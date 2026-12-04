import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commands import import_guides as command
from database.session import get_session
from main import app
from models.source_passage import GuidePassage
from models.support_guide import SupportGuideRevision
from services.guide_import import GuideImportError, import_guides
from services.guide_service import guide_reference_date

SAMPLE_GUIDES = Path(__file__).parent / "fixtures" / "guides"
GUIDES_URL = "/api/v1/guides"


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SupportGuideRevision.__table__.create(engine)
    GuidePassage.__table__.create(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture
def guides(tmp_path) -> Path:
    """A writable copy of the sample guides directory."""
    target = tmp_path / "guides"
    shutil.copytree(SAMPLE_GUIDES, target)
    return target


def run_import(factory, path: Path):
    with factory() as session, session.begin():
        return import_guides(session, path)


def revisions(factory) -> list[tuple[str, str, str, date | None, str]]:
    with factory() as session:
        rows = session.scalars(
            select(SupportGuideRevision).order_by(
                SupportGuideRevision.guide_id, SupportGuideRevision.version
            )
        )
        return [(r.guide_id, r.version, r.status, r.effective_from, r.source_path) for r in rows]


def body_of(factory, guide_id: str, version: str) -> str:
    with factory() as session:
        return session.get(SupportGuideRevision, (guide_id, version)).markdown_body


def write_guide(directory: Path, name: str, front_matter: str, body: str = "# Guide\n\nText.\n") -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{front_matter}\n---\n\n{body}", encoding="utf-8")
    return path


VALID = 'id: GUIDE-900\ntitle: Test guide\nversion: "1.0"\nstatus: published\neffective_from: 2026-10-01'


def test_sample_yields_six_published_one_archived_one_draft(factory):
    result = run_import(factory, SAMPLE_GUIDES)

    assert (result.created, result.updated, result.unchanged) == (8, 0, 0)
    assert result.warnings == []
    statuses = [row[2] for row in revisions(factory)]
    assert (statuses.count("published"), statuses.count("archived"), statuses.count("draft")) == (6, 1, 1)
    assert ("GUIDE-101", "3.0", "draft", None, "drafts/loan-device-policy-v3.md") in revisions(factory)
    assert ("GUIDE-101", "2.0", "published", date(2026, 11, 16), "current/loan-device-policy-v2.md") in revisions(factory)


def test_sample_pack_root_is_accepted(factory):
    result = run_import(factory, SAMPLE_GUIDES.parent)  # fixtures/ contains guides/

    assert result.created == 8


def test_front_matter_is_not_stored_and_markdown_is_preserved(factory):
    run_import(factory, SAMPLE_GUIDES)

    body = body_of(factory, "GUIDE-101", "2.0")
    assert body.startswith("# Loan device policy\n")
    assert "status: published" not in body and "---" not in body.splitlines()[0]
    assert "## Eligibility and stock" in body
    assert "[after-hours procedure](after-hours-support.md)" in body
    assert "**Office C**" in body_of(factory, "GUIDE-101", "3.0")


def test_reimport_creates_no_duplicates(factory):
    run_import(factory, SAMPLE_GUIDES)
    result = run_import(factory, SAMPLE_GUIDES)

    assert (result.created, result.updated, result.unchanged) == (0, 0, 8)
    assert len(revisions(factory)) == 8


def test_changed_file_updates_only_that_revision(factory, guides):
    run_import(factory, guides)
    loan = guides / "current" / "loan-device-policy-v2.md"
    loan.write_text(loan.read_text(encoding="utf-8").replace("Office B", "Office E"), encoding="utf-8")

    result = run_import(factory, guides)

    assert (result.created, result.updated, result.unchanged) == (0, 1, 7)
    assert "Office E" in body_of(factory, "GUIDE-101", "2.0")


def test_windows_line_endings_are_accepted(factory, guides):
    for path in guides.rglob("*.md"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    result = run_import(factory, guides)

    assert result.created == 8
    assert "\r" not in body_of(factory, "GUIDE-102", "1.0")


@pytest.mark.parametrize(
    ("front_matter", "reason"),
    [
        (VALID.replace("id: GUIDE-900\n", ""), "id is required"),
        (VALID.replace("title: Test guide", "title: ''"), "title is required"),
        (VALID.replace('version: "1.0"', "version: 1.0"), "version must be text"),
        (VALID.replace("status: published", "status: live"), "status must be one of"),
        (VALID.replace("effective_from: 2026-10-01", "effective_from: 1.10.2026"), "effective_from must be a date"),
        (VALID.replace("effective_from: 2026-10-01", "effective_from: 2026-10-01 09:00:00"), "effective_from must be a date"),
        (VALID.replace("effective_from: 2026-10-01", "effective_from: 2026-10-01T09:00:00+02:00"), "effective_from must be a date"),
        (VALID.replace("effective_from: 2026-10-01", "effective_from: '20261001'"), "effective_from must be a date"),
        (VALID.replace("effective_from: 2026-10-01", "effective_from: '2026-W40-4'"), "effective_from must be a date"),
        (VALID + "\neffective_until: 2026-12-31 23:59", "effective_until must be a date"),
        (VALID.replace("\neffective_from: 2026-10-01", ""), "a published guide needs effective_from"),
        (VALID + "\neffective_until: 2026-09-01", "effective_until is before effective_from"),
        (VALID + "\ntitle: [unclosed", "invalid front matter"),
        ("just text", "front matter must be a set"),
    ],
)
def test_invalid_metadata_names_the_file_and_saves_nothing(factory, guides, front_matter, reason):
    run_import(factory, guides)
    write_guide(guides, "current/zz-broken.md", front_matter)
    loan = guides / "current" / "loan-device-policy-v2.md"
    loan.write_text(loan.read_text(encoding="utf-8").replace("Office B", "Office E"), encoding="utf-8")

    with pytest.raises(GuideImportError) as error:
        run_import(factory, guides)

    assert error.value.source == "current/zz-broken.md"
    assert reason in error.value.reason
    assert len(revisions(factory)) == 8
    assert "Office B" in body_of(factory, "GUIDE-101", "2.0")


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("# No front matter\n", "missing front matter"),
        (f"---\n{VALID}\n---\n\n   \n", "no Markdown content"),
    ],
)
def test_malformed_files_are_rejected(factory, guides, content, reason):
    (guides / "current" / "zz-broken.md").write_text(content, encoding="utf-8")

    with pytest.raises(GuideImportError, match=reason):
        run_import(factory, guides)
    assert revisions(factory) == []


def test_non_utf8_file_is_rejected(factory, guides):
    (guides / "current" / "zz-latin1.md").write_bytes(f"---\n{VALID}\n---\n\nNäsijärvi\n".encode("latin-1"))

    with pytest.raises(GuideImportError) as error:
        run_import(factory, guides)
    assert (error.value.source, error.value.reason) == ("current/zz-latin1.md", "file is not valid UTF-8")


def test_quoted_plain_date_is_accepted(factory, guides):
    write_guide(guides, "current/zz-quoted.md", VALID.replace("effective_from: 2026-10-01", "effective_from: '2026-10-01'"))

    run_import(factory, guides)

    assert ("GUIDE-900", "1.0", "published", date(2026, 10, 1), "current/zz-quoted.md") in revisions(factory)


def test_symlink_to_a_file_outside_the_guides_directory_is_rejected(factory, guides, tmp_path):
    outside = write_guide(tmp_path, "outside.md", VALID)
    link = guides / "current" / "zz-link.md"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("creating symlinks needs extra privileges on this system")

    with pytest.raises(GuideImportError) as error:
        run_import(factory, guides)

    assert (error.value.source, error.value.reason) == (
        "current/zz-link.md", "file links outside the guides directory"
    )
    assert revisions(factory) == []


def test_symlink_inside_the_guides_directory_is_allowed(factory, guides):
    # The target is not a .md file, so only the link itself is imported.
    target = write_guide(guides, "shared/guide-900.txt", VALID)
    try:
        (guides / "current" / "zz-link.md").symlink_to(target)
    except OSError:
        pytest.skip("creating symlinks needs extra privileges on this system")

    result = run_import(factory, guides)

    assert result.created == 9
    assert ("GUIDE-900", "1.0", "published", date(2026, 10, 1), "current/zz-link.md") in revisions(factory)


def test_unreadable_file_is_reported_cleanly(factory, guides, monkeypatch):
    broken = guides / "current" / "loan-device-policy-v2.md"
    original = Path.read_text

    def read_text(self, *args, **kwargs):
        if self == broken:
            raise PermissionError(13, "Permission denied")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)

    with pytest.raises(GuideImportError) as error:
        run_import(factory, guides)
    assert (error.value.source, error.value.reason) == (
        "current/loan-device-policy-v2.md", "file could not be read: Permission denied"
    )


def test_duplicate_revision_in_directory_is_rejected(factory, guides):
    shutil.copy(guides / "current" / "after-hours-support.md", guides / "current" / "after-hours-copy.md")

    with pytest.raises(GuideImportError, match="duplicate revision GUIDE-103 version 1.0"):
        run_import(factory, guides)
    assert revisions(factory) == []


def test_two_published_revisions_starting_the_same_day_are_rejected(factory, guides):
    write_guide(guides, "current/loan-v2-1.md", VALID.replace("GUIDE-900", "GUIDE-101")
                .replace('"1.0"', '"2.1"').replace("2026-10-01", "2026-11-16"))

    with pytest.raises(GuideImportError, match="two published revisions of GUIDE-101 start on 2026-11-16"):
        run_import(factory, guides)
    assert revisions(factory) == []


def test_clash_with_an_already_imported_revision_is_rejected(factory, guides, tmp_path):
    run_import(factory, guides)
    later = tmp_path / "later"
    write_guide(later, "current/loan-v2-1.md", VALID.replace("GUIDE-900", "GUIDE-101")
                .replace('"1.0"', '"2.1"').replace("2026-10-01", "2026-11-16"))

    with pytest.raises(GuideImportError, match="two published revisions of GUIDE-101"):
        run_import(factory, later)
    assert len(revisions(factory)) == 8


def test_later_published_revision_is_added_without_removing_earlier_ones(factory, guides):
    run_import(factory, guides)
    write_guide(guides, "current/loan-device-policy-v4.md", VALID.replace("GUIDE-900", "GUIDE-101")
                .replace('"1.0"', '"4.0"').replace("2026-10-01", "2027-01-01"))

    result = run_import(factory, guides)

    assert (result.created, result.unchanged) == (1, 8)
    versions = [row[1] for row in revisions(factory) if row[0] == "GUIDE-101"]
    assert versions == ["1.0", "2.0", "3.0", "4.0"]


def test_unresolved_internal_link_is_a_warning_not_an_error(factory, guides):
    write_guide(guides, "current/zz-links.md", VALID,
                "# Links\n\nSee the [missing guide](missing.md) and [Google](https://google.com).\n")

    result = run_import(factory, guides)

    assert result.created == 9
    assert result.warnings == ["current/zz-links.md: link to missing.md matches no imported guide"]


def test_imported_links_resolve_through_the_api_without_source_files(factory, guides, monkeypatch):
    run_import(factory, guides)
    shutil.rmtree(guides)  # content and links must not depend on the source directory

    def session_override():
        with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    monkeypatch.setitem(app.dependency_overrides, guide_reference_date, lambda: date(2026, 11, 20))
    with TestClient(app) as client:
        loan = client.get(f"{GUIDES_URL}/GUIDE-101").json()
        checklist = client.get(f"{GUIDES_URL}/GUIDE-104").json()
        troubleshooting = client.get(f"{GUIDES_URL}/GUIDE-102").json()
        listed = client.get(GUIDES_URL).json()

    assert loan["version"] == "2.0"
    assert f"[after-hours procedure]({GUIDES_URL}/GUIDE-103)" in loan["markdown_body"]
    assert f"[loan device policy]({GUIDES_URL}/GUIDE-101)" in checklist["markdown_body"]
    assert f"[loan device policy]({GUIDES_URL}/GUIDE-101)" in troubleshooting["markdown_body"]
    assert listed["total"] == 6


class _KeepOpenEngine:
    def dispose(self) -> None:
        pass


def test_command_reports_counts_warnings_and_errors(factory, guides, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)
    write_guide(guides, "current/zz-links.md", VALID, "[gone](gone.md)\n")

    assert command.main([str(guides)]) == 0
    output = capsys.readouterr()
    assert "9 created, 0 updated, 0 unchanged" in output.out
    assert "Warning: current/zz-links.md: link to gone.md" in output.err

    write_guide(guides, "current/zz-broken.md", VALID.replace("status: published", "status: live"))
    assert command.main([str(guides)]) == 1
    assert "current/zz-broken.md: status must be one of" in capsys.readouterr().err
    assert len(revisions(factory)) == 9


def test_command_reports_missing_directory(factory, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(command, "get_session_factory", lambda: factory)
    monkeypatch.setattr(command, "get_engine", _KeepOpenEngine)

    assert command.main([str(tmp_path / "nope")]) == 1
    assert "directory not found" in capsys.readouterr().err
