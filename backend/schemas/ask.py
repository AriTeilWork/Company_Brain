from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator


Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000, pattern=r"^[^\x00]+$")]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128, pattern=r"^[^\x00]+$")]
WorkerError = Literal["model_unavailable", "inference_timeout", "invalid_model_output", "inference_error"]


class AskQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    device_id: Identifier | None = None
    customer_id: Identifier | None = None
    incident_at: datetime | date | None = None


class AskAccepted(BaseModel):
    job_id: UUID
    poll_token: str = Field(description="Job-specific bearer token for the polling endpoint.")


class Citation(BaseModel):
    passage_id: str
    kind: Literal["guide", "agreement", "inventory", "handover"]
    source_id: str
    source_url: str = Field(description="Relative API URL for the cited revision, page or timestamped record.")
    version: str | None = None
    heading: str | None = None
    heading_anchor: str | None = None
    page_number: int | None = None
    source_timestamp: str | None = None


class RetrievalIssue(BaseModel):
    code: str
    references: list[str]


class JobStatus(BaseModel):
    job_id: UUID
    attempt: int = Field(description="Number of leases issued. Zero until the first claim.")


class AskPending(JobStatus):
    status: Literal["queued", "running"]


class AskAnswered(JobStatus):
    status: Literal["answered"]
    answer: str
    sources: list[Citation]


class AskInsufficientEvidence(JobStatus):
    status: Literal["insufficient_evidence"]
    issues: list[RetrievalIssue] = Field(default_factory=list)


class AskFailed(JobStatus):
    status: Literal["failed"]
    error_code: WorkerError | Literal["lease_expired", "job_timeout"]


AskStatus = Annotated[
    AskPending | AskAnswered | AskInsufficientEvidence | AskFailed,
    Field(discriminator="status"),
]


class WorkerPassage(BaseModel):
    passage_id: str
    text: str


class WorkerJob(BaseModel):
    job_id: UUID
    lease_token: str = Field(description="Send as X-Worker-Lease-Token when completing this attempt.")
    lease_expires_at: datetime
    attempt: int
    question: str
    evidence: list[WorkerPassage]


class WorkerOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkerAnswer(WorkerOutcome):
    status: Literal["answered"]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    cited_passage_ids: list[Annotated[str, StringConstraints(min_length=1)]] = Field(min_length=1, max_length=8)

    @field_validator("cited_passage_ids")
    @classmethod
    def _unique_citations(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("cited_passage_ids must be unique")
        return value


class WorkerInsufficientEvidence(WorkerOutcome):
    status: Literal["insufficient_evidence"]


class WorkerFailure(WorkerOutcome):
    status: Literal["failed"]
    error_code: WorkerError
    retryable: StrictBool = False


WorkerResult = WorkerAnswer | WorkerInsufficientEvidence | WorkerFailure
