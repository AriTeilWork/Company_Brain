from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database.session import get_session
from main import app
from models.customer import Customer
from models.device import Device


def setup_device_database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Customer.__table__.create(engine)
    Device.__table__.create(engine)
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
        session.add(
            Device(
                device_id="LT-1042",
                customer_id="CUST-002",
                manufacturer="Example Manufacturer",
                model="Example Model",
                serial_number="SERIAL-1042",
                operating_system="Example OS",
                site="Central Office",
                status="in_repair",
            )
        )
        session.commit()

    def override_get_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    return engine, override_get_session


def test_get_device_includes_linked_customer() -> None:
    engine, override_get_session = setup_device_database()
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/devices/LT-1042")

        assert response.status_code == 200
        assert response.json() == {
            "device_id": "LT-1042",
            "manufacturer": "Example Manufacturer",
            "model": "Example Model",
            "serial_number": "SERIAL-1042",
            "operating_system": "Example OS",
            "site": "Central Office",
            "status": "in_repair",
            "customer": {
                "customer_id": "CUST-002",
                "organisation_name": "West Quay Accounting",
            },
        }
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_get_missing_device_returns_404() -> None:
    engine, override_get_session = setup_device_database()
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/devices/UNKNOWN")

        assert response.status_code == 404
        assert response.json() == {"detail": "Device not found"}
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_device_id_with_nul_byte_returns_422() -> None:
    engine, override_get_session = setup_device_database()
    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/devices/%00")

        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


def test_device_detail_is_documented_in_openapi() -> None:
    openapi = app.openapi()
    operation = openapi["paths"]["/api/v1/devices/{device_id}"]["get"]

    assert "200" in operation["responses"]
    schema_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert schema_ref.endswith("/DeviceResponse")
    assert operation["responses"]["404"]["description"] == "Device not found"
    assert operation["responses"]["404"]["content"]["application/json"]["example"] == {
        "detail": "Device not found"
    }
