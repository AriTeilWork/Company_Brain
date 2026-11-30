from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.customer import CustomerResponse
from services.customer_service import get_customer

router = APIRouter(prefix="/api/v1", tags=["customers"])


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
