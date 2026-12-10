import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.operational_evidence_import import OperationalEvidenceImportError, import_operational_evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import loan inventory and shift handovers from the sample pack.")
    parser.add_argument("pack_root", type=Path, help="Sample pack directory containing optional/.")
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_operational_evidence(session, args.pack_root)
    except OperationalEvidenceImportError as error:
        print(f"Operational evidence import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Operational evidence import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    print(f"Loan inventory: {result.observations_created} imported, {result.observations_unchanged} unchanged.")
    print(f"Shift handovers: {result.handovers_created} imported, {result.handovers_unchanged} unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
