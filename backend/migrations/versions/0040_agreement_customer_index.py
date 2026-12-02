"""Index support agreements for customer agreement lists."""

from alembic import op

revision: str = "0040_agreement_customer_index"
down_revision: str | None = "0038_support_agreements"
branch_labels: str | None = None
depends_on: str | None = None

_INDEX = "ix_support_agreements_customer_valid_from"
_TABLE = "support_agreements"


def upgrade() -> None:
    op.create_index(_INDEX, _TABLE, ["customer_id", "valid_from"])


def downgrade() -> None:
    op.drop_index(_INDEX, table_name=_TABLE)
