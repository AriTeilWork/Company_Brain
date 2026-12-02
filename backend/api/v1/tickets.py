from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.ticket import TicketDetail, TicketListResponse, TicketSummary
from services.ticket_service import get_ticket, list_customer_tickets, list_device_tickets

router = APIRouter(prefix="/api/v1", tags=["tickets"])

Limit = Annotated[int, Query(ge=1, le=100, description="Maximum results to return.")]
Offset = Annotated[int, Query(ge=0, le=2**63 - 1, description="Number of tickets to skip.")]


def _not_found(detail: str) -> dict:
    return {
        404: {
            "description": detail,
            "content": {"application/json": {"example": {"detail": detail}}},
        }
    }


def _page(result, detail: str, limit: int, offset: int) -> TicketListResponse:
    if result is None:
        raise HTTPException(status_code=404, detail=detail)
    items, total = result
    return TicketListResponse(
        items=[TicketSummary.model_validate(ticket) for ticket in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}/tickets",
    response_model=TicketListResponse,
    responses=_not_found("Customer not found"),
)
def list_tickets_for_customer(
    customer_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable customer identifier.")],
    session: Annotated[Session, Depends(get_session)],
    limit: Limit = 20,
    offset: Offset = 0,
) -> TicketListResponse:
    """List a customer's tickets, including tickets without a linked laptop."""
    result = list_customer_tickets(session, customer_id, limit=limit, offset=offset)
    return _page(result, "Customer not found", limit, offset)


@router.get(
    "/devices/{device_id}/tickets",
    response_model=TicketListResponse,
    responses=_not_found("Device not found"),
)
def list_tickets_for_device(
    device_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable device identifier.")],
    session: Annotated[Session, Depends(get_session)],
    limit: Limit = 20,
    offset: Offset = 0,
) -> TicketListResponse:
    """List the tickets linked to a laptop."""
    result = list_device_tickets(session, device_id, limit=limit, offset=offset)
    return _page(result, "Device not found", limit, offset)


@router.get(
    "/tickets/{ticket_id:path}",
    response_model=TicketDetail,
    responses=_not_found("Ticket not found"),
)
def get_ticket_by_id(
    ticket_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable ticket identifier.")],
    session: Annotated[Session, Depends(get_session)],
) -> TicketDetail:
    """Read all fields of one ticket."""
    ticket = get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return TicketDetail.model_validate(ticket)
