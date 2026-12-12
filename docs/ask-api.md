# Ask and worker API

FastAPI serves the OpenAPI contract at `/openapi.json` and Swagger UI at
`/docs`. Ask uses PostgreSQL to select evidence and Redis to hold short-lived
jobs. A worker runs inference after claiming a job.

| Method and path | Credentials | Successful response |
| --- | --- | --- |
| `POST /api/v1/ask` | Access to the application API | `202` with `job_id`, `poll_token`, and the polling path in the `Location` header |
| `GET /api/v1/ask/{job_id}` | `Authorization: Bearer <poll_token>` | `200` with the job status or result |
| `POST /api/v1/worker/jobs/claim` | `Authorization: Bearer <worker_token>` | `200` with one job or `204` when the queue has no available job |
| `POST /api/v1/worker/jobs/{job_id}/result` | Worker bearer token and `X-Worker-Lease-Token` | `204` when the result or failure report is accepted |

## Desktop and web clients

Submit JSON with a `question` of 1–4,000 characters after trimming whitespace.
The optional `device_id`, `customer_id`, and `incident_at` fields pass context
to retrieval. `incident_at` accepts an ISO date or date-time. Retrieval uses
the Helsinki incident day for agreements and the current Helsinki day for guides.

```json
{
  "question": "Does the agreement include a loan laptop, and who handles the request on Friday evening?",
  "device_id": "LT-1042",
  "incident_at": "2026-11-20T17:30:00+02:00"
}
```

For a status question such as `What is the current status of ticket HD-218?`,
Ask reads the current ticket record and returns a completed job without an
inference lease. Poll it the same way as other Ask requests. The citation
has kind `ticket` and links to `/api/v1/tickets/HD-218`.

A question about both status and resolution goes to the worker with both facts
from the same ticket citation. A missing resolution is identified in the
ticket evidence.

Keep the returned `poll_token` with its job ID and send it as a bearer token
on each poll. Treat the token as a short-lived secret. Use your trusted
application connection and HTTPS across untrusted networks. Polling without
a bearer token returns `401`. Unknown jobs, expired jobs, and tokens for a
different job return the same `404`.

| `status` | Response |
| --- | --- |
| `queued`, `running` | Keep polling. `attempt` counts leases issued, starting at zero. A retry can move the job back to `queued`. |
| `answered` | `answer` and `sources`. Each source includes `passage_id`, `kind`, `source_id`, and a relative `source_url`. Guide citations give the exact `version` and any `heading` and `heading_anchor`. Agreement citations give the one-based `page_number`. Inventory and handover citations give the record's `source_timestamp` in ISO 8601 format with its Helsinki UTC offset. |
| `insufficient_evidence` | `issues` contains retrieval issue codes and references when retrieval could not support the question. A worker's insufficient-evidence outcome has an empty list. |
| `failed` | `error_code` describes a worker failure, `lease_expired`, or `job_timeout`. |

## Workers

See the [local Ollama worker](../worker/README.md) for setup and testing.

Use the [worker HTTPS listener](deployment.md#worker-https-listener) and
its trusted CA. Claim with an empty request body. A claim returns `job_id`,
`lease_token`, `lease_expires_at` (UTC), `attempt`, `question`, and
`evidence`. An evidence item contains `passage_id` and `text`.

Send the matching lease token in the `X-Worker-Lease-Token` header with
one of the following JSON bodies.

```json
{"status":"answered","answer":"The agreement includes a loan laptop.","cited_passage_ids":["agreement:AGR-002-2026B:1"]}
```

```json
{"status":"insufficient_evidence"}
```

```json
{"status":"failed","error_code":"inference_timeout","retryable":true}
```

Supported worker errors are `model_unavailable`, `inference_timeout`,
`invalid_model_output`, and `inference_error`. `retryable` defaults to
`false`. A retryable failure requeues the job while attempts remain.
An expired lease also becomes eligible for retry. A replacement claim
gets a fresh lease token. Use an inference timeout shorter than the
remaining lease time.

The backend validates the answer's citation IDs against the leased evidence
and resolves links from its stored source metadata. An answer must be
1–8,000 characters after trimming and cite 1–8 distinct passage IDs.
An invalid payload or citation returns `422`. The current worker can still
submit a corrected outcome during the lease. A stale completion or completion
from the wrong worker returns `409`. An unknown or expired job returns `404`.
Invalid worker credentials return `401`.

## Configuration and expiry

Set the following in the root `.env` for local development or in
`/etc/company-brain/backend.env` on LXC 2.

| Setting | Default | Purpose |
| --- | --- | --- |
| `ASK_ENABLED` | `false` | Enables the Ask and worker routes. |
| `ASK_REDIS_URL` | `redis://127.0.0.1:6379/0` | Connection to the standalone Redis 7.2+ instance on the application host. Compose sets this using `COMPOSE_ASK_REDIS_URL`, which defaults to `redis://redis:6379/0`. |
| `ASK_WORKER_TOKENS` | `{}` | JSON mapping of worker IDs to distinct URL-safe tokens. Generate each token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. |
| `ASK_LEASE_SECONDS` | `90` | Maximum length of a lease, capped by the job processing deadline. |
| `ASK_MAX_ATTEMPTS` | `3` | Maximum leases issued for a job. |
| `ASK_JOB_TIMEOUT_SECONDS` | `300` | Total time allowed for queueing and inference before the job fails. |
| `ASK_RESULT_TTL_SECONDS` | `300` | Time to retain the result, with a final expiry no later than the processing deadline plus this interval. |

Set `ASK_WORKER_TOKENS='{"support-worker":"<generated token>"}'` and replace
the placeholder with the generated token. Give each worker its own token.

For Compose, set `ASK_ENABLED=true` and `ASK_WORKER_TOKENS` in `.env`,
then run `docker compose --profile ask up -d --build`. Apply existing
database migrations and [backfill previously imported passages](../backend/README.md#searchable-source-passages).
The Compose Redis port is internal and its temporary state is lost on restart.
For LXC deployment, keep Redis on the application host and supply worker
credentials through the HTTPS route.

The Ask and worker routes return `503` when Ask is disabled or its queue is
unavailable. The core API starts and serves requests independently of Redis.
