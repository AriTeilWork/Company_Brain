"""Add customer-linked device registry."""

import sqlalchemy as sa
from alembic import op

revision: str = "0045_devices"
down_revision: str | None = "0036_customers"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "devices",
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("manufacturer", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("serial_number", sa.String(), nullable=False),
        sa.Column("operating_system", sa.String(), nullable=False),
        sa.Column("site", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("device_id"),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.customer_id"],
            name="fk_devices_customer_id_customers",
        ),
        sa.CheckConstraint("trim(device_id) <> ''", name="ck_devices_device_id_not_blank"),
        sa.CheckConstraint("trim(customer_id) <> ''", name="ck_devices_customer_id_not_blank"),
        sa.CheckConstraint("trim(manufacturer) <> ''", name="ck_devices_manufacturer_not_blank"),
        sa.CheckConstraint("trim(model) <> ''", name="ck_devices_model_not_blank"),
        sa.CheckConstraint("trim(serial_number) <> ''", name="ck_devices_serial_number_not_blank"),
        sa.CheckConstraint(
            "trim(operating_system) <> ''",
            name="ck_devices_operating_system_not_blank",
        ),
        sa.CheckConstraint("trim(site) <> ''", name="ck_devices_site_not_blank"),
        sa.CheckConstraint(
            "status IN ('active', 'in_repair', 'retired')",
            name="ck_devices_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("devices")
