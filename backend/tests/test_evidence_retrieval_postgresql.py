import os
from datetime import date, datetime, timezone
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urldefrag
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import websearch_to_tsquery
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from conftest import WORKER_A
from database.session import get_engine, get_session
from main import app
from models.source_passage import PASSAGE_SEARCH_CONFIG, GuidePassage
from models.support_agreement import SupportAgreement
from models.support_guide import SupportGuideRevision
from services.agreement_import import import_agreements
from services.customer_import import import_customers
from services.device_import import import_devices
from services.evidence_retrieval import (
    AFTER_HOURS_SEARCH_TERMS,
    LOAN_SEARCH_TERMS,
    agreement_passage_matches,
    guide_passage_matches,
    retrieve_evidence,
)
from services.guide_import import import_guides
from services.guide_service import guide_reference_date

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test evidence against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
DAY = date(2026, 11, 20)
AGREEMENT_ID = "AGR-002-2026B"
QUESTION = (
    "Laptop LT-1042 will not start at 17:30 on 20 November 2026. "
    "Does the customer's agreement include a loan laptop, and who handles the request on Friday evening?"
)
EXPECTED = {
    (AGREEMENT_ID, 1),
    ("GUIDE-101", "eligibility-and-stock"),
    ("GUIDE-103", "escalate-eligible-cases"),
}


@pytest.fixture
def evidence_db(tmp_path, make_pdf):
    schema = f"retrieval_test_{uuid4().hex}"
    admin = get_engine()
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        factory = sessionmaker(bind=engine)
        (tmp_path / "data").mkdir()
        (tmp_path / "agreements").mkdir()
        (tmp_path / "data" / "agreement-index.csv").write_text(
            "agreement_id,customer_id,title,support_plan,valid_from,valid_until,pdf_path\n"
            "AGR-002-2026A,CUST-002,Previous support,Standard,2025-10-01,2026-09-30,agreements/old.pdf\n"
            "AGR-002-2026B,CUST-002,Premium IT support,Premium,2026-10-01,2027-09-30,agreements/current.pdf\n"
            "AGR-001-2026A,CUST-001,Other customer support,Standard,2026-10-01,2027-09-30,agreements/other.pdf\n",
            encoding="utf-8",
        )
        (tmp_path / "agreements" / "old.pdf").write_bytes(make_pdf("Previous loan laptop terms."))
        (tmp_path / "agreements" / "current.pdf").write_bytes(
            make_pdf("Loan laptop coverage is included.", "Contact details for the Service Desk.")
        )
        (tmp_path / "agreements" / "other.pdf").write_bytes(make_pdf("Loan laptop terms for the other customer."))
        with factory.begin() as session:
            import_customers(session, FIXTURES / "customers.csv")
            import_devices(session, FIXTURES / "devices.csv")
            import_guides(session, FIXTURES / "guides")
            import_agreements(session, tmp_path)
        yield factory
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))


def _keys(result):
    return {(passage.source_id, passage.page_number or passage.heading_anchor) for passage in result.passages}


@pytest.mark.parametrize(("incident_at", "agreement_id"), [
    (None, AGREEMENT_ID),
    ("2026-10-01T00:00:00+07:00", "AGR-002-2026A"),
])
def test_ask_returns_resolving_sources_from_postgresql(evidence_db, ask_redis, monkeypatch, incident_at, agreement_id):
    def override_session():
        with evidence_db() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, override_session)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: DAY)
    worker = {"Authorization": f"Bearer {WORKER_A}"}
    with TestClient(app) as client, patch("services.evidence_retrieval.guide_reference_date", return_value=DAY):
        accepted = client.post("/api/v1/ask", json={"question": QUESTION, "incident_at": incident_at})
        assert accepted.status_code == 202
        job = accepted.json()
        lease = client.post("/api/v1/worker/jobs/claim", headers=worker).json()
        assert lease["job_id"] == job["job_id"]
        cited_ids = [row["passage_id"] for row in lease["evidence"]]
        completed = client.post(
            f"/api/v1/worker/jobs/{job['job_id']}/result",
            headers={**worker, "X-Worker-Lease-Token": lease["lease_token"]},
            json={"status": "answered", "answer": "Loan coverage is included.", "cited_passage_ids": cited_ids},
        )
        assert completed.status_code == 204
        answer = client.get(
            accepted.headers["location"], headers={"Authorization": f"Bearer {job['poll_token']}"},
        ).json()
        assert answer["status"] == "answered"
        expected = (EXPECTED - {(AGREEMENT_ID, 1)}) | {(agreement_id, 1)}
        assert expected <= {
            (source["source_id"], source["page_number"] or source["heading_anchor"]) for source in answer["sources"]
        }
        assert {source["source_id"] for source in answer["sources"] if source["kind"] == "agreement"} == {agreement_id}
        assert [source["passage_id"] for source in answer["sources"]] == cited_ids
        for source in answer["sources"]:
            url, fragment = urldefrag(source["source_url"])
            response = client.get(url)
            assert response.status_code == 200
            if source["kind"] == "guide":
                assert fragment == source["heading_anchor"]
                assert response.json()["version"] == source["version"]
            else:
                assert fragment == f"page={source['page_number']}"
                assert response.headers["content-type"] == "application/pdf"


def test_scenario_retrieves_the_clause_and_both_guides_with_resolving_sources(evidence_db, monkeypatch):
    def override_session():
        with evidence_db() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, override_session)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: DAY)
    with evidence_db() as session:
        session.add(SupportGuideRevision(
            guide_id="GUIDE-101", version="4.0", status="published", effective_from=date(2026, 11, 21),
            title="Future loan policy", markdown_body="# Future loan policy", source_path="future.md",
        ))
        session.flush()
        session.add_all([
            GuidePassage(guide_id="GUIDE-101", version=version, position=50, heading="Loan laptop terms",
                         heading_anchor="loan-laptop-terms", text=f"Loan laptop. Loan laptop. {office}")
            for version, office in (("3.0", "Office C"), ("4.0", "Future Office"))
        ])
        session.commit()
        with patch("services.evidence_retrieval.guide_reference_date", return_value=date(2027, 10, 1)):
            result = retrieve_evidence(session, QUESTION, guide_date=DAY)
            assert result == retrieve_evidence(session, QUESTION, guide_date=DAY)

    assert result.status == "found"
    assert not result.issues
    assert [(ref.kind, ref.record_id) for ref in result.records] == [
        ("device", "LT-1042"), ("customer", "CUST-002"), ("agreement", AGREEMENT_ID),
    ]
    assert len(result.passages) <= 8
    assert len(result.passages) == len({passage.passage_id for passage in result.passages})
    assert EXPECTED <= _keys(result)
    assert {passage.version for passage in result.passages if passage.source_id == "GUIDE-101"} == {"2.0"}
    assert not any("Office A" in passage.text or "Office C" in passage.text for passage in result.passages)
    assert {passage.source_id for passage in result.passages if passage.kind == "agreement"} == {AGREEMENT_ID}

    with TestClient(app) as client:
        for ref in result.records:
            assert client.get(ref.source_url).status_code == 200
        for passage in result.passages:
            url, fragment = urldefrag(passage.source_url)
            response = client.get(url)
            assert response.status_code == 200
            if passage.kind == "guide":
                assert fragment == passage.heading_anchor
                assert response.json()["version"] == passage.version
                assert passage.heading in response.json()["markdown_body"]
            else:
                assert fragment == f"page={passage.page_number}"
                assert response.headers["content-type"] == "application/pdf"


@pytest.mark.parametrize("incident_at", [date(2026, 10, 1), date(2027, 9, 30), datetime(2026, 9, 30, 21, 30, tzinfo=timezone.utc)])
def test_agreement_dates_are_inclusive_in_helsinki(evidence_db, incident_at):
    with evidence_db() as session:
        result = retrieve_evidence(session, "Does CUST-002 have loan laptop coverage?", incident_at=incident_at, guide_date=DAY)
    assert result.status == "found"
    assert (AGREEMENT_ID, 1) in _keys(result)


def test_agreement_uses_helsinki_today_when_question_has_no_date(evidence_db):
    with evidence_db() as session, patch("services.evidence_retrieval.guide_reference_date", return_value=DAY):
        result = retrieve_evidence(session, "Does the agreement for LT-1042 cover a loan laptop?")
    assert result.status == "found"
    assert (AGREEMENT_ID, 1) in _keys(result)


def test_iso_date_in_the_question_overrides_today(evidence_db):
    question = "Does the agreement for LT-1042 cover a loan laptop on 2026-10-01?"
    with evidence_db() as session, patch("services.evidence_retrieval.guide_reference_date", return_value=date(2027, 10, 1)):
        result = retrieve_evidence(session, question, guide_date=DAY)
    assert result.status == "found"
    assert (AGREEMENT_ID, 1) in _keys(result)


def test_missing_agreement_leaves_only_general_policy_evidence(evidence_db):
    with evidence_db() as session:
        result = retrieve_evidence(session, "Does CUST-002 have loan laptop coverage?", incident_at=date(2027, 10, 1), guide_date=DAY)
    assert result.status == "insufficient_evidence"
    assert {issue.code for issue in result.issues} == {"missing_agreement", "insufficient_evidence"}
    assert result.passages and all(passage.kind == "guide" for passage in result.passages)


def test_overlap_returns_two_candidate_ids_without_using_either_contract(evidence_db, make_pdf):
    with evidence_db.begin() as session:
        session.add(SupportAgreement(
            agreement_id="AGR-002-OVERLAP", customer_id="CUST-002", title="Duplicate support", support_plan="Standard",
            valid_from=DAY, valid_until=DAY, pdf_content=make_pdf("Loan laptop is excluded."),
        ))
    with evidence_db() as session:
        result = retrieve_evidence(session, QUESTION, guide_date=DAY)
    assert result.status == "insufficient_evidence"
    overlap = next(issue for issue in result.issues if issue.code == "ambiguous_agreement")
    assert set(overlap.references) == {AGREEMENT_ID, "AGR-002-OVERLAP"}
    assert all(passage.kind == "guide" for passage in result.passages)
    assert all(ref.kind != "agreement" for ref in result.records)


@pytest.mark.parametrize(("question", "code"), [
    ("Does LT-9999 have loan laptop coverage?", "unknown_device_id"),
    ("Does CUST-999 have loan laptop coverage?", "unknown_customer_id"),
    ("Does CUST-001 cover a loan laptop for LT-1042?", "device_customer_mismatch"),
    ("Does LT-1042 or LT-1043 have loan laptop coverage?", "ambiguous_device_id"),
    ("Does LT-1042 have a loan laptop on 31 November 2026?", "invalid_incident_date"),
])
def test_bad_identifiers_and_dates_are_reported_without_contract_evidence(evidence_db, question, code):
    with evidence_db() as session:
        result = retrieve_evidence(session, question, guide_date=DAY)
    assert result.status == "insufficient_evidence"
    assert code in {issue.code for issue in result.issues}
    assert all(passage.kind == "guide" for passage in result.passages)


def test_unavailable_extract_is_distinguishable_from_a_missing_agreement(evidence_db):
    with evidence_db.begin() as session:
        session.get(SupportAgreement, AGREEMENT_ID).pdf_text_status = "unavailable"
        session.execute(text("DELETE FROM agreement_passages WHERE agreement_id = :id"), {"id": AGREEMENT_ID})
    with evidence_db() as session:
        result = retrieve_evidence(session, QUESTION, guide_date=DAY)
    assert result.status == "insufficient_evidence"
    assert {issue.code for issue in result.issues} == {"agreement_text_unavailable", "insufficient_evidence"}
    assert any(ref.record_id == AGREEMENT_ID for ref in result.records)


def test_unsupported_and_partially_supported_questions_are_explicit(evidence_db):
    with evidence_db() as session:
        unsupported = retrieve_evidence(session, "Can you restore a deleted blockchain wallet?", guide_date=DAY)
        unrelated_loan = retrieve_evidence(session, "Can you approve a home loan?", guide_date=DAY)
        partial = retrieve_evidence(session, "Where is the loan laptop, and how do I restore a deleted blockchain wallet?", guide_date=DAY)
    assert unsupported.status == partial.status == "insufficient_evidence"
    assert not unsupported.passages
    assert unrelated_loan.status == "insufficient_evidence" and not unrelated_loan.passages
    assert partial.passages
    assert partial.issues[-1].references == ("question",)


@pytest.mark.skipif(os.environ.get("COMPANY_BRAIN_BENCHMARK_RETRIEVAL") != "1", reason="Opt-in retrieval benchmark.")
def test_retrieval_benchmark(evidence_db, make_pdf):
    with evidence_db.begin() as session:
        session.add_all([
            SupportGuideRevision(
                guide_id="GUIDE-NOISE", version="1.0", status="published", effective_from=DAY,
                title="Background procedures", markdown_body="# Background procedures", source_path="noise.md",
            ),
            SupportAgreement(
                agreement_id="AGR-NOISE", customer_id="CUST-003", title="Large synthetic agreement", support_plan="Standard",
                valid_from=DAY, valid_until=DAY, pdf_content=make_pdf("Synthetic benchmark agreement."),
            ),
        ])
        session.flush()
        session.execute(text("""
            INSERT INTO guide_passages (guide_id, version, position, heading, text)
            SELECT 'GUIDE-NOISE', '1.0', i, 'Background procedure',
                   'Printer network cabling diagram ' || i FROM generate_series(1, 25000) AS i
        """))
        session.execute(text("""
            INSERT INTO agreement_passages (agreement_id, page_number, text)
            SELECT 'AGR-NOISE', i, 'Printer network cabling diagram ' || i FROM generate_series(1, 15000) AS i
        """))
        session.execute(text("INSERT INTO agreement_passages VALUES ('AGR-NOISE', 15001, 'Loan laptop coverage.')"))
        session.execute(text("ANALYZE"))

    warmup = 20
    measured = 100
    durations = []
    for iteration in range(warmup + measured):
        start = perf_counter()
        with evidence_db() as session:
            result = retrieve_evidence(session, QUESTION, guide_date=DAY)
        if iteration >= warmup:
            durations.append((perf_counter() - start) * 1000)
    recall = len(EXPECTED & _keys(result)) / len(EXPECTED)
    assert recall == 1 and result.status == "found"
    p95 = sorted(durations)[ceil(0.95 * len(durations)) - 1]
    print(f"\nRecall@8={recall:.3f} ({len(EXPECTED)} expected passages), returned={len(result.passages)}")
    print(f"Service latency: p50={median(durations):.3f} ms, p95={p95:.3f} ms, warmup={warmup}, measured={measured}")

    loan = websearch_to_tsquery(PASSAGE_SEARCH_CONFIG, LOAN_SEARCH_TERMS)
    after_hours = websearch_to_tsquery(PASSAGE_SEARCH_CONFIG, AFTER_HOURS_SEARCH_TERMS)
    with evidence_db() as session:
        for name, statement in (
            ("guide passages, loan", guide_passage_matches(loan, DAY)),
            ("guide passages, after hours", guide_passage_matches(after_hours, DAY)),
            ("agreement passages, sample contract", agreement_passage_matches(loan, AGREEMENT_ID)),
            ("agreement passages, large synthetic contract", agreement_passage_matches(loan, "AGR-NOISE")),
        ):
            sql = statement.compile(session.get_bind(), compile_kwargs={"literal_binds": True})
            plan = session.scalars(text(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")).all()
            print(f"\n{name}\n" + "\n".join(plan))
