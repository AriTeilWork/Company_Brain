from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, undefer

from models.source_passage import AgreementPassage, GuidePassage
from models.support_agreement import SupportAgreement
from models.support_guide import SupportGuideRevision
from services.passage_extraction import extract_agreement_passages, split_guide_passages


def replace_guide_passages(session: Session, guide: SupportGuideRevision) -> None:
    sections = split_guide_passages(guide.markdown_body)
    session.execute(
        delete(GuidePassage).where(
            GuidePassage.guide_id == guide.guide_id, GuidePassage.version == guide.version
        )
    )
    session.add_all(
        GuidePassage(
            guide_id=guide.guide_id,
            version=guide.version,
            position=position,
            heading=section.heading,
            heading_anchor=section.heading_anchor,
            text=section.text,
        )
        for position, section in enumerate(sections, start=1)
    )


def replace_agreement_passages(session: Session, agreement: SupportAgreement) -> list[str]:
    extraction = extract_agreement_passages(agreement.pdf_content)
    session.execute(
        delete(AgreementPassage).where(AgreementPassage.agreement_id == agreement.agreement_id)
    )
    session.add_all(
        AgreementPassage(agreement_id=agreement.agreement_id, page_number=page_number, text=text)
        for page_number, text in extraction.pages
    )
    agreement.pdf_text_status = extraction.status
    return [f"{agreement.agreement_id}: {warning}" for warning in extraction.warnings]


@dataclass(frozen=True)
class SourcePassageBackfillResult:
    guide_revisions: int
    agreements: int
    warnings: list[str]


def backfill_source_passages(session: Session) -> SourcePassageBackfillResult:
    session.flush()
    guides = (
        select(SupportGuideRevision)
        .order_by(SupportGuideRevision.guide_id, SupportGuideRevision.version)
        .with_for_update()
        .execution_options(yield_per=32, populate_existing=True)
    )
    agreements = (
        select(SupportAgreement)
        .options(undefer(SupportAgreement.pdf_content))
        .order_by(SupportAgreement.agreement_id)
        .with_for_update()
        .execution_options(yield_per=32, populate_existing=True)
    )
    guide_count = agreement_count = 0
    warnings: list[str] = []
    for batch in session.scalars(guides).partitions():
        for guide in batch:
            replace_guide_passages(session, guide)
        session.flush()
        guide_count += len(batch)

    for batch in session.scalars(agreements).partitions():
        for agreement in batch:
            warnings.extend(replace_agreement_passages(session, agreement))
        session.flush()
        agreement_count += len(batch)

    return SourcePassageBackfillResult(guide_count, agreement_count, warnings)
