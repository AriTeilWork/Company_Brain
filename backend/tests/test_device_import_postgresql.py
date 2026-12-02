"""Device import against PostgreSQL in an isolated, temporary schema.

Opt-in: set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 and DATABASE_URL. The
database user must be allowed to create schemas. Each test creates its own
schema, applies all migrations and drops the schema afterwards.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine
from models.device import Device
from services.customer_import import import_customers
from services.device_import import DeviceImportError, import_devices

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the import against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
CUSTOMER_CSV = Path(__file__).parent / "fixtures" / "customers.csv"
SAMPLE_CSV = Path(__file__).parent / "fixtures" / "devices.csv"


@pytest.fixture
def pg_factory() -> Iterator[sessionmaker[Session]]:
    admin = get_engine()
    schema = f"device_import_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            alembic_command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        factory = sessionmaker(bind=engine)
        with factory() as session, session.begin():
            import_customers(session, CUSTOMER_CSV)
        yield factory
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_devices(session, path)


def devices(factory: sessionmaker[Session]) -> list[tuple[str, str, str]]:
    with factory() as session:
        return [
            (device.device_id, device.customer_id, device.status)
            for device in session.scalars(select(Device).order_by(Device.device_id))
        ]


def test_postgresql_import_and_reimport(pg_factory):
    first = run_import(pg_factory, SAMPLE_CSV)
    second = run_import(pg_factory, SAMPLE_CSV)

    assert (first.created, first.updated, first.unchanged) == (12, 0, 0)
    assert (second.created, second.updated, second.unchanged) == (0, 0, 12)
    assert len(devices(pg_factory)) == 12
    assert ("LT-1042", "CUST-002", "in_repair") in devices(pg_factory)


def test_postgresql_unknown_customer_rolls_back_the_import(pg_factory, tmp_path):
    run_import(pg_factory, SAMPLE_CSV)
    before = devices(pg_factory)
    content = SAMPLE_CSV.read_text(encoding="utf-8").replace(
        "LT-1042,CUST-002,Dell,Latitude 5450",
        "LT-1042,CUST-002,Dell,Changed Model",
    )
    content += "LT-2001,CUST-UNKNOWN,Dell,Model,SERIAL-2001,Windows,Office,active\n"
    path = tmp_path / "unknown-customer.csv"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(DeviceImportError, match="unknown customer_id CUST-UNKNOWN"):
        run_import(pg_factory, path)

    assert devices(pg_factory) == before
