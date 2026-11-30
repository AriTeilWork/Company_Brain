from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.customer import CustomerResponse, CustomerSearchResponse
from services.customer_service import get_customer, search_customers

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


@router.get(
    "/customers/{customer_id}",
    response_model=CustomerResponse,
    responses={
        404: {
            "description": "Customer not found",
            "content": {
                "application/json": {
                    "example": {"detail": "Customer not found"},
                }
            },
        }
    },
)
def get_customer_by_id(
    customer_id: str,
    session: Annotated[Session, Depends(get_session)],
) -> CustomerResponse:
    customer = get_customer(session, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return CustomerResponse.model_validate(customer)
  