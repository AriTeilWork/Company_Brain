import pytest
from pypdf import PageObject
from pypdf.errors import DependencyError

from services.passage_extraction import (
    AgreementExtraction,
    GuideSection,
    extract_agreement_passages,
    split_guide_passages,
)


def test_guide_sections_keep_visible_headings_preamble_and_fenced_code():
    sections = split_guide_passages(
        "Check these rules first.\n\n"
        "## Pickup &amp; `Return`\n\n"
        "The pickup point is **Office B**.\n\n"
        "```markdown\n## This is an example, not a heading\n```\n\n"
        "Pickup &amp; Return\n"
        "------------------\n\n"
        "Follow the [after-hours procedure](after-hours-support.md).\n"
    )

    assert sections == [
        GuideSection(None, None, "Check these rules first."),
        GuideSection(
            "Pickup & Return",
            "pickup-return",
            "The pickup point is Office B.\n\n## This is an example, not a heading",
        ),
        GuideSection("Pickup & Return", "pickup-return-2", "Follow the after-hours procedure."),
    ]


def test_heading_anchors_decode_only_complete_markdown_entities():
    sections = split_guide_passages(
        "## Send &copy to legal\n\n"
        "## Review &notit; and `&amp;`\n\n"
        "## Use &copy; and &#65; and &#x42; and &#00000065; and &#x0000042;\n"
    )

    assert [(section.heading, section.heading_anchor) for section in sections] == [
        ("Send &copy to legal", "send-copy-to-legal"),
        ("Review &notit; and &amp;", "review-notit-and-amp"),
        ("Use © and A and B and &#00000065; and &#x0000042;", "use-and-a-and-b-and-00000065-and-x0000042"),
    ]


def test_heading_anchors_skip_suffixes_that_are_already_used():
    sections = split_guide_passages("## Setup\n\n## Setup-2\n\n## Setup\n\n## Setup-3\n\n## Setup")

    assert [section.heading_anchor for section in sections] == [
        "setup",
        "setup-2",
        "setup-4",
        "setup-3",
        "setup-5",
    ]


def test_pdf_keeps_the_original_page_numbers_when_some_pages_have_no_text(make_pdf):
    assert extract_agreement_passages(make_pdf(None, "Loan laptop coverage")) == AgreementExtraction(
        [(2, "Loan laptop coverage")], "partial", ["PDF page 1 has no extractable text"]
    )


def test_pdf_normalizes_unindexable_characters_and_keeps_readable_text(make_pdf, monkeypatch):
    text = iter(("\udfff\x00\ud800", "Loan\x00laptop\ud800coverage \U0001f600"))
    monkeypatch.setattr(PageObject, "extract_text", lambda _: next(text))

    result = extract_agreement_passages(make_pdf(None, None))

    assert result == AgreementExtraction(
        [(2, "Loan laptop coverage \U0001f600")],
        "partial",
        ["PDF page 1 has no extractable text"],
    )


@pytest.mark.parametrize("error_type", [AssertionError, DependencyError])
def test_pdf_keeps_readable_pages_when_page_decoding_raises(make_pdf, monkeypatch, error_type):
    original_extract = PageObject.extract_text

    def extract(page):
        text = original_extract(page)
        if text == "Unreadable page":
            raise error_type("could not decode the page stream")
        return text

    monkeypatch.setattr(PageObject, "extract_text", extract)
    assert extract_agreement_passages(
        make_pdf("Unreadable page", "Loan laptop coverage")
    ) == AgreementExtraction(
        [(2, "Loan laptop coverage")],
        "partial",
        ["PDF page 1 could not be read for text extraction"],
    )


def test_pdf_without_text_and_password_protected_pdf_are_unavailable(make_pdf):
    assert extract_agreement_passages(make_pdf(None)) == AgreementExtraction(
        [], "unavailable", ["PDF page 1 has no extractable text"]
    )
    protected_pdf = make_pdf("Loan laptop coverage", password="test")
    assert extract_agreement_passages(protected_pdf) == AgreementExtraction(
        [], "unavailable", ["PDF text extraction requires a password"]
    )
