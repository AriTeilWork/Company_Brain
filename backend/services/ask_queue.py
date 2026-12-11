import json
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID, uuid4

from redis import Redis

from core.config import AskSettings
from schemas.ask import AskAccepted, Citation, WorkerJob, WorkerResult
from services.evidence_retrieval import EvidenceResult


_QUEUE_SCRIPT = Path(__file__).with_suffix(".lua").read_text(encoding="utf-8")


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


class AskQueue:
    """Short-lived inference jobs on one Redis instance."""

    def __init__(self, redis: Redis, settings: AskSettings, *, prefix: str = "company-brain:ask") -> None:
        self.settings = settings
        self.keys = [f"{prefix}:ready", f"{prefix}:leased", f"{prefix}:job:"]
        self.run = redis.register_script(_QUEUE_SCRIPT)

    def submit(self, question: str, retrieved: EvidenceResult) -> AskAccepted:
        job_id = uuid4()
        token = token_urlsafe(32)
        evidence = sources = ""
        if retrieved.status == "insufficient_evidence":
            status = "insufficient_evidence"
            result = json.dumps({"issues": [asdict(issue) for issue in retrieved.issues]})
            question = ""
        else:
            citations = {
                passage.passage_id: Citation.model_validate(passage, from_attributes=True).model_dump(exclude_none=True)
                for passage in retrieved.passages
            }
            if len(retrieved.passages) == 1 and (passage := retrieved.passages[0]).kind == "ticket":
                status = "answered"
                result = json.dumps({"answer": passage.text, "sources": [citations[passage.passage_id]]})
                question = ""
            else:
                status, result = "queued", ""
                evidence = json.dumps([
                    {"passage_id": passage.passage_id, "text": passage.text} for passage in retrieved.passages
                ])
                sources = json.dumps(citations)

        self.run(keys=self.keys, args=[
            "submit", str(job_id), token_digest(token), self.settings.job_timeout_seconds * 1000,
            self.settings.result_ttl_seconds * 1000, self.settings.max_attempts,
            status, result, question, evidence, sources,
        ])
        return AskAccepted(job_id=job_id, poll_token=token)

    def poll(self, job_id: UUID, token: str) -> dict | None:
        row = self.run(keys=self.keys, args=["poll", str(job_id), token_digest(token)])
        if not row:
            return None
        status, attempt, result = row
        return dict(job_id=job_id, status=status, attempt=int(attempt), **json.loads(result))

    def claim(self, worker: str) -> WorkerJob | None:
        token = token_urlsafe(32)
        row = self.run(keys=self.keys, args=[
            "claim", "", worker, token_digest(token), self.settings.lease_seconds * 1000,
        ])
        if not row:
            return None
        job_id, expires_at_ms, attempt, question, evidence = row
        return WorkerJob(
            job_id=job_id,
            lease_token=token,
            lease_expires_at=datetime.fromtimestamp(expires_at_ms / 1000, timezone.utc),
            attempt=attempt,
            question=question,
            evidence=json.loads(evidence),
        )

    def complete(self, job_id: UUID, worker: str, token: str, result: WorkerResult) -> str:
        return self.run(keys=self.keys, args=[
            "complete", str(job_id), worker, token_digest(token), result.model_dump_json(),
        ])
