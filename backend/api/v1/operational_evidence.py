from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import PlainTextResponse
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from database.session import get_session
from models.operational_evidence import LoanInventoryObservation, ShiftHandover
from services.operational_evidence import handover_text, inventory_text


router = APIRouter(prefix="/api/v1/evidence", tags=["evidence"], default_response_class=PlainTextResponse)


@router.get("/loan-inventory/{loan_device_id}")
def get_inventory_observation(
    loan_device_id: Annotated[str, Path(pattern=r"^LOAN-[0-9]+$")],
    at: AwareDatetime,
    session: Annotated[Session, Depends(get_session)],
) -> str:
    row = session.get(LoanInventoryObservation, (loan_device_id, at))
    if row is None:
        raise HTTPException(404, "Loan inventory observation not found")
    return inventory_text(row)


@router.get("/shift-handovers/{ticket_id}")
def get_shift_handover(
    ticket_id: Annotated[str, Path(pattern=r"^HD-[0-9]+$")],
    at: AwareDatetime,
    session: Annotated[Session, Depends(get_session)],
) -> str:
    row = session.get(ShiftHandover, (ticket_id, at))
    if row is None:
        raise HTTPException(404, "Shift handover not found")
    return handover_text(row)
