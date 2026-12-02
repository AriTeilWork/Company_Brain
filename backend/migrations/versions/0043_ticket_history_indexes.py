"""Index support tickets for customer and device ticket histories."""

from alembic import op

revision: str = "0043_ticket_history_indexes"
down_revision: str | None = "0041_support_tickets"
branch_labels: str | None = None
depends_on: str | None = None

_TABLE = "support_tickets"
_INDEXES = {
    "ix_support_tickets_customer_opened_at": ["customer_id", "opened_at"],
    "ix_support_tickets_device_opened_at": ["device_id", "opened_at"],
}


def upgrade() -> None:
    for name, columns in _INDEXES.items():
        op.create_index(name, _TABLE, columns)


def downgrade() -> None:
    for name in reversed(_INDEXES):
        op.drop_index(name, table_name=_TABLE)
