import os
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine, get_session
from main import app
from models.support_guide import SupportGuideRevision
from services.guide_markdown import render_guide_markdown
from services.guide_service import guide_reference_date

REFERENCE_DATE = date(2026, 11, 20)
GUIDES_URL = "/api/v1/guides"
LOAN_BODY = (
    "# Loan device policy\n\n"
    "The current pickup point is **Office B**. "
    "Follow the [after-hours procedure](after-hours-support.md#check-the-agreement).\n"
)
LOAN_LINK = "Follow the [loan device policy](loan-device-policy-v2.md#pickup-and-return)."


def seed_guides(engine):
    rows = [
        ("GUIDE-101", "1.0", "Loan device policy", "archived", "2026-01-01", "2026-11-15",
         "archive/loan-device-policy-v1.md", "Archived collection at Office A."),
        ("GUIDE-101", "2.0", "Loan device policy", "published", "2026-11-16", None,
         "current/loan-device-policy-v2.md", LOAN_BODY),
        ("GUIDE-101", "3.0", "Loan device policy", "draft", "2026-11-19", None,
         "drafts/loan-device-policy-v3.md", "Draft collection at Office C."),
        ("GUIDE-101", "4.0", "Temporary device policy", "published", "2026-12-01", None,
         "current/temporary-device-policy.md", "Future collection at Office D."),
        ("GUIDE-102", "1.0", "Laptop will not start", "published", "2026-10-19", None,
         "current/laptop-will-not-start.md", LOAN_LINK),
        ("GUIDE-103", "1.0", "After-hours support", "published", "2026-10-01", None,
         "current/after-hours-support.md", "## Check the agreement\n\nContact dispatch."),
        ("GUIDE-104", "1.0", "Device replacement checklist", "published", "2026-10-15", None,
         "current/device-replacement.md", LOAN_LINK),
        ("GUIDE-105", "1.0", "Ticket priority and handover", "published", "2026-10-20", None,
         "current/ticket-handover.md", "Record the next action."),
        ("GUIDE-106", "1.0", "Sign-in and MFA problems", "published", "2026-10-20", None,
         "current/sign-in-and-mfa.md", "Identify the issue."),
        ("GUIDE-107", "1.0", "Expired guide", "published", "2026-10-19", "2026-11-19",
         "current/expired.md", "Superseded instructions."),
        ("GUIDE-108", "1.0", "Future guide", "published", "2026-12-01", None,
         "current/future.md", "Forthcoming instructions."),
        ("GUIDE-109", "1.0", "Archived guide", "archived", "2026-11-19", None,
         "archive/archived.md", "Retired instructions."),
        ("GUIDE-110", "1.0", "Draft guide", "draft", None, None,
         "drafts/draft.md", "Unpublished instructions."),
    ]
    with Session(engine) as session:
        for guide_id, version, title, status, start, end, path, body in rows:
            session.add(SupportGuideRevision(
                guide_id=guide_id,
                version=version,
                title=title,
                status=status,
                effective_from=date.fromisoformat(start) if start else None,
                effective_until=date.fromisoformat(end) if end else None,
                source_path=path,
                markdown_body=body,
            ))
        session.commit()


def guide_client(engine, monkeypatch):
    def test_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, test_session)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: REFERENCE_DATE)
    return TestClient(app)


@pytest.fixture
def guide_engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        SupportGuideRevision.__table__.create(engine)
        seed_guides(engine)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def client(guide_engine, monkeypatch):
    with guide_client(guide_engine, monkeypatch) as test_client:
        yield test_client


def test_current_list_and_detail_agree(client):
    response = client.get(GUIDES_URL, params={"q": " \t "})
    assert response.status_code == 200
    payload = response.json()
    assert (payload["total"], payload["limit"], payload["offset"]) == (6, 20, 0)
    assert [item["guide_id"] for item in payload["items"]] == [f"GUIDE-{i}" for i in range(101, 107)]
    assert payload["items"][0] == {
        "guide_id": "GUIDE-101",
        "title": "Loan device policy",
        "version": "2.0",
        "effective_from": "2026-11-16",
        "effective_until": None,
    }

    detail = client.get(f"{GUIDES_URL}/GUIDE-101").json()
    markdown = detail.pop("markdown_body")
    assert detail == payload["items"][0]
    assert "**Office B**" in markdown
    assert f"[after-hours procedure]({GUIDES_URL}/GUIDE-103#check-the-agreement)" in markdown
    assert client.get(f"{GUIDES_URL}/GUIDE-103").status_code == 200


def test_guide_pagination(client):
    response = client.get(GUIDES_URL, params={"limit": 2, "offset": 1}).json()
    assert [item["guide_id"] for item in response["items"]] == ["GUIDE-102", "GUIDE-103"]
    assert (response["total"], response["limit"], response["offset"]) == (6, 2, 1)
    assert client.get(GUIDES_URL, params={"offset": 6}).json() == {
        "items": [], "total": 6, "limit": 20, "offset": 6,
    }


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "\x00"}])
def test_invalid_guide_queries_return_422(client, params):
    assert client.get(GUIDES_URL, params=params).status_code == 422


def test_only_eligible_published_guides_can_be_read(client, monkeypatch):
    for missing in ("GUIDE-107", "GUIDE-108", "GUIDE-109", "GUIDE-110", "UNKNOWN"):
        assert client.get(f"{GUIDES_URL}/{missing}").status_code == 404

    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: date(2026, 11, 19))
    expiring = client.get(f"{GUIDES_URL}/GUIDE-107").json()
    assert expiring["effective_until"] == "2026-11-19"
    assert "GUIDE-107" in {item["guide_id"] for item in client.get(GUIDES_URL).json()["items"]}


def test_links_keep_working_when_another_revision_becomes_effective(client, guide_engine, monkeypatch):
    for reference_date, version, office in (
        (REFERENCE_DATE, "2.0", "Office B"),
        (date(2026, 12, 1), "4.0", "Office D"),
    ):
        monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: reference_date)
        for source_id in ("GUIDE-102", "GUIDE-104"):
            detail = client.get(f"{GUIDES_URL}/{source_id}").json()
            assert f"[loan device policy]({GUIDES_URL}/GUIDE-101#pickup-and-return)" in detail["markdown_body"]
        linked_guide = client.get(f"{GUIDES_URL}/GUIDE-101").json()
        assert linked_guide["version"] == version
        assert office in linked_guide["markdown_body"]
        assert client.get(GUIDES_URL).json()["items"][0]["version"] == version

    with Session(guide_engine) as session:
        assert session.scalar(select(SupportGuideRevision.markdown_body).where(
            SupportGuideRevision.guide_id == "GUIDE-102"
        )) == LOAN_LINK


def test_markdown_renders_relative_links_and_keeps_external_urls():
    body = (
        "- [**Next guide**][next]\n"
        "- [Missing](../unknown.md) and [expired](expired.md)\n"
        "- [External](https://example.org/help?q=loan#setup) and [anchor](#heading)\n\n"
        "```markdown\n[Example](example.md)\n```\n\n"
        "[next]: ../current/next%20guide.md#details\n"
    )
    rendered = render_guide_markdown(
        body,
        source_path="current/example.md",
        guide_ids_by_path={"current/next guide.md": "GUIDE-103"},
        guide_url=lambda guide_id: f"{GUIDES_URL}/{guide_id}",
    )

    assert f"[**Next guide**]({GUIDES_URL}/GUIDE-103#details)" in rendered
    assert "- Missing and expired\n" in rendered
    assert "../unknown.md" not in rendered and "expired.md" not in rendered
    assert "[External](https://example.org/help?q=loan#setup) and [anchor](#heading)" in rendered
    assert "```markdown\n[Example](example.md)\n```" in rendered


def test_guide_response_fields_are_documented_in_openapi():
    openapi = app.openapi()
    schemas = openapi["components"]["schemas"]
    assert set(schemas["GuideSearchResponse"]["properties"]) == {"items", "total", "limit", "offset"}
    assert set(schemas["GuideDetail"]["properties"]) == {
        "guide_id", "title", "version", "effective_from", "effective_until", "markdown_body",
    }
    assert "404" in openapi["paths"][f"{GUIDES_URL}/{{guide_id}}"]["get"]["responses"]


@pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to verify guide search in PostgreSQL.",
)
def test_postgresql_full_text_search_and_index(monkeypatch):
    admin = get_engine()
    schema = f"guide_search_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    migration_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    index_name = "ix_support_guide_revisions_search"
    try:
        monkeypatch.setattr("database.session.get_engine", lambda: engine)
        command.upgrade(migration_config, "head")
        command.check(migration_config)
        indexes = inspect(engine).get_indexes("support_guide_revisions")
        assert any(index["name"] == index_name and index["dialect_options"]["postgresql_using"] == "gin"
                   for index in indexes)

        seed_guides(engine)
        with guide_client(engine, monkeypatch) as test_client:
            page = test_client.get(GUIDES_URL, params={"q": "loans!", "limit": 1})
            assert page.status_code == 200
            assert page.json()["total"] == 3
            detail = test_client.get(f"{GUIDES_URL}/GUIDE-101").json()
            assert page.json()["items"][0]["version"] == detail["version"] == "2.0"
            assert "Office B" in detail["markdown_body"]

            title_match = test_client.get(GUIDES_URL, params={"q": "checklist"}).json()
            body_match = test_client.get(GUIDES_URL, params={"q": "dispatch"}).json()
            assert [item["guide_id"] for item in title_match["items"]] == ["GUIDE-104"]
            assert [item["guide_id"] for item in body_match["items"]] == ["GUIDE-103"]
            for query in ("archived collection", "draft collection", "future collection", "superseded", "!()"):
                assert test_client.get(GUIDES_URL, params={"q": query}).json() == {
                    "items": [], "total": 0, "limit": 20, "offset": 0,
                }

            monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: date(2026, 12, 1))
            assert test_client.get(GUIDES_URL, params={"q": "future collection"}).json()["items"][0]["version"] == "4.0"
            assert test_client.get(GUIDES_URL, params={"q": "loan policy"}).json()["total"] == 2

        command.downgrade(migration_config, "0045_devices")
        assert not any(index["name"] == index_name for index in inspect(engine).get_indexes("support_guide_revisions"))
        command.upgrade(migration_config, "head")
        with Session(engine) as session:
            assert session.get(SupportGuideRevision, ("GUIDE-101", "2.0")).markdown_body == LOAN_BODY
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
