import csv
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models.operational_evidence import LoanInventoryObservation, ShiftHandover
from services.ticket_service import get_ticket


INVENTORY_FILE = Path("optional/loan-inventory.csv")
HANDOVER_FILES = "optional/shift-handover-*.txt"
INVENTORY_FIELDS = ("loan_device_id", "model", "pickup_site", "status", "last_checked_at")
_MONTHS = "January February March April May June July August September October November December".split()
_HANDOVER_TIME = re.compile(r"[A-Za-z]+ (\d{1,2}) ([A-Za-z]+) (\d{4}), (\d{2}):(\d{2}) Europe/Helsinki")
_TICKET_LINE = re.compile(r"(HD-[0-9]+)\s*\|\s*(CUST-[0-9]+)\s*\|\s*(LT-[0-9]+)?")


class OperationalEvidenceImportError(ValueError):
    pass


@dataclass(frozen=True)
class OperationalEvidenceImportResult:
    observations_created: int
    observations_unchanged: int
    handovers_created: int
    handovers_unchanged: int


def _read_inventory(path: Path) -> list[dict]:
    observations = []
    seen = set()
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            rows = csv.DictReader(source, strict=True)
            if rows.fieldnames is None or sorted(rows.fieldnames) != sorted(INVENTORY_FIELDS):
                raise OperationalEvidenceImportError(f"{path.name}: expected columns {', '.join(INVENTORY_FIELDS)}")
            for row in rows:
                location = f"{path.name}, line {rows.line_num}"
                if None in row or any(not value or not value.strip() for value in row.values()):
                    raise OperationalEvidenceImportError(f"{location}: expected one value for each column")
                values = {key: value.strip() for key, value in row.items()}
                loan_device_id = values["loan_device_id"]
                if not re.fullmatch(r"LOAN-[0-9]+", loan_device_id):
                    raise OperationalEvidenceImportError(f"{location}: invalid loan_device_id {loan_device_id}")
                try:
                    observed_at = datetime.fromisoformat(values.pop("last_checked_at"))
                    if observed_at.utcoffset() is None:
                        raise ValueError
                    observed_at = observed_at.astimezone(UTC)
                except (ValueError, OverflowError):
                    raise OperationalEvidenceImportError(
                        f"{location}: last_checked_at must be an ISO 8601 timestamp with a UTC offset"
                    ) from None
                key = (loan_device_id, observed_at)
                if key in seen:
                    raise OperationalEvidenceImportError(f"{location}: duplicate observation for {loan_device_id}")
                seen.add(key)
                observations.append(dict(values, observed_at=observed_at, source_file=INVENTORY_FILE.as_posix()))
    except (OSError, UnicodeError, csv.Error) as error:
        raise OperationalEvidenceImportError(f"{path.name}: {error}") from error
    if not observations:
        raise OperationalEvidenceImportError(f"{path.name}: no inventory rows")
    return observations


def _read_handover(session: Session, path: Path, pack_root: Path) -> dict:
    try:
        content = path.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError) as error:
        raise OperationalEvidenceImportError(f"{path.name}: {error}") from error
    blocks = re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", content, maxsplit=2)
    if len(blocks) != 3:
        raise OperationalEvidenceImportError(f"{path.name}: expected a dated header, ticket reference and handover text")
    header, ticket_line, body = blocks
    header_lines = header.splitlines()
    if len(header_lines) != 2:
        raise OperationalEvidenceImportError(f"{path.name}: expected a dated handover header")

    timestamp = _HANDOVER_TIME.fullmatch(header_lines[1].strip())
    if not timestamp:
        raise OperationalEvidenceImportError(f"{path.name}: expected a dated Europe/Helsinki timestamp")
    day, month, year, hour, minute = timestamp.groups()
    try:
        local_time = datetime(
            int(year), _MONTHS.index(month) + 1, int(day), int(hour), int(minute),
            tzinfo=ZoneInfo("Europe/Helsinki"),
        )
        if local_time.utcoffset() != local_time.replace(fold=1).utcoffset():
            raise ValueError
        handed_over_at = local_time.astimezone(UTC)
    except (ValueError, OverflowError):
        raise OperationalEvidenceImportError(f"{path.name}: invalid or ambiguous local timestamp") from None

    reference = _TICKET_LINE.fullmatch(ticket_line.strip())
    if not reference:
        raise OperationalEvidenceImportError(f"{path.name}: expected ticket, customer and device identifiers")
    ticket_id, customer_id, device_id = reference.groups()
    ticket = get_ticket(session, ticket_id)
    if ticket is None:
        raise OperationalEvidenceImportError(f"{path.name}: unknown ticket_id {ticket_id}")
    if (customer_id, device_id) != (ticket.customer_id, ticket.device_id):
        raise OperationalEvidenceImportError(f"{path.name}: customer or device does not match ticket {ticket_id}")
    return dict(
        ticket_id=ticket_id, handed_over_at=handed_over_at, text=body.strip(),
        source_file=path.relative_to(pack_root).as_posix(),
    )


def import_operational_evidence(session: Session, pack_root: Path) -> OperationalEvidenceImportResult:
    observations = _read_inventory(pack_root / INVENTORY_FILE)
    paths = sorted(pack_root.glob(HANDOVER_FILES))
    if not paths:
        raise OperationalEvidenceImportError(f"no handover files matching {HANDOVER_FILES}")
    handovers = [_read_handover(session, path, pack_root) for path in paths]

    observation_insert = insert(LoanInventoryObservation).on_conflict_do_nothing(
        index_elements=[LoanInventoryObservation.loan_device_id, LoanInventoryObservation.observed_at]
    ).returning(LoanInventoryObservation.loan_device_id)
    handover_insert = insert(ShiftHandover).on_conflict_do_nothing(
        index_elements=[ShiftHandover.ticket_id, ShiftHandover.handed_over_at]
    ).returning(ShiftHandover.ticket_id)
    observations_created = len(session.scalars(observation_insert, observations).all())
    handovers_created = len(session.scalars(handover_insert, handovers).all())
    return OperationalEvidenceImportResult(
        observations_created, len(observations) - observations_created,
        handovers_created, len(handovers) - handovers_created,
    )
