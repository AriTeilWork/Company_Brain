from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from database.session import get_session
from schemas.device import DeviceCustomerSummary, DeviceResponse
from services.device_service import get_device

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


@router.get(
    "/{device_id}",
    response_model=DeviceResponse,
    responses={
        404: {
            "description": "Device not found",
            "content": {
                "application/json": {
                    "example": {"detail": "Device not found"},
                }
            },
        }
    },
)
def get_device_by_id(
    device_id: Annotated[
        str,
        Path(pattern=r"^[^\x00]+$", description="Stable device identifier."),
    ],
    session: Annotated[Session, Depends(get_session)],
) -> DeviceResponse:
    result = get_device(session, device_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Device not found")

    device, customer = result
    return DeviceResponse(
        device_id=device.device_id,
        manufacturer=device.manufacturer,
        model=device.model,
        serial_number=device.serial_number,
        operating_system=device.operating_system,
        site=device.site,
        status=device.status,
        customer=DeviceCustomerSummary.model_validate(customer),
    )
