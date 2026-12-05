from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, true, tuple_
from sqlalchemy.dialects.postgresql import plainto_tsquery
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session, aliased

from models.support_guide import GUIDE_SEARCH_CONFIG, GUIDE_SEARCH_VECTOR, SupportGuideRevision


def guide_reference_date() -> date:
    return datetime.now(ZoneInfo("Europe/Helsinki")).date()


def _eligible_on(guide, reference_date: date):
    return and_(
        guide.status == "published",
        guide.effective_from <= reference_date,
        or_(guide.effective_until.is_(None), guide.effective_until >= reference_date),
    )


def current_guide_revisions(reference_date: date):
    guide = SupportGuideRevision
    newer = aliased(guide)
    newer_exists = (
        select(1)
        .select_from(newer)
        .where(
            newer.guide_id == guide.guide_id,
            _eligible_on(newer, reference_date),
            tuple_(newer.effective_from, newer.version) > tuple_(guide.effective_from, guide.version),
        )
        .exists()
    )
    return select(guide).where(_eligible_on(guide, reference_date), ~newer_exists)


def search_guides(
    session: Session,
    *,
    reference_date: date,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[RowMapping], int]:
    guide = SupportGuideRevision
    matches = current_guide_revisions(reference_date).with_only_columns(
        guide.guide_id, guide.title, guide.version, guide.effective_from, guide.effective_until
    )
    query = q.strip() if q else ""
    if query:
        matches = matches.where(
            GUIDE_SEARCH_VECTOR.bool_op("@@")(
                plainto_tsquery(GUIDE_SEARCH_CONFIG, query)
            )
        )

    matched = matches.cte()
    count = select(func.count().label("total")).select_from(matched).subquery()
    page = select(matched).order_by(matched.c.guide_id).limit(limit).offset(offset).subquery()
    statement = (
        select(page, count.c.total)
        .select_from(count.outerjoin(page, true()))
        .order_by(page.c.guide_id)
    )
    rows = session.execute(statement).mappings().all()
    return [row for row in rows if row["guide_id"] is not None], rows[0]["total"]


def get_guide(
    session: Session, guide_id: str, *, reference_date: date, version: str | None = None
) -> SupportGuideRevision | None:
    guide = SupportGuideRevision
    if version is None:
        return session.scalar(current_guide_revisions(reference_date).where(guide.guide_id == guide_id))

    revision = select(guide).where(
        guide.guide_id == guide_id,
        guide.version == version,
        guide.status.in_(("published", "archived")),
        guide.effective_from <= reference_date,
    )
    return session.scalar(revision)


def guide_ids_by_source_path(session: Session, *, reference_date: date) -> dict[str, str]:
    guide = SupportGuideRevision
    current = current_guide_revisions(reference_date).with_only_columns(guide.guide_id).subquery()
    paths = (
        select(guide.source_path, func.min(guide.guide_id).label("guide_id"))
        .group_by(guide.source_path)
        .having(func.count(guide.guide_id.distinct()) == 1)
        .subquery()
    )
    matches = select(paths.c.source_path, paths.c.guide_id).join(
        current, paths.c.guide_id == current.c.guide_id
    )
    return dict(session.execute(matches).all())
