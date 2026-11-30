from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database.session import get_session
from main import app
from models.customer import Customer


def test_get_existing_customer() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Customer.__table__.create(engine)
    with Session(engine) as session:
        session.add(
            Customer(
                customer_id="CUST-002",
                organisation_name="West Quay Accounting",
                support_email="it@westquay.example",
                site="Central Office",
            )
        )
        session.commit()

    def override_get_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/customers/CUST-002")

        assert response.status_code == 200
        assert response.json() == {
            "customer_id": "CUST-002",
            "organisation_name": "West Quay Accounting",
            "support_email": "it@westquay.example",
            "site": "Central Office",
        }
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_get_missing_customer_returns_404() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Customer.__table__.create(engine)

    def override_get_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/customers/UNKNOWN")

        assert response.status_code == 404
        assert response.json() == {"detail": "Customer not found"}
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_customer_detail_is_documented_in_openapi() -> None:
    openapi = app.openapi()
    operation = openapi["paths"]["/api/v1/customers/{customer_id}"]["get"]

    assert "200" in operation["responses"]
    schema_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert schema_ref.endswith("/CustomerResponse")
    assert operation["responses"]["404"]["description"] == "Customer not found"
    assert operation["responses"]["404"]["content"]["application/json"]["example"] == {
        "detail": "Customer not found"
    }
