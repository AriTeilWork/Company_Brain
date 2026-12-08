from datetime import date, datetime, time, timedelta
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from models.operational_evidence import LoanInventoryObservation, ShiftHandover


INVENTORY_LIMIT = 4


def _helsinki_day_bounds(day: date) -> tuple[datetime, datetime]:
    zone = ZoneInfo("Europe/Helsinki")
    return datetime.combine(day, time.min, zone), datetime.combine(day + timedelta(days=1), time.min, zone)


def find_inventory_observations(
    session: Session, day: date | None, loan_device_id: str | None, at_or_before: datetime | None = None
) -> list[LoanInventoryObservation]:
    row = LoanInventoryObservation
    ranked = select(row, func.row_number().over(
        partition_by=row.loan_device_id, order_by=row.observed_at.desc()
    ).label("position"))
    if day is not None:
        start, end = _helsinki_day_bounds(day)
        ranked = ranked.where(row.observed_at >= start, row.observed_at < end)
    if loan_device_id is not None:
        ranked = ranked.where(row.loan_device_id == loan_device_id)
    if at_or_before is not None:
        ranked = ranked.where(row.observed_at <= at_or_before)
    candidates = ranked.subquery()
    observation = aliased(row, candidates)
    query = (
        select(observation)
        .where(candidates.c.position == 1)
        .order_by(observation.observed_at.desc(), observation.loan_device_id)
        .limit(INVENTORY_LIMIT)
    )
    return list(session.scalars(query))


def find_handover(session: Session, ticket_id: str, day: date | None) -> ShiftHandover | None:
    query = select(ShiftHandover).where(ShiftHandover.ticket_id == ticket_id)
    if day is not None:
        start, end = _helsinki_day_bounds(day)
        query = query.where(ShiftHandover.handed_over_at >= start, ShiftHandover.handed_over_at < end)
    return session.scalar(query.order_by(ShiftHandover.handed_over_at.desc()).limit(1))


def operational_source_url(path: str, record_id: str, timestamp: datetime) -> str:
    return f"/api/v1/evidence/{path}/{quote(record_id, safe='')}?{urlencode({'at': timestamp.isoformat()})}"


def helsinki_timestamp(timestamp: datetime) -> str:
    return timestamp.astimezone(ZoneInfo("Europe/Helsinki")).isoformat()


def inventory_text(row: LoanInventoryObservation) -> str:
    status = row.status.replace("_", " ")
    return (
        f"Loan inventory observation from {row.source_file} at {helsinki_timestamp(row.observed_at)} (Europe/Helsinki). "
        f"{row.loan_device_id} ({row.model}) at {row.pickup_site} was marked {status} in the stock export. "
        "A technician still needs to confirm current availability, a suitable unit and pickup. "
        "The snapshot does not confirm an assignment or a pickup arrangement for any ticket."
    )


def handover_text(row: ShiftHandover) -> str:
    return (
        f"Shift handover for {row.ticket_id} from {row.source_file} at "
        f"{helsinki_timestamp(row.handed_over_at)} (Europe/Helsinki).\n\n{row.text}"
    )
