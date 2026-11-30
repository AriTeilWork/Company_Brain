"""Customer import against PostgreSQL in an isolated, temporary schema.

Opt-in: set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 and DATABASE_URL. The
database user must be allowed to create schemas. Each test creates its own
schema, applies all migrations there and drops the schema afterwards.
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

from commands import import_customers as command
from database.session import get_engine
from models.customer import Customer
from services.customer_import import CustomerImportError, import_customers

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the import against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE_CSV = Path(__file__).parent / "fixtures" / "customers.csv"
HEADER = "customer_id,organisation_name,support_email,site\n"
ORIGINAL = [
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
]


@pytest.fixture
def pg_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"customer_import_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with patch("database.session.get_engine", return_value=engine):
            alembic_command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
        get_engine.cache_clear()


@pytest.fixture
def factory(pg_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=pg_engine)


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_customers(session, path)


def customers(factory: sessionmaker[Session]) -> list[tuple[str, str, str, str]]:
    with factory() as session:
        return [
            (c.customer_id, c.organisation_name, c.support_email, c.site)
            for c in session.scalars(select(Customer).order_by(Customer.customer_id))
        ]


def write_csv(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "customers.csv"
    path.write_text(content, encoding="utf-8")
    return path


def test_import_creates_supplied_customers(factory):
    result = run_import(factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (3, 0, 0)
    assert customers(factory) == ORIGINAL


def test_reimport_creates_no_duplicates(factory):
    run_import(factory, SAMPLE_CSV)
    result = run_import(factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 3)
    assert customers(factory) == ORIGINAL


def test_changed_values_update_only_matching_customer(factory, tmp_path):
    run_import(factory, SAMPLE_CSV)
    changed = SAMPLE_CSV.read_text(encoding="utf-8").replace("Central Office", "Harbour Office")

    result = run_import(factory, write_csv(tmp_path, changed))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 2)
    expected = list(ORIGINAL)
    expected[1] = ("CUST-002", "West Quay Accounting", "it@westquay.example", "Harbour Office")
    assert customers(factory) == expected


@pytest.mark.parametrize(
    "content",
    [
        HEADER + "CUST-001,Renamed,it@birchline.example,Studio Office\nCUST-004,,it@new.example,Office\n",
        HEADER + 'CUST-001,Renamed,it@birchline.example,Studio Office\nCUST-004,New,it@new.example,"Office\n',
    ],
    ids=["missing-value", "unclosed-quote"],
)
def test_invalid_input_leaves_database_unchanged(factory, tmp_path, content):
    run_import(factory, SAMPLE_CSV)

    with pytest.raises(CustomerImportError):
        run_import(factory, write_csv(tmp_path, content))

    assert customers(factory) == ORIGINAL


def test_database_error_rolls_back_the_transaction(factory, tmp_path):
    """A constraint violation during the write must undo the rows already flushed."""
    run_import(factory, SAMPLE_CSV)
    content = HEADER + "CUST-001,Renamed,it@birchline.example,Studio Office\n"

    with pytest.raises(RuntimeError):
        with factory() as session, session.begin():
            import_customers(session, write_csv(tmp_path, content))
            raise RuntimeError("simulated failure after the upsert")

    assert customers(factory) == ORIGINAL


def test_command_imports_and_reports_errors(factory, pg_engine, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", lambda: pg_engine)

    assert command.main([str(SAMPLE_CSV)]) == 0
    assert "3 created" in capsys.readouterr().out

    bad = write_csv(tmp_path, HEADER + "CUST-001,Renamed,it@birchline.example,Studio Office\nCUST-004,,a@b.c,X\n")
    assert command.main([str(bad)]) == 1
    assert "row 3: organisation_name is required" in capsys.readouterr().err
    assert customers(factory) == ORIGINAL
