from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TicketSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: str = Field(description="Stable support ticket identifier.", examples=["HD-230"])
    customer_id: str = Field(description="Customer the ticket belongs to.", examples=["CUST-002"])
    device_id: str | None = Field(
        description="Linked laptop, or null for tickets without a device.", examples=["LT-1042"]
    )
    opened_at: datetime = Field(
        description="When the ticket was opened, as an ISO 8601 timestamp with a UTC offset.",
        examples=["2026-11-20T15:30:00Z"],
    )
    title: str = Field(description="Short ticket title.", examples=["Laptop fails on Friday evening"])
    status: str = Field(description="Ticket status as recorded in the source data.", examples=["open"])


class TicketDetail(TicketSummary):
    description: str = Field(
        description="Problem description.",
        examples=["Laptop stays off with an approved charger connected directly."],
    )
    resolution: str | None = Field(
        description="Recorded resolution, or null for an unresolved ticket.", examples=[None]
    )


class TicketListResponse(BaseModel):
    items: list[TicketSummary] = Field(
        description="Page of tickets ordered by opened_at (newest first), then ticket ID."
    )
    total: int = Field(description="Number of tickets for the customer or device before pagination.")
    limit: int = Field(description="Maximum number of items in the requested page.")
    offset: int = Field(description="Number of tickets skipped.")
