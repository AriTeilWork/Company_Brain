from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class GuideSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    guide_id: str = Field(description="Stable identifier shared by all revisions of the guide.")
    title: str = Field(description="Title of the current published revision.")
    version: str = Field(description="Version of the current published revision.")
    effective_from: date = Field(description="Inclusive start date in Europe/Helsinki.")
    effective_until: date | None = Field(description="Inclusive end date, or null for no end date.")


class GuideDetail(GuideSummary):
    markdown_body: str = Field(description="Guide Markdown with internal links resolved by guide ID.")


class GuideSearchResponse(BaseModel):
    items: list[GuideSummary] = Field(description="Page of matching guides ordered by guide ID.")
    total: int = Field(description="Number of matching guides before pagination.")
    limit: int = Field(description="Maximum number of items in the requested page.")
    offset: int = Field(description="Number of matching guides skipped.")
