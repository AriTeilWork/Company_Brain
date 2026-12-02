import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commands import import_tickets as command
from models.customer import Customer
from models.device import Device
from models.support_ticket import SupportTicket
from services.customer_import import import_customers
from services.device_import import import_devices
from services.ticket_import import (
    TicketImportError,
    import_tickets,
    read_tickets,
    ticket_reference_error,
)

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_TICKETS = FIXTURES / "support-tickets.json"


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for model in (Customer, Device, SupportTicket):
        model.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session, session.begin():
        import_customers(session, FIXTURES / "customers.csv")
        import_devices(session, FIXTURES / "devices.csv")
    yield factory
    engine.dispose()


@pytest.fixture
def tickets() -> list[dict]:
    return json.loads(SAMPLE_TICKETS.read_text(encoding="utf-8"))


def write_tickets(tmp_path: Path, tickets: list | dict | str) -> Path:
    path = tmp_path / "support-tickets.json"
    content = tickets if isinstance(tickets, str) else json.dumps(tickets)
    path.write_text(content, encoding="utf-8")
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


class _KeepOpenEngine:
    """The command disposes its engine; keep the in-memory test database alive."""

    def dispose(self) -> None:
        pass


def use_test_database(monkeypatch, factory: sessionmaker[Session]) -> None:
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)


def test_sample_creates_nine_tickets_three_per_customer(session_factory):
    result = run_import(session_factory, SAMPLE_TICKETS)

    assert (result.created, result.updated, result.unchanged) == (9, 0, 0)
    tickets = stored(session_factory)
    per_customer = {}
    for customer_id, *_ in tickets.values():
        per_customer[customer_id] = per_customer.get(customer_id, 0) + 1
    assert per_customer == {"CUST-001": 3, "CUST-002": 3, "CUST-003": 3}


def test_sample_links_lt_1042_and_keeps_null_device_and_resolution(session_factory):
    run_import(session_factory, SAMPLE_TICKETS)
    tickets = stored(session_factory)

    assert sorted(key for key, value in tickets.items() if value[1] == "LT-1042") == ["HD-218", "HD-230"]
    assert tickets["HD-210"][:2] == ("CUST-003", None)
    assert tickets["HD-230"][4:] == ("open", None)
    assert tickets["HD-218"][4] == "resolved"


def test_timestamps_keep_their_instant(session_factory):
    run_import(session_factory, SAMPLE_TICKETS)

    with session_factory() as session:
        opened_at = session.get(SupportTicket, "HD-230").opened_at
    # 17:30 at +02:00 is 15:30 UTC. SQLite returns it without an offset.
    assert opened_at.replace(tzinfo=UTC) == datetime(2026, 11, 20, 17, 30, tzinfo=timezone(timedelta(hours=2)))


def test_reimport_updates_matching_ids_without_duplicates(session_factory, tickets, tmp_path):
    run_import(session_factory, SAMPLE_TICKETS)
    repeat = run_import(session_factory, SAMPLE_TICKETS)
    assert (repeat.created, repeat.updated, repeat.unchanged) == (0, 0, 9)

    tickets[8]["status"] = "resolved"
    tickets[8]["resolution"] = "Loan laptop allocated on Monday."
    # Same instant written with another offset is not a change.
    tickets[0]["opened_at"] = "2026-10-28T07:15:00+00:00"
    result = run_import(session_factory, write_tickets(tmp_path, tickets))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 8)
    after = stored(session_factory)
    assert len(after) == 9
    assert after["HD-230"][4:] == ("resolved", "Loan laptop allocated on Monday.")


def test_tickets_missing_from_the_file_are_preserved(session_factory, tickets, tmp_path):
    run_import(session_factory, SAMPLE_TICKETS)

    result = run_import(session_factory, write_tickets(tmp_path, tickets[:2]))

    assert (result.created, result.updated, result.unchanged) == (0, 0, 2)
    assert len(stored(session_factory)) == 9


def test_pack_root_reads_data_support_tickets_json(session_factory, tickets, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "support-tickets.json").write_text(json.dumps(tickets), encoding="utf-8")

    assert run_import(session_factory, tmp_path).created == 9


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"customer_id": "CUST-404"}, "record 1 (HD-206): unknown customer_id CUST-404"),
        ({"device_id": "LT-9999"}, "record 1 (HD-206): unknown device_id LT-9999"),
        ({"device_id": "LT-1042"}, "record 1 (HD-206): device LT-1042 belongs to CUST-002, not CUST-001"),
    ],
    ids=["unknown-customer", "unknown-device", "wrong-customer-device"],
)
def test_invalid_relationship_rejects_the_whole_import(session_factory, tickets, tmp_path, change, message):
    run_import(session_factory, SAMPLE_TICKETS)
    before = stored(session_factory)
    tickets[1]["title"] = "Renamed before the failing record"
    tickets[0].update(change)

    with pytest.raises(TicketImportError) as error:
        run_import(session_factory, write_tickets(tmp_path, tickets))

    assert str(error.value) == message
    assert stored(session_factory) == before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"resolution": None}, "a resolved ticket must have a resolution"),
        ({"resolution": "   "}, "resolution must not be blank (use null when there is none)"),
        ({"device_id": ""}, "device_id must not be blank (use null when there is none)"),
        ({"opened_at": "2026-10-28T09:15:00"}, "opened_at must include a UTC offset"),
        ({"opened_at": "28.10.2026 9:15"}, "opened_at must be an ISO 8601 timestamp"),
        ({"opened_at": None}, "opened_at must be a string"),
        ({"title": 5}, "title must be a string"),
        ({"status": " "}, "status must not be blank"),
        ({"device_id": 1042}, "device_id must be a string or null"),
    ],
)
def test_invalid_fields_are_reported_with_record_and_id(tmp_path, tickets, change, message):
    tickets[0].update(change)

    with pytest.raises(TicketImportError) as error:
        read_tickets(write_tickets(tmp_path, tickets))

    assert error.value.record == 1
    assert error.value.ticket_id == "HD-206"
    assert message in error.value.reason


def test_missing_and_unexpected_fields_are_rejected(tmp_path, tickets):
    del tickets[2]["resolution"]
    tickets[2]["priority"] = "high"

    with pytest.raises(TicketImportError) as error:
        read_tickets(write_tickets(tmp_path, tickets))

    assert str(error.value).startswith("record 3 (HD-214): expected fields")
    assert "missing: resolution; unexpected: priority" in error.value.reason


def test_duplicate_ticket_id_is_rejected(tmp_path, tickets):
    tickets.append(dict(tickets[3]))

    with pytest.raises(TicketImportError) as error:
        read_tickets(write_tickets(tmp_path, tickets))

    assert str(error.value) == "record 10 (HD-218): duplicate ticket_id (first seen in record 4)"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('{"ticket_id": "HD-1"}', "ticket file must contain a JSON array of tickets"),
        ('[{"ticket_id": "HD-1",}]', "invalid JSON at line 1"),
        ('["HD-1"]', "record 1: each ticket must be a JSON object"),
    ],
)
def test_malformed_input_is_rejected(tmp_path, content, message):
    with pytest.raises(TicketImportError) as error:
        read_tickets(write_tickets(tmp_path, content))

    assert str(error.value).startswith(message)


def test_empty_array_imports_nothing(session_factory, tmp_path):
    result = run_import(session_factory, write_tickets(tmp_path, []))

    assert (result.created, result.updated, result.unchanged) == (0, 0, 0)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(TicketImportError, match="ticket file not found"):
        read_tickets(tmp_path / "missing.json")


def test_directory_instead_of_a_file_is_reported(tmp_path):
    (tmp_path / "tickets.json").mkdir()

    with pytest.raises(TicketImportError, match="ticket file could not be read"):
        read_tickets(tmp_path / "tickets.json")


@pytest.mark.parametrize(
    "error",
    [PermissionError(13, "Permission denied"), OSError(5, "Input/output error")],
    ids=["permission", "other-os-error"],
)
def test_unreadable_file_is_reported_without_a_traceback(tmp_path, monkeypatch, error):
    path = write_tickets(tmp_path, [])

    def broken_open(self, *args, **kwargs):
        raise error

    monkeypatch.setattr(Path, "open", broken_open)

    with pytest.raises(TicketImportError) as raised:
        read_tickets(path)
    assert str(raised.value) == f"ticket file could not be read: {path}: {error.strerror}"


def test_command_reports_unreadable_file_cleanly(session_factory, tmp_path, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)
    path = write_tickets(tmp_path, [])

    def broken_open(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "open", broken_open)

    assert command.main([str(path)]) == 1
    assert capsys.readouterr().err.strip() == (
        f"Ticket import failed: ticket file could not be read: {path}: Permission denied. "
        "No changes were saved."
    )


def test_reference_check_is_reusable_on_its_own():
    customers = {"CUST-001", "CUST-002"}
    owners = {"LT-1031": "CUST-001"}

    assert ticket_reference_error("CUST-001", None, customers, owners) is None
    assert ticket_reference_error("CUST-001", "LT-1031", customers, owners) is None
    assert ticket_reference_error("CUST-002", "LT-1031", customers, owners) == (
        "device LT-1031 belongs to CUST-001, not CUST-002"
    )
    assert ticket_reference_error("CUST-404", None, customers, owners) == "unknown customer_id CUST-404"


def test_command_imports_and_reports_counts(session_factory, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)

    assert command.main([str(SAMPLE_TICKETS)]) == 0
    assert capsys.readouterr().out.strip() == "Ticket import complete: 9 created, 0 updated, 0 unchanged."


def test_command_reports_failing_record_and_saves_nothing(session_factory, tickets, tmp_path, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)
    tickets[4]["device_id"] = "LT-1042"

    assert command.main([str(write_tickets(tmp_path, tickets))]) == 1
    assert capsys.readouterr().err.strip() == (
        "Ticket import failed: record 5 (HD-220): device LT-1042 belongs to CUST-002, not CUST-003. "
        "No changes were saved."
    )
    assert stored(session_factory) == {}
