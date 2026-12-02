from datetime import date

from pydantic import BaseModel, Field


class AgreementSummary(BaseModel):
    agreement_id: str = Field(description="Stable support agreement identifier.")
    customer_id: str = Field(description="Customer the agreement belongs to.")
    title: str = Field(description="Agreement title.")
    support_plan: str = Field(description="Support plan named in the agreement.")
    valid_from: date = Field(description="First day the agreement applies (inclusive).")
    valid_until: date = Field(description="Last day the agreement applies (inclusive).")
    pdf_url: str = Field(
        description="Relative API path that returns the original agreement PDF.",
        examples=["/api/v1/agreements/AGR-002-2026B/pdf"],
    )


class AgreementListResponse(BaseModel):
    items: list[AgreementSummary] = Field(
        description="Page of agreements ordered by validity start (newest first), then agreement ID."
    )
    total: int = Field(description="Number of agreements for the customer before pagination.")
    limit: int = Field(description="Maximum number of items in the requested page.")
    offset: int = Field(description="Number of agreements skipped.")
