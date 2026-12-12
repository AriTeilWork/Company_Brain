import re
from calendar import month_name
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import zip_longest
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
from models.support_ticket import SupportTicket
from services.agreement_service import find_applicable_agreements
from services.customer_service import get_customer
from services.device_service import get_device
from services.guide_service import current_guide_revisions, guide_reference_date
from services.operational_evidence import (
    find_handover,
    find_inventory_observations,
    handover_text,
    helsinki_timestamp,
    inventory_text,
    operational_source_url,
)
from services.ticket_service import get_ticket

GUIDE_LIMIT = 6
AGREEMENT_LIMIT = 2
LOAN_SEARCH_TERMS = '"loan laptop" OR "loan device" OR "loan unit"'
AFTER_HOURS_SEARCH_TERMS = '"after-hours" OR "duty technician" OR "duty queue"'

_DEVICE_ID = re.compile(r"(?<![\w-])LT-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
_CUSTOMER_ID = re.compile(r"(?<![\w-])CUST-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
_TICKET_ID = re.compile(r"(?<![\w-])HD-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
_LOAN_DEVICE_ID = re.compile(r"(?<![\w-])LOAN-\d+(?![\w-])", re.IGNORECASE | re.ASCII)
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
_INVENTORY = re.compile(r"\b(?:inventory|stock)\b", re.IGNORECASE)
_AVAILABILITY = re.compile(r"\b(?:availability|available|reservation|reserved)\b", re.IGNORECASE)
_HANDOVER = re.compile(r"\b(?:hand[ -]?over|duty notes?)\b", re.IGNORECASE)
_FULFILMENT = re.compile(r"\b(?:pick[ -]?up|suitable unit|assign\w*|confirm\w*|reserv\w*)\b", re.IGNORECASE)
_TICKET_STATUS = re.compile(
    r"\b(?:status|is\s+(?:(?:the\s+)?(?:support\s+)?ticket\s+)?(?:still\s+|already\s+)?(?:open|resolved|closed))\b",
    re.IGNORECASE,
)
_TICKET_RESOLUTION = re.compile(
    r"\b(?:resolution|how\b.*\b(?:resolved?|fix(?:ed)?|solved?)|what\s+(?:resolved|fixed|solved))\b",
    re.IGNORECASE,
)
_CURRENT_STATUS = re.compile(r"\b(?:current|currently|now|today)\b", re.IGNORECASE)
_TICKET_UPDATE = re.compile(r"\b(?:what happened|what(?:'s| is) next|next steps?)\b", re.IGNORECASE)
_POLICY = re.compile(r"\b(?:policy|eligib\w*|entitle\w*|cover\w*)\b", re.IGNORECASE)
_TICKET_TOPICS = {"ticket_status", "ticket_resolution"}
_RECORD_TOPICS = {"inventory", "handover"} | _TICKET_TOPICS


@dataclass(frozen=True)
class RecordReference:
    kind: Literal["device", "customer", "agreement", "ticket"]
    record_id: str
    source_url: str


@dataclass(frozen=True)
class EvidencePassage:
    kind: Literal["guide", "agreement", "inventory", "handover", "ticket"]
    passage_id: str
    source_id: str
    source_url: str
    text: str
    score: float
    version: str | None = None
    heading: str | None = None
    heading_anchor: str | None = None
    page_number: int | None = None
    source_timestamp: str | None = None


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
    status_only: bool = False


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
            dates.add(_helsinki_date(datetime.fromisoformat(iso.upper())))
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
        ids.discard(provided.upper())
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
    elif device_id is not None:
        issues.append(EvidenceIssue("unknown_device_id", (device_id,)))

    if customer is None and customer_id:
        customer = get_customer(session, customer_id)
    if customer:
        customer_url = f"/api/v1/customers/{quote(customer.customer_id, safe='')}"
        records.append(RecordReference("customer", customer.customer_id, customer_url))
        return records, issues, customer.customer_id
    if customer_id is not None:
        issues.append(EvidenceIssue("unknown_customer_id", (customer_id,)))
    return records, issues, None


def _ticket_source_url(ticket_id: str) -> str:
    return f"/api/v1/tickets/{quote(ticket_id, safe='')}"


def _resolve_ticket(
    session: Session, ticket_id: str, records: list[RecordReference], issues: list[EvidenceIssue]
) -> SupportTicket | None:
    ticket = get_ticket(session, ticket_id)
    if ticket is None:
        issues.append(EvidenceIssue("unknown_ticket_id", (ticket_id,)))
        return None
    records.append(RecordReference("ticket", ticket_id, _ticket_source_url(ticket_id)))
    identifiers = {"device": ticket.device_id, "customer": ticket.customer_id}
    for record in records:
        if record.kind in identifiers and identifiers[record.kind] != record.record_id:
            issues.append(EvidenceIssue(f"ticket_{record.kind}_mismatch", (ticket_id, record.record_id)))
    return ticket


def _search_parts(question: str, customer_context: bool, ticket_context: bool) -> list[_SearchPart]:
    for pattern in (_TICKET_ID, _DEVICE_ID, _CUSTOMER_ID, _INCIDENT_DATE):
        question = pattern.sub(" ", question)
    sentences = re.findall(r"[^.!?;\n]+[.!?;\n]?", question)
    questions = [sentence for sentence in sentences if sentence.endswith("?")]
    topics: dict[str, bool] = {}
    other_terms: list[str] = []
    for sentence in questions or sentences:
        for clause in _SUBQUESTION.split(sentence):
            clause = clause.strip(" \t\r\n.!?;,")
            if not clause:
                continue
            loan = bool(_LOAN.search(clause)) or clause.lower() in ("loan", "loans")
            after_hours = bool(_AFTER_HOURS.search(clause) and _SUPPORT.search(clause))
            agreement = bool(_AGREEMENT.search(clause))
            policy = bool(agreement or after_hours or _POLICY.search(clause))
            fulfilment = ticket_context and bool(_FULFILMENT.search(clause)) and not policy
            inventory = bool(_LOAN_DEVICE_ID.search(clause) or _INVENTORY.search(clause) or fulfilment
                             or (loan and not policy and _AVAILABILITY.search(clause)))
            handover = bool(_HANDOVER.search(clause) or fulfilment or (ticket_context and _TICKET_UPDATE.search(clause)))
            asks_status = ticket_context and bool(_TICKET_STATUS.search(clause))
            ticket_status = asks_status and not (inventory or handover or policy)
            ticket_resolution = ticket_context and bool(_TICKET_RESOLUTION.search(clause))
            if ticket_status:
                topics["ticket_status"] = False
            if ticket_resolution:
                topics["ticket_resolution"] = False
            if inventory:
                topics["inventory"] = False
            if handover or (asks_status and not ticket_status):
                topics["handover"] = False
            if (inventory or handover or ticket_status or ticket_resolution) and not policy:
                continue
            if loan:
                topics["loan"] = topics.get("loan", False) or customer_context or agreement
            if after_hours:
                topics["after_hours"] = topics.get("after_hours", False) or (agreement and not loan)
            if not loan and not after_hours:
                other_terms.append(clause)
    search_terms = {"loan": LOAN_SEARCH_TERMS, "after_hours": AFTER_HOURS_SEARCH_TERMS}
    parts = [_SearchPart(topic, search_terms.get(topic, ""), requires_agreement) for topic, requires_agreement in topics.items()]
    if other_terms:
        terms = " ".join(other_terms)
        parts.append(_SearchPart("question", terms, bool(_AGREEMENT.search(terms))))
    return parts


def guide_passage_matches(query, reference_date: date):
    guide = SupportGuideRevision
    revision = current_guide_revisions(reference_date).with_only_columns(guide.guide_id, guide.version).subquery()
    vector = GUIDE_PASSAGE_SEARCH_VECTOR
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


def _record_passages(
    session: Session, topics: set[str], ticket: SupportTicket | None, day: date | None, loan_device_id: str | None
) -> dict[str, list[EvidencePassage]]:
    matches: dict[str, list[EvidencePassage]] = {topic: [] for topic in topics}
    ticket_topics = topics & _TICKET_TOPICS
    if ticket is not None and ticket_topics:
        facts = []
        if "ticket_status" in ticket_topics:
            facts.append(f"Ticket {ticket.ticket_id} has status {ticket.status}.")
        if "ticket_resolution" in ticket_topics:
            facts.append(
                f"Recorded resolution for ticket {ticket.ticket_id}: {ticket.resolution}"
                if ticket.resolution is not None
                else f"No resolution is recorded for ticket {ticket.ticket_id}."
            )
        passage = EvidencePassage(
            "ticket", f"ticket:{quote(ticket.ticket_id, safe='')}", ticket.ticket_id,
            _ticket_source_url(ticket.ticket_id), " ".join(facts), 1.0,
        )
        for topic in ticket_topics:
            matches[topic].append(passage)
    handover = find_handover(session, ticket.ticket_id, day) if ticket and "handover" in topics else None
    if handover is not None:
        timestamp = handover.handed_over_at.astimezone(UTC)
        matches["handover"].append(EvidencePassage(
            "handover", f"handover:{handover.ticket_id}:{timestamp.isoformat()}", handover.ticket_id,
            operational_source_url("shift-handovers", handover.ticket_id, timestamp), handover_text(handover), 1.0,
            source_timestamp=helsinki_timestamp(timestamp),
        ))
    if "inventory" in topics:
        inventory_day = day
        if inventory_day is None and ticket is not None:
            inventory_day = _helsinki_date(handover.handed_over_at if handover else ticket.opened_at)
        observations = find_inventory_observations(
            session, inventory_day, loan_device_id, at_or_before=handover.handed_over_at if handover else None
        )
        for row in observations:
            timestamp = row.observed_at.astimezone(UTC)
            matches["inventory"].append(EvidencePassage(
                "inventory", f"inventory:{row.loan_device_id}:{timestamp.isoformat()}", row.loan_device_id,
                operational_source_url("loan-inventory", row.loan_device_id, timestamp), inventory_text(row), 1.0,
                source_timestamp=helsinki_timestamp(timestamp),
            ))
    return matches


def _select_passages(groups: Iterable[list[EvidencePassage]], limit: int) -> list[EvidencePassage]:
    if limit <= 0:
        return []
    selected: dict[str, EvidencePassage] = {}
    for row in zip_longest(*groups):
        for passage in row:
            if passage is not None:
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
    ticket_id: str | None = None,
    incident_at: date | datetime | None = None,
    guide_date: date | None = None,
) -> EvidenceResult:
    today = guide_reference_date()
    guide_date = guide_date or today
    records, issues, resolved_customer = _resolve_identifiers(session, question, device_id, customer_id)
    ticket_context = ticket_id is not None or bool(_TICKET_ID.search(question))
    ticket_id = _explicit_id(question, ticket_id, _TICKET_ID, "ticket", issues)
    ticket = _resolve_ticket(session, ticket_id, records, issues) if ticket_id is not None else None
    customer_context = bool(records or issues)
    try:
        requested_day = _helsinki_date(incident_at) if incident_at is not None else _question_date(question)
    except ValueError:
        return EvidenceResult("insufficient_evidence", tuple(records), (), (*issues, EvidenceIssue("invalid_incident_date")))

    parts = _search_parts(question, customer_context, ticket_context)
    policy_parts = [part for part in parts if part.name not in _RECORD_TOPICS]
    record_topics = {part.name for part in parts} & _RECORD_TOPICS
    loan_device_id = (
        _explicit_id(question, None, _LOAN_DEVICE_ID, "loan_device", issues)
        if record_topics & {"inventory", "handover"} else None
    )
    if "handover" in record_topics and not ticket_context:
        issues.append(EvidenceIssue("ticket_required"))
    # The current ticket record cannot verify when its status or resolution changed.
    if requested_day is not None and requested_day != today and not _CURRENT_STATUS.search(question):
        record_topics.difference_update(_TICKET_TOPICS)
    identifiers_resolved = not issues
    record_matches = (
        _record_passages(session, record_topics, ticket, requested_day, loan_device_id)
        if identifiers_resolved and record_topics else {}
    )

    agreement_id = None
    if ticket is not None and policy_parts and resolved_customer is None and identifiers_resolved:
        resolved_customer = ticket.customer_id
        customer_url = f"/api/v1/customers/{quote(resolved_customer, safe='')}"
        records.append(RecordReference("customer", resolved_customer, customer_url))
    if policy_parts and identifiers_resolved and resolved_customer:
        incident_date = requested_day or (_helsinki_date(ticket.opened_at) if ticket else today)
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
    for part in policy_parts:
        query = part.tsquery()
        guide_matches[part.name] = [
            _guide_evidence(passage, score)
            for passage, score in session.execute(guide_passage_matches(query, guide_date))
        ]
        if agreement_id:
            agreement_matches[part.name] = [
                _agreement_evidence(passage, score)
                for passage, score in session.execute(agreement_passage_matches(query, agreement_id))
            ]

    agreement_order = sorted(policy_parts, key=lambda part: not part.requires_agreement)
    pdfs = _select_passages(
        (agreement_matches[part.name] for part in agreement_order if part.name in agreement_matches),
        AGREEMENT_LIMIT,
    )
    record_passages = list({
        passage.passage_id: passage for part in parts for passage in record_matches.get(part.name, ())
    }.values())
    remaining = GUIDE_LIMIT + AGREEMENT_LIMIT - len(pdfs) - len(record_passages)
    guides = _select_passages(guide_matches.values(), min(GUIDE_LIMIT, remaining))
    passages = (*pdfs, *record_passages, *guides)
    selected = {passage.passage_id for passage in passages}
    uncovered = []
    for part in parts:
        candidates = agreement_matches.get(part.name, [])
        if not part.requires_agreement:
            candidates = candidates + guide_matches.get(part.name, []) + record_matches.get(part.name, [])
        if selected.isdisjoint(passage.passage_id for passage in candidates):
            uncovered.append(part.name)
    if not parts or uncovered:
        issues.append(EvidenceIssue("insufficient_evidence", tuple(uncovered)))
    status = "found" if identifiers_resolved and parts and not uncovered else "insufficient_evidence"
    status_only = len(parts) == 1 and parts[0].name == "ticket_status"
    return EvidenceResult(status, tuple(records), passages, tuple(issues), status_only=status_only)
