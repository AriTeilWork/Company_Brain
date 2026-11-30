import unittest
from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database.session import get_session
from main import app
from models.customer import Customer


CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
    ("OTHER-001", "Other Organisation", "it@other.example", "Other Office"),
    ("SPECIAL%_001", "Percent_% Organisation", "it@special.example", "Special Office"),
)


class CustomerSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Customer.__table__.create(self.engine)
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
            session.commit()

        self.previous_dependency = app.dependency_overrides.get(get_session)

        def override_get_session() -> Iterator[Session]:
            with Session(self.engine) as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        self.client = TestClient(app)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.restore_session_dependency)
        self.addCleanup(self.client.close)

    def restore_session_dependency(self) -> None:
        if self.previous_dependency is None:
            app.dependency_overrides.pop(get_session, None)
        else:
            app.dependency_overrides[get_session] = self.previous_dependency

    def test_search_matches_customer_id_and_name_case_insensitively(self) -> None:
        for query in ("cust-002", "west quay"):
            with self.subTest(query=query):
                response = self.client.get("/api/v1/customers", params={"q": query})

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], 1)
                self.assertEqual(
                    response.json()["items"],
                    [{
                        "customer_id": "CUST-002",
                        "organisation_name": "West Quay Accounting",
                        "support_email": "it@westquay.example",
                        "site": "Central Office",
                    }],
                )

    def test_no_matches_returns_empty_items(self) -> None:
        response = self.client.get("/api/v1/customers", params={"q": "not found"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"items": [], "total": 0, "limit": 20, "offset": 0},
        )

    def test_search_treats_percent_and_underscore_as_literals(self) -> None:
        for query in ("%", "_"):
            with self.subTest(query=query):
                response = self.client.get("/api/v1/customers", params={"q": query})

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], 1)
                self.assertEqual(
                    [item["customer_id"] for item in response.json()["items"]],
                    ["SPECIAL%_001"],
                )

    def test_pagination_is_ordered_and_total_is_unpaginated(self) -> None:
        response = self.client.get(
            "/api/v1/customers",
            params={"q": "CUST", "limit": 1, "offset": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 3)
        self.assertEqual(response.json()["limit"], 1)
        self.assertEqual(response.json()["offset"], 1)
        self.assertEqual(
            [item["customer_id"] for item in response.json()["items"]],
            ["CUST-002"],
        )

    def test_invalid_pagination_returns_unprocessable_entity(self) -> None:
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"offset": 9223372036854775808},
        ):
            with self.subTest(params=params):
                response = self.client.get("/api/v1/customers", params=params)
                self.assertEqual(response.status_code, 422)

    def test_maximum_postgresql_bigint_offset_is_accepted(self) -> None:
        response = self.client.get(
            "/api/v1/customers",
            params={"offset": 9223372036854775807},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["offset"], 9223372036854775807)
        self.assertEqual(response.json()["items"], [])

    def test_customer_search_is_in_openapi(self) -> None:
        response = self.client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        operation = response.json()["paths"]["/api/v1/customers"]["get"]
        self.assertEqual(
            {parameter["name"] for parameter in operation["parameters"]},
            {"q", "limit", "offset"},
        )
