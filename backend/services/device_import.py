"""Read laptop records from a CSV file and upsert them by device_id."""

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.customer import Customer
from models.device import Device

DEVICE_CSV_HEADERS = (
    "device_id",
    "customer_id",
    "manufacturer",
    "model",
    "serial_number",
    "operating_system",
    "site",
    "status",
)
DEVICE_STATUSES = frozenset({"active", "in_repair", "retired"})


class DeviceImportError(Exception):
    """Invalid laptop CSV input. ``row`` is the CSV line number, if known."""

    def __init__(self, reason: str, row: int | None = None) -> None:
        self.reason = reason
        self.row = row
        location = f"row {row}: " if row is not None else ""
        super().__init__(f"{location}{reason}")


@dataclass(frozen=True)
class DeviceRecord:
    device_id: str
    customer_id: str
    manufacturer: str
    model: str
    serial_number: str
    operating_system: str
    site: str
    status: str
    row: int


@dataclass(frozen=True)
class DeviceImportResult:
    created: int
    updated: int
    unchanged: int


def read_device_csv(path: Path) -> list[DeviceRecord]:
    """Parse and validate the whole file before anything is written."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            try:
                headers = reader.fieldnames
            except csv.Error as error:
                raise DeviceImportError(f"invalid CSV: {error}", 1) from None
            _validate_headers(headers)
            reader.fieldnames = [header.strip() for header in headers]
            return _read_records(reader)
    except FileNotFoundError:
        raise DeviceImportError(f"file not found: {path}") from None
    except UnicodeDecodeError:
        raise DeviceImportError("file is not valid UTF-8") from None


def _read_records(reader: csv.DictReader) -> list[DeviceRecord]:
    records: list[DeviceRecord] = []
    seen_ids: dict[str, int] = {}
    rows = iter(reader)
    while True:
        try:
            row = next(rows)
        except StopIteration:
            return records
        except csv.Error as error:
            line = reader.line_num + 1
            raise DeviceImportError(f"invalid CSV: {error}", line) from None
        line = reader.line_num
        if None in row:
            raise DeviceImportError("row has more values than headers", line)

        values = {name: (row[name] or "").strip() for name in DEVICE_CSV_HEADERS}
        for name, value in values.items():
            if not value:
                raise DeviceImportError(f"{name} is required", line)
        if values["status"] not in DEVICE_STATUSES:
            expected = ", ".join(sorted(DEVICE_STATUSES))
            raise DeviceImportError(f"status must be one of: {expected}", line)

        device_id = values["device_id"]
        if device_id in seen_ids:
            raise DeviceImportError(
                f"duplicate device_id {device_id} (first seen on row {seen_ids[device_id]})",
                line,
            )
        seen_ids[device_id] = line
        records.append(DeviceRecord(**values, row=line))


def _validate_headers(headers: list[str] | None) -> None:
    if not headers:
        raise DeviceImportError("file is empty or has no header row", 1)
    actual = [header.strip() for header in headers]
    missing = [name for name in DEVICE_CSV_HEADERS if name not in actual]
    unexpected = [name for name in actual if name not in DEVICE_CSV_HEADERS]
    if missing or unexpected or len(actual) != len(set(actual)):
        raise DeviceImportError(
            f"expected headers {', '.join(DEVICE_CSV_HEADERS)}; "
            f"missing: {', '.join(missing) or '-'}; unexpected: {', '.join(unexpected) or '-'}",
            1,
        )


def upsert_devices(session: Session, records: list[DeviceRecord]) -> DeviceImportResult:
    """Insert or update listed devices, leaving devices absent from the file untouched."""
    customer_ids = {record.customer_id for record in records}
    known_customer_ids = set(
        session.scalars(select(Customer.customer_id).where(Customer.customer_id.in_(customer_ids)))
    )
    for record in records:
        if record.customer_id not in known_customer_ids:
            raise DeviceImportError(f"unknown customer_id {record.customer_id}", record.row)

    device_ids = [record.device_id for record in records]
    existing = {
        device.device_id: device
        for device in session.scalars(select(Device).where(Device.device_id.in_(device_ids)))
    }

    created = updated = unchanged = 0
    fields = (
        "customer_id",
        "manufacturer",
        "model",
        "serial_number",
        "operating_system",
        "site",
        "status",
    )
    for record in records:
        device = existing.get(record.device_id)
        if device is None:
            session.add(
                Device(
                    device_id=record.device_id,
                    **{name: getattr(record, name) for name in fields},
                )
            )
            created += 1
            continue

        changed = False
        for name in fields:
            new_value = getattr(record, name)
            if getattr(device, name) != new_value:
                setattr(device, name, new_value)
                changed = True
        if changed:
            updated += 1
        else:
            unchanged += 1

    session.flush()
    return DeviceImportResult(created=created, updated=updated, unchanged=unchanged)


def import_devices(session: Session, path: Path) -> DeviceImportResult:
    """Validate the CSV and upsert its records in the session's current transaction."""
    return upsert_devices(session, read_device_csv(path))
