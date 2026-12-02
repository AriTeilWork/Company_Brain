import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine, get_session
from main import app
from models.customer import Customer
from models.support_agreement import SupportAgreement

BACKEND = Path(__file__).resolve().parents[1]
CUSTOMERS = ("CUST-001", "CUST-002", "CUST-003", "CUST-EMPTY")
AGREEMENTS = (
    ("AGR-001-2026", "CUST-001", "Standard IT support", "Standard", date(2026, 1, 1), date(2026, 12, 31)),
    ("AGR-002-2026A", "CUST-002", "Business IT support", "Business", date(2026, 1, 1), date(2026, 9, 30)),
    ("AGR-002-2026B", "CUST-002", "Premium IT support", "Premium", date(2026, 10, 1), date(2027, 9, 30)),
    ("AGR-003-2026", "CUST-003", "Business IT support", "Business", date(2026, 3, 1), date(2027, 2, 28)),
)


def pdf_bytes(agreement_id: str) -> bytes:
    return b"%PDF-1.4\n" + agreement_id.encode() + b"\n" + bytes(range(256)) + b"\r\n%%EOF\n"


def seed(engine: Engine) -> None:
    with Session(engine) as session:
        session.add_all(
            Customer(
                customer_id=customer_id,
                organisation_name=f"Organisation {customer_id}",
                support_email="it@example.test",
                site="Office",
            )
            for customer_id in CUSTOMERS
        )
        session.flush()
        session.add_all(
            SupportAgreement(
                agreement_id=agreement_id,
                customer_id=customer_id,
                title=title,
                support_plan=plan,
                valid_from=valid_from,
                valid_until=valid_until,
                pdf_content=pdf_bytes(agreement_id),
            )
            for agreement_id, customer_id, title, plan, valid_from, valid_until in AGREEMENTS
        )
        session.commit()


def client_for(engine: Engine) -> Iterator[TestClient]:
    def override_get_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    previous = app.dependency_overrides.get(get_session)
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_session, None)
        else:
            app.dependency_overrides[get_session] = previous


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Customer.__table__.create(engine)
    SupportAgreement.__table__.create(engine)
    seed(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    yield from client_for(engine)


def test_customer_agreements_are_listed_newest_first_with_inclusive_dates(client):
    response = client.get("/api/v1/customers/CUST-002/agreements")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "agreement_id": "AGR-002-2026B",
                "customer_id": "CUST-002",
                "title": "Premium IT support",
                "support_plan": "Premium",
                "valid_from": "2026-10-01",
                "valid_until": "2027-09-30",
                "pdf_url": "/api/v1/agreements/AGR-002-2026B/pdf",
            },
            {
                "agreement_id": "AGR-002-2026A",
                "customer_id": "CUST-002",
                "title": "Business IT support",
                "support_plan": "Business",
                "valid_from": "2026-01-01",
                "valid_until": "2026-09-30",
                "pdf_url": "/api/v1/agreements/AGR-002-2026A/pdf",
            },
        ],
        "total": 2,
        "limit": 20,
        "offset": 0,
    }


def test_agreements_with_the_same_start_are_ordered_by_id(client, engine):
    with Session(engine) as session:
        session.add(
            SupportAgreement(
                agreement_id="AGR-002-2026C",
                customer_id="CUST-002",
                title="Extra",
                support_plan="Extra",
                valid_from=date(2026, 10, 1),
                valid_until=date(2026, 10, 1),
                pdf_content=pdf_bytes("AGR-002-2026C"),
            )
        )
        session.commit()

    items = client.get("/api/v1/customers/CUST-002/agreements").json()["items"]

    assert [item["agreement_id"] for item in items] == ["AGR-002-2026B", "AGR-002-2026C", "AGR-002-2026A"]


def test_other_customers_agreements_are_excluded(client):
    items = client.get("/api/v1/customers/CUST-001/agreements").json()["items"]

    assert [item["agreement_id"] for item in items] == ["AGR-001-2026"]


def test_existing_customer_without_agreements_returns_an_empty_list(client):
    response = client.get("/api/v1/customers/CUST-EMPTY/agreements")

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_unknown_customer_returns_404(client):
    response = client.get("/api/v1/customers/CUST-404/agreements")

    assert response.status_code == 404
    assert response.json() == {"detail": "Customer not found"}


def test_pagination_returns_the_requested_page_and_total(client):
    response = client.get("/api/v1/customers/CUST-002/agreements", params={"limit": 1, "offset": 1})

    body = response.json()
    assert [item["agreement_id"] for item in body["items"]] == ["AGR-002-2026A"]
    assert (body["total"], body["limit"], body["offset"]) == (2, 1, 1)
    assert client.get(
        "/api/v1/customers/CUST-002/agreements", params={"offset": 5}
    ).json()["items"] == []


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "many"}],
)
def test_invalid_pagination_returns_422(client, params):
    assert client.get("/api/v1/customers/CUST-002/agreements", params=params).status_code == 422


def test_list_query_does_not_load_pdf_bytes(client, engine):
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        assert client.get("/api/v1/customers/CUST-002/agreements").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert any("support_agreements" in statement for statement in statements)
    assert not any("pdf_content" in statement for statement in statements)


@pytest.mark.parametrize("agreement_id", ["AGR-002-2026A", "AGR-002-2026B"])
def test_pdf_endpoint_returns_the_exact_document_with_pdf_headers(client, agreement_id):
    response = client.get(f"/api/v1/agreements/{agreement_id}/pdf")

    assert response.status_code == 200
    assert response.content == pdf_bytes(agreement_id)
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == f'inline; filename="{agreement_id}.pdf"'


def test_listed_pdf_urls_open_their_own_documents(client):
    for item in client.get("/api/v1/customers/CUST-002/agreements").json()["items"]:
        assert client.get(item["pdf_url"]).content == pdf_bytes(item["agreement_id"])


def test_unknown_agreement_pdf_returns_404(client):
    response = client.get("/api/v1/agreements/AGR-404/pdf")

    assert response.status_code == 404
    assert response.json() == {"detail": "Agreement not found"}


@pytest.mark.parametrize(
    ("agreement_id", "encoded_id", "filename"),
    [
        ('AGR "x";y', "AGR%20%22x%22%3By", "AGR__x__y.pdf"),
        ("AGR/EDGE-2026", "AGR%2FEDGE-2026", "AGR_EDGE-2026.pdf"),
    ],
    ids=["punctuation", "slash"],
)
def test_listed_pdf_urls_handle_encoded_ids_and_sanitise_filenames(
    client, engine, agreement_id, encoded_id, filename
):
    with Session(engine) as session:
        session.add(
            SupportAgreement(
                agreement_id=agreement_id,
                customer_id="CUST-001",
                title="Unusual",
                support_plan="Standard",
                valid_from=date(2026, 1, 1),
                valid_until=date(2026, 1, 1),
                pdf_content=pdf_bytes(agreement_id),
            )
        )
        session.commit()

    listing = client.get("/api/v1/customers/CUST-001/agreements")
    assert listing.status_code == 200
    pdf_url = next(
        item["pdf_url"] for item in listing.json()["items"] if item["agreement_id"] == agreement_id
    )
    assert pdf_url == f"/api/v1/agreements/{encoded_id}/pdf"

    response = client.get(pdf_url)

    assert response.status_code == 200
    assert response.content == pdf_bytes(agreement_id)
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == f'inline; filename="{filename}"'


@pytest.mark.parametrize(
    "path",
    ["/api/v1/customers/CUST%00/agreements", "/api/v1/agreements/AGR%00/pdf"],
)
def test_nul_bytes_in_ids_are_rejected(client, path):
    assert client.get(path).status_code == 422


def test_openapi_documents_both_routes():
    paths = app.openapi()["paths"]

    listing = paths["/api/v1/customers/{customer_id}/agreements"]["get"]
    assert set(listing["responses"]) >= {"200", "404", "422"}
    pdf = paths["/api/v1/agreements/{agreement_id}/pdf"]["get"]
    assert "application/pdf" in pdf["responses"]["200"]["content"]
    assert "404" in pdf["responses"]


@pytest.fixture
def postgresql_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"agreement_api_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        seed(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


@pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the agreement API against PostgreSQL.",
)
def test_postgresql_lists_agreements_and_serves_bytea_pdfs(postgresql_engine):
    indexes = {index["name"]: index["column_names"] for index in inspect(postgresql_engine).get_indexes("support_agreements")}
    assert indexes["ix_support_agreements_customer_valid_from"] == ["customer_id", "valid_from"]

    for client in client_for(postgresql_engine):
        body = client.get("/api/v1/customers/CUST-002/agreements").json()
        assert [item["agreement_id"] for item in body["items"]] == ["AGR-002-2026B", "AGR-002-2026A"]
        assert body["items"][1]["valid_until"] == "2026-09-30"
        for item in body["items"]:
            response = client.get(item["pdf_url"])
            assert response.headers["content-type"] == "application/pdf"
            assert response.content == pdf_bytes(item["agreement_id"])
        assert client.get("/api/v1/customers/CUST-EMPTY/agreements").json()["total"] == 0
        assert client.get("/api/v1/customers/CUST-404/agreements").status_code == 404
        assert client.get("/api/v1/agreements/AGR-404/pdf").status_code == 404
