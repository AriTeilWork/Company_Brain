from datetime import date

from sqlalchemy import func, select
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from models.customer import Customer
from models.support_agreement import SupportAgreement

_METADATA_COLUMNS = (
    SupportAgreement.agreement_id,
    SupportAgreement.customer_id,
    SupportAgreement.title,
    SupportAgreement.support_plan,
    SupportAgreement.valid_from,
    SupportAgreement.valid_until,
)


def list_customer_agreements(
    session: Session,
    customer_id: str,
    *,
    limit: int,
    offset: int,
) -> tuple[list[RowMapping], int] | None:
    """Return a page of a customer's agreement metadata, or None for an unknown customer.

    Only metadata columns are selected; PDF bytes are never loaded here.
    """
    if session.get(Customer, customer_id) is None:
        return None
    belongs_to_customer = SupportAgreement.customer_id == customer_id
    total = (
        session.scalar(select(func.count()).select_from(SupportAgreement).where(belongs_to_customer))
        or 0
    )
    items = session.execute(
        select(*_METADATA_COLUMNS)
        .where(belongs_to_customer)
        .order_by(SupportAgreement.valid_from.desc(), SupportAgreement.agreement_id)
        .limit(limit)
        .offset(offset)
    ).mappings().all()
    return list(items), total


def get_agreement_pdf(session: Session, agreement_id: str) -> bytes | None:
    """Return the stored PDF bytes for an agreement, or None if it does not exist."""
    return session.scalar(
        select(SupportAgreement.pdf_content).where(SupportAgreement.agreement_id == agreement_id)
    )


def find_applicable_agreements(session: Session, customer_id: str, incident_date: date) -> list[RowMapping]:
    """Fetch enough matching records to distinguish a single agreement from an overlap."""
    agreement = SupportAgreement
    statement = (
        select(agreement.agreement_id, agreement.pdf_text_status)
        .where(
            agreement.customer_id == customer_id,
            agreement.valid_from <= incident_date,
            agreement.valid_until >= incident_date,
        )
        .order_by(agreement.valid_from.desc(), agreement.agreement_id)
        .limit(2)
    )
    return list(session.execute(statement).mappings())
