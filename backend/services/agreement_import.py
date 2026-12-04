"""Read the support agreement index and its PDFs, then upsert them by agreement_id."""

import csv
from dataclasses import dataclass, field, fields
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import TextIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError, PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from models.customer import Customer
from models.support_agreement import SupportAgreement
from services.source_passage_service import replace_agreement_passages

AGREEMENT_INDEX_HEADERS = (
    "agreement_id",
    "customer_id",
    "title",
    "support_plan",
    "valid_from",
    "valid_until",
    "pdf_path",
)
DEFAULT_INDEX_PATH = Path("data") / "agreement-index.csv"


class AgreementImportError(Exception):
    """Invalid agreement input. ``row`` is the record's first line, if known."""

    def __init__(self, reason: str, row: int | None = None) -> None:
        self.reason = reason
        self.row = row
        location = f"row {row}: " if row is not None else ""
        super().__init__(f"{location}{reason}")


@dataclass(frozen=True)
class AgreementRecord:
    agreement_id: str
    customer_id: str
    title: str
    support_plan: str
    valid_from: date
    valid_until: date
    pdf_content: bytes


@dataclass(frozen=True)
class AgreementImportResult:
    created: int
    updated: int
    unchanged: int
    warnings: list[str] = field(default_factory=list)


def read_agreement_pack(pack_root: Path, index_path: Path) -> list[tuple[int, AgreementRecord]]:
    """Parse the index and read every referenced PDF before anything is written.

    Returns each record with its index line number so later checks can report it.
    """
    if not pack_root.is_dir():
        raise AgreementImportError(f"sample pack root is not a directory: {pack_root}")
    root = pack_root.resolve()
    try:
        with index_path.open(encoding="utf-8-sig", newline="") as file:
            return _read_records(file, root)
    except FileNotFoundError:
        raise AgreementImportError(f"index file not found: {index_path}") from None
    except UnicodeDecodeError:
        raise AgreementImportError("index file is not valid UTF-8") from None


def _read_records(file: TextIO, root: Path) -> list[tuple[int, AgreementRecord]]:
    reader = csv.reader(file, strict=True)
    try:
        headers = [header.strip() for header in next(reader, [])]
    except csv.Error as error:
        raise AgreementImportError(f"invalid CSV: {error}", 1) from None
    _validate_headers(headers)

    records: list[tuple[int, AgreementRecord]] = []
    seen_ids: dict[str, int] = {}
    while True:
        line = reader.line_num + 1
        try:
            row = next(reader)
        except StopIteration:
            return records
        except csv.Error as error:
            raise AgreementImportError(f"invalid CSV: {error}", line) from None
        if not row:
            continue
        if len(row) > len(headers):
            raise AgreementImportError("row has more values than headers", line)

        values = {name: value.strip() for name, value in zip(headers, row)}
        for name in AGREEMENT_INDEX_HEADERS:
            if not values.get(name):
                raise AgreementImportError(f"{name} is required", line)

        agreement_id = values["agreement_id"]
        if agreement_id in seen_ids:
            raise AgreementImportError(
                f"duplicate agreement_id {agreement_id} (first seen on row {seen_ids[agreement_id]})",
                line,
            )
        seen_ids[agreement_id] = line

        valid_from = _parse_date(values["valid_from"], "valid_from", line)
        valid_until = _parse_date(values["valid_until"], "valid_until", line)
        if valid_until < valid_from:
            raise AgreementImportError("valid_until is earlier than valid_from", line)

        records.append(
            (
                line,
                AgreementRecord(
                    agreement_id=agreement_id,
                    customer_id=values["customer_id"],
                    title=values["title"],
                    support_plan=values["support_plan"],
                    valid_from=valid_from,
                    valid_until=valid_until,
                    pdf_content=_read_pdf(root, values["pdf_path"], line),
                ),
            )
        )


def _parse_date(value: str, name: str, line: int) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        raise AgreementImportError(f"{name} must be a date in YYYY-MM-DD format", line) from None


def _read_pdf(root: Path, pdf_path: str, line: int) -> bytes:
    """Read a PDF referenced by the index; it must stay inside the pack root."""
    relative = Path(pdf_path)
    if relative.is_absolute() or "\\" in pdf_path:
        raise AgreementImportError(f"pdf_path must be relative to the sample pack root: {pdf_path}", line)
    # resolve() follows symlinks, so a link pointing outside the pack is rejected too.
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise AgreementImportError(f"pdf_path is outside the sample pack root: {pdf_path}", line)
    if not path.is_file():
        raise AgreementImportError(f"PDF file not found: {pdf_path}", line)
    content = path.read_bytes()
    try:
        with BytesIO(content) as stream:
            reader = PdfReader(stream, strict=True)
            # Password-protected pages can only be checked after decryption.
            if not reader.is_encrypted and not reader.pages:
                raise PdfReadError("PDF has no pages")
    except (PyPdfError, KeyError, TypeError, ValueError) as error:
        raise AgreementImportError(f"file is not a PDF document: {pdf_path}", line) from error
    return content


def _validate_headers(headers: list[str]) -> None:
    if not headers:
        raise AgreementImportError("index file is empty or has no header row", 1)
    missing = [name for name in AGREEMENT_INDEX_HEADERS if name not in headers]
    unexpected = [name for name in headers if name not in AGREEMENT_INDEX_HEADERS]
    if missing or unexpected or len(headers) != len(set(headers)):
        raise AgreementImportError(
            f"expected headers {', '.join(AGREEMENT_INDEX_HEADERS)}; "
            f"missing: {', '.join(missing) or '-'}; unexpected: {', '.join(unexpected) or '-'}",
            1,
        )


def upsert_agreements(
    session: Session, records: list[tuple[int, AgreementRecord]]
) -> AgreementImportResult:
    """Insert new agreements and update changed ones. The caller commits or rolls back.

    Every customer reference is checked before writing. Agreements that are not
    in the index are left untouched.
    """
    session.flush()
    customer_ids = {record.customer_id for _, record in records}
    known_customers = set(
        session.scalars(select(Customer.customer_id).where(Customer.customer_id.in_(customer_ids)))
    )
    for line, record in records:
        if record.customer_id not in known_customers:
            raise AgreementImportError(f"unknown customer_id {record.customer_id}", line)

    ids = [record.agreement_id for _, record in records]
    existing = {
        agreement.agreement_id: agreement
        for agreement in session.scalars(
            select(SupportAgreement)
            .options(undefer(SupportAgreement.pdf_content))
            .where(SupportAgreement.agreement_id.in_(ids))
            .order_by(SupportAgreement.agreement_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    created = updated = unchanged = 0
    imported: list[SupportAgreement] = []
    for _, record in records:
        agreement = existing.get(record.agreement_id)
        if agreement is None:
            agreement = SupportAgreement(**record.__dict__)
            session.add(agreement)
            created += 1
        else:
            changed = False
            for record_field in fields(AgreementRecord):
                new_value = getattr(record, record_field.name)
                if getattr(agreement, record_field.name) != new_value:
                    setattr(agreement, record_field.name, new_value)
                    changed = True
            updated += changed
            unchanged += not changed
        imported.append(agreement)
    session.flush()

    warnings = []
    for agreement in imported:
        warnings.extend(replace_agreement_passages(session, agreement))
    session.flush()
    return AgreementImportResult(created=created, updated=updated, unchanged=unchanged, warnings=warnings)


def import_agreements(
    session: Session, pack_root: Path, index_path: Path | None = None
) -> AgreementImportResult:
    """Validate the index and PDFs, then upsert them in the session's current transaction.

    A relative ``index_path`` is resolved from ``pack_root``; it defaults to
    ``data/agreement-index.csv``.
    """
    index = pack_root / (index_path if index_path is not None else DEFAULT_INDEX_PATH)
    return upsert_agreements(session, read_agreement_pack(pack_root, index))
