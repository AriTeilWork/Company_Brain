import os
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine, get_session
from main import app
from models.customer import Customer
from models.device import Device
from models.support_ticket import SupportTicket

BACKEND = Path(__file__).resolve().parents[1]
PLUS_TWO = timezone(timedelta(hours=2))
CUSTOMERS = ("CUST-001", "CUST-002", "CUST-003", "CUST-EMPTY")
DEVICES = {
    "LT-1031": "CUST-001",
    "LT-1032": "CUST-001",
    "LT-1042": "CUST-002",
    "LT-1043": "CUST-002",
    "LT-1044": "CUST-002",  # no tickets
    "LT-1051": "CUST-003",
    "LT-1054": "CUST-003",
}
HD_218_RESOLUTION = (
    "Tested with an approved charger directly. The laptop charged and started. "
    "A replacement dock cable resolved the original issue."
)
# The nine supplied tickets: (id, customer, device, opened, title, status, resolution).
TICKETS = (
    ("HD-206", "CUST-001", "LT-1032", "2026-10-28T09:15", "External screen stays blank", "resolved", "Replaced the display cable."),
    ("HD-210", "CUST-003", None, "2026-11-03T10:10", "Sign-in problem after a phone change", "resolved", "Account support restored access."),
    ("HD-214", "CUST-002", "LT-1043", "2026-11-09T13:20", "USB-C dock disconnects", "resolved", "Replaced the faulty dock."),
    ("HD-218", "CUST-002", "LT-1042", "2026-11-13T14:05", "Laptop will not start", "resolved", HD_218_RESOLUTION),
    ("HD-220", "CUST-003", "LT-1051", "2026-11-16T11:45", "Loan laptop setup", "resolved", "Loan approved and returned."),
    ("HD-221", "CUST-001", None, "2026-11-17T08:50", "New starter cannot sign in", "resolved", "Account assignment corrected."),
    ("HD-223", "CUST-003", "LT-1054", "2026-11-18T15:30", "Wi-Fi drops in meeting room", "open", None),
    ("HD-226", "CUST-001", "LT-1031", "2026-11-19T10:40", "Laptop charging is intermittent", "resolved", "Inspection scheduled."),
    ("HD-230", "CUST-002", "LT-1042", "2026-11-20T17:30", "Laptop fails on Friday evening", "open", None),
)


def seed(engine: Engine) -> None:
    with Session(engine) as session:
        session.add_all(
            Customer(customer_id=customer_id, organisation_name=customer_id, support_email="it@example.test", site="Office")
            for customer_id in CUSTOMERS
        )
        session.flush()
        session.add_all(
            Device(
                device_id=device_id,
                customer_id=customer_id,
                manufacturer="Example",
                model="Example",
                serial_number=f"SERIAL-{device_id}",
                operating_system="Example OS",
                site="Office",
                status="active",
            )
            for device_id, customer_id in DEVICES.items()
        )
        session.flush()
        session.add_all(
            SupportTicket(
                ticket_id=ticket_id,
                customer_id=customer_id,
                device_id=device_id,
                opened_at=datetime.fromisoformat(opened).replace(tzinfo=PLUS_TWO),
                title=title,
                description=f"Description of {ticket_id}.",
                status=status,
                resolution=resolution,
            )
            for ticket_id, customer_id, device_id, opened, title, status, resolution in TICKETS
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
    for table in (Customer.__table__, Device.__table__, SupportTicket.__table__):
        table.create(engine)
    seed(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    yield from client_for(engine)


def ids(response) -> list[str]:
    return [item["ticket_id"] for item in response.json()["items"]]


def test_device_history_is_newest_first(client):
    response = client.get("/api/v1/devices/LT-1042/tickets")

    assert response.status_code == 200
    assert ids(response) == ["HD-230", "HD-218"]
    first = response.json()["items"][0]
    assert set(first) == {"ticket_id", "customer_id", "device_id", "opened_at", "title", "status"}
    assert (first["customer_id"], first["device_id"], first["status"]) == ("CUST-002", "LT-1042", "open")


def test_customer_history_includes_device_less_tickets(client):
    assert ids(client.get("/api/v1/customers/CUST-003/tickets")) == ["HD-223", "HD-220", "HD-210"]
    assert ids(client.get("/api/v1/customers/CUST-002/tickets")) == ["HD-230", "HD-218", "HD-214"]


def test_device_less_ticket_is_absent_from_every_device_history(client):
    for device_id in DEVICES:
        assert "HD-210" not in ids(client.get(f"/api/v1/devices/{device_id}/tickets"))


def test_device_less_ticket_opens_with_null_device(client):
    response = client.get("/api/v1/tickets/HD-210")

    assert response.status_code == 200
    body = response.json()
    assert body["customer_id"] == "CUST-003"
    assert body["device_id"] is None
    assert body["description"] == "Description of HD-210."


def test_ticket_detail_exposes_resolution_or_null(client):
    resolved = client.get("/api/v1/tickets/HD-218").json()
    open_ticket = client.get("/api/v1/tickets/HD-230").json()

    assert resolved["status"] == "resolved"
    assert resolved["resolution"] == HD_218_RESOLUTION
    assert open_ticket["status"] == "open"
    assert open_ticket["resolution"] is None
    assert set(open_ticket) == {
        "ticket_id", "customer_id", "device_id", "opened_at", "title", "status", "description", "resolution"
    }


def test_ticket_with_slash_in_id_opens_from_customer_history(client, engine):
    ticket_id = "HD/EDGE-231"
    with Session(engine) as session, session.begin():
        session.add(
            SupportTicket(
                ticket_id=ticket_id,
                customer_id="CUST-EMPTY",
                opened_at=datetime(2026, 11, 20, 17, 30, tzinfo=PLUS_TWO),
                title="Ticket with a slash in its ID",
                description="The detail endpoint can open this ticket.",
                status="open",
            )
        )

    history = client.get("/api/v1/customers/CUST-EMPTY/tickets")
    assert history.status_code == 200
    listed_ids = ids(history)
    assert listed_ids == [ticket_id]

    encoded_id = quote(listed_ids[0], safe="")
    detail = client.get(f"/api/v1/tickets/{encoded_id}")
    assert detail.status_code == 200
    assert detail.json()["ticket_id"] == ticket_id


def test_tickets_with_the_same_opened_time_are_ordered_by_id(client, engine):
    with Session(engine) as session:
        session.add(
            SupportTicket(
                ticket_id="HD-229",
                customer_id="CUST-002",
                device_id="LT-1042",
                opened_at=datetime(2026, 11, 20, 17, 30, tzinfo=PLUS_TWO),
                title="Duplicate time",
                description="Same instant.",
                status="open",
            )
        )
        session.commit()

    assert ids(client.get("/api/v1/devices/LT-1042/tickets")) == ["HD-229", "HD-230", "HD-218"]


def test_existing_parents_without_tickets_return_empty_lists(client):
    empty = {"items": [], "total": 0, "limit": 20, "offset": 0}
    assert client.get("/api/v1/customers/CUST-EMPTY/tickets").json() == empty
    assert client.get("/api/v1/devices/LT-1044/tickets").json() == empty


@pytest.mark.parametrize(
    ("path", "detail"),
    [
        ("/api/v1/customers/CUST-404/tickets", "Customer not found"),
        ("/api/v1/devices/LT-404/tickets", "Device not found"),
        ("/api/v1/tickets/HD-404", "Ticket not found"),
    ],
)
def test_unknown_parents_and_tickets_return_404(client, path, detail):
    response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {"detail": detail}


def test_pagination_returns_the_requested_page_and_total(client):
    body = client.get("/api/v1/customers/CUST-003/tickets", params={"limit": 2, "offset": 1}).json()

    assert [item["ticket_id"] for item in body["items"]] == ["HD-220", "HD-210"]
    assert (body["total"], body["limit"], body["offset"]) == (3, 2, 1)


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "x"}])
@pytest.mark.parametrize("path", ["/api/v1/customers/CUST-002/tickets", "/api/v1/devices/LT-1042/tickets"])
def test_invalid_pagination_returns_422(client, path, params):
    assert client.get(path, params=params).status_code == 422


@pytest.mark.parametrize(
    "path",
    ["/api/v1/customers/C%00/tickets", "/api/v1/devices/D%00/tickets", "/api/v1/tickets/T%00"],
)
def test_nul_bytes_in_ids_are_rejected(client, path):
    assert client.get(path).status_code == 422


def test_existing_device_lookup_still_works(client):
    assert client.get("/api/v1/devices/LT-1042").json()["customer"]["customer_id"] == "CUST-002"


def test_openapi_documents_the_ticket_routes():
    paths = app.openapi()["paths"]

    for path in (
        "/api/v1/customers/{customer_id}/tickets",
        "/api/v1/devices/{device_id}/tickets",
        "/api/v1/tickets/{ticket_id}",
    ):
        assert set(paths[path]["get"]["responses"]) >= {"200", "404", "422"}
    detail = app.openapi()["components"]["schemas"]["TicketDetail"]["properties"]
    assert detail["resolution"]["examples"] == [None]


@pytest.fixture
def postgresql_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"ticket_api_test_{uuid4().hex}"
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
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the ticket API against PostgreSQL.",
)
def test_postgresql_ticket_history_and_timestamps(postgresql_engine):
    indexes = {index["name"]: index["column_names"] for index in inspect(postgresql_engine).get_indexes("support_tickets")}
    assert indexes["ix_support_tickets_customer_opened_at"] == ["customer_id", "opened_at"]
    assert indexes["ix_support_tickets_device_opened_at"] == ["device_id", "opened_at"]

    for client in client_for(postgresql_engine):
        assert ids(client.get("/api/v1/devices/LT-1042/tickets")) == ["HD-230", "HD-218"]
        assert ids(client.get("/api/v1/customers/CUST-003/tickets")) == ["HD-223", "HD-220", "HD-210"]
        hd230 = client.get("/api/v1/tickets/HD-230").json()
        # The API returns an offset-aware timestamp for the same instant as the source.
        assert datetime.fromisoformat(hd230["opened_at"]) == datetime(2026, 11, 20, 17, 30, tzinfo=PLUS_TWO)
        assert client.get("/api/v1/tickets/HD-210").json()["device_id"] is None
