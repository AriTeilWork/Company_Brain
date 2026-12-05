"""Support agreement table: constraints, PDF bytes and a reversible migration.

The SQLite check always runs. The PostgreSQL check runs in an isolated,
temporary schema when COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 is set.
"""

import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, MetaData, Table, create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from database.session import get_engine
from models import Customer, Device

BACKEND = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0046_guide_search"
REVISION = "0038_support_agreements"

CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
)
DEVICE = {
    "device_id": "LT-1042",
    "customer_id": "CUST-002",
    "manufacturer": "Dell",
    "model": "Latitude 5450",
    "serial_number": "EI-SAMPLE-1042",
    "operating_system": "Windows 11 Pro",
    "site": "Central Office",
    "status": "in_repair",
}
# Every byte value, so any text decoding or newline translation would show up.
PDF_BYTES = b"%PDF-1.4\n" + bytes(range(256)) + b"\r\n%%EOF\n"
AGREEMENTS = (
    ("AGR-001-2026", "CUST-001", "Standard IT support", "Standard", date(2026, 1, 1), date(2026, 12, 31)),
    ("AGR-002-2026A", "CUST-002", "Business IT support", "Business", date(2026, 1, 1), date(2026, 9, 30)),
    ("AGR-002-2026B", "CUST-002", "Premium IT support", "Premium", date(2026, 10, 1), date(2027, 9, 30)),
    ("AGR-003-2026", "CUST-003", "Business IT support", "Business", date(2026, 3, 1), date(2027, 2, 28)),
)


def agreement_row(agreement_id, customer_id, title, support_plan, valid_from, valid_until) -> dict:
    return {
        "agreement_id": agreement_id,
        "customer_id": customer_id,
        "title": title,
        "support_plan": support_plan,
        "valid_from": valid_from,
        "valid_until": valid_until,
        "pdf_content": PDF_BYTES + agreement_id.encode(),
    }


ROWS = tuple(agreement_row(*agreement) for agreement in AGREEMENTS)
VALID = ROWS[0] | {"agreement_id": "AGR-TEST"}


def insert_fails(engine: Engine, agreements: Table, values: dict, *, constraint: str | None = None) -> None:
    with pytest.raises(IntegrityError, match=constraint), engine.begin() as connection:
        connection.execute(agreements.insert().values(values))


def verify_migration(engine: Engine) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    if engine.dialect.name == "sqlite":
        event.listen(
            engine,
            "connect",
            lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
        )

    with patch("database.session.get_engine", return_value=engine):
        command.upgrade(config, PREVIOUS_REVISION)
        existing_tables = set(inspect(engine).get_table_names())
        with Session(engine) as session:
            session.add_all(
                Customer(customer_id=customer_id, organisation_name=name, support_email=email, site=site)
                for customer_id, name, email, site in CUSTOMERS
            )
            session.flush()
            session.add(Device(**DEVICE))
            session.commit()

        command.upgrade(config, REVISION)
        assert set(inspect(engine).get_table_names()) == existing_tables | {"support_agreements"}
        assert {
            foreign_key["referred_table"]
            for foreign_key in inspect(engine).get_foreign_keys("support_agreements")
        } == {"customers"}
        agreements = Table("support_agreements", MetaData(), autoload_with=engine)

        # All four supplied agreements fit, including both CUST-002 agreements.
        with engine.begin() as connection:
            connection.execute(agreements.insert(), list(ROWS))
            stored = connection.execute(select(agreements).order_by(agreements.c.agreement_id)).all()
            assert [agreement.agreement_id for agreement in stored] == [row["agreement_id"] for row in ROWS]
            assert connection.scalars(
                select(agreements.c.agreement_id)
                .where(agreements.c.customer_id == "CUST-002")
                .order_by(agreements.c.agreement_id)
            ).all() == ["AGR-002-2026A", "AGR-002-2026B"]
            for agreement, row in zip(stored, ROWS):
                assert (agreement.valid_from, agreement.valid_until) == (row["valid_from"], row["valid_until"])
                assert agreement.pdf_content == row["pdf_content"]

        insert_fails(engine, agreements, ROWS[0])  # duplicate agreement_id
        insert_fails(engine, agreements, VALID | {"customer_id": "UNKNOWN"})
        for field in VALID:
            blank_values = (None, b"") if field == "pdf_content" else (None,)
            for value in blank_values:
                insert_fails(engine, agreements, VALID | {field: value})
            if isinstance(VALID[field], str):
                for value in ("", "   ", "\t", "\n", "\r\n", " \t\n\r\v\f "):
                    insert_fails(
                        engine,
                        agreements,
                        VALID | {field: value},
                        constraint=f"ck_support_agreements_{field}_not_blank",
                    )
        insert_fails(
            engine,
            agreements,
            VALID | {"valid_from": date(2026, 2, 1), "valid_until": date(2026, 1, 31)},
        )

        # A one-day agreement and formatted text are both valid.
        one_day = VALID | {
            "title": " Business\tIT\r\nsupport ",
            "support_plan": "\tBusiness\n",
            "valid_from": date(2026, 2, 1),
            "valid_until": date(2026, 2, 1),
        }
        with engine.begin() as connection:
            connection.execute(agreements.insert().values(one_day))
            stored = connection.execute(
                select(agreements.c.title, agreements.c.support_plan)
                .where(agreements.c.agreement_id == one_day["agreement_id"])
            ).one()
            assert (stored.title, stored.support_plan) == (one_day["title"], one_day["support_plan"])

        command.downgrade(config, PREVIOUS_REVISION)
        assert set(inspect(engine).get_table_names()) == existing_tables
        with Session(engine) as session:
            assert session.scalars(select(Customer.customer_id).order_by(Customer.customer_id)).all() == [
                customer[0] for customer in CUSTOMERS
            ]
            assert session.scalars(select(Device.device_id)).all() == ["LT-1042"]

        command.upgrade(config, REVISION)
        with engine.connect() as connection:
            assert connection.execute(select(agreements)).all() == []


def test_sqlite_migration(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'agreements.db'}")
    try:
        verify_migration(engine)
    finally:
        engine.dispose()


@pytest.fixture
def postgresql_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"agreement_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


@pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test migrations in an isolated PostgreSQL schema.",
)
def test_postgresql_migration(postgresql_engine: Engine) -> None:
    verify_migration(postgresql_engine)
    columns = {
        column["name"]: column
        for column in inspect(postgresql_engine).get_columns("support_agreements")
    }
    assert columns["pdf_content"]["type"].__class__.__name__ == "BYTEA"
