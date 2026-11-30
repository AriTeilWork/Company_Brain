from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("trim(customer_id) <> ''", name="ck_customers_customer_id_not_blank"),
        CheckConstraint("trim(organisation_name) <> ''", name="ck_customers_organisation_name_not_blank"),
        CheckConstraint("trim(support_email) <> ''", name="ck_customers_support_email_not_blank"),
        CheckConstraint("trim(site) <> ''", name="ck_customers_site_not_blank"),
    )

    customer_id: Mapped[str] = mapped_column(String, primary_key=True)
    organisation_name: Mapped[str] = mapped_column(String, nullable=False)
    support_email: Mapped[str] = mapped_column(String, nullable=False)
    site: Mapped[str] = mapped_column(String, nullable=False)
