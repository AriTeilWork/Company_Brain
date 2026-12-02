from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


_WHITESPACE = " \t\r\n"


class SupportTicket(Base):
    """A support ticket for a customer, optionally linked to one of its laptops.

    ``opened_at`` is timezone-aware; PostgreSQL stores the instant, so the
    source UTC offset does not change its meaning. Account or password tickets
    have no device, and open tickets have no resolution. Status values are kept
    exactly as supplied.
    """

    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint(f"trim(ticket_id, '{_WHITESPACE}') <> ''", name="ck_support_tickets_ticket_id_not_blank"),
        CheckConstraint(f"trim(customer_id, '{_WHITESPACE}') <> ''", name="ck_support_tickets_customer_id_not_blank"),
        CheckConstraint(f"trim(title, '{_WHITESPACE}') <> ''", name="ck_support_tickets_title_not_blank"),
        CheckConstraint(f"trim(description, '{_WHITESPACE}') <> ''", name="ck_support_tickets_description_not_blank"),
        CheckConstraint(f"trim(status, '{_WHITESPACE}') <> ''", name="ck_support_tickets_status_not_blank"),
        CheckConstraint(
            f"resolution IS NULL OR trim(resolution, '{_WHITESPACE}') <> ''",
            name="ck_support_tickets_resolution_not_blank",
        ),
        # Customer and device ticket histories filter by parent and sort by opened_at.
        Index("ix_support_tickets_customer_opened_at", "customer_id", "opened_at"),
        Index("ix_support_tickets_device_opened_at", "device_id", "opened_at"),
    )

    ticket_id: Mapped[str] = mapped_column(String, primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("customers.customer_id", name="fk_support_tickets_customer_id_customers"),
        nullable=False,
    )
    device_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("devices.device_id", name="fk_support_tickets_device_id_devices"),
        nullable=True,
    )
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
