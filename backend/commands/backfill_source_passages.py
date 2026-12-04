import argparse
import sys

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.source_passage_service import backfill_source_passages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.backfill_source_passages",
        description="Rebuild searchable passages from guide revisions and agreement PDFs in the database.",
    )
    parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = backfill_source_passages(session)
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Source passage backfill failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    print(
        f"Source passage backfill complete: {result.guide_revisions} guide revisions, "
        f"{result.agreements} agreements."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
