from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commands import import_customers as command
from models.customer import Customer
from services.customer_import import CustomerImportError, import_customers

SAMPLE_CSV = Path(__file__).parent / "fixtures" / "customers.csv"
HEADER = "customer_id,organisation_name,support_email,site\n"


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Customer.__table__.create(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()


def write_csv(tmp_path: Path, content: str, name: str = "customers.csv") -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


class _KeepOpenEngine:
    """The command disposes its engine; keep the in-memory test database alive."""

    def dispose(self) -> None:
        pass


def use_test_database(monkeypatch, factory: sessionmaker[Session]) -> None:
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_customers(session, path)


def all_customers(factory: sessionmaker[Session]) -> list[tuple[str, str, str, str]]:
    with factory() as session:
        return [
            (c.customer_id, c.organisation_name, c.support_email, c.site)
            for c in session.scalars(select(Customer).order_by(Customer.customer_id))
        ]


def test_supplied_file_creates_three_customers_with_original_values(session_factory):
    result = run_import(session_factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (3, 0, 0)
    assert all_customers(session_factory) == [
        ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
        ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
        ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
    ]


def test_reimport_creates_no_duplicates(session_factory):
    run_import(session_factory, SAMPLE_CSV)
    result = run_import(session_factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 3)
    assert len(all_customers(session_factory)) == 3


def test_changed_values_update_only_the_matching_customer(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    changed = SAMPLE_CSV.read_text(encoding="utf-8").replace("Central Office", "Harbour Office")

    result = run_import(session_factory, write_csv(tmp_path, changed))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 2)
    customers = dict((c[0], c[3]) for c in all_customers(session_factory))
    assert customers == {
        "CUST-001": "Studio Office",
        "CUST-002": "Harbour Office",
        "CUST-003": "Event Office",
    }


def test_customers_missing_from_file_are_preserved(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    only_one = HEADER + "CUST-004,New Customer,it@new.example,New Office\n"

    run_import(session_factory, write_csv(tmp_path, only_one))

    assert [c[0] for c in all_customers(session_factory)] == [
        "CUST-001", "CUST-002", "CUST-003", "CUST-004",
    ]


@pytest.mark.parametrize(
    ("content", "row", "reason"),
    [
        (HEADER + "CUST-009,,it@x.example,Office\n", 2, "organisation_name is required"),
        (HEADER + "CUST-009,Org,   ,Office\n", 2, "support_email is required"),
        (HEADER + "CUST-009,Org,not-an-email,Office\n", 2, "support_email is not a valid email"),
        (HEADER + "CUST-009,Org,it@x.example,Office,extra\n", 2, "more values than headers"),
        (
            HEADER + "CUST-009,Org,it@x.example,Office\nCUST-009,Org 2,it@y.example,Office\n",
            3,
            "duplicate customer_id CUST-009",
        ),
        ("customer_id,organisation_name,email,site\nCUST-009,Org,it@x.example,Office\n", 1, "missing: support_email"),
        ("", 1, "no header row"),
    ],
)
def test_invalid_input_reports_row_and_reason(session_factory, tmp_path, content, row, reason):
    with pytest.raises(CustomerImportError) as error:
        run_import(session_factory, write_csv(tmp_path, content))

    assert error.value.row == row
    assert reason in error.value.reason


# Regression tests for issues found in review: malformed CSV must be rejected
# and must not change the database.
def test_unclosed_quote_is_rejected_and_database_is_unchanged(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    malformed = (
        HEADER
        + "CUST-001,Renamed Studio,it@birchline.example,Studio Office\n"
        + 'CUST-003,Harbour Room Events,it@harbourroom.example,"Event Office\n'
    )

    with pytest.raises(CustomerImportError) as error:
        run_import(session_factory, write_csv(tmp_path, malformed))

    assert error.value.row == 3
    assert "invalid CSV" in error.value.reason
    assert all_customers(session_factory)[0][1] == "Birchline Design Studio"
    assert len(all_customers(session_factory)) == 3


def test_unclosed_quote_in_header_is_rejected(session_factory, tmp_path):
    with pytest.raises(CustomerImportError) as error:
        run_import(session_factory, write_csv(tmp_path, '"customer_id,organisation_name\n'))

    assert error.value.row == 1
    assert all_customers(session_factory) == []


def test_whitespace_around_headers_is_accepted(session_factory, tmp_path):
    content = (
        "customer_id , organisation_name,support_email ,site\n"
        "CUST-001,Birchline Design Studio,it@birchline.example,Studio Office\n"
    )

    result = run_import(session_factory, write_csv(tmp_path, content))

    assert result.created == 1
    assert all_customers(session_factory) == [
        ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office")
    ]


def test_invalid_row_rolls_back_the_whole_import(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    content = (
        HEADER
        + "CUST-001,Renamed Studio,it@birchline.example,Studio Office\n"
        + "CUST-004,,it@new.example,New Office\n"
    )

    with pytest.raises(CustomerImportError):
        run_import(session_factory, write_csv(tmp_path, content))

    customers = all_customers(session_factory)
    assert len(customers) == 3
    assert customers[0][1] == "Birchline Design Studio"


def test_utf8_bom_and_non_ascii_values_are_supported(session_factory, tmp_path):
    path = tmp_path / "bom.csv"
    path.write_text(HEADER + "CUST-010,Näsijärven Työpaja,it@nasi.example,Tampere\n", encoding="utf-8-sig")

    run_import(session_factory, path)

    assert all_customers(session_factory)[0][1] == "Näsijärven Työpaja"


def test_non_utf8_file_is_rejected(session_factory, tmp_path):
    path = tmp_path / "latin1.csv"
    path.write_bytes((HEADER + "CUST-010,Näsijärvi,it@x.example,Office\n").encode("latin-1"))

    with pytest.raises(CustomerImportError, match="not valid UTF-8"):
        run_import(session_factory, path)


def test_command_imports_file_and_reports_counts(session_factory, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)

    exit_code = command.main([str(SAMPLE_CSV)])

    assert exit_code == 0
    assert "3 created, 0 updated, 0 unchanged" in capsys.readouterr().out
    assert len(all_customers(session_factory)) == 3


def test_command_reports_row_and_saves_nothing_on_error(
    session_factory, tmp_path, monkeypatch, capsys
):
    use_test_database(monkeypatch, session_factory)
    path = write_csv(tmp_path, HEADER + "CUST-001,Org,it@x.example,Office\nCUST-002,,it@y.example,Office\n")

    exit_code = command.main([str(path)])

    assert exit_code == 1
    assert "row 3: organisation_name is required" in capsys.readouterr().err
    assert all_customers(session_factory) == []


def test_command_reports_missing_file(session_factory, tmp_path, monkeypatch, capsys):
    use_test_database(monkeypatch, session_factory)

    assert command.main([str(tmp_path / "missing.csv")]) == 1
    assert "file not found" in capsys.readouterr().err


def test_command_reports_database_errors_without_traceback(tmp_path, monkeypatch, capsys):
    engine = create_engine("sqlite://", poolclass=StaticPool)  # no customers table
    use_test_database(monkeypatch, sessionmaker(bind=engine))

    assert command.main([str(SAMPLE_CSV)]) == 1
    assert "database error" in capsys.readouterr().err
    engine.dispose()
