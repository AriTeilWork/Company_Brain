from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("trim(device_id) <> ''", name="ck_devices_device_id_not_blank"),
        CheckConstraint("trim(customer_id) <> ''", name="ck_devices_customer_id_not_blank"),
        CheckConstraint("trim(manufacturer) <> ''", name="ck_devices_manufacturer_not_blank"),
        CheckConstraint("trim(model) <> ''", name="ck_devices_model_not_blank"),
        CheckConstraint("trim(serial_number) <> ''", name="ck_devices_serial_number_not_blank"),
        CheckConstraint(
            "trim(operating_system) <> ''",
            name="ck_devices_operating_system_not_blank",
        ),
        CheckConstraint("trim(site) <> ''", name="ck_devices_site_not_blank"),
        CheckConstraint(
            "status IN ('active', 'in_repair', 'retired')",
            name="ck_devices_status",
        ),
    )

    device_id: Mapped[str] = mapped_column(String, primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("customers.customer_id", name="fk_devices_customer_id_customers"),
        nullable=False,
    )
    manufacturer: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str] = mapped_column(String, nullable=False)
    serial_number: Mapped[str] = mapped_column(String, nullable=False)
    operating_system: Mapped[str] = mapped_column(String, nullable=False)
    site: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
