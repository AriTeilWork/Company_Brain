"""Add customer organisations."""

import sqlalchemy as sa
from alembic import op

revision: str = "0036_customers"
down_revision: str | None = "0044_support_guide_revisions"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("organisation_name", sa.String(), nullable=False),
        sa.Column("support_email", sa.String(), nullable=False),
        sa.Column("site", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("customer_id"),
        sa.CheckConstraint("trim(customer_id) <> ''", name="ck_customers_customer_id_not_blank"),
        sa.CheckConstraint("trim(organisation_name) <> ''", name="ck_customers_organisation_name_not_blank"),
        sa.CheckConstraint("trim(support_email) <> ''", name="ck_customers_support_email_not_blank"),
        sa.CheckConstraint("trim(site) <> ''", name="ck_customers_site_not_blank"),
    )


def downgrade() -> None:
    op.drop_table("customers")
