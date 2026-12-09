from collections.abc import Iterator
from functools import lru_cache
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Response, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ValidationError
from pydantic_settings import SettingsError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from core.config import AskSettings, get_ask_settings
from database.session import get_session
from schemas.ask import AskAccepted, AskQuestion, AskStatus, WorkerJob, WorkerResult
from services.ask_queue import AskQueue, token_digest
from services.evidence_retrieval import retrieve_evidence


ask_router = APIRouter(prefix="/api/v1/ask", tags=["ask"])
worker_router = APIRouter(prefix="/api/v1/worker/jobs", tags=["worker"])
poll_auth = HTTPBearer(scheme_name="AskPollToken", description="Token returned by POST /api/v1/ask.", auto_error=False)
worker_auth = HTTPBearer(scheme_name="WorkerToken", description="Dedicated worker token.", auto_error=False)


class ErrorResponse(BaseModel):
    detail: str


_UNAVAILABLE = {"model": ErrorResponse, "description": "Ask is disabled or a required backend service is unavailable."}
_WORKER_UNAUTHORIZED = {"model": ErrorResponse, "description": "Missing or invalid dedicated worker credentials."}


def _require_enabled() -> AskSettings:
    try:
        settings = get_ask_settings()
    except (ValidationError, SettingsError):
        raise HTTPException(503, "Ask configuration is invalid") from None
    if not settings.enabled:
        raise HTTPException(503, "Ask is disabled")
    return settings


@lru_cache(maxsize=1)
def _redis_client(url: str) -> Redis:
    return Redis.from_url(
        url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )


def get_ask_queue(settings: Annotated[AskSettings, Depends(_require_enabled)]) -> Iterator[AskQueue]:
    try:
        # Redis connects only on the first queue operation.
        queue = AskQueue(_redis_client(settings.redis_url.get_secret_value()), settings)
    except ValueError:
        raise HTTPException(503, "Ask Redis configuration is invalid") from None
    try:
        yield queue
    except RedisError:
        raise HTTPException(503, "Ask queue is unavailable") from None


def _require_worker(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(worker_auth)],
    settings: Annotated[AskSettings, Depends(_require_enabled)],
) -> str:
    if credentials is not None:
        supplied = token_digest(credentials.credentials)
        for worker_id, token in settings.worker_tokens.items():
            if compare_digest(supplied, token_digest(token.get_secret_value())):
                return worker_id
    raise HTTPException(401, "Worker credentials required", headers={"WWW-Authenticate": "Bearer"})


def _require_poll_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(poll_auth)],
) -> str:
    if credentials is None:
        raise HTTPException(401, "Ask poll token required", headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


@ask_router.post(
    "", status_code=202,
    responses={
        202: {"headers": {"Location": {"description": "Polling URL for this job.", "schema": {"type": "string"}}}},
        503: _UNAVAILABLE,
    },
)
def submit_question(
    submission: AskQuestion,
    response: Response,
    queue: Annotated[AskQueue, Depends(get_ask_queue)],
    session: Annotated[Session, Depends(get_session)],
) -> AskAccepted:
    """Retrieve evidence and submit an Ask job. Poll using the returned token."""
    try:
        retrieved = retrieve_evidence(
            session, submission.question, device_id=submission.device_id,
            customer_id=submission.customer_id, incident_at=submission.incident_at,
        )
    except SQLAlchemyError:
        raise HTTPException(503, "Ask evidence retrieval is unavailable") from None
    accepted = queue.submit(submission.question, retrieved)
    response.headers["Location"] = f"/api/v1/ask/{accepted.job_id}"
    response.headers["Cache-Control"] = "no-store"
    return accepted


@ask_router.get(
    "/{job_id}", response_model=AskStatus,
    responses={
        401: {"model": ErrorResponse, "description": "Missing bearer token."},
        404: {"model": ErrorResponse, "description": "Unknown job, expired job, or token for a different job."},
        503: _UNAVAILABLE,
    },
)
def poll_question(
    job_id: UUID,
    response: Response,
    token: Annotated[str, Depends(_require_poll_token)],
    queue: Annotated[AskQueue, Depends(get_ask_queue)],
) -> dict:
    """Read the status or terminal result of a submitted question."""
    result = queue.poll(job_id, token)
    if result is None:
        raise HTTPException(404, "Ask job not found")
    response.headers["Cache-Control"] = "no-store"
    return result


@worker_router.post(
    "/claim", response_model=WorkerJob,
    responses={
        204: {"description": "No job is currently available."},
        401: _WORKER_UNAUTHORIZED,
        503: _UNAVAILABLE,
    },
)
def claim_job(
    response: Response,
    worker: Annotated[str, Depends(_require_worker)],
    queue: Annotated[AskQueue, Depends(get_ask_queue)],
) -> WorkerJob | Response:
    """Lease the next available job and return its question and evidence."""
    job = queue.claim(worker)
    if job is None:
        return Response(status_code=204)
    response.headers["Cache-Control"] = "no-store"
    return job


@worker_router.post(
    "/{job_id}/result", status_code=204, response_class=Response,
    responses={
        401: _WORKER_UNAUTHORIZED,
        404: {"model": ErrorResponse, "description": "Unknown or expired job."},
        409: {"model": ErrorResponse, "description": "The worker or lease token does not match an active lease."},
        503: _UNAVAILABLE,
    },
)
def complete_job(
    job_id: UUID,
    result: Annotated[WorkerResult, Body(discriminator="status")],
    lease_token: Annotated[str, Header(alias="X-Worker-Lease-Token", description="Token from this job's claim.")],
    worker: Annotated[str, Depends(_require_worker)],
    queue: Annotated[AskQueue, Depends(get_ask_queue)],
) -> Response:
    """Accept an outcome for an active lease. Citations outside the job's evidence return 422."""
    outcome = queue.complete(job_id, worker, lease_token, result)
    if outcome == "missing":
        raise HTTPException(404, "Ask job not found")
    if outcome == "stale":
        raise HTTPException(409, "Worker lease is no longer active")
    if outcome == "unknown_citation":
        raise HTTPException(422, [{
            "type": "unknown_citation",
            "loc": ["body", "cited_passage_ids"],
            "msg": "Cited passage is not part of this job's evidence",
        }])
    return Response(status_code=204)
