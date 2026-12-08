from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class LoanInventoryObservation(Base):
    __tablename__ = "loan_inventory_observations"
    __table_args__ = (Index("ix_loan_inventory_observations_observed_at", "observed_at"),)

    loan_device_id: Mapped[str] = mapped_column(String, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    pickup_site: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String)
    source_file: Mapped[str] = mapped_column(Text)


class ShiftHandover(Base):
    __tablename__ = "shift_handovers"

    ticket_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("support_tickets.ticket_id", name="fk_shift_handovers_ticket_id", ondelete="CASCADE"),
        primary_key=True,
    )
    handed_over_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    source_file: Mapped[str] = mapped_column(Text)
