import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.agreement import AgreementListResponse, AgreementSummary
from services.agreement_service import get_agreement_pdf, list_customer_agreements

router = APIRouter(prefix="/api/v1", tags=["agreements"])
_UNSAFE_FILENAME_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")


@router.get(
    "/customers/{customer_id}/agreements",
    response_model=AgreementListResponse,
    responses={
        404: {
            "description": "Customer not found",
            "content": {"application/json": {"example": {"detail": "Customer not found"}}},
        }
    },
)
def list_agreements_for_customer(
    request: Request,
    customer_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable customer identifier.")],
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100, description="Maximum results to return.")] = 20,
    offset: Annotated[
        int, Query(ge=0, le=2**63 - 1, description="Number of agreements to skip.")
    ] = 0,
) -> AgreementListResponse:
    """List a customer's support agreements with their inclusive validity periods."""
    result = list_customer_agreements(session, customer_id, limit=limit, offset=offset)
    if result is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    items, total = result
    return AgreementListResponse(
        items=[
            AgreementSummary(
                **item,
                pdf_url=request.url_for(
                    "get_agreement_pdf_by_id", agreement_id=quote(item["agreement_id"], safe="")
                ).path,
            )
            for item in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/agreements/{agreement_id:path}/pdf",
    response_class=Response,
    responses={
        200: {
            "description": "The original agreement PDF.",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        404: {
            "description": "Agreement not found",
            "content": {"application/json": {"example": {"detail": "Agreement not found"}}},
        },
    },
)
def get_agreement_pdf_by_id(
    agreement_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable agreement identifier.")],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Return the stored agreement PDF unchanged."""
    content = get_agreement_pdf(session, agreement_id)
    if content is None:
        raise HTTPException(status_code=404, detail="Agreement not found")

    filename = _UNSAFE_FILENAME_CHARACTERS.sub("_", agreement_id) + ".pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
