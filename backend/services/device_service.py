from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.customer import Customer
from models.device import Device


def list_customer_devices(
    session: Session,
    customer_id: str,
    *,
    limit: int,
    offset: int,
) -> tuple[list[Device], int] | None:
    if session.get(Customer, customer_id) is None:
        return None

    total = session.scalar(
        select(func.count()).select_from(Device).where(Device.customer_id == customer_id)
    ) or 0
    devices = session.scalars(
        select(Device)
        .where(Device.customer_id == customer_id)
        .order_by(Device.device_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return devices, total


def get_device(session: Session, device_id: str) -> tuple[Device, Customer] | None:
    result = session.execute(
        select(Device, Customer)
        .join(Customer, Device.customer_id == Customer.customer_id)
        .where(Device.device_id == device_id)
    )
    return result.one_or_none()
