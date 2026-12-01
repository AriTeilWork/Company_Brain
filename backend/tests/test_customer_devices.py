from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database.session import get_session
from main import app
from models.customer import Customer
from models.device import Device


CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
)

DEVICES = (
    ("LT-1039", "CUST-001", "active"),
    ("LT-1040", "CUST-002", "active"),
    ("LT-1041", "CUST-002", "retired"),
    ("LT-1042", "CUST-002", "in_repair"),
    ("LT-1043", "CUST-002", "active"),
)


class TestCustomerDeviceList:
    def setup_method(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Customer.__table__.create(self.engine)
        Device.__table__.create(self.engine)
        with Session(self.engine) as session:
            session.add_all(
                Customer(
                    customer_id=customer_id,
                    organisation_name=organisation_name,
                    support_email=support_email,
                    site=site,
                )
                for customer_id, organisation_name, support_email, site in CUSTOMERS
            )
            session.flush()
            session.add_all(
                Device(
                    device_id=device_id,
                    customer_id=customer_id,
                    manufacturer="Example Manufacturer",
                    model="Example Model",
                    serial_number=f"SERIAL-{device_id}",
                    operating_system="Example OS",
                    site="Example Site",
                    status=status,
                )
                for device_id, customer_id, status in DEVICES
            )
            session.commit()

        self.previous_dependency = app.dependency_overrides.get(get_session)

        def override_get_session() -> Iterator[Session]:
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        self.client = TestClient(app)

    def teardown_method(self) -> None:
        self.client.close()
        if self.previous_dependency is None:
            app.dependency_overrides.pop(get_session, None)
        else:
            app.dependency_overrides[get_session] = self.previous_dependency
        self.engine.dispose()

    def test_lists_only_customers_devices_with_all_statuses_in_device_id_order(self) -> None:
        response = self.client.get("/api/v1/customers/CUST-002/devices")

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 4
        assert body["limit"] == 20
        assert body["offset"] == 0
        assert [item["device_id"] for item in body["items"]] == [
            "LT-1040",
            "LT-1041",
            "LT-1042",
            "LT-1043",
        ]
        assert {item["status"] for item in body["items"]} == {
            "active",
            "in_repair",
            "retired",
        }
        assert "LT-1039" not in {item["device_id"] for item in body["items"]}

    def test_existing_customer_without_devices_returns_empty_list(self) -> None:
        response = self.client.get("/api/v1/customers/CUST-003/devices")

        assert response.status_code == 200
        assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    def test_unknown_customer_returns_404(self) -> None:
        response = self.client.get("/api/v1/customers/UNKNOWN/devices")

        assert response.status_code == 404
        assert response.json() == {"detail": "Customer not found"}

    def test_pagination_preserves_total_and_device_id_order(self) -> None:
        response = self.client.get(
            "/api/v1/customers/CUST-002/devices",
            params={"limit": 2, "offset": 1},
        )

        assert response.status_code == 200
        assert response.json()["total"] == 4
        assert response.json()["limit"] == 2
        assert response.json()["offset"] == 1
        assert [item["device_id"] for item in response.json()["items"]] == [
            "LT-1041",
            "LT-1042",
        ]

    def test_invalid_pagination_returns_422(self) -> None:
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"offset": 9223372036854775808},
        ):
            response = self.client.get(
                "/api/v1/customers/CUST-002/devices",
                params=params,
            )
            assert response.status_code == 422

    def test_customer_device_list_is_documented_in_openapi(self) -> None:
        response = self.client.get("/openapi.json")

        assert response.status_code == 200
        operation = response.json()["paths"]["/api/v1/customers/{customer_id}/devices"]["get"]
        assert {parameter["name"] for parameter in operation["parameters"]} == {
            "customer_id",
            "limit",
            "offset",
        }
        schema_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert schema_ref.endswith("/CustomerDeviceListResponse")
        assert operation["responses"]["404"]["description"] == "Customer not found"
