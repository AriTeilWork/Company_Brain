from sqlalchemy import select
from sqlalchemy.orm import Session

from models.customer import Customer
from models.device import Device


def get_device(session: Session, device_id: str) -> tuple[Device, Customer] | None:
    result = session.execute(
        select(Device, Customer)
        .join(Customer, Device.customer_id == Customer.customer_id)
        .where(Device.device_id == device_id)
    )
    return result.one_or_none()
