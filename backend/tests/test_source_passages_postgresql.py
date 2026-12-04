import os
import shutil
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PageObject
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.dialects.postgresql import plainto_tsquery
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine, get_session
from main import app
from models.customer import Customer
from models.source_passage import (
    AGREEMENT_PASSAGE_SEARCH_VECTOR,
    GUIDE_PASSAGE_SEARCH_VECTOR,
    PASSAGE_SEARCH_CONFIG,
    AgreementPassage,
    GuidePassage,
)
from models.support_agreement import SupportAgreement
from models.support_guide import SupportGuideRevision
from services.agreement_import import import_agreements
from services.guide_import import import_guides, read_guides
from services.guide_service import guide_reference_date
from services.source_passage_service import backfill_source_passages

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test passages against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE_GUIDES = Path(__file__).parent / "fixtures" / "guides"
LOAN_GUIDE = Path("current") / "loan-device-policy-v2.md"
GUIDE_KEY = ("GUIDE-101", "2.0")
AGREEMENT_ID = "AGR-002-2026B"
PDF_URL = f"/api/v1/agreements/{AGREEMENT_ID}/pdf"
LOAN_CLAUSE = "Loan laptop coverage is included."
GUIDE_PASSAGES = select(GuidePassage).where(
    GuidePassage.guide_id == GUIDE_KEY[0],
    GuidePassage.version == GUIDE_KEY[1],
).order_by(GuidePassage.position)
AGREEMENT_PASSAGES = select(AgreementPassage).where(
    AgreementPassage.agreement_id == AGREEMENT_ID,
).order_by(AgreementPassage.page_number)


@pytest.fixture
def pg_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"source_passages_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


def migrate(engine: Engine, revision: str = "head") -> None:
    with patch("database.session.get_engine", return_value=engine):
        command.upgrade(Config(str(BACKEND / "alembic.ini")), revision)


def seed_customer(session: Session) -> None:
    session.add(
        Customer(
            customer_id="CUST-002",
            organisation_name="North Clinic",
            support_email="it@example.test",
            site="Office B",
        )
    )


@pytest.fixture
def factory(pg_engine: Engine) -> sessionmaker[Session]:
    migrate(pg_engine)
    factory = sessionmaker(bind=pg_engine)
    with factory.begin() as session:
        seed_customer(session)
    return factory


@pytest.fixture
def client(factory, monkeypatch) -> Iterator[TestClient]:
    def override_session():
        with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, override_session)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: date(2026, 11, 20))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def pack(tmp_path: Path, make_pdf) -> Path:
    (tmp_path / "data").mkdir()
    (tmp_path / "agreements").mkdir()
    (tmp_path / "data" / "agreement-index.csv").write_text(
        "agreement_id,customer_id,title,support_plan,valid_from,valid_until,pdf_path\n"
        "AGR-002-2026B,CUST-002,Premium IT support,Premium,2026-10-01,2027-09-30,agreements/loan.pdf\n",
        encoding="utf-8",
    )
    (tmp_path / "agreements" / "loan.pdf").write_bytes(
        make_pdf(LOAN_CLAUSE, "Check stock before confirming collection.")
    )
    shutil.copytree(SAMPLE_GUIDES, tmp_path / "guides")
    return tmp_path


def prepare_imports(factory: sessionmaker[Session], pack: Path) -> None:
    with factory.begin() as session:
        import_guides(session, pack)
        import_agreements(session, pack)


def match_text(vector, query: str):
    return vector.bool_op("@@")(plainto_tsquery(PASSAGE_SEARCH_CONFIG, query))


def test_imported_passages_support_postgresql_search_and_source_links(factory, pack, client, pg_engine):
    prepare_imports(factory, pack)

    schema = inspect(pg_engine)
    for table in (GuidePassage.__tablename__, AgreementPassage.__tablename__):
        assert any(
            index["dialect_options"].get("postgresql_using") == "gin"
            for index in schema.get_indexes(table)
        )

    with factory() as session:
        guide = session.scalars(GUIDE_PASSAGES.where(
            match_text(GUIDE_PASSAGE_SEARCH_VECTOR, "pickup return"),
        )).one()
        assert (guide.guide_id, guide.version, guide.heading, guide.heading_anchor) == (
            "GUIDE-101", "2.0", "Pickup and return", "pickup-and-return",
        )
        assert "Office B" in guide.text
        assert guide.source_url == "/api/v1/guides/GUIDE-101?version=2.0#pickup-and-return"
        pdf = session.scalars(AGREEMENT_PASSAGES.where(
            match_text(AGREEMENT_PASSAGE_SEARCH_VECTOR, "loan laptops coverage"),
        )).one()
        assert (pdf.agreement_id, pdf.page_number, pdf.source_url) == (AGREEMENT_ID, 1, PDF_URL)
        assert LOAN_CLAUSE in pdf.text
        assert session.get(SupportAgreement, AGREEMENT_ID).pdf_text_status == "available"

    response = client.get(guide.source_url.split("#", 1)[0])
    assert response.status_code == 200
    assert response.json()["version"] == guide.version
    assert "## Pickup and return" in response.json()["markdown_body"]
    response = client.get(pdf.source_url)
    assert response.status_code == 200
    assert response.content == (pack / "agreements" / "loan.pdf").read_bytes()


def test_reimport_keeps_one_copy_and_replaces_removed_passages(factory, pack, make_pdf):
    prepare_imports(factory, pack)
    with factory() as session:
        first_guides = [(row.position, row.text) for row in session.scalars(GUIDE_PASSAGES)]
        first_pdf = [(row.page_number, row.text) for row in session.scalars(AGREEMENT_PASSAGES)]

    prepare_imports(factory, pack)
    with factory() as session:
        assert [(row.position, row.text) for row in session.scalars(GUIDE_PASSAGES)] == first_guides
        assert [(row.page_number, row.text) for row in session.scalars(AGREEMENT_PASSAGES)] == first_pdf

    guide_file = pack / "guides" / LOAN_GUIDE
    guide_file.write_text(
        guide_file.read_text(encoding="utf-8").split("\n## Pickup and return", 1)[0],
        encoding="utf-8",
    )
    (pack / "agreements" / "loan.pdf").write_bytes(make_pdf("Confirm replacement coverage."))
    prepare_imports(factory, pack)

    with factory() as session:
        remaining_guides = list(session.scalars(GUIDE_PASSAGES))
        assert "eligibility-and-stock" in {row.heading_anchor for row in remaining_guides}
        assert "pickup-and-return" not in {row.heading_anchor for row in remaining_guides}
        assert "after-hours" not in {row.heading_anchor for row in remaining_guides}
        remaining_pdf = session.scalars(AGREEMENT_PASSAGES).one()
        assert remaining_pdf.page_number == 1
        assert "Confirm replacement coverage." in remaining_pdf.text


def test_saved_guide_citation_opens_its_revision_when_current_guide_changes(factory, pack, client):
    prepare_imports(factory, pack)
    with factory() as session:
        cited = session.scalars(GUIDE_PASSAGES.where(GuidePassage.heading_anchor == "pickup-and-return")).one()
        source_url = cited.source_url

    guide_file = pack / "guides" / LOAN_GUIDE
    original = guide_file.read_text(encoding="utf-8")
    guide_file.write_text(original.replace("status: published", "status: archived"), encoding="utf-8")
    newer = original.replace('version: "2.0"', 'version: "4.0"').replace(
        "effective_from: 2026-11-16", "effective_from: 2026-11-19"
    ).replace("Office B", "Office D")
    guide_file.with_name("loan-device-policy-v4.md").write_text(newer, encoding="utf-8")
    future = newer.replace('version: "4.0"', 'version: "5.0"').replace(
        "effective_from: 2026-11-19", "effective_from: 2026-11-25"
    )
    guide_file.with_name("loan-device-policy-v5.md").write_text(future, encoding="utf-8")
    with factory.begin() as session:
        import_guides(session, pack)

    current = client.get("/api/v1/guides/GUIDE-101")
    assert current.json()["version"] == "4.0"
    assert "Office D" in current.json()["markdown_body"]
    cited_revision = client.get(source_url.split("#", 1)[0])
    assert cited_revision.status_code == 200
    assert cited_revision.json()["version"] == "2.0"
    assert "Office B" in cited_revision.json()["markdown_body"]
    for version in ("3.0", "5.0", "99.0"):
        assert client.get("/api/v1/guides/GUIDE-101", params={"version": version}).status_code == 404


@pytest.mark.parametrize("refresh", ["backfill", "reimport"])
def test_passages_stay_in_sync_when_session_already_loaded_an_older_source(factory, pack, make_pdf, refresh):
    prepare_imports(factory, pack)
    guide_file = pack / "guides" / LOAN_GUIDE
    pdf_file = pack / "agreements" / "loan.pdf"
    original_markdown = guide_file.read_text(encoding="utf-8")
    original_pdf = pdf_file.read_bytes()
    updated_markdown = original_markdown.replace("Office B", "Office D")
    updated_pdf = make_pdf("Updated loan coverage.")

    with factory.begin() as writer:
        loaded_guide = writer.get(SupportGuideRevision, GUIDE_KEY)
        loaded_agreement = writer.get(SupportAgreement, AGREEMENT_ID)
        assert "Office B" in loaded_guide.markdown_body
        assert loaded_agreement.pdf_content == original_pdf
        guide_file.write_text(updated_markdown, encoding="utf-8")
        pdf_file.write_bytes(updated_pdf)
        prepare_imports(factory, pack)

        if refresh == "backfill":
            backfill_source_passages(writer)
            expected_office, expected_pdf, expected_clause = "Office D", updated_pdf, "Updated loan coverage."
        else:
            guide_file.write_text(original_markdown, encoding="utf-8")
            pdf_file.write_bytes(original_pdf)
            import_guides(writer, pack)
            import_agreements(writer, pack)
            expected_office, expected_pdf, expected_clause = "Office B", original_pdf, LOAN_CLAUSE

    with factory() as session:
        actual_guide = session.get(SupportGuideRevision, GUIDE_KEY)
        actual_agreement = session.get(SupportAgreement, AGREEMENT_ID)
        actual_section = session.scalars(GUIDE_PASSAGES.where(GuidePassage.heading_anchor == "pickup-and-return")).one()
        actual_page = session.scalars(AGREEMENT_PASSAGES).first()
        assert expected_office in actual_guide.markdown_body
        assert expected_office in actual_section.text
        assert actual_agreement.pdf_content == expected_pdf
        assert expected_clause in actual_page.text


def test_import_warns_about_no_text_and_keeps_original_pdf_available(factory, pack, client, make_pdf):
    prepare_imports(factory, pack)
    blank_pdf = make_pdf(None)
    (pack / "agreements" / "loan.pdf").write_bytes(blank_pdf)
    with factory.begin() as session:
        result = import_agreements(session, pack)
    assert any(AGREEMENT_ID in warning and "text" in warning.lower() for warning in result.warnings)

    with factory() as session:
        assert session.get(SupportAgreement, AGREEMENT_ID).pdf_text_status == "unavailable"
        assert session.scalars(AGREEMENT_PASSAGES).all() == []

    response = client.get(PDF_URL)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == blank_pdf


def test_oversized_pdf_page_does_not_roll_back_the_agreement_import(factory, pack, client, monkeypatch, make_pdf):
    original_pdf = make_pdf(LOAN_CLAUSE)
    (pack / "agreements" / "loan.pdf").write_bytes(original_pdf)
    extracted_text = LOAN_CLAUSE + " " + " ".join(f"lookup{i}" for i in range(120_000))
    monkeypatch.setattr(PageObject, "extract_text", lambda self: extracted_text)

    with factory.begin() as session:
        result = import_agreements(session, pack)
    assert result.created == 1
    assert any("PDF page 1 searchable text was limited" in warning for warning in result.warnings)

    with factory() as session:
        passage = session.scalars(AGREEMENT_PASSAGES.where(
            match_text(AGREEMENT_PASSAGE_SEARCH_VECTOR, "loan laptop coverage"),
        )).one()
        assert passage.page_number == 1
        assert LOAN_CLAUSE in passage.text
        assert len(passage.text) < len(extracted_text)
        assert session.get(SupportAgreement, AGREEMENT_ID).pdf_text_status == "partial"
    assert client.get(PDF_URL).content == original_pdf


def test_backfill_prepares_preexisting_sources_without_duplicates(pg_engine, make_pdf):
    migrate(pg_engine, "0043_ticket_history_indexes")
    factory = sessionmaker(bind=pg_engine)
    guide_record = next(
        row for row in read_guides(SAMPLE_GUIDES) if (row.guide_id, row.version) == GUIDE_KEY
    )
    original_pdf = make_pdf(LOAN_CLAUSE)
    with factory.begin() as session:
        seed_customer(session)
        session.add(SupportGuideRevision(**asdict(guide_record)))
        session.flush()
        session.execute(text("""
            INSERT INTO support_agreements
                (agreement_id, customer_id, title, support_plan, valid_from, valid_until, pdf_content)
            VALUES (:agreement_id, 'CUST-002', 'Premium IT support', 'Premium',
                '2026-10-01', '2027-09-30', :pdf_content)
        """), {"agreement_id": AGREEMENT_ID, "pdf_content": original_pdf})

    migrate(pg_engine)
    with factory() as session:
        assert session.get(SupportAgreement, AGREEMENT_ID).pdf_text_status == "pending"
        assert session.scalars(GUIDE_PASSAGES).all() == []
        assert session.scalars(AGREEMENT_PASSAGES).all() == []

    for _ in range(2):
        with factory.begin() as session:
            result = backfill_source_passages(session)
            assert (result.guide_revisions, result.agreements) == (1, 1)
            assert not result.warnings
        with factory() as session:
            stored_guides = [row.heading_anchor for row in session.scalars(GUIDE_PASSAGES)]
            assert stored_guides.count("pickup-and-return") == 1
            assert session.scalars(AGREEMENT_PASSAGES).one().page_number == 1
            stored_agreement = session.get(SupportAgreement, AGREEMENT_ID)
            assert stored_agreement.pdf_text_status == "available"
            assert stored_agreement.pdf_content == original_pdf
