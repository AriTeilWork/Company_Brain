"""Ticket import against PostgreSQL in an isolated, temporary schema.

Opt-in: set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 and DATABASE_URL. The
database user must be allowed to create schemas. Each test creates its own
schema, applies all migrations there and drops the schema afterwards.
"""

import json
import os
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from commands import import_tickets as command
from database.session import get_engine
from models.support_ticket import SupportTicket
from services.customer_import import import_customers
from services.device_import import import_devices
from services.ticket_import import TicketImportError, import_tickets

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the import against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_TICKETS = FIXTURES / "support-tickets.json"


@pytest.fixture
def pg_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"ticket_import_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            alembic_command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


@pytest.fixture
def factory(pg_engine: Engine) -> sessionmaker[Session]:
    factory = sessionmaker(bind=pg_engine)
    with factory() as session, session.begin():
        import_customers(session, FIXTURES / "customers.csv")
        import_devices(session, FIXTURES / "devices.csv")
    return factory


@pytest.fixture
def tickets() -> list[dict]:
    return json.loads(SAMPLE_TICKETS.read_text(encoding="utf-8"))


def write_tickets(tmp_path: Path, tickets: list) -> Path:
    path = tmp_path / "support-tickets.json"
    path.write_text(json.dumps(tickets), encoding="utf-8")
    return path


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_tickets(session, path)


def stored(factory: sessionmaker[Session]) -> dict[str, tuple]:
    with factory() as session:
        return {
            t.ticket_id: (t.customer_id, t.device_id, t.opened_at, t.title, t.status, t.resolution)
            for t in session.scalars(select(SupportTicket))
        }


def test_sample_import_preserves_instants_nulls_and_links(factory):
    result = run_import(factory, SAMPLE_TICKETS)

    assert (result.created, result.updated, result.unchanged) == (9, 0, 0)
    tickets = stored(factory)
    assert sorted(key for key, value in tickets.items() if value[1] == "LT-1042") == ["HD-218", "HD-230"]
    assert tickets["HD-210"][:2] == ("CUST-003", None)
    assert tickets["HD-230"][5] is None
    assert tickets["HD-230"][2] == datetime(2026, 11, 20, 17, 30, tzinfo=timezone(timedelta(hours=2)))


def test_reimport_updates_without_duplicates(factory, tickets, tmp_path):
    run_import(factory, SAMPLE_TICKETS)
    assert run_import(factory, SAMPLE_TICKETS).unchanged == 9

    tickets[8]["status"] = "resolved"
    tickets[8]["resolution"] = "Loan laptop allocated on Monday."
    result = run_import(factory, write_tickets(tmp_path, tickets))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 8)
    assert len(stored(factory)) == 9


def test_wrong_customer_device_leaves_database_unchanged(factory, tickets, tmp_path):
    run_import(factory, SAMPLE_TICKETS)
    before = stored(factory)
    tickets[0]["title"] = "Renamed"
    tickets[4]["device_id"] = "LT-1042"

    with pytest.raises(TicketImportError) as error:
        run_import(factory, write_tickets(tmp_path, tickets))

    assert error.value.record == 5
    assert stored(factory) == before


def test_failure_after_the_upsert_rolls_back(factory):
    with pytest.raises(RuntimeError), factory() as session, session.begin():
        import_tickets(session, SAMPLE_TICKETS)
        raise RuntimeError("simulated failure after the upsert")

    assert stored(factory) == {}


def test_command_imports_and_reports_errors(factory, pg_engine, tickets, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", lambda: pg_engine)

    assert command.main([str(SAMPLE_TICKETS)]) == 0
    assert "9 created, 0 updated, 0 unchanged" in capsys.readouterr().out

    tickets[0]["customer_id"] = "CUST-404"
    assert command.main([str(write_tickets(tmp_path, tickets))]) == 1
    assert "record 1 (HD-206): unknown customer_id CUST-404" in capsys.readouterr().err
    assert len(stored(factory)) == 9
