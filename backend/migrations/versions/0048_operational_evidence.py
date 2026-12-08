import sqlalchemy as sa
from alembic import op

revision: str = "0048_operational_evidence"
down_revision: str | None = "0047_source_passages"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "loan_inventory_observations",
        sa.Column("loan_device_id", sa.String(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("pickup_site", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source_file", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("loan_device_id", "observed_at"),
    )
    op.create_index("ix_loan_inventory_observations_observed_at", "loan_inventory_observations", ["observed_at"])
    op.create_table(
        "shift_handovers",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("handed_over_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_file", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", "handed_over_at"),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["support_tickets.ticket_id"], name="fk_shift_handovers_ticket_id", ondelete="CASCADE"
        ),
    )


def downgrade() -> None:
    op.drop_table("shift_handovers")
    op.drop_table("loan_inventory_observations")
