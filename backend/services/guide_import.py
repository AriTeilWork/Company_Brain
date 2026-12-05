"""Import Markdown support guides with YAML front matter.

The guides directory holds ``current/``, ``archive/`` and ``drafts/``. Each
``.md`` file is one revision of a guide::

    ---
    id: GUIDE-101
    title: Loan device policy
    version: "2.0"
    status: published
    effective_from: 2026-11-16
    ---
    # Loan device policy
    ...

The whole directory is parsed and validated before anything is written, and
revisions are upserted by (guide_id, version) in the caller's transaction.
"""

import posixpath
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml
from mistune import create_markdown
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.support_guide import SupportGuideRevision
from services.source_passage_service import replace_guide_passages

GUIDE_STATUSES = ("published", "archived", "draft")
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
# Parses Markdown into tokens, so links inside code blocks are not counted as links.
_MARKDOWN_AST = create_markdown(renderer=None, plugins=["table", "strikethrough", "task_lists"])


class GuideImportError(Exception):
    """Invalid guide input. ``source`` is the guide's path relative to the guides directory."""

    def __init__(self, reason: str, source: str | None = None) -> None:
        self.reason = reason
        self.source = source
        location = f"{source}: " if source else ""
        super().__init__(f"{location}{reason}")


@dataclass(frozen=True)
class GuideRecord:
    guide_id: str
    version: str
    title: str
    status: str
    effective_from: date | None
    effective_until: date | None
    markdown_body: str
    source_path: str


@dataclass(frozen=True)
class GuideImportResult:
    created: int
    updated: int
    unchanged: int
    warnings: list[str] = field(default_factory=list)


def resolve_guides_dir(path: Path) -> Path:
    """Accept either the guides directory itself or a sample pack that contains ``guides/``."""
    if (path / "guides").is_dir():
        return path / "guides"
    return path


def read_guides(guides_dir: Path) -> list[GuideRecord]:
    """Parse and validate every ``.md`` file under ``guides_dir``."""
    if not guides_dir.is_dir():
        raise GuideImportError(f"directory not found: {guides_dir}")
    root = guides_dir.resolve()
    files = sorted(p for p in guides_dir.rglob("*.md") if p.is_file())
    if not files:
        raise GuideImportError(f"no .md files found in {guides_dir}")

    records = []
    for file in files:
        source = file.relative_to(guides_dir).as_posix()
        # resolve() follows symlinks, so a link to a file outside the guides
        # directory is rejected instead of being imported.
        if not file.resolve().is_relative_to(root):
            raise GuideImportError("file links outside the guides directory", source)
        records.append(_read_guide(file, source))
    _reject_duplicates(records)
    return records


def _read_guide(file: Path, source: str) -> GuideRecord:
    try:
        text = file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise GuideImportError("file is not valid UTF-8", source) from None
    except OSError as error:
        raise GuideImportError(f"file could not be read: {error.strerror or error}", source) from None
    text = text.replace("\r\n", "\n")

    match = _FRONT_MATTER.match(text)
    if match is None:
        raise GuideImportError("missing front matter (the file must start with a --- block)", source)
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as error:
        problem = getattr(error, "problem", None) or "invalid YAML"
        raise GuideImportError(f"invalid front matter: {problem}", source) from None
    if not isinstance(meta, dict):
        raise GuideImportError("front matter must be a set of key: value pairs", source)

    guide_id = _required_text(meta, "id", source)
    title = _required_text(meta, "title", source)
    version = _required_text(meta, "version", source, hint=' (quote it, e.g. version: "2.0")')
    status = _required_text(meta, "status", source)
    if status not in GUIDE_STATUSES:
        raise GuideImportError(
            f"status must be one of {', '.join(GUIDE_STATUSES)}, not {status!r}", source
        )
    effective_from = _optional_date(meta, "effective_from", source)
    effective_until = _optional_date(meta, "effective_until", source)
    if status == "published" and effective_from is None:
        raise GuideImportError("a published guide needs effective_from", source)
    if effective_from and effective_until and effective_until < effective_from:
        raise GuideImportError("effective_until is before effective_from", source)

    body = text[match.end():].lstrip("\n")
    if not body.strip():
        raise GuideImportError("guide has no Markdown content", source)

    return GuideRecord(
        guide_id=guide_id,
        version=version,
        title=title,
        status=status,
        effective_from=effective_from,
        effective_until=effective_until,
        markdown_body=body,
        source_path=source,
    )


def _required_text(meta: dict, key: str, source: str, hint: str = "") -> str:
    value = meta.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise GuideImportError(f"{key} is required", source)
    if not isinstance(value, str):
        raise GuideImportError(f"{key} must be text{hint}", source)
    return value.strip()


def _optional_date(meta: dict, key: str, source: str) -> date | None:
    value = meta.get(key)
    if value is None:
        return None
    # YAML turns 2026-11-16 into a date but 2026-11-16 10:00 into a datetime,
    # which is a subclass of date. Only plain dates are valid.
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            parsed = None
        # fromisoformat also accepts forms such as 20261116 and 2026-W47-1.
        if parsed is not None and parsed.isoformat() == text:
            return parsed
    raise GuideImportError(f"{key} must be a date in YYYY-MM-DD format", source)


def _reject_duplicates(records: list[GuideRecord]) -> None:
    revisions: dict[tuple[str, str], str] = {}
    published_starts: dict[tuple[str, date], str] = {}
    for record in records:
        key = (record.guide_id, record.version)
        if key in revisions:
            raise GuideImportError(
                f"duplicate revision {record.guide_id} version {record.version} "
                f"(also defined in {revisions[key]})",
                record.source_path,
            )
        revisions[key] = record.source_path
        if record.status == "published":
            start = (record.guide_id, record.effective_from)
            if start in published_starts:
                raise GuideImportError(
                    f"two published revisions of {record.guide_id} start on "
                    f"{record.effective_from} (also {published_starts[start]})",
                    record.source_path,
                )
            published_starts[start] = record.source_path


def _link_urls(markdown_body: str) -> list[str]:
    urls: list[str] = []
    stack = list(_MARKDOWN_AST(markdown_body))
    while stack:
        token = stack.pop()
        if token.get("type") in ("link", "image"):
            urls.append(token["attrs"]["url"])
        stack.extend(token.get("children") or ())
    return urls


def find_unresolved_links(records: list[GuideRecord], known_paths: set[str]) -> list[str]:
    """Relative links to .md files that match no guide. Reported as warnings, never fatal."""
    warnings = []
    for record in records:
        for url in _link_urls(record.markdown_body):
            try:
                parts = urlsplit(url)
            except ValueError:
                continue
            if parts.scheme or url.startswith(("/", "#")):
                continue
            path = unquote(parts.path)
            if not path.endswith(".md"):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(record.source_path), path))
            if target not in known_paths:
                warnings.append(f"{record.source_path}: link to {url} matches no imported guide")
    return warnings


_FIELDS = ("title", "status", "effective_from", "effective_until", "markdown_body", "source_path")


def upsert_guides(session: Session, records: list[GuideRecord]) -> GuideImportResult:
    """Insert new revisions and update changed ones. The caller commits or rolls back.

    Revisions that are not in the directory are left untouched.
    """
    session.flush()
    existing = {
        (row.guide_id, row.version): row
        for row in session.scalars(
            select(SupportGuideRevision)
            .where(SupportGuideRevision.guide_id.in_({r.guide_id for r in records}))
            .order_by(SupportGuideRevision.guide_id, SupportGuideRevision.version)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    created = updated = unchanged = 0
    imported: list[SupportGuideRevision] = []
    for record in records:
        row = existing.get((record.guide_id, record.version))
        if row is None:
            row = SupportGuideRevision(**record.__dict__)
            session.add(row)
            created += 1
        else:
            changed = False
            for name in _FIELDS:
                value = getattr(record, name)
                if getattr(row, name) != value:
                    setattr(row, name, value)
                    changed = True
            updated += changed
            unchanged += not changed
        imported.append(row)
    session.flush()
    _reject_ambiguous_published(session)
    for guide in imported:
        replace_guide_passages(session, guide)
    session.flush()

    known_paths = set(session.scalars(select(SupportGuideRevision.source_path)))
    return GuideImportResult(
        created=created,
        updated=updated,
        unchanged=unchanged,
        warnings=find_unresolved_links(records, known_paths),
    )


def _reject_ambiguous_published(session: Session) -> None:
    """Two published revisions of one guide starting on the same day would make selection ambiguous."""
    guide = SupportGuideRevision
    clash = session.execute(
        select(guide.guide_id, guide.effective_from)
        .where(guide.status == "published")
        .group_by(guide.guide_id, guide.effective_from)
        .having(func.count() > 1)
        .limit(1)
    ).first()
    if clash is not None:
        sources = session.scalars(
            select(guide.source_path)
            .where(
                guide.guide_id == clash.guide_id,
                guide.effective_from == clash.effective_from,
                guide.status == "published",
            )
            .order_by(guide.source_path)
        ).all()
        raise GuideImportError(
            f"two published revisions of {clash.guide_id} start on {clash.effective_from}: "
            + ", ".join(sources)
        )


def import_guides(session: Session, guides_dir: Path) -> GuideImportResult:
    """Validate the directory and upsert it in the session's current transaction."""
    return upsert_guides(session, read_guides(resolve_guides_dir(guides_dir)))
