import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine
from models import Customer, Device


BACKEND = Path(__file__).resolve().parents[1]
CUSTOMER_REVISION = "0036_customers"
REVISION = "0045_devices"

CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
)

DEVICES = tuple(
    {
        "device_id": f"LT-{1041 + index}",
        "customer_id": CUSTOMERS[index % len(CUSTOMERS)][0],
        "manufacturer": "Example Manufacturer",
        "model": f"Model {index + 1}",
        "serial_number": f"SERIAL-{index + 1:04}",
        "operating_system": "Example OS",
        "site": CUSTOMERS[index % len(CUSTOMERS)][3],
        "status": ("active", "in_repair", "retired")[index % 3],
    }
    for index in range(12)
)


class DeviceMigrationTests(unittest.TestCase):
    def verify_migration(self, engine) -> None:
        config = Config(str(BACKEND / "alembic.ini"))
        if engine.dialect.name == "sqlite":
            event.listen(
                engine,
                "connect",
                lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
            )

        with patch("database.session.get_engine", return_value=engine):
            command.upgrade(config, CUSTOMER_REVISION)
            existing_tables = set(inspect(engine).get_table_names())
            with Session(engine) as session:
                session.add_all(
                    Customer(
                        customer_id=customer_id,
                        organisation_name=organisation_name,
                        support_email=support_email,
                        site=site,
                    )
                    for customer_id, organisation_name, support_email, site in CUSTOMERS
                )
                session.commit()

            command.upgrade(config, REVISION)
            self.assertEqual(set(inspect(engine).get_table_names()), existing_tables | {"devices"})
            self.assertEqual(
                {foreign_key["referred_table"] for foreign_key in inspect(engine).get_foreign_keys("devices")},
                {"customers"},
            )

            with Session(engine) as session:
                session.add_all(Device(**device) for device in DEVICES)
                session.commit()

                self.assertEqual(
                    session.scalar(select(func.count()).select_from(Device)),
                    12,
                )
                self.assertEqual(
                    set(session.scalars(select(Device.status)).all()),
                    {"active", "in_repair", "retired"},
                )

            valid = DEVICES[0] | {"device_id": "LT-TEST"}
            table = Device.__table__
            with self.assertRaises(IntegrityError), engine.begin() as connection:
                connection.execute(table.insert().values(DEVICES[0]))

            for field in valid:
                for value in (None, "", "   "):
                    with self.subTest(field=field, value=value), self.assertRaises(IntegrityError):
                        with engine.begin() as connection:
                            connection.execute(table.insert().values(valid | {field: value}))

            with self.assertRaises(IntegrityError), engine.begin() as connection:
                connection.execute(table.insert().values(valid | {"customer_id": "UNKNOWN"}))

            with self.assertRaises(IntegrityError), engine.begin() as connection:
                connection.execute(table.insert().values(valid | {"status": "pending"}))

            with engine.begin() as connection:
                connection.execute(table.insert().values(valid))

            command.downgrade(config, CUSTOMER_REVISION)
            self.assertEqual(set(inspect(engine).get_table_names()), existing_tables)
            with Session(engine) as session:
                self.assertEqual(
                    session.scalars(select(Customer.customer_id).order_by(Customer.customer_id)).all(),
                    [customer[0] for customer in CUSTOMERS],
                )

            command.upgrade(config, REVISION)
            with Session(engine) as session:
                self.assertEqual(session.scalars(select(Device)).all(), [])
                self.assertEqual(len(session.scalars(select(Customer)).all()), len(CUSTOMERS))

    def test_sqlite_migration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            engine = create_engine(f"sqlite:///{Path(directory) / 'devices.db'}")
            try:
                self.verify_migration(engine)
            finally:
                engine.dispose()

    @unittest.skipUnless(
        os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") == "1",
        "Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test migrations in an isolated PostgreSQL schema.",
    )
    def test_postgresql_migration(self) -> None:
        admin = get_engine()
        self.addCleanup(get_engine.cache_clear)
        self.addCleanup(admin.dispose)
        schema = f"device_test_{uuid4().hex}"
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))

        engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
        try:
            self.verify_migration(engine)
        finally:
            engine.dispose()
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
