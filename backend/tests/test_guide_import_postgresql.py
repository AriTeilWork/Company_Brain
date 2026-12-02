"""Guide import against PostgreSQL in an isolated, temporary schema.

Opt-in: set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 and DATABASE_URL. The
database user must be allowed to create schemas. Each test creates its own
schema, applies all migrations and drops the schema afterwards.
"""

import os
import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine, get_session
from main import app
from models.support_guide import SupportGuideRevision
from services.guide_import import GuideImportError, import_guides
from services.guide_service import guide_reference_date

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the import against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE_GUIDES = Path(__file__).parent / "fixtures" / "guides"
GUIDES_URL = "/api/v1/guides"


@pytest.fixture
def pg_factory() -> Iterator[sessionmaker[Session]]:
    admin = get_engine()
    schema = f"guide_import_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            alembic_command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        yield sessionmaker(bind=engine)
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_guides(session, path)


def revisions(factory: sessionmaker[Session]) -> list[tuple[str, str, str]]:
    with factory() as session:
        rows = session.scalars(
            select(SupportGuideRevision).order_by(
                SupportGuideRevision.guide_id, SupportGuideRevision.version
            )
        )
        return [(r.guide_id, r.version, r.status) for r in rows]


def test_import_and_reimport(pg_factory):
    first = run_import(pg_factory, SAMPLE_GUIDES)
    second = run_import(pg_factory, SAMPLE_GUIDES)

    assert (first.created, second.created, second.unchanged) == (8, 0, 8)
    statuses = [row[2] for row in revisions(pg_factory)]
    assert (statuses.count("published"), statuses.count("archived"), statuses.count("draft")) == (6, 1, 1)


def test_update_changes_only_the_edited_revision(pg_factory, tmp_path):
    guides = tmp_path / "guides"
    shutil.copytree(SAMPLE_GUIDES, guides)
    run_import(pg_factory, guides)
    loan = guides / "current" / "loan-device-policy-v2.md"
    loan.write_text(loan.read_text(encoding="utf-8").replace("Office B", "Office E"), encoding="utf-8")

    result = run_import(pg_factory, guides)

    assert (result.created, result.updated, result.unchanged) == (0, 1, 7)


def test_invalid_metadata_rolls_back_everything(pg_factory, tmp_path):
    guides = tmp_path / "guides"
    shutil.copytree(SAMPLE_GUIDES, guides)
    (guides / "current" / "zz-broken.md").write_text(
        '---\nid: GUIDE-900\ntitle: Broken\nversion: "1.0"\nstatus: published\n---\n\n# Broken\n',
        encoding="utf-8",
    )

    with pytest.raises(GuideImportError, match="zz-broken.md"):
        run_import(pg_factory, guides)
    assert revisions(pg_factory) == []


def test_database_clash_rolls_back_the_transaction(pg_factory, tmp_path):
    run_import(pg_factory, SAMPLE_GUIDES)
    later = tmp_path / "later" / "current"
    later.mkdir(parents=True)
    (later / "loan-v2-1.md").write_text(
        '---\nid: GUIDE-101\ntitle: Loan device policy\nversion: "2.1"\nstatus: published\n'
        "effective_from: 2026-11-16\n---\n\n# Loan device policy\n",
        encoding="utf-8",
    )

    with pytest.raises(GuideImportError, match="two published revisions of GUIDE-101"):
        run_import(pg_factory, later.parent)
    assert len(revisions(pg_factory)) == 8


def test_full_text_search_and_links_after_import(pg_factory, monkeypatch):
    run_import(pg_factory, SAMPLE_GUIDES)

    def session_override():
        with pg_factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: date(2026, 11, 20))
    with TestClient(app) as client:
        found = client.get(GUIDES_URL, params={"q": "loan"}).json()
        loan = client.get(f"{GUIDES_URL}/GUIDE-101").json()

    assert "GUIDE-101" in {item["guide_id"] for item in found["items"]}
    assert loan["version"] == "2.0"
    assert f"[after-hours procedure]({GUIDES_URL}/GUIDE-103)" in loan["markdown_body"]
