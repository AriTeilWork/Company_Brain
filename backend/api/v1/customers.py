from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.customer import CustomerSearchResponse
from services.customer_service import search_customers

router = APIRouter(prefix="/api/v1", tags=["customers"])
_MAX_POSTGRES_BIGINT = 2**63 - 1


@router.get("/customers", response_model=CustomerSearchResponse)
def list_customers(
    session: Annotated[Session, Depends(get_session)],
    q: Annotated[
        str | None,
        Query(description="Case-insensitive substring match on customer ID or organisation name."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="Maximum results to return.")] = 20,
    offset: Annotated[
        int,
        Query(
            ge=0,
            le=_MAX_POSTGRES_BIGINT,
            description="Number of matching results to skip.",
        ),
    ] = 0,
) -> CustomerSearchResponse:
    """List customers, optionally filtering by ID or organisation name."""
    items, total = search_customers(session, q=q, limit=limit, offset=offset)
    return CustomerSearchResponse(items=items, total=total, limit=limit, offset=offset)
