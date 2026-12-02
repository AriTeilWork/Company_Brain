"""Read support tickets from a JSON array and upsert them by ticket_id."""

import json
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.customer import Customer
from models.device import Device
from models.support_ticket import SupportTicket

TICKET_FIELDS = (
    "ticket_id",
    "customer_id",
    "device_id",
    "opened_at",
    "title",
    "description",
    "status",
    "resolution",
)
NULLABLE_FIELDS = frozenset({"device_id", "resolution"})
DEFAULT_TICKETS_PATH = Path("data") / "support-tickets.json"


class TicketImportError(Exception):
    """Invalid ticket input. ``record`` is the 1-based position in the array, if known."""

    def __init__(self, reason: str, record: int | None = None, ticket_id: str | None = None) -> None:
        self.reason = reason
        self.record = record
        self.ticket_id = ticket_id
        location = ""
        if record is not None:
            location = f"record {record}"
            if ticket_id:
                location += f" ({ticket_id})"
            location += ": "
        super().__init__(f"{location}{reason}")


@dataclass(frozen=True)
class TicketRecord:
    ticket_id: str
    customer_id: str
    device_id: str | None
    opened_at: datetime
    title: str
    description: str
    status: str
    resolution: str | None


@dataclass(frozen=True)
class TicketImportResult:
    created: int
    updated: int
    unchanged: int


def resolve_tickets_path(path: Path) -> Path:
    """Accept the JSON file itself or a sample pack root containing data/support-tickets.json."""
    if path.is_dir():
        return path / DEFAULT_TICKETS_PATH
    return path


def read_tickets(path: Path) -> list[tuple[int, TicketRecord]]:
    """Parse and validate every ticket before anything is written."""
    try:
        with path.open(encoding="utf-8-sig") as file:
            data = json.load(file)
    except FileNotFoundError:
        raise TicketImportError(f"ticket file not found: {path}") from None
    except UnicodeDecodeError:
        raise TicketImportError("ticket file is not valid UTF-8") from None
    except json.JSONDecodeError as error:
        raise TicketImportError(f"invalid JSON at line {error.lineno}, column {error.colno}: {error.msg}") from None
    except OSError as error:
        # Any other file problem (permissions, a directory, a locked or broken
        # file) becomes a clean import error instead of a traceback.
        raise TicketImportError(f"ticket file could not be read: {path}: {error.strerror or error}") from None

    if not isinstance(data, list):
        raise TicketImportError("ticket file must contain a JSON array of tickets")

    records: list[tuple[int, TicketRecord]] = []
    seen_ids: dict[str, int] = {}
    for position, item in enumerate(data, start=1):
        record = _parse_record(item, position)
        if record.ticket_id in seen_ids:
            raise TicketImportError(
                f"duplicate ticket_id (first seen in record {seen_ids[record.ticket_id]})",
                position,
                record.ticket_id,
            )
        seen_ids[record.ticket_id] = position
        records.append((position, record))
    return records


def _parse_record(item: Any, position: int) -> TicketRecord:
    if not isinstance(item, dict):
        raise TicketImportError("each ticket must be a JSON object", position)

    raw_id = item.get("ticket_id")
    ticket_id = raw_id.strip() if isinstance(raw_id, str) else None

    def fail(reason: str) -> TicketImportError:
        return TicketImportError(reason, position, ticket_id)

    missing = [name for name in TICKET_FIELDS if name not in item]
    unexpected = sorted(name for name in item if name not in TICKET_FIELDS)
    if missing or unexpected:
        raise fail(
            f"expected fields {', '.join(TICKET_FIELDS)}; "
            f"missing: {', '.join(missing) or '-'}; unexpected: {', '.join(unexpected) or '-'}"
        )

    values: dict[str, Any] = {}
    for name in TICKET_FIELDS:
        value = item[name]
        if value is None and name in NULLABLE_FIELDS:
            # null is the source's way of saying "no device" or "no resolution yet".
            values[name] = None
            continue
        if not isinstance(value, str):
            allowed = "a string or null" if name in NULLABLE_FIELDS else "a string"
            raise fail(f"{name} must be {allowed}")
        value = value.strip()
        if not value:
            hint = " (use null when there is none)" if name in NULLABLE_FIELDS else ""
            raise fail(f"{name} must not be blank{hint}")
        values[name] = value

    values["opened_at"] = _parse_timestamp(values["opened_at"], fail)

    if values["status"] == "resolved" and values["resolution"] is None:
        raise fail("a resolved ticket must have a resolution")

    return TicketRecord(**values)


def _parse_timestamp(value: str, fail: Callable[[str], TicketImportError]) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise fail("opened_at must be an ISO 8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise fail("opened_at must include a UTC offset, for example 2026-11-20T17:30:00+02:00")
    # Store the instant in UTC. The offset only describes local time; the
    # moment itself is preserved exactly.
    return parsed.astimezone(UTC)


def ticket_reference_error(
    customer_id: str,
    device_id: str | None,
    known_customers: set[str],
    device_owners: dict[str, str],
) -> str | None:
    """Return why a ticket's customer/device link is invalid, or None if it is valid.

    The customer must exist. A device is optional, but if it is given it must
    exist and belong to the same customer.
    """
    if customer_id not in known_customers:
        return f"unknown customer_id {customer_id}"
    if device_id is None:
        return None
    owner = device_owners.get(device_id)
    if owner is None:
        return f"unknown device_id {device_id}"
    if owner != customer_id:
        return f"device {device_id} belongs to {owner}, not {customer_id}"
    return None


def upsert_tickets(session: Session, records: list[tuple[int, TicketRecord]]) -> TicketImportResult:
    """Insert new tickets and update changed ones. The caller commits or rolls back.

    All references are checked before anything is written. Tickets that are
    not in the file are left untouched.
    """
    customer_ids = {record.customer_id for _, record in records}
    device_ids = {record.device_id for _, record in records if record.device_id is not None}
    known_customers = set(
        session.scalars(select(Customer.customer_id).where(Customer.customer_id.in_(customer_ids)))
    )
    device_owners = {
        device_id: owner
        for device_id, owner in session.execute(
            select(Device.device_id, Device.customer_id).where(Device.device_id.in_(device_ids))
        )
    }
    for position, record in records:
        error = ticket_reference_error(record.customer_id, record.device_id, known_customers, device_owners)
        if error is not None:
            raise TicketImportError(error, position, record.ticket_id)

    ids = [record.ticket_id for _, record in records]
    existing = {
        ticket.ticket_id: ticket
        for ticket in session.scalars(select(SupportTicket).where(SupportTicket.ticket_id.in_(ids)))
    }
    created = updated = unchanged = 0
    for _, record in records:
        ticket = existing.get(record.ticket_id)
        if ticket is None:
            session.add(SupportTicket(**record.__dict__))
            created += 1
            continue
        changed = False
        for field in fields(TicketRecord):
            new_value = getattr(record, field.name)
            if not _same_value(getattr(ticket, field.name), new_value):
                setattr(ticket, field.name, new_value)
                changed = True
        if changed:
            updated += 1
        else:
            unchanged += 1
    session.flush()
    return TicketImportResult(created=created, updated=updated, unchanged=unchanged)


def _same_value(stored: Any, new: Any) -> bool:
    if isinstance(stored, datetime) and isinstance(new, datetime):
        # SQLite returns naive datetimes; the importer always stores UTC.
        if stored.tzinfo is None:
            stored = stored.replace(tzinfo=UTC)
        return stored == new
    return stored == new


def import_tickets(session: Session, path: Path) -> TicketImportResult:
    """Validate the ticket file, then upsert it in the session's current transaction."""
    return upsert_tickets(session, read_tickets(resolve_tickets_path(path)))
