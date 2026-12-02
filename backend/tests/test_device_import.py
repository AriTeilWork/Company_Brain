from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commands import import_devices as command
from models.customer import Customer
from models.device import Device
from services.device_import import DeviceImportError, import_devices


SAMPLE_CSV = Path(__file__).parent / "fixtures" / "devices.csv"
HEADER = (
    "device_id,customer_id,manufacturer,model,serial_number,"
    "operating_system,site,status\n"
)
CUSTOMERS = (
    ("CUST-001", "Birchline Design Studio", "it@birchline.example", "Studio Office"),
    ("CUST-002", "West Quay Accounting", "it@westquay.example", "Central Office"),
    ("CUST-003", "Harbour Room Events", "it@harbourroom.example", "Event Office"),
)


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Customer.__table__.create(engine)
    Device.__table__.create(engine)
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
    yield sessionmaker(bind=engine)
    engine.dispose()


def write_csv(tmp_path: Path, content: str, name: str = "devices.csv") -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def run_import(factory: sessionmaker[Session], path: Path):
    with factory() as session, session.begin():
        return import_devices(session, path)


def all_devices(factory: sessionmaker[Session]) -> list[Device]:
    with factory() as session:
        return list(session.scalars(select(Device).order_by(Device.device_id)))


def test_supplied_file_imports_all_twelve_laptops_with_customer_links(session_factory):
    result = run_import(session_factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (12, 0, 0)
    devices = all_devices(session_factory)
    assert len(devices) == 12
    assert {device.customer_id for device in devices} == {"CUST-001", "CUST-002", "CUST-003"}
    assert {
        customer_id: sum(device.customer_id == customer_id for device in devices)
        for customer_id in ("CUST-001", "CUST-002", "CUST-003")
    } == {"CUST-001": 4, "CUST-002": 4, "CUST-003": 4}
    laptop = next(device for device in devices if device.device_id == "LT-1042")
    assert (laptop.customer_id, laptop.status) == ("CUST-002", "in_repair")


def test_reimport_creates_no_duplicates(session_factory):
    run_import(session_factory, SAMPLE_CSV)

    result = run_import(session_factory, SAMPLE_CSV)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 12)
    assert len(all_devices(session_factory)) == 12


def test_changed_device_is_updated_without_removing_unlisted_devices(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    with session_factory() as session, session.begin():
        session.add(
            Device(
                device_id="LT-9999",
                customer_id="CUST-001",
                manufacturer="Other Manufacturer",
                model="Other Model",
                serial_number="OTHER-9999",
                operating_system="Other OS",
                site="Other Site",
                status="retired",
            )
        )

    changed = SAMPLE_CSV.read_text(encoding="utf-8").replace(
        "EI-SAMPLE-1042,Windows 11 Pro",
        "EI-SAMPLE-1042,Ubuntu 24.04 LTS",
    )
    result = run_import(session_factory, write_csv(tmp_path, changed))

    assert (result.created, result.updated, result.unchanged) == (0, 1, 11)
    devices = {device.device_id: device for device in all_devices(session_factory)}
    assert devices["LT-1042"].operating_system == "Ubuntu 24.04 LTS"
    assert devices["LT-1042"].status == "in_repair"
    assert devices["LT-9999"].serial_number == "OTHER-9999"


@pytest.mark.parametrize(
    ("content", "row", "reason"),
    [
        (HEADER + "LT-2001,CUST-001,Dell,,SERIAL-2001,Windows,Office,active\n", 2, "model is required"),
        (HEADER + "LT-2001,CUST-001,Dell,Model,SERIAL-2001,Windows,Office,\n", 2, "status is required"),
        (HEADER + "LT-2001,CUST-001,Dell,Model,SERIAL-2001,Windows,Office,pending\n", 2, "status must be one of"),
        (HEADER + "LT-2001,CUST-001,Dell,Model,SERIAL-2001,Windows,Office,active,extra\n", 2, "more values than headers"),
        (
            HEADER
            + "LT-2001,CUST-001,Dell,Model,SERIAL-2001,Windows,Office,active\n"
            + "LT-2001,CUST-001,Dell,Model 2,SERIAL-2002,Windows,Office,active\n",
            3,
            "duplicate device_id LT-2001",
        ),
        (
            "device_id,customer_id,manufacturer,model,serial_number,operating_system,site,state\n",
            1,
            "missing: status",
        ),
        ("", 1, "no header row"),
    ],
)
def test_invalid_csv_reports_row_and_reason(session_factory, tmp_path, content, row, reason):
    with pytest.raises(DeviceImportError) as error:
        run_import(session_factory, write_csv(tmp_path, content))

    assert error.value.row == row
    assert reason in error.value.reason


@pytest.mark.parametrize(
    ("record", "line", "reason"),
    [
        (
            "\nLT-2001,CUST-001,Dell,,SERIAL-2001,Windows,Office,active\n",
            4,
            "model is required",
        ),
        (
            'LT-2001,CUST-001,Dell,,SERIAL-2001,Windows,"Main Office\nSecond floor",active\n',
            3,
            "model is required",
        ),
        (
            '\nLT-2001,CUST-404,Dell,Model,SERIAL-2001,Windows,"Main Office\nSecond floor",active\n',
            4,
            "unknown customer_id CUST-404",
        ),
    ],
    ids=["blank-line", "multiline-record", "blank-line-before-multiline-record"],
)
def test_invalid_record_reports_starting_line(session_factory, tmp_path, record, line, reason):
    content = HEADER + "LT-2000,CUST-001,Dell,Model,SERIAL-2000,Windows,Office,active\n" + record

    with pytest.raises(DeviceImportError) as error:
        run_import(session_factory, write_csv(tmp_path, content))

    assert error.value.row == line
    assert reason in error.value.reason
    assert all_devices(session_factory) == []


def test_unknown_customer_rolls_back_updates_and_preserves_existing_devices(
    session_factory, tmp_path
):
    run_import(session_factory, SAMPLE_CSV)
    before = [
        (
            device.device_id,
            device.customer_id,
            device.model,
            device.status,
        )
        for device in all_devices(session_factory)
    ]
    content = SAMPLE_CSV.read_text(encoding="utf-8").replace(
        "LT-1031,CUST-001,Dell,Latitude 5450",
        "LT-1031,CUST-001,Dell,Updated Model",
    )
    content += "LT-2001,CUST-UNKNOWN,Dell,Model,SERIAL-2001,Windows,Office,active\n"

    with pytest.raises(DeviceImportError, match="unknown customer_id CUST-UNKNOWN"):
        run_import(session_factory, write_csv(tmp_path, content))

    assert [
        (
            device.device_id,
            device.customer_id,
            device.model,
            device.status,
        )
        for device in all_devices(session_factory)
    ] == before


def test_invalid_row_rolls_back_the_whole_import(session_factory, tmp_path):
    run_import(session_factory, SAMPLE_CSV)
    before = [(device.device_id, device.model) for device in all_devices(session_factory)]
    content = SAMPLE_CSV.read_text(encoding="utf-8").replace(
        "LT-1031,CUST-001,Dell,Latitude 5450",
        "LT-1031,CUST-001,Dell,Updated Model",
    )
    content += "LT-2001,CUST-001,Dell,,SERIAL-2001,Windows,Office,active\n"

    with pytest.raises(DeviceImportError, match="model is required"):
        run_import(session_factory, write_csv(tmp_path, content))

    assert [(device.device_id, device.model) for device in all_devices(session_factory)] == before


def test_utf8_bom_and_non_ascii_values_are_supported(session_factory, tmp_path):
    path = tmp_path / "utf8.csv"
    path.write_text(
        HEADER + "LT-2001,CUST-001,Dell,Latitude,SERIAL-2001,Windows,Näsijärvi,active\n",
        encoding="utf-8-sig",
    )
    result = run_import(session_factory, path)

    assert result.created == 1
    assert (
        next(device for device in all_devices(session_factory) if device.device_id == "LT-2001").site
        == "Näsijärvi"
    )


def test_non_utf8_file_is_rejected(session_factory, tmp_path):
    path = tmp_path / "latin1.csv"
    path.write_bytes((HEADER + "LT-2001,CUST-001,Dell,Model,SERIAL-2001,Windows,Caf\xe9,active\n").encode("latin-1"))

    with pytest.raises(DeviceImportError, match="not valid UTF-8"):
        run_import(session_factory, path)


class _KeepOpenEngine:
    def dispose(self) -> None:
        pass


def test_command_imports_file_and_reports_counts(session_factory, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)

    exit_code = command.main([str(SAMPLE_CSV)])

    assert exit_code == 0
    assert "12 created, 0 updated, 0 unchanged" in capsys.readouterr().out
    assert len(all_devices(session_factory)) == 12


def test_command_reports_error_and_saves_nothing(session_factory, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)
    path = write_csv(
        tmp_path,
        HEADER + "LT-2001,CUST-UNKNOWN,Dell,Model,SERIAL-2001,Windows,Office,active\n",
    )

    exit_code = command.main([str(path)])

    assert exit_code == 1
    assert "row 2: unknown customer_id CUST-UNKNOWN" in capsys.readouterr().err
    assert all_devices(session_factory) == []
