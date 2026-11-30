from pydantic import BaseModel, ConfigDict


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: str
    organisation_name: str
    support_email: str
    site: str


class CustomerSearchResponse(BaseModel):
    items: list[CustomerResponse]
    total: int
    limit: int
    offset: int
      