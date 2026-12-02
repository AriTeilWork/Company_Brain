"""Import laptops from a CSV file: python -m commands.import_devices <path>."""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.device_import import DeviceImportError, import_devices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.import_devices",
        description="Import or update laptops from a UTF-8 CSV file "
        "(device_id, customer_id, manufacturer, model, serial_number, "
        "operating_system, site, status).",
    )
    parser.add_argument("csv_path", type=Path, help="Path to the laptop CSV file")
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_devices(session, args.csv_path)
    except DeviceImportError as error:
        print(f"Device import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Device import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    print(
        f"Device import complete: {result.created} created, "
        f"{result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
