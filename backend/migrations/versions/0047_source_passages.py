"""Store and index searchable guide sections and agreement PDF pages."""

import sqlalchemy as sa
from alembic import op

revision: str = "0047_source_passages"
down_revision: str | None = "0043_ticket_history_indexes"
branch_labels: str | None = None
depends_on: str | None = None


_PDF_STATUS_CHECK = "ck_support_agreements_pdf_text_status"
_INDEXES = (
    (
        "ix_guide_passages_search",
        "guide_passages",
        "to_tsvector('english'::regconfig, (coalesce(heading, '') || ' ') || text)",
    ),
    (
        "ix_agreement_passages_search",
        "agreement_passages",
        "to_tsvector('english'::regconfig, text)",
    ),
)


def upgrade() -> None:
    with op.batch_alter_table("support_agreements") as batch:
        batch.add_column(sa.Column("pdf_text_status", sa.String(), nullable=False, server_default="pending"))
        batch.create_check_constraint(
            _PDF_STATUS_CHECK,
            "pdf_text_status IN ('pending', 'available', 'partial', 'unavailable')",
        )

    op.create_table(
        "guide_passages",
        sa.Column("guide_id", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=True),
        sa.Column("heading_anchor", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("guide_id", "version", "position"),
        sa.ForeignKeyConstraint(
            ["guide_id", "version"],
            ["support_guide_revisions.guide_id", "support_guide_revisions.version"],
            name="fk_guide_passages_support_guide_revisions",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position > 0", name="ck_guide_passages_position"),
        sa.CheckConstraint("length(trim(text)) > 0", name="ck_guide_passages_text_not_blank"),
    )
    op.create_table(
        "agreement_passages",
        sa.Column("agreement_id", sa.String(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("agreement_id", "page_number"),
        sa.ForeignKeyConstraint(
            ["agreement_id"],
            ["support_agreements.agreement_id"],
            name="fk_agreement_passages_support_agreements",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("page_number > 0", name="ck_agreement_passages_page_number"),
        sa.CheckConstraint("length(trim(text)) > 0", name="ck_agreement_passages_text_not_blank"),
    )

    if op.get_context().dialect.name == "postgresql":
        for name, table, expression in _INDEXES:
            op.create_index(name, table, [sa.text(expression)], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("agreement_passages")
    op.drop_table("guide_passages")
    with op.batch_alter_table("support_agreements") as batch:
        batch.drop_constraint(_PDF_STATUS_CHECK, type_="check")
        batch.drop_column("pdf_text_status")
