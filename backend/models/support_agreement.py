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
        CheckConstraint("trim(agreement_id) <> ''", name="ck_support_agreements_agreement_id_not_blank"),
        CheckConstraint("trim(customer_id) <> ''", name="ck_support_agreements_customer_id_not_blank"),
        CheckConstraint("trim(title) <> ''", name="ck_support_agreements_title_not_blank"),
        CheckConstraint("trim(support_plan) <> ''", name="ck_support_agreements_support_plan_not_blank"),
        CheckConstraint(
            "valid_until >= valid_from",
            name="ck_support_agreements_validity_period",
        ),
        CheckConstraint(
            "length(pdf_content) > 0",
            name="ck_support_agreements_pdf_content_not_empty",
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
