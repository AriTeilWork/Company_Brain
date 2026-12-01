"""Add customer support agreements with their PDF documents."""

import sqlalchemy as sa
from alembic import op

revision: str = "0038_support_agreements"
down_revision: str | None = "0046_guide_search"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "support_agreements",
        sa.Column("agreement_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("support_plan", sa.String(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=False),
        sa.Column("pdf_content", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("agreement_id"),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.customer_id"],
            name="fk_support_agreements_customer_id_customers",
        ),
        sa.CheckConstraint("trim(agreement_id) <> ''", name="ck_support_agreements_agreement_id_not_blank"),
        sa.CheckConstraint("trim(customer_id) <> ''", name="ck_support_agreements_customer_id_not_blank"),
        sa.CheckConstraint("trim(title) <> ''", name="ck_support_agreements_title_not_blank"),
        sa.CheckConstraint("trim(support_plan) <> ''", name="ck_support_agreements_support_plan_not_blank"),
        sa.CheckConstraint(
            "valid_until >= valid_from",
            name="ck_support_agreements_validity_period",
        ),
        sa.CheckConstraint(
            "length(pdf_content) > 0",
            name="ck_support_agreements_pdf_content_not_empty",
        ),
    )


def downgrade() -> None:
    op.drop_table("support_agreements")
