"""Import support guides: python -m commands.import_guides <guides directory or sample pack>."""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.guide_import import GuideImportError, import_guides


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.import_guides",
        description="Import or update Markdown support guides with YAML front matter "
        "(id, title, version, status, effective_from, effective_until) from a guides "
        "directory, or from a sample pack that contains guides/.",
    )
    parser.add_argument("path", type=Path, help="Guides directory or sample pack root")
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_guides(session, args.path)
    except GuideImportError as error:
        print(f"Guide import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Guide import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    print(
        f"Guide import complete: {result.created} created, "
        f"{result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
