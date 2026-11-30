from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from models.customer import Customer


def search_customers(
    session: Session,
    *,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Customer], int]:
    filters: list[ColumnElement[bool]] = []
    if q is not None:
        search_pattern = f"%{q}%"
        filters.append(
            or_(
                Customer.customer_id.ilike(search_pattern),
                Customer.organisation_name.ilike(search_pattern),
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
  