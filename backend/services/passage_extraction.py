import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from html import unescape
from html.entities import html5
from io import BytesIO
from unicodedata import category

from mistune import create_markdown
from pypdf import PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError, PyPdfError

_MARKDOWN_AST = create_markdown(renderer=None, plugins=["table", "strikethrough", "task_lists"])
_BLOCK_CONTAINERS = {"block_quote", "list", "list_item", "task_list_item", "table", "table_body"}
_PDF_ERRORS = (
    PyPdfError,
    DependencyError,
    AssertionError,
    IndexError,
    KeyError,
    NotImplementedError,
    TypeError,
    ValueError,
)
_UNINDEXABLE_PDF_TEXT = re.compile(r"[\x00\ud800-\udfff]+")
_MAX_PDF_PAGE_TEXT_LENGTH = 64_000
_MARKDOWN_ENTITY = re.compile(
    r"&(#(?:[0-9]{1,7}|[xX][0-9A-Fa-f]{1,6});|[A-Za-z][A-Za-z0-9]{1,31};)"
)


@dataclass(frozen=True)
class GuideSection:
    heading: str | None
    heading_anchor: str | None
    text: str


@dataclass(frozen=True)
class AgreementExtraction:
    pages: list[tuple[int, str]]
    status: str
    warnings: list[str]


def _blocks(tokens: list[dict]) -> Iterator[dict]:
    for token in tokens:
        if token["type"] in _BLOCK_CONTAINERS:
            yield from _blocks(token.get("children", []))
        else:
            yield token


def _decode_entity(match: re.Match[str]) -> str:
    reference = match[1]
    if reference.startswith("#"):
        return unescape(match[0])
    return html5.get(reference, match[0])


def _inline_text(tokens: list[dict]) -> str:
    parts = []
    for token in tokens:
        kind = token["type"]
        if kind == "text":
            parts.append(_MARKDOWN_ENTITY.sub(_decode_entity, token["raw"]))
        elif kind == "codespan":
            parts.append(token["raw"])
        elif kind in {"softbreak", "linebreak"}:
            parts.append("\n")
        elif "children" in token:
            parts.append(_inline_text(token["children"]))
    return "".join(parts)


def _block_text(token: dict) -> str:
    kind = token["type"]
    if kind == "block_code":
        return token["raw"]
    children = token.get("children", [])
    if kind in {"table_head", "table_row"}:
        return " | ".join(_inline_text(cell.get("children", [])) for cell in children)
    return _inline_text(children)


def _heading_slug(heading: str) -> str:
    slug: list[str] = []
    pending_dash = False
    for character in heading.lower():
        character_category = category(character)
        if character_category.startswith("L") or character_category == "Nd" or character == "-":
            if pending_dash and slug and slug[-1] != "-":
                slug.append("-")
            slug.append(character)
            pending_dash = False
        else:
            pending_dash = True
    return "".join(slug).strip("-")


def split_guide_passages(markdown: str) -> list[GuideSection]:
    section_blocks: list[tuple[str | None, list[str]]] = [(None, [])]
    for token in _blocks(_MARKDOWN_AST(markdown)):
        text = _block_text(token).replace("\x00", " ").strip()
        if token["type"] == "heading":
            section_blocks.append((text.replace("\n", " ") or None, []))
        elif text:
            section_blocks[-1][1].append(text)

    sections = []
    slug_counts: Counter[str] = Counter()
    used_anchors: set[str] = set()
    colliding_sections: list[tuple[int, str]] = []

    for heading, blocks in section_blocks:
        section_text = "\n\n".join(blocks) or heading
        if not section_text:
            continue
        slug = _heading_slug(heading or "")
        anchor = None
        if slug:
            slug_counts[slug] += 1
            count = slug_counts[slug]
            candidate = slug if count == 1 else f"{slug}-{count}"
            if candidate in used_anchors:
                colliding_sections.append((len(sections), slug))
            else:
                anchor = candidate
                used_anchors.add(anchor)
        sections.append(GuideSection(heading, anchor, section_text))

    for position, slug in colliding_sections:
        count = slug_counts[slug] + 1
        while f"{slug}-{count}" in used_anchors:
            count += 1
        slug_counts[slug] = count
        anchor = f"{slug}-{count}"
        used_anchors.add(anchor)
        sections[position] = replace(sections[position], heading_anchor=anchor)
    return sections


def extract_agreement_passages(content: bytes) -> AgreementExtraction:
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        page_count = len(reader.pages)
    except FileNotDecryptedError:
        return AgreementExtraction([], "unavailable", ["PDF text extraction requires a password"])
    except _PDF_ERRORS:
        return AgreementExtraction([], "unavailable", ["PDF could not be read for text extraction"])

    pages = []
    warnings = []
    for index in range(page_count):
        page_number = index + 1
        try:
            extracted = reader.pages[index].extract_text() or ""
        except _PDF_ERRORS:
            warnings.append(f"PDF page {page_number} could not be read for text extraction")
            continue
        text = _UNINDEXABLE_PDF_TEXT.sub(" ", extracted).strip()
        if not text:
            warnings.append(f"PDF page {page_number} has no extractable text")
            continue
        if len(text) > _MAX_PDF_PAGE_TEXT_LENGTH:
            text = text[:_MAX_PDF_PAGE_TEXT_LENGTH].rstrip()
            warnings.append(
                f"PDF page {page_number} searchable text was limited to "
                f"{_MAX_PDF_PAGE_TEXT_LENGTH:,} characters"
            )
        pages.append((page_number, text))

    if not pages:
        return AgreementExtraction([], "unavailable", warnings or ["PDF has no extractable text"])
    return AgreementExtraction(pages, "partial" if warnings else "available", warnings)
