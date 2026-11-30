from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from models.customer import Customer

_LIKE_ESCAPE = "\\"


def search_customers(
    session: Session,
    *,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Customer], int]:
    filters: list[ColumnElement[bool]] = []
    if q is not None:
        escaped_query = q.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        escaped_query = escaped_query.replace("%", f"{_LIKE_ESCAPE}%")
        escaped_query = escaped_query.replace("_", f"{_LIKE_ESCAPE}_")
        search_pattern = f"%{escaped_query}%"
        filters.append(
            or_(
                Customer.customer_id.ilike(search_pattern, escape=_LIKE_ESCAPE),
                Customer.organisation_name.ilike(search_pattern, escape=_LIKE_ESCAPE),
            )
        )

    total = (
        session.scalar(select(func.count()).select_from(Customer).where(*filters))
        or 0
    )
    items = session.scalars(
        select(Customer)
        .where(*filters)
        .order_by(Customer.customer_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return items, total


def get_customer(session: Session, customer_id: str) -> Customer | None:
    return session.get(Customer, customer_id)
  