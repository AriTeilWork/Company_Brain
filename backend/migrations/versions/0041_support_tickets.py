"""Add customer support tickets with optional laptop links."""

import sqlalchemy as sa
from alembic import op

revision: str = "0041_support_tickets"
down_revision: str | None = "0040_agreement_customer_index"
branch_labels: str | None = None
depends_on: str | None = None

_WHITESPACE = " \t\r\n"


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("ticket_id"),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.customer_id"],
            name="fk_support_tickets_customer_id_customers",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.device_id"],
            name="fk_support_tickets_device_id_devices",
        ),
        sa.CheckConstraint(f"trim(ticket_id, '{_WHITESPACE}') <> ''", name="ck_support_tickets_ticket_id_not_blank"),
        sa.CheckConstraint(f"trim(customer_id, '{_WHITESPACE}') <> ''", name="ck_support_tickets_customer_id_not_blank"),
        sa.CheckConstraint(f"trim(title, '{_WHITESPACE}') <> ''", name="ck_support_tickets_title_not_blank"),
        sa.CheckConstraint(f"trim(description, '{_WHITESPACE}') <> ''", name="ck_support_tickets_description_not_blank"),
        sa.CheckConstraint(f"trim(status, '{_WHITESPACE}') <> ''", name="ck_support_tickets_status_not_blank"),
        sa.CheckConstraint(
            f"resolution IS NULL OR trim(resolution, '{_WHITESPACE}') <> ''",
            name="ck_support_tickets_resolution_not_blank",
        ),
    )


def downgrade() -> None:
    op.drop_table("support_tickets")
