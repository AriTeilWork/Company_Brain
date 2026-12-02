from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from models.customer import Customer
from models.device import Device
from models.support_ticket import SupportTicket


def _ticket_page(
    session: Session, condition: ColumnElement[bool], *, limit: int, offset: int
) -> tuple[list[SupportTicket], int]:
    total = session.scalar(select(func.count()).select_from(SupportTicket).where(condition)) or 0
    items = session.scalars(
        select(SupportTicket)
        .where(condition)
        .order_by(SupportTicket.opened_at.desc(), SupportTicket.ticket_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total


def list_customer_tickets(
    session: Session, customer_id: str, *, limit: int, offset: int
) -> tuple[list[SupportTicket], int] | None:
    """A customer's tickets, including those without a device; None for an unknown customer."""
    if session.get(Customer, customer_id) is None:
        return None
    return _ticket_page(session, SupportTicket.customer_id == customer_id, limit=limit, offset=offset)


def list_device_tickets(
    session: Session, device_id: str, *, limit: int, offset: int
) -> tuple[list[SupportTicket], int] | None:
    """Tickets linked to one device; None for an unknown device."""
    if session.get(Device, device_id) is None:
        return None
    return _ticket_page(session, SupportTicket.device_id == device_id, limit=limit, offset=offset)


def get_ticket(session: Session, ticket_id: str) -> SupportTicket | None:
    return session.get(SupportTicket, ticket_id)
