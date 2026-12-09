from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.v1 import ask
from conftest import WORKER_A, WORKER_B
from core.config import AskSettings
from database.session import get_session
from main import app
from services.evidence_retrieval import EvidenceIssue, EvidencePassage, EvidenceResult


ASK = "/api/v1/ask"
WORKER = "/api/v1/worker/jobs"
PASSAGE = EvidencePassage(
    "guide", "guide:GUIDE-101:2.0:1", "GUIDE-101",
    "/api/v1/guides/GUIDE-101?version=2.0#eligibility",
    "Loan laptop coverage is included.", 1.0,
    version="2.0", heading="Eligibility", heading_anchor="eligibility",
)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: object())
    monkeypatch.setattr(ask, "retrieve_evidence", lambda *args, **kwargs: EvidenceResult("found", (), (PASSAGE,), ()))
    with TestClient(app) as client:
        yield client


def submit(client, question="Can I borrow a laptop?"):
    accepted = client.post(ASK, json={"question": question})
    assert accepted.status_code == 202
    job = accepted.json()
    url = f"{ASK}/{job['job_id']}"
    assert accepted.headers["location"] == url
    assert accepted.headers["cache-control"] == "no-store"
    return url, bearer(job["poll_token"])


def claim(client, worker=WORKER_A):
    return client.post(f"{WORKER}/claim", headers=bearer(worker))


def complete(client, lease, result, worker=WORKER_A):
    return client.post(
        f"{WORKER}/{lease['job_id']}/result", json=result,
        headers={**bearer(worker), "X-Worker-Lease-Token": lease["lease_token"]},
    )


def expire_lease(ask_redis, job_id):
    redis, prefix = ask_redis
    with redis.pipeline() as transaction:
        transaction.hset(f"{prefix}:job:{job_id}", "lease_expires_at", 1)
        transaction.zadd(f"{prefix}:leased", {job_id: 1})
        transaction.execute()


def test_openapi_exposes_all_four_operations(api):
    paths = api.get("/openapi.json").json()["paths"]
    assert paths[ASK]["post"]["responses"].keys() >= {"202", "422", "503"}
    assert paths[f"{ASK}/{{job_id}}"]["get"]["security"] == [{"AskPollToken": []}]
    assert paths[f"{WORKER}/claim"]["post"]["security"] == [{"WorkerToken": []}]
    result = paths[f"{WORKER}/{{job_id}}/result"]["post"]
    assert result["security"] == [{"WorkerToken": []}]
    schema = result["requestBody"]["content"]["application/json"]["schema"]
    assert schema["discriminator"]["propertyName"] == "status"


@pytest.mark.parametrize("enabled", [False, True])
def test_disabled_or_unreachable_queue_does_not_take_down_core_api(api, monkeypatch, enabled):
    settings = AskSettings(enabled=enabled, redis_url="redis://127.0.0.1:1/0", worker_tokens={"a": WORKER_A})
    monkeypatch.setattr(ask, "get_ask_settings", lambda: settings)
    expected = "Ask queue is unavailable" if enabled else "Ask is disabled"
    for response in (
        api.post(ASK, json={"question": "Can I borrow a laptop?"}),
        api.get(f"{ASK}/{uuid4()}", headers=bearer("example")),
        claim(api),
    ):
        assert response.status_code == 503
        assert response.json() == {"detail": expected}
    assert api.get("/api/v1/health").json() == {"status": "healthy"}


def test_poll_is_private_and_only_one_worker_gets_the_lease(api, ask_redis):
    assert api.post(ASK, json={"question": "  "}).status_code == 422
    url, owner = submit(api)
    job_id = url.rsplit("/", 1)[1]
    assert api.get(url).status_code == 401
    assert api.get(url, headers=bearer(WORKER_A)).status_code == 404
    assert api.get(url, headers=owner).json() == {"job_id": job_id, "status": "queued", "attempt": 0}
    assert api.post(f"{WORKER}/claim", headers=owner).status_code == 401
    assert api.post(f"{WORKER}/{job_id}/result", headers=owner, json={}).status_code == 401

    workers = (WORKER_A, WORKER_B)
    barrier = Barrier(len(workers))

    def race(worker):
        barrier.wait(timeout=5)
        return claim(api, worker)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(race, workers))
    assert sorted(response.status_code for response in responses) == [200, 204]
    winner = next(i for i, response in enumerate(responses) if response.status_code == 200)
    lease = responses[winner].json()
    assert set(lease) == {"job_id", "lease_token", "lease_expires_at", "attempt", "question", "evidence"}
    assert lease["job_id"] == job_id
    assert lease["evidence"] == [{"passage_id": PASSAGE.passage_id, "text": PASSAGE.text}]
    assert api.get(url, headers=owner).json()["status"] == "running"

    answer = {"status": "answered", "answer": "Coverage is included.", "cited_passage_ids": [PASSAGE.passage_id]}
    assert complete(api, lease, answer, workers[1 - winner]).status_code == 409
    assert complete(api, lease, {**answer, "cited_passage_ids": ["unknown"]}, workers[winner]).status_code == 422
    assert complete(api, lease, {**answer, "sources": []}, workers[winner]).status_code == 422
    assert complete(api, lease, answer, workers[winner]).status_code == 204
    assert complete(api, lease, answer, workers[winner]).status_code == 409

    other_url, other_owner = submit(api)
    assert api.get(url, headers=other_owner).status_code == 404
    assert api.get(other_url, headers=owner).status_code == 404
    result = api.get(url, headers=owner).json()
    assert result["status"] == "answered"
    assert result["answer"] == "Coverage is included."
    assert [(source["passage_id"], source["source_url"]) for source in result["sources"]] == [
        (PASSAGE.passage_id, PASSAGE.source_url),
    ]


def test_ask_preserves_inventory_and_handover_citations(api, ask_redis, monkeypatch):
    passages = (
        EvidencePassage(
            "inventory", "inventory:LOAN-301:2026-11-20T13:45:00+00:00", "LOAN-301",
            "/api/v1/evidence/loan-inventory/LOAN-301?at=2026-11-20T13%3A45%3A00%2B00%3A00",
            "The inventory observation marked LOAN-301 available.", 1.0,
            source_timestamp="2026-11-20T15:45:00+02:00",
        ),
        EvidencePassage(
            "handover", "handover:HD-230:2026-11-20T15:55:00+00:00", "HD-230",
            "/api/v1/evidence/shift-handovers/HD-230?at=2026-11-20T15%3A55%3A00%2B00%3A00",
            "The handover says availability still needs to be confirmed.", 1.0,
            source_timestamp="2026-11-20T17:55:00+02:00",
        ),
    )
    monkeypatch.setattr(ask, "retrieve_evidence", lambda *args, **kwargs: EvidenceResult("found", (), passages, ()))
    url, owner = submit(api, "What do the inventory and the shift handover for HD-230 say?")
    lease_response = claim(api)
    assert lease_response.status_code == 200
    lease = lease_response.json()
    cited_ids = [passage.passage_id for passage in passages]
    assert [row["passage_id"] for row in lease["evidence"]] == cited_ids
    answer = {"status": "answered", "answer": "Availability needs to be confirmed.", "cited_passage_ids": cited_ids}
    assert complete(api, lease, answer).status_code == 204

    response = api.get(url, headers=owner)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "answered"
    assert [(source["kind"], source["source_url"], source["source_timestamp"]) for source in result["sources"]] == [
        (passage.kind, passage.source_url, passage.source_timestamp) for passage in passages
    ]


def test_abandoned_leases_retry_then_fail(api, ask_redis):
    url, owner = submit(api)
    lease = claim(api).json()
    expire_lease(ask_redis, lease["job_id"])
    outcome = {"status": "insufficient_evidence"}
    assert complete(api, lease, outcome).status_code == 409

    replacement = claim(api, WORKER_B).json()
    assert replacement["job_id"] == lease["job_id"]
    assert replacement["attempt"] == 2
    assert replacement["lease_token"] != lease["lease_token"]
    assert complete(api, {**replacement, "lease_token": lease["lease_token"]}, outcome, WORKER_B).status_code == 409
    expire_lease(ask_redis, replacement["job_id"])
    assert api.get(url, headers=owner).json() == {
        "job_id": lease["job_id"], "attempt": 2, "status": "failed", "error_code": "lease_expired",
    }
    assert claim(api).status_code == 204


def test_worker_failures_can_retry_up_to_the_limit(api, ask_redis):
    url, owner = submit(api)
    failure = {"status": "failed", "error_code": "inference_timeout", "retryable": True}
    first = claim(api).json()
    assert complete(api, first, failure).status_code == 204
    assert api.get(url, headers=owner).json()["status"] == "queued"
    second = claim(api).json()
    assert second["attempt"] == 2
    assert complete(api, second, failure).status_code == 204
    assert api.get(url, headers=owner).json()["error_code"] == "inference_timeout"
    assert claim(api).status_code == 204


@pytest.mark.parametrize("from_worker", [True, False])
def test_insufficient_evidence_can_come_from_retrieval_or_worker(api, ask_redis, monkeypatch, from_worker):
    if not from_worker:
        retrieved = EvidenceResult("insufficient_evidence", (), (PASSAGE,), (EvidenceIssue("unknown_device_id", ("LT-9",)),))
        monkeypatch.setattr(ask, "retrieve_evidence", lambda *args, **kwargs: retrieved)
    url, owner = submit(api)
    if from_worker:
        lease = claim(api).json()
        assert complete(api, lease, {"status": "insufficient_evidence"}).status_code == 204
    result = api.get(url, headers=owner).json()
    assert result["status"] == "insufficient_evidence"
    assert result["issues"] == ([] if from_worker else [{"code": "unknown_device_id", "references": ["LT-9"]}])
    assert claim(api).status_code == 204


def test_unclaimed_job_reaches_timeout_then_expires_from_redis(api, ask_redis, monkeypatch):
    monkeypatch.setenv("ASK_JOB_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("ASK_RESULT_TTL_SECONDS", "2")
    url, owner = submit(api)
    redis, prefix = ask_redis
    job_id = url.rsplit("/", 1)[1]
    key = f"{prefix}:job:{job_id}"
    assert 0 < redis.pttl(key) <= 3000
    until = monotonic() + 2
    while True:
        result = api.get(url, headers=owner).json()
        if result["status"] == "failed" or monotonic() >= until:
            break
        sleep(0.03)
    assert result == {"job_id": job_id, "status": "failed", "attempt": 0, "error_code": "job_timeout"}
    assert claim(api).status_code == 204
    until = monotonic() + 3
    while redis.exists(key) and monotonic() < until:
        sleep(0.03)
    assert api.get(url, headers=owner).status_code == 404
