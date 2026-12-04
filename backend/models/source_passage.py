from urllib.parse import quote

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    literal_column,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


_PASSAGE_SEARCH_CONFIG_SQL = "'english'::regconfig"
PASSAGE_SEARCH_CONFIG = literal_column(_PASSAGE_SEARCH_CONFIG_SQL)
GUIDE_PASSAGE_SEARCH_VECTOR = literal_column(
    f"to_tsvector({_PASSAGE_SEARCH_CONFIG_SQL}, (coalesce(heading, '') || ' ') || text)",
    type_=TSVECTOR,
)
AGREEMENT_PASSAGE_SEARCH_VECTOR = literal_column(
    f"to_tsvector({_PASSAGE_SEARCH_CONFIG_SQL}, text)",
    type_=TSVECTOR,
)


class GuidePassage(Base):
    __tablename__ = "guide_passages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["guide_id", "version"],
            ["support_guide_revisions.guide_id", "support_guide_revisions.version"],
            name="fk_guide_passages_support_guide_revisions",
            ondelete="CASCADE",
        ),
        CheckConstraint("position > 0", name="ck_guide_passages_position"),
        CheckConstraint("length(trim(text)) > 0", name="ck_guide_passages_text_not_blank"),
    )

    guide_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[str] = mapped_column(String, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    heading: Mapped[str | None] = mapped_column(Text)
    heading_anchor: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    @property
    def source_url(self) -> str:
        path = f"/api/v1/guides/{quote(self.guide_id, safe='')}?version={quote(self.version, safe='')}"
        if self.heading_anchor:
            return f"{path}#{quote(self.heading_anchor, safe='')}"
        return path


class AgreementPassage(Base):
    __tablename__ = "agreement_passages"
    __table_args__ = (
        CheckConstraint("page_number > 0", name="ck_agreement_passages_page_number"),
        CheckConstraint("length(trim(text)) > 0", name="ck_agreement_passages_text_not_blank"),
    )

    agreement_id: Mapped[str] = mapped_column(
        String,
        ForeignKey(
            "support_agreements.agreement_id",
            name="fk_agreement_passages_support_agreements",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    page_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    @property
    def source_url(self) -> str:
        return f"/api/v1/agreements/{quote(self.agreement_id, safe='')}/pdf"


GuidePassage.__table__.append_constraint(
    Index(
        "ix_guide_passages_search",
        GUIDE_PASSAGE_SEARCH_VECTOR,
        postgresql_using="gin",
    ).ddl_if(dialect="postgresql")
)
AgreementPassage.__table__.append_constraint(
    Index(
        "ix_agreement_passages_search",
        AGREEMENT_PASSAGE_SEARCH_VECTOR,
        postgresql_using="gin",
    ).ddl_if(dialect="postgresql")
)
