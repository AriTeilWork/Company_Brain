from collections.abc import Iterator
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commands import import_agreements as command
from models.customer import Customer
from models.source_passage import AgreementPassage
from models.support_agreement import SupportAgreement
from services.agreement_import import AgreementImportError, import_agreements

HEADER = "agreement_id,customer_id,title,support_plan,valid_from,valid_until,pdf_path\n"
INDEX = HEADER + (
    "AGR-001-2026,CUST-001,Standard IT support,Standard,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf\n"
    "AGR-002-2026A,CUST-002,Business IT support,Business,2026-01-01,2026-09-30,agreements/agr-002-2026a.pdf\n"
    "AGR-002-2026B,CUST-002,Premium IT support,Premium,2026-10-01,2027-09-30,agreements/agr-002-2026b.pdf\n"
    "AGR-003-2026,CUST-003,Business IT support,Business,2026-03-01,2027-02-28,agreements/agr-003-2026.pdf\n"
)
CUSTOMER_IDS = ("CUST-001", "CUST-002", "CUST-003")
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
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Customer.__table__.create(engine)
    SupportAgreement.__table__.create(engine)
    AgreementPassage.__table__.create(engine)
    with Session(engine) as session:
        session.add_all(
            Customer(
                customer_id=customer_id,
                organisation_name=f"Organisation {customer_id}",
                support_email="it@example.test",
                site="Office",
            )
            for customer_id in CUSTOMER_IDS
        )
        session.commit()
    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    root = tmp_path / "pack"
    (root / "data").mkdir(parents=True)
    (root / "agreements").mkdir()
    for name in PDF_NAMES:
        (root / "agreements" / name).write_bytes(pdf_bytes(name))
    write_index(root, INDEX)
    return root


def write_index(root: Path, content: str) -> None:
    (root / "data" / "agreement-index.csv").write_text(content, encoding="utf-8")


class _KeepOpenEngine:
    """The command disposes its engine; keep the in-memory test database alive."""

    def dispose(self) -> None:
        pass


def use_test_database(monkeypatch, factory: sessionmaker[Session]) -> None:
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)


def run_import(factory: sessionmaker[Session], root: Path, index: Path | None = None):
    with factory() as session, session.begin():
        return import_agreements(session, root, index)


def stored(factory: sessionmaker[Session]) -> dict[str, tuple]:
    with factory() as session:
        return {
            a.agreement_id: (a.customer_id, a.title, a.support_plan, a.valid_from, a.valid_until, a.pdf_content)
            for a in session.scalars(select(SupportAgreement))
        }


def test_sample_pack_creates_four_agreements_with_exact_pdf_bytes(session_factory, pack):
    result = run_import(session_factory, pack)

    assert (result.created, result.updated, result.unchanged) == (4, 0, 0)
    agreements = stored(session_factory)
    assert sorted(agreements) == ["AGR-001-2026", "AGR-002-2026A", "AGR-002-2026B", "AGR-003-2026"]
    assert agreements["AGR-002-2026A"][:5] == (
        "CUST-002", "Business IT support", "Business", date(2026, 1, 1), date(2026, 9, 30)
    )
    assert agreements["AGR-002-2026B"][:5] == (
        "CUST-002", "Premium IT support", "Premium", date(2026, 10, 1), date(2027, 9, 30)
    )
    for agreement_id, name in zip(sorted(agreements), PDF_NAMES):
        assert agreements[agreement_id][5] == (pack / "agreements" / name).read_bytes()


def test_reimport_creates_no_duplicates(session_factory, pack):
    run_import(session_factory, pack)
    result = run_import(session_factory, pack)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 4)
    assert len(stored(session_factory)) == 4


def test_changed_pdf_content_updates_only_that_agreement(session_factory, pack):
    run_import(session_factory, pack)
    before = stored(session_factory)
    changed = pdf_bytes("agr-002-2026a.pdf revised")
    (pack / "agreements" / "agr-002-2026a.pdf").write_bytes(changed)

    result = run_import(session_factory, pack)

    assert (result.created, result.updated, result.unchanged) == (0, 1, 3)
    after = stored(session_factory)
    assert after["AGR-002-2026A"][5] == changed
    assert {key: value for key, value in after.items() if key != "AGR-002-2026A"} == {
        key: value for key, value in before.items() if key != "AGR-002-2026A"
    }


def test_agreements_missing_from_index_are_preserved(session_factory, pack):
    run_import(session_factory, pack)
    write_index(pack, HEADER + INDEX.splitlines(keepends=True)[1])

    result = run_import(session_factory, pack)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 1)
    assert len(stored(session_factory)) == 4


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        ("AGR-X,CUST-404,Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf", "unknown customer_id CUST-404"),
        ("AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,agreements/missing.pdf", "PDF file not found: agreements/missing.pdf"),
        ("AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,../outside.pdf", "pdf_path is outside the sample pack root"),
        ("AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,/etc/passwd", "pdf_path must be relative"),
        ("AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,data/agreement-index.csv", "file is not a PDF document"),
        ("AGR-X,CUST-001,,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf", "title is required"),
        ("AGR-X,CUST-001,Title,Plan,2026-02-30,2026-12-31,agreements/agr-001-2026.pdf", "valid_from must be a date"),
        ("AGR-X,CUST-001,Title,Plan,20260101,2026-12-31,agreements/agr-001-2026.pdf", "valid_from must be a date"),
        ("AGR-X,CUST-001,Title,Plan,2026-W01-1,2026-12-31,agreements/agr-001-2026.pdf", "valid_from must be a date"),
        ("AGR-X,CUST-001,Title,Plan,2026-12-31,2026-01-01,agreements/agr-001-2026.pdf", "valid_until is earlier"),
        ("AGR-001-2026,CUST-001,Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf", "duplicate agreement_id AGR-001-2026 (first seen on row 2)"),
        ("AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf,extra", "more values than headers"),
    ],
    ids=[
        "unknown-customer", "missing-pdf", "path-traversal", "absolute-path", "not-a-pdf",
        "missing-title", "impossible-date", "non-iso-date", "week-date", "reversed-dates", "duplicate-id", "extra-value",
    ],
)
def test_invalid_row_reports_row_and_leaves_database_unchanged(session_factory, pack, row, reason):
    run_import(session_factory, pack)
    before = stored(session_factory)
    lines = INDEX.splitlines(keepends=True)
    # Change the first agreement as well, so a partial write would be visible.
    write_index(pack, HEADER + lines[1].replace("Standard IT support", "Renamed") + row + "\n")

    with pytest.raises(AgreementImportError) as error:
        run_import(session_factory, pack)

    assert error.value.row == 3
    assert reason in str(error.value)
    assert stored(session_factory) == before


@pytest.mark.parametrize(
    "title",
    ["Title", '"Title\ncontinued"'],
    ids=["single-line", "multiline"],
)
def test_invalid_record_after_blank_line_reports_starting_line(session_factory, pack, title):
    run_import(session_factory, pack)
    before = stored(session_factory)
    first = INDEX.splitlines(keepends=True)[1].replace("Standard IT support", "Renamed")
    missing_pdf = f"AGR-X,CUST-001,{title},Plan,2026-01-01,2026-12-31,agreements/missing.pdf\n"
    write_index(pack, HEADER + first + "\n" + missing_pdf)

    with pytest.raises(AgreementImportError, match="row 4: PDF file not found"):
        run_import(session_factory, pack)

    assert stored(session_factory) == before


def test_truncated_pdf_does_not_replace_existing_document(session_factory, pack):
    run_import(session_factory, pack)
    before = stored(session_factory)
    path = pack / "agreements" / "agr-002-2026a.pdf"
    path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    write_index(pack, INDEX.replace("Standard IT support", "Renamed"))

    with pytest.raises(AgreementImportError, match="row 3: file is not a PDF document"):
        run_import(session_factory, pack)

    assert stored(session_factory) == before


def test_symlink_pointing_outside_the_pack_is_rejected(session_factory, pack, tmp_path):
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(pdf_bytes("outside"))
    (pack / "agreements" / "link.pdf").symlink_to(outside)
    write_index(pack, HEADER + "AGR-X,CUST-001,Title,Plan,2026-01-01,2026-12-31,agreements/link.pdf\n")

    with pytest.raises(AgreementImportError, match="outside the sample pack root"):
        run_import(session_factory, pack)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("", "empty or has no header row"),
        ("agreement_id,customer_id,title\n", "missing: support_plan, valid_from, valid_until, pdf_path"),
        (HEADER + 'AGR-X,CUST-001,"Title,Plan,2026-01-01,2026-12-31,agreements/agr-001-2026.pdf\n', "invalid CSV"),
    ],
    ids=["empty", "missing-headers", "unclosed-quote"],
)
def test_malformed_index_is_rejected(session_factory, pack, content, reason):
    write_index(pack, content)

    with pytest.raises(AgreementImportError, match=reason):
        run_import(session_factory, pack)
    assert stored(session_factory) == {}


def test_missing_pack_root_and_index_are_reported(session_factory, tmp_path, pack):
    with pytest.raises(AgreementImportError, match="not a directory"):
        run_import(session_factory, tmp_path / "missing")
    with pytest.raises(AgreementImportError, match="index file not found"):
        run_import(session_factory, pack, Path("data/other.csv"))


def test_custom_index_path_is_resolved_from_pack_root(session_factory, pack):
    (pack / "data" / "agreement-index.csv").rename(pack / "index.csv")

    result = run_import(session_factory, pack, Path("index.csv"))

    assert result.created == 4


def test_command_imports_pack_and_reports_counts(session_factory, pack, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)

    assert command.main([str(pack)]) == 0
    assert capsys.readouterr().out.strip() == "Agreement import complete: 4 created, 0 updated, 0 unchanged."
    assert len(stored(session_factory)) == 4


def test_command_reports_failing_file_and_saves_nothing(session_factory, pack, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)
    (pack / "agreements" / "agr-003-2026.pdf").unlink()

    assert command.main([str(pack)]) == 1
    assert capsys.readouterr().err.strip() == (
        "Agreement import failed: row 5: PDF file not found: agreements/agr-003-2026.pdf. "
        "No changes were saved."
    )
    assert stored(session_factory) == {}
