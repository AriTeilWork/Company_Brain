"""Select citable evidence for an Ask question using PostgreSQL text search."""

import re
from calendar import month_name
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import plainto_tsquery, websearch_to_tsquery
from sqlalchemy.orm import Session, aliased

from models.source_passage import (
    AGREEMENT_PASSAGE_SEARCH_VECTOR,
    GUIDE_PASSAGE_SEARCH_VECTOR,
    PASSAGE_SEARCH_CONFIG,
    AgreementPassage,
    GuidePassage,
)
from models.support_guide import SupportGuideRevision
from services.agreement_service import find_applicable_agreements
from services.customer_service import get_customer
from services.device_service import get_device
from services.guide_service import current_guide_revisions, guide_reference_date

GUIDE_LIMIT = 6
AGREEMENT_LIMIT = 2
LOAN_SEARCH_TERMS = '"loan laptop" OR "loan device" OR "loan unit"'
# In the English dictionary, the unhyphenated phrase "after hours" reduces to "hour".
AFTER_HOURS_SEARCH_TERMS = '"after-hours" OR "duty technician" OR "duty queue"'

_DEVICE_ID = re.compile(r"(?<![\w-])LT-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
_CUSTOMER_ID = re.compile(r"(?<![\w-])CUST-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
_MONTHS = {name.lower(): number for number, name in enumerate(month_name) if name}
_INCIDENT_DATE = re.compile(
    r"\b(?P<iso>\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?)\b"
    rf"|\b(?P<day>\d{{1,2}}) (?P<month>{'|'.join(_MONTHS)}) (?P<year>\d{{4}})\b",
    re.IGNORECASE | re.ASCII,
)
_SUBQUESTION = re.compile(r"\band\s+(?=(?:who|when|where|why|what|which|how|can|does|is)\b)", re.IGNORECASE)
_LOAN = re.compile(
    r"\b(?:loan(?:[ -](?:laptops?|devices?|units?|policy|coverage)|ers?)|borrow(?:ing)? (?:a )?(?:laptop|device))\b",
    re.IGNORECASE,
)
_AFTER_HOURS = re.compile(
    r"\b(?:after[ -]hours|outside (?:business|office|working) hours|evening|duty (?:technician|queue))\b",
    re.IGNORECASE,
)
_SUPPORT = re.compile(r"\b(?:support|handles?|duty|contact|call|escalate|procedure|coverage)\b", re.IGNORECASE)
_AGREEMENT = re.compile(r"\b(?:agreement|contract|support plan)\b", re.IGNORECASE)


@dataclass(frozen=True)
class RecordReference:
    kind: Literal["device", "customer", "agreement"]
    record_id: str
    source_url: str


@dataclass(frozen=True)
class EvidencePassage:
    kind: Literal["guide", "agreement"]
    passage_id: str
    source_id: str
    source_url: str
    text: str
    score: float
    version: str | None = None
    heading: str | None = None
    heading_anchor: str | None = None
    page_number: int | None = None


@dataclass(frozen=True)
class EvidenceIssue:
    code: str
    references: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvidenceResult:
    status: Literal["found", "insufficient_evidence"]
    records: tuple[RecordReference, ...]
    passages: tuple[EvidencePassage, ...]
    issues: tuple[EvidenceIssue, ...]


@dataclass(frozen=True)
class _SearchPart:
    name: str
    terms: str
    requires_agreement: bool = False

    def tsquery(self):
        if self.name == "question":
            return plainto_tsquery(PASSAGE_SEARCH_CONFIG, self.terms)
        return websearch_to_tsquery(PASSAGE_SEARCH_CONFIG, self.terms)


def _helsinki_date(value: date | datetime) -> date:
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is not None:
        value = value.astimezone(ZoneInfo("Europe/Helsinki"))
    return value.date()


def _question_date(question: str) -> date | None:
    dates = set()
    for match in _INCIDENT_DATE.finditer(question):
        if iso := match["iso"]:
            value = datetime.fromisoformat(iso.upper()) if "T" in iso.upper() else date.fromisoformat(iso)
            dates.add(_helsinki_date(value))
        else:
            dates.add(date(int(match["year"]), _MONTHS[match["month"].lower()], int(match["day"])))
    if len(dates) > 1:
        raise ValueError("The question contains multiple incident dates.")
    return next(iter(dates), None)


def _explicit_id(
    question: str, provided: str | None, pattern: re.Pattern[str], kind: str, issues: list[EvidenceIssue]
) -> str | None:
    ids = {match.group().upper() for match in pattern.finditer(question)}
    if provided is not None:
        ids = {provided if identifier == provided.upper() else identifier for identifier in ids}
        ids.add(provided)
    if len(ids) > 1:
        issues.append(EvidenceIssue(f"ambiguous_{kind}_id", tuple(sorted(ids))))
        return None
    return next(iter(ids), None)


def _resolve_identifiers(
    session: Session, question: str, device_id: str | None, customer_id: str | None
) -> tuple[list[RecordReference], list[EvidenceIssue], str | None]:
    issues: list[EvidenceIssue] = []
    records: list[RecordReference] = []
    device_id = _explicit_id(question, device_id, _DEVICE_ID, "device", issues)
    customer_id = _explicit_id(question, customer_id, _CUSTOMER_ID, "customer", issues)

    customer = None
    device_result = get_device(session, device_id) if device_id else None
    if device_result:
        device, device_owner = device_result
        device_url = f"/api/v1/devices/{quote(device.device_id, safe='')}"
        records.append(RecordReference("device", device.device_id, device_url))
        if customer_id and customer_id != device.customer_id:
            issues.append(EvidenceIssue("device_customer_mismatch", (device.device_id, customer_id)))
        else:
            customer = device_owner
            customer_id = device_owner.customer_id
    elif device_id is not None:
        issues.append(EvidenceIssue("unknown_device_id", (device_id,)))

    if customer is None and customer_id:
        customer = get_customer(session, customer_id)
    if customer:
        customer_url = f"/api/v1/customers/{quote(customer.customer_id, safe='')}"
        records.append(RecordReference("customer", customer.customer_id, customer_url))
    elif customer_id is not None:
        issues.append(EvidenceIssue("unknown_customer_id", (customer_id,)))
    return records, issues, customer_id if customer else None


def _search_parts(question: str, customer_context: bool) -> list[_SearchPart]:
    question = _INCIDENT_DATE.sub(" ", _CUSTOMER_ID.sub(" ", _DEVICE_ID.sub(" ", question)))
    sentences = re.findall(r"[^.!?;\n]+[.!?;\n]?", question)
    questions = [sentence for sentence in sentences if sentence.endswith("?")]
    topics: dict[str, bool] = {}
    other_terms: list[str] = []
    for sentence in questions or sentences:
        for clause in _SUBQUESTION.split(sentence):
            loan = bool(_LOAN.search(clause)) or clause.strip(" \t\r\n.!?;,").lower() in ("loan", "loans")
            after_hours = bool(_AFTER_HOURS.search(clause) and _SUPPORT.search(clause))
            agreement = bool(_AGREEMENT.search(clause))
            if loan:
                topics["loan"] = topics.get("loan", False) or customer_context or agreement
            if after_hours:
                topics["after_hours"] = topics.get("after_hours", False) or (agreement and not loan)
            if not (loan or after_hours) and clause.strip(" \t\r\n.!?;,"):
                other_terms.append(clause)
    search_terms = {"loan": LOAN_SEARCH_TERMS, "after_hours": AFTER_HOURS_SEARCH_TERMS}
    parts = [_SearchPart(topic, search_terms[topic], requires_agreement) for topic, requires_agreement in topics.items()]
    if other_terms:
        terms = " ".join(other_terms)
        parts.append(_SearchPart("question", terms, bool(_AGREEMENT.search(terms))))
    return parts


def guide_passage_matches(query, reference_date: date):
    guide = SupportGuideRevision
    revision = current_guide_revisions(reference_date).with_only_columns(guide.guide_id, guide.version).subquery()
    vector = GUIDE_PASSAGE_SEARCH_VECTOR
    # Keep the text search independent of the revision join. A revision with many
    # sections can otherwise lead to repeated text filtering via the primary key.
    matches = (
        select(GuidePassage)
        .where(vector.bool_op("@@")(query), GuidePassage.text.is_distinct_from(GuidePassage.heading))
        .cte("matching_guide_passages")
        .prefix_with("MATERIALIZED", dialect="postgresql")
    )
    passage = aliased(GuidePassage, matches)
    rank = func.ts_rank_cd(vector, query, 1).label("score")
    return (
        select(passage, rank)
        .join(revision, (passage.guide_id == revision.c.guide_id) & (passage.version == revision.c.version))
        .order_by(rank.desc(), passage.guide_id, passage.version, passage.position)
        .limit(GUIDE_LIMIT)
    )


def agreement_passage_matches(query, agreement_id: str):
    passage = AgreementPassage
    vector = AGREEMENT_PASSAGE_SEARCH_VECTOR
    rank = func.ts_rank_cd(vector, query, 1).label("score")
    return (
        select(passage, rank)
        .where(passage.agreement_id == agreement_id, vector.bool_op("@@")(query))
        .order_by(rank.desc(), passage.page_number)
        .limit(AGREEMENT_LIMIT)
    )


def _guide_evidence(passage: GuidePassage, score: float) -> EvidencePassage:
    return EvidencePassage(
        "guide", f"guide:{quote(passage.guide_id, safe='')}:{quote(passage.version, safe='')}:{passage.position}",
        passage.guide_id, passage.source_url, passage.text, score,
        version=passage.version, heading=passage.heading, heading_anchor=passage.heading_anchor,
    )


def _agreement_evidence(passage: AgreementPassage, score: float) -> EvidencePassage:
    return EvidencePassage(
        "agreement", f"agreement:{quote(passage.agreement_id, safe='')}:{passage.page_number}",
        passage.agreement_id, f"{passage.source_url}#page={passage.page_number}", passage.text, score,
        page_number=passage.page_number,
    )


def _select_passages(groups: dict[str, list[EvidencePassage]], limit: int) -> list[EvidencePassage]:
    selected = {}
    for position in range(limit):
        for passages in groups.values():
            if position < len(passages):
                passage = passages[position]
                selected.setdefault(passage.passage_id, passage)
                if len(selected) == limit:
                    return list(selected.values())
    return list(selected.values())


def retrieve_evidence(
    session: Session,
    question: str,
    *,
    device_id: str | None = None,
    customer_id: str | None = None,
    incident_at: date | datetime | None = None,
    guide_date: date | None = None,
) -> EvidenceResult:
    """Return current guides and, for a resolved customer, the incident-date agreement evidence."""
    today = guide_reference_date()
    records, issues, resolved_customer = _resolve_identifiers(session, question, device_id, customer_id)
    customer_context = bool(records or issues)
    try:
        incident_date = _helsinki_date(incident_at) if incident_at is not None else _question_date(question) or today
    except ValueError:
        return EvidenceResult("insufficient_evidence", tuple(records), (), (*issues, EvidenceIssue("invalid_incident_date")))

    parts = _search_parts(question, customer_context)
    identifiers_resolved = not issues
    agreement_id = None
    if identifiers_resolved and resolved_customer:
        agreements = find_applicable_agreements(session, resolved_customer, incident_date)
        if len(agreements) == 1:
            agreement = agreements[0]
            agreement_id = agreement.agreement_id
            agreement_url = f"/api/v1/agreements/{quote(agreement_id, safe='')}/pdf"
            records.append(RecordReference("agreement", agreement_id, agreement_url))
            if agreement.pdf_text_status != "available":
                issues.append(EvidenceIssue(f"agreement_text_{agreement.pdf_text_status}", (agreement_id,)))
        elif agreements:
            issues.append(EvidenceIssue("ambiguous_agreement", tuple(row.agreement_id for row in agreements)))
        else:
            issues.append(EvidenceIssue("missing_agreement", (resolved_customer,)))
    elif not customer_context and any(part.requires_agreement for part in parts):
        issues.append(EvidenceIssue("customer_required"))

    guide_matches: dict[str, list[EvidencePassage]] = {}
    agreement_matches: dict[str, list[EvidencePassage]] = {}
    for part in parts:
        query = part.tsquery()
        guide_matches[part.name] = [
            _guide_evidence(passage, score)
            for passage, score in session.execute(guide_passage_matches(query, guide_date or today))
        ]
        if agreement_id:
            agreement_matches[part.name] = [
                _agreement_evidence(passage, score)
                for passage, score in session.execute(agreement_passage_matches(query, agreement_id))
            ]

    agreement_order = sorted(parts, key=lambda part: not part.requires_agreement)
    pdfs = _select_passages(
        {part.name: agreement_matches[part.name] for part in agreement_order if part.name in agreement_matches},
        AGREEMENT_LIMIT,
    )
    guides = _select_passages(guide_matches, GUIDE_LIMIT)
    selected = {passage.passage_id for passage in (*pdfs, *guides)}
    uncovered = []
    for part in parts:
        candidates = agreement_matches.get(part.name, [])
        if not part.requires_agreement:
            candidates = candidates + guide_matches[part.name]
        if selected.isdisjoint(passage.passage_id for passage in candidates):
            uncovered.append(part.name)
    if not parts or uncovered:
        issues.append(EvidenceIssue("insufficient_evidence", tuple(uncovered)))
    status = "found" if identifiers_resolved and parts and not uncovered else "insufficient_evidence"
    return EvidenceResult(status, tuple(records), (*pdfs, *guides), tuple(issues))
