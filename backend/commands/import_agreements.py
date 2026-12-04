"""Import support agreements and their PDFs: python -m commands.import_agreements <pack_root>."""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.agreement_import import DEFAULT_INDEX_PATH, AgreementImportError, import_agreements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.import_agreements",
        description="Import or update support agreements and their original PDF documents "
        "from a sample pack. Each pdf_path in the index is resolved inside the pack root.",
    )
    parser.add_argument("pack_root", type=Path, help="Root directory of the sample pack")
    parser.add_argument(
        "--index",
        type=Path,
        default=DEFAULT_INDEX_PATH,
        help=f"Agreement index CSV, relative to the pack root (default: {DEFAULT_INDEX_PATH.as_posix()})",
    )
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_agreements(session, args.pack_root, args.index)
    except AgreementImportError as error:
        print(f"Agreement import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Agreement import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    print(
        f"Agreement import complete: {result.created} created, "
        f"{result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
