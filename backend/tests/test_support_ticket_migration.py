"""Support ticket table: constraints, nullable links, timestamps and a reversible migration.

The SQLite check always runs. The PostgreSQL check runs in an isolated,
temporary schema when COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 is set.
"""

import os
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, MetaData, Table, create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine
from models import Customer, Device, SupportTicket

BACKEND = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0040_agreement_customer_index"
REVISION = "0041_support_tickets"
HELSINKI_WINTER = timezone(timedelta(hours=2))

CUSTOMERS = ("CUST-001", "CUST-002", "CUST-003")
DEVICES = {
    "LT-1031": "CUST-001",
    "LT-1032": "CUST-001",
    "LT-1042": "CUST-002",
    "LT-1043": "CUST-002",
    "LT-1051": "CUST-003",
    "LT-1054": "CUST-003",
}


def opened(day: int, hour: int, minute: int, month: int = 11) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=HELSINKI_WINTER)


# The nine supplied tickets (descriptions and resolutions shortened).
TICKETS = (
    ("HD-206", "CUST-001", "LT-1032", opened(28, 9, 15, month=10), "External screen stays blank", "resolved", "Replaced the display cable."),
    ("HD-210", "CUST-003", None, opened(3, 10, 10), "Sign-in problem after a phone change", "resolved", "Account support restored access."),
    ("HD-214", "CUST-002", "LT-1043", opened(9, 13, 20), "USB-C dock disconnects", "resolved", "Replaced the faulty dock."),
    ("HD-218", "CUST-002", "LT-1042", opened(13, 14, 5), "Laptop will not start", "resolved", "A replacement dock cable resolved the issue."),
    ("HD-220", "CUST-003", "LT-1051", opened(16, 11, 45), "Loan laptop setup", "resolved", "A loan was approved and returned."),
    ("HD-221", "CUST-001", None, opened(17, 8, 50), "New starter cannot sign in", "resolved", "Account support corrected the assignment."),
    ("HD-223", "CUST-003", "LT-1054", opened(18, 15, 30), "Wi-Fi drops in meeting room", "open", None),
    ("HD-226", "CUST-001", "LT-1031", opened(19, 10, 40), "Laptop charging is intermittent", "resolved", "Scheduled a hardware inspection."),
    ("HD-230", "CUST-002", "LT-1042", opened(20, 17, 30), "Laptop fails on Friday evening", "open", None),
)
ROWS = tuple(
    {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "device_id": device_id,
        "opened_at": opened_at,
        "title": title,
        "description": f"Description of {ticket_id}.",
        "status": status,
        "resolution": resolution,
    }
    for ticket_id, customer_id, device_id, opened_at, title, status, resolution in TICKETS
)
VALID = ROWS[3] | {"ticket_id": "HD-TEST"}
REQUIRED = ("ticket_id", "customer_id", "opened_at", "title", "description", "status")


def insert_fails(engine: Engine, values: dict) -> None:
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(SupportTicket.__table__.insert().values(values))


def seed_related_records(engine: Engine, agreements: Table) -> None:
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
        session.execute(
            agreements.insert().values(
                agreement_id="AGR-002-2026B",
                customer_id="CUST-002",
                title="Premium IT support",
                support_plan="Premium",
                valid_from=date(2026, 10, 1),
                valid_until=date(2027, 9, 30),
                pdf_content=b"%PDF-1.4\n%%EOF\n",
            )
        )
        session.commit()


def verify_migration(engine: Engine) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    if engine.dialect.name == "sqlite":
        event.listen(
            engine,
            "connect",
            lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
        )

    with patch("database.session.get_engine", return_value=engine):
        command.upgrade(config, PREVIOUS_REVISION)
        existing_tables = set(inspect(engine).get_table_names())
        agreements = Table("support_agreements", MetaData(), autoload_with=engine)
        seed_related_records(engine, agreements)

        command.upgrade(config, REVISION)
        assert set(inspect(engine).get_table_names()) == existing_tables | {"support_tickets"}
        assert {
            foreign_key["referred_table"]
            for foreign_key in inspect(engine).get_foreign_keys("support_tickets")
        } == {"customers", "devices"}

        with Session(engine) as session:
            session.add_all(SupportTicket(**row) for row in ROWS)
            session.commit()

        with Session(engine) as session:
            stored = {ticket.ticket_id: ticket for ticket in session.scalars(select(SupportTicket))}
            assert sorted(stored) == [row["ticket_id"] for row in ROWS]
            assert stored["HD-210"].device_id is None
            assert stored["HD-221"].device_id is None
            assert stored["HD-230"].resolution is None
            assert stored["HD-230"].status == "open"
            assert stored["HD-218"].resolution == "A replacement dock cable resolved the issue."
            if engine.dialect.name == "postgresql":
                # The instant is preserved, whatever offset PostgreSQL returns it in.
                for row in ROWS:
                    assert stored[row["ticket_id"]].opened_at == row["opened_at"]

        insert_fails(engine, ROWS[0])  # duplicate ticket_id
        insert_fails(engine, VALID | {"customer_id": "UNKNOWN"})
        insert_fails(engine, VALID | {"device_id": "LT-UNKNOWN"})
        whitespace_values = ("", "   ", "\t", "\r\n", " \t\r\n ")
        for field in REQUIRED:
            insert_fails(engine, VALID | {field: None})
            if isinstance(VALID[field], str):
                for value in whitespace_values:
                    insert_fails(engine, VALID | {field: value})
        for value in whitespace_values:
            insert_fails(engine, VALID | {"resolution": value})

        # Preserve source statuses and formatting in nonblank text.
        description = " First line.\r\nSecond line.\t"
        resolution = "\tReplaced the dock.\n"
        formatted_ticket = VALID | {
            "status": "waiting_for_customer",
            "description": description,
            "resolution": resolution,
        }
        with Session(engine) as session, session.begin():
            session.add(SupportTicket(**formatted_ticket))
        with Session(engine) as session:
            stored_ticket = session.get(SupportTicket, VALID["ticket_id"])
            assert stored_ticket is not None
            assert (stored_ticket.status, stored_ticket.description, stored_ticket.resolution) == (
                "waiting_for_customer", description, resolution,
            )

        command.downgrade(config, PREVIOUS_REVISION)
        assert set(inspect(engine).get_table_names()) == existing_tables
        with Session(engine) as session:
            assert len(session.scalars(select(Customer)).all()) == len(CUSTOMERS)
            assert len(session.scalars(select(Device)).all()) == len(DEVICES)
            assert session.scalars(select(agreements.c.agreement_id)).all() == ["AGR-002-2026B"]

        command.upgrade(config, REVISION)
        with Session(engine) as session:
            assert session.scalars(select(SupportTicket)).all() == []


def test_sqlite_migration(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'tickets.db'}")
    try:
        verify_migration(engine)
    finally:
        engine.dispose()


@pytest.fixture
def postgresql_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"ticket_test_{uuid4().hex}"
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


@pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test migrations in an isolated PostgreSQL schema.",
)
def test_postgresql_migration(postgresql_engine: Engine) -> None:
    verify_migration(postgresql_engine)
    columns = {column["name"]: column for column in inspect(postgresql_engine).get_columns("support_tickets")}
    assert columns["opened_at"]["type"].timezone is True
    assert columns["device_id"]["nullable"] is True
    assert columns["resolution"]["nullable"] is True
