"""Import customers from a CSV file: python -m commands.import_customers <path>."""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.customer_import import CustomerImportError, import_customers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.import_customers",
        description="Import or update customers from a UTF-8 CSV file "
        "(customer_id, organisation_name, support_email, site).",
    )
    parser.add_argument("csv_path", type=Path, help="Path to the customer CSV file")
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_customers(session, args.csv_path)
    except CustomerImportError as error:
        print(f"Customer import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Customer import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    print(
        f"Customer import complete: {result.created} created, "
        f"{result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
