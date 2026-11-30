"""Index full-text searches on support guide revisions."""

import sqlalchemy as sa
from alembic import op

revision: str = "0046_guide_search"
down_revision: str | None = "0045_devices"
branch_labels: str | None = None
depends_on: str | None = None

_INDEX = "ix_support_guide_revisions_search"
_TABLE = "support_guide_revisions"


def upgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.create_index(
            _INDEX,
            _TABLE,
            [sa.text("to_tsvector('english'::regconfig, (title || ' ') || markdown_body)")],
            postgresql_using="gin",
        )


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.drop_index(_INDEX, table_name=_TABLE)
