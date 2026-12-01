from pydantic import BaseModel, ConfigDict


class DeviceCustomerSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: str
    organisation_name: str


class DeviceResponse(BaseModel):
    device_id: str
    manufacturer: str
    model: str
    serial_number: str
    operating_system: str
    site: str
    status: str
    customer: DeviceCustomerSummary
