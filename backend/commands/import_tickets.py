"""Import support tickets: python -m commands.import_tickets <tickets.json | pack_root>."""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from database.session import get_engine, get_session_factory
from services.ticket_import import (
    DEFAULT_TICKETS_PATH,
    TicketImportError,
    import_tickets,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m commands.import_tickets",
        description="Import or update support tickets from a JSON array. Customers and "
        "laptops must be imported first.",
    )
    parser.add_argument(
        "path",
        type=Path,
        help=f"Ticket JSON file, or a sample pack root containing {DEFAULT_TICKETS_PATH.as_posix()}",
    )
    args = parser.parse_args(argv)

    try:
        with get_session_factory()() as session, session.begin():
            result = import_tickets(session, args.path)
    except TicketImportError as error:
        print(f"Ticket import failed: {error}. No changes were saved.", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        detail = str(getattr(error, "orig", None) or error).splitlines()[0]
        print(f"Ticket import failed: database error: {detail}. No changes were saved.", file=sys.stderr)
        return 1
    finally:
        get_engine().dispose()

    print(
        f"Ticket import complete: {result.created} created, "
        f"{result.updated} updated, {result.unchanged} unchanged."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
