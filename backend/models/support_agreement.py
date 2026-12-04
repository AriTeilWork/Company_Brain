from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class SupportAgreement(Base):
    """A customer's support agreement and its original PDF document.

    The validity period is inclusive: an agreement applies on every day from
    ``valid_from`` through ``valid_until``, including both dates.
    """

    __tablename__ = "support_agreements"
    __table_args__ = (
        *(
            CheckConstraint(
                f"trim({column}, ' \t\n\r\v\f') <> ''",
                name=f"ck_support_agreements_{column}_not_blank",
            )
            for column in ("agreement_id", "customer_id", "title", "support_plan")
        ),
        CheckConstraint(
            "valid_until >= valid_from",
            name="ck_support_agreements_validity_period",
        ),
        CheckConstraint(
            "length(pdf_content) > 0",
            name="ck_support_agreements_pdf_content_not_empty",
        ),
        CheckConstraint(
            "pdf_text_status IN ('pending', 'available', 'partial', 'unavailable')",
            name="ck_support_agreements_pdf_text_status",
        ),
        # Customer agreement lists filter by customer and sort by validity start.
        Index("ix_support_agreements_customer_valid_from", "customer_id", "valid_from"),
    )

    agreement_id: Mapped[str] = mapped_column(String, primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("customers.customer_id", name="fk_support_agreements_customer_id_customers"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    support_plan: Mapped[str] = mapped_column(String, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    pdf_content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    pdf_text_status: Mapped[str] = mapped_column(String, nullable=False, server_default="pending")
