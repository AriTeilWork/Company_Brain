"""Read customer records from a CSV file and upsert them by customer_id."""

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.customer import Customer

CUSTOMER_CSV_HEADERS = ("customer_id", "organisation_name", "support_email", "site")


class CustomerImportError(Exception):
    """Invalid customer CSV input. ``row`` is the CSV line number, if known."""

    def __init__(self, reason: str, row: int | None = None) -> None:
        self.reason = reason
        self.row = row
        location = f"row {row}: " if row is not None else ""
        super().__init__(f"{location}{reason}")


@dataclass(frozen=True)
class CustomerRecord:
    customer_id: str
    organisation_name: str
    support_email: str
    site: str


@dataclass(frozen=True)
class CustomerImportResult:
    created: int
    updated: int
    unchanged: int


def read_customer_csv(path: Path) -> list[CustomerRecord]:
    """Parse and validate the whole file before anything is written."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            # strict=True rejects malformed CSV such as an unclosed quote,
            # instead of silently reading the rest of the file into one field.
            reader = csv.DictReader(file, strict=True)
            try:
                headers = reader.fieldnames
            except csv.Error as error:
                raise CustomerImportError(f"invalid CSV: {error}", 1) from None
            _validate_headers(headers)
            # Read rows with the same stripped names that were validated.
            reader.fieldnames = [header.strip() for header in headers]
            return _read_records(reader)
    except FileNotFoundError:
        raise CustomerImportError(f"file not found: {path}") from None
    except UnicodeDecodeError:
        raise CustomerImportError("file is not valid UTF-8") from None


def _read_records(reader: csv.DictReader) -> list[CustomerRecord]:
    records: list[CustomerRecord] = []
    seen_ids: dict[str, int] = {}
    rows = iter(reader)
    while True:
        line = reader.line_num + 1  # first line of the next record
        try:
            row = next(rows)
        except StopIteration:
            return records
        except csv.Error as error:
            raise CustomerImportError(f"invalid CSV: {error}", line) from None
        if None in row:
            raise CustomerImportError("row has more values than headers", line)
        values = {name: (row[name] or "").strip() for name in CUSTOMER_CSV_HEADERS}
        for name, value in values.items():
            if not value:
                raise CustomerImportError(f"{name} is required", line)
        if "@" not in values["support_email"]:
            raise CustomerImportError("support_email is not a valid email address", line)
        customer_id = values["customer_id"]
        if customer_id in seen_ids:
            raise CustomerImportError(
                f"duplicate customer_id {customer_id} (first seen on row {seen_ids[customer_id]})",
                line,
            )
        seen_ids[customer_id] = line
        records.append(CustomerRecord(**values))


def _validate_headers(headers: list[str] | None) -> None:
    if not headers:
        raise CustomerImportError("file is empty or has no header row", 1)
    actual = [header.strip() for header in headers]
    missing = [name for name in CUSTOMER_CSV_HEADERS if name not in actual]
    unexpected = [name for name in actual if name not in CUSTOMER_CSV_HEADERS]
    if missing or unexpected or len(actual) != len(set(actual)):
        raise CustomerImportError(
            f"expected headers {', '.join(CUSTOMER_CSV_HEADERS)}; "
            f"missing: {', '.join(missing) or '-'}; unexpected: {', '.join(unexpected) or '-'}",
            1,
        )


def upsert_customers(session: Session, records: list[CustomerRecord]) -> CustomerImportResult:
    """Insert new customers and update changed ones. The caller commits or rolls back.

    Customers that are not in the file are left untouched.
    """
    ids = [record.customer_id for record in records]
    existing = {
        customer.customer_id: customer
        for customer in session.scalars(select(Customer).where(Customer.customer_id.in_(ids)))
    }
    created = updated = unchanged = 0
    for record in records:
        customer = existing.get(record.customer_id)
        if customer is None:
            session.add(Customer(**record.__dict__))
            created += 1
            continue
        changed = False
        for name in ("organisation_name", "support_email", "site"):
            new_value = getattr(record, name)
            if getattr(customer, name) != new_value:
                setattr(customer, name, new_value)
                changed = True
        if changed:
            updated += 1
        else:
            unchanged += 1
    session.flush()
    return CustomerImportResult(created=created, updated=updated, unchanged=unchanged)


def import_customers(session: Session, path: Path) -> CustomerImportResult:
    """Validate the file and upsert it in the session's current transaction."""
    return upsert_customers(session, read_customer_csv(path))
