from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.guide import GuideDetail, GuideSearchResponse, GuideSummary
from services.guide_markdown import render_guide_markdown
from services.guide_service import (
    get_guide,
    guide_ids_by_source_path,
    guide_reference_date,
    search_guides,
)

router = APIRouter(prefix="/api/v1/guides", tags=["guides"])


@router.get("")
def list_guides(
    session: Annotated[Session, Depends(get_session)],
    reference_date: Annotated[date, Depends(guide_reference_date)],
    q: Annotated[
        str | None,
        Query(pattern=r"^[^\x00]*$", description="Full-text search on the guide title and Markdown."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="Maximum results to return.")] = 20,
    offset: Annotated[
        int, Query(ge=0, le=2**63 - 1, description="Number of matching results to skip.")
    ] = 0,
) -> GuideSearchResponse:
    """List current published guides, optionally filtered by keywords."""
    items, total = search_guides(session, reference_date=reference_date, q=q, limit=limit, offset=offset)
    return GuideSearchResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{guide_id}",
    responses={404: {"description": "No current published revision for this guide ID"}},
)
def get_guide_by_id(
    request: Request,
    guide_id: Annotated[str, Path(pattern=r"^[^\x00]+$", description="Stable guide identifier.")],
    session: Annotated[Session, Depends(get_session)],
    reference_date: Annotated[date, Depends(guide_reference_date)],
) -> GuideDetail:
    """Read the current published revision of a guide."""
    guide = get_guide(session, guide_id, reference_date=reference_date)
    if guide is None:
        raise HTTPException(status_code=404, detail="Current published guide not found")

    def guide_url(target_id: str) -> str:
        return request.url_for("get_guide_by_id", guide_id=quote(target_id, safe="")).path

    markdown = render_guide_markdown(
        guide.markdown_body,
        source_path=guide.source_path,
        guide_ids_by_path=guide_ids_by_source_path(session, reference_date=reference_date),
        guide_url=guide_url,
    )
    return GuideDetail(**GuideSummary.model_validate(guide).model_dump(), markdown_body=markdown)
