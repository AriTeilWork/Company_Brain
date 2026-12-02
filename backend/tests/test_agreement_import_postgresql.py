"""Agreement import against PostgreSQL in an isolated, temporary schema.

Opt-in: set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 and DATABASE_URL. The
database user must be allowed to create schemas. Each test creates its own
schema, applies all migrations there and drops the schema afterwards.
"""

import os
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from alembic.config import Config
from pypdf import PdfWriter
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from commands import import_agreements as command
from database.session import get_engine
from models.customer import Customer
from models.support_agreement import SupportAgreement
from services.agreement_import import AgreementImportError, import_agreements

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS") != "1",
    reason="Set COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 to test the import against PostgreSQL.",
)

BACKEND = Path(__file__).resolve().parents[1]
HEADER = "agreement_id,customer_id,title,support_plan,valid_from,valid_until,pdf_path\n"
ROWS = (
    "AGR-001-2026,CUST-001,Standard IT support,Standard,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf\n",
    "AGR-002-2026A,CUST-002,Business IT support,Business,2026-01-01,2026-09-30,agreements/agr-002-2026a.pdf\n",
    "AGR-002-2026B,CUST-002,Premium IT support,Premium,2026-10-01,2027-09-30,agreements/agr-002-2026b.pdf\n",
    "AGR-003-2026,CUST-003,Business IT support,Business,2026-03-01,2027-02-28,agreements/agr-003-2026.pdf\n",
)
PDF_NAMES = ("agr-001-2026.pdf", "agr-002-2026a.pdf", "agr-002-2026b.pdf", "agr-003-2026.pdf")


def pdf_bytes(name: str) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({"/Title": name})
    writer.add_attachment("data.bin", bytes(range(256)))
    with BytesIO() as stream:
        writer.write(stream)
        return stream.getvalue()


@pytest.fixture
def pg_engine() -> Iterator[Engine]:
    admin = get_engine()
    schema = f"agreement_import_test_{uuid4().hex}"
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
    factory = sessionmaker(bind=pg_engine)
    with factory() as session, session.begin():
        session.add_all(
            Customer(
                customer_id=customer_id,
                organisation_name=f"Organisation {customer_id}",
                support_email="it@example.test",
                site="Office",
            )
            for customer_id in ("CUST-001", "CUST-002", "CUST-003")
        )
    return factory


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    root = tmp_path / "pack"
    (root / "data").mkdir(parents=True)
    (root / "agreements").mkdir()
    for name in PDF_NAMES:
        (root / "agreements" / name).write_bytes(pdf_bytes(name))
    write_index(root, HEADER + "".join(ROWS))
    return root


def write_index(root: Path, content: str) -> None:
    (root / "data" / "agreement-index.csv").write_text(content, encoding="utf-8")


def run_import(factory: sessionmaker[Session], root: Path):
    with factory() as session, session.begin():
        return import_agreements(session, root)


def stored(factory: sessionmaker[Session]) -> dict[str, tuple]:
    with factory() as session:
        return {
            a.agreement_id: (a.customer_id, a.title, a.valid_from, a.valid_until, a.pdf_content)
            for a in session.scalars(select(SupportAgreement))
        }


def test_import_stores_exact_pdf_bytes_in_bytea(factory, pack):
    result = run_import(factory, pack)

    assert (result.created, result.updated, result.unchanged) == (4, 0, 0)
    agreements = stored(factory)
    assert [key for key in sorted(agreements) if agreements[key][0] == "CUST-002"] == [
        "AGR-002-2026A",
        "AGR-002-2026B",
    ]
    with factory() as session:
        for agreement_id, name in zip(sorted(agreements), PDF_NAMES):
            raw = session.scalar(
                text("SELECT pdf_content FROM support_agreements WHERE agreement_id = :id"),
                {"id": agreement_id},
            )
            assert bytes(raw) == (pack / "agreements" / name).read_bytes()


def test_reimport_and_changed_pdf_update_without_duplicates(factory, pack):
    run_import(factory, pack)
    repeat = run_import(factory, pack)
    assert (repeat.created, repeat.updated, repeat.unchanged) == (0, 0, 4)

    changed = pdf_bytes("agr-002-2026a.pdf revised")
    (pack / "agreements" / "agr-002-2026a.pdf").write_bytes(changed)
    result = run_import(factory, pack)

    assert (result.created, result.updated, result.unchanged) == (0, 1, 3)
    agreements = stored(factory)
    assert len(agreements) == 4
    assert agreements["AGR-002-2026A"][4] == changed


@pytest.mark.parametrize(
    "bad_row",
    [
        "AGR-X,CUST-404,Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf\n",
        "AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,agreements/missing.pdf\n",
    ],
    ids=["unknown-customer", "missing-pdf"],
)
def test_invalid_input_leaves_database_unchanged(factory, pack, bad_row):
    run_import(factory, pack)
    before = stored(factory)
    write_index(pack, HEADER + ROWS[0].replace("Standard IT support", "Renamed") + bad_row)

    with pytest.raises(AgreementImportError) as error:
        run_import(factory, pack)

    assert error.value.row == 3
    assert stored(factory) == before


def test_database_error_rolls_back_the_transaction(factory, pack):
    """A failure after the upsert must undo the rows already flushed."""
    with pytest.raises(RuntimeError):
        with factory() as session, session.begin():
            import_agreements(session, pack)
            raise RuntimeError("simulated failure after the upsert")

    assert stored(factory) == {}


def test_command_imports_and_reports_errors(factory, pg_engine, pack, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", lambda: pg_engine)

    assert command.main([str(pack)]) == 0
    assert "4 created, 0 updated, 0 unchanged" in capsys.readouterr().out

    write_index(pack, HEADER + "AGR-X,CUST-404,Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf\n")
    assert command.main([str(pack)]) == 1
    assert "row 2: unknown customer_id CUST-404" in capsys.readouterr().err
    assert len(stored(factory)) == 4
