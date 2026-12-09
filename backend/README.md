# Backend

Python 3.13, FastAPI and Uvicorn. See the
[project architecture](https://github.com/AriTeilWork/Company_Brain/wiki/Architecture).

The backend is organized by responsibility:

| Directory | Responsibility |
| --- | --- |
| [`api/`](api/) | HTTP routes and API boundary logic. |
| [`core/`](core/) | Application configuration and shared core concerns. |
| [`database/`](database/) | Database connection and persistence setup. |
| [`models/`](models/) | Domain and persistence models. |
| [`schemas/`](schemas/) | Request, response and validation schemas. |
| [`services/`](services/) | Business logic used by API handlers. |
| [`tests/`](tests/) | Automated backend tests. |

Keep desktop application code in [`../desktop/`](../desktop/) and project
documentation in [`../docs/`](../docs/).

## Local development

To run the backend and PostgreSQL together in Docker Compose, follow the
[local development setup](../docs/local-development.md).

To run Uvicorn directly on your machine, use the commands below from `backend/`.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

### Linux / macOS

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --reload
```

API: <http://127.0.0.1:8000/>.
Swagger UI: <http://127.0.0.1:8000/docs>.
OpenAPI: <http://127.0.0.1:8000/openapi.json>.
Health check: `GET /api/v1/health` returns `{"status": "healthy"}`.
Customer detail: `GET /api/v1/customers/{customer_id}` returns one customer or
HTTP 404 when the ID is unknown. Both endpoints are documented in Swagger at
`/docs`. Device detail: `GET /api/v1/devices/{device_id}` returns laptop fields
and its customer ID and organisation name, or HTTP 404 when the ID is unknown.
Customer devices: `GET /api/v1/customers/{customer_id}/devices` lists that
customer's laptops ordered by device ID, or returns HTTP 404 when the customer
is unknown. It supports `limit` (1–100, default 20) and `offset` (non-negative,
default 0). The response includes the total number of matching devices before
pagination is applied.

## Customer search

`GET /api/v1/customers` returns customer records ordered by `customer_id`.
An optional `q` searches customer IDs and organisation names using a
case-insensitive substring match. `limit` defaults to 20 and accepts 1–100;
`offset` defaults to 0 and must be non-negative. The response includes `items`,
the total number of matching records, and the applied `limit` and `offset`.
Invalid pagination returns HTTP 422. The endpoint is documented in Swagger at
`/docs`.

## Support guides

`GET /api/v1/guides?q=loan` searches the title and stored Markdown of current
published guides. An omitted or blank `q` lists them all. The `items` are ordered
by `guide_id` and include `guide_id`, `title`, `version`, `effective_from`, and
`effective_until`. The response also contains the unpaginated `total`, `limit`
(1–100, default 20), and `offset` (non-negative, default 0).

`GET /api/v1/guides/{guide_id}` returns the same fields plus `markdown_body`, or
HTTP 404 when the guide has no current published revision. Both routes default
to the eligible revision with the latest start date in `Europe/Helsinki`.
Start and end dates are inclusive. A null end date is open-ended. Ties in start
dates use descending version text.

Add `?version=2.0` to the detail URL to open an exact published or archived
revision that has taken effect. Draft, future, and unknown versions return
HTTP 404.

Relative guide links open the current revision by guide ID and retain heading
fragments. Missing targets become plain labels. External URLs are preserved.
See `/docs` for the response schemas.

Search uses PostgreSQL's `english` configuration with `plainto_tsquery`.
All remaining terms must match after stemming and stop-word removal.
`alembic upgrade head` applies the GIN index in revision `0046_guide_search`.
Set `COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` to test it against PostgreSQL.

## Support agreements

`GET /api/v1/customers/{customer_id}/agreements` lists every agreement of a
customer, including historical ones, ordered by `valid_from` (newest first) and
then `agreement_id`. Each item has `agreement_id`, `customer_id`, `title`,
`support_plan`, `valid_from`, `valid_until` and a relative `pdf_url`. Validity
dates are inclusive. The list uses the standard `items`, `total`, `limit` (1–100,
default 20) and `offset` (non-negative, default 0) envelope and reads only
metadata, never PDF bytes. An existing customer without agreements returns an
empty list; an unknown customer returns HTTP 404.

`GET /api/v1/agreements/{agreement_id}/pdf` returns the stored PDF unchanged with
`Content-Type: application/pdf` and an inline filename based on the agreement
ID, or HTTP 404 for an unknown agreement. It does not need the original sample
files. Revision `0040_agreement_customer_index` adds the
`(customer_id, valid_from)` index used by the customer list.

## Support tickets

`GET /api/v1/customers/{customer_id}/tickets` lists a customer's tickets,
including tickets without a laptop. `GET /api/v1/devices/{device_id}/tickets`
lists only the tickets linked to that laptop. Both are ordered by `opened_at`
(newest first), then `ticket_id`, use the standard `items`, `total`, `limit`
(1–100, default 20) and `offset` (non-negative, default 0) envelope, and return
`ticket_id`, `customer_id`, `device_id`, `opened_at`, `title` and `status`.
An existing customer or device without tickets returns an empty list; an
unknown one returns HTTP 404.

`GET /api/v1/tickets/{ticket_id}` returns every field, adding `description` and
`resolution`, or HTTP 404. `device_id` is null for tickets without a laptop and
`resolution` is null for unresolved tickets. `opened_at` is an ISO 8601
timestamp with an offset; PostgreSQL returns the stored instant in UTC, so
`2026-11-20T17:30:00+02:00` is served as `2026-11-20T15:30:00Z`. Clients
convert it to local time for display. Revision `0043_ticket_history_indexes`
adds the `(customer_id, opened_at)` and `(device_id, opened_at)` indexes used by
the history lists.

## Ask and inference workers

See the [Ask and worker API contract](../docs/ask-api.md) for request schemas,
polling, worker credentials, Redis configuration, and retry behavior.

Stop with `Ctrl+C`. Use `--reload` only during development.

## Running tests

Install the development dependencies and run pytest from `backend/`.

### Windows PowerShell

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

### Linux / macOS

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Pytest discovers the existing `unittest` tests and new pytest tests. The default
suite uses isolated test data and does not require a running PostgreSQL instance.
See [database tests](database/README.md#tests) for optional PostgreSQL checks.
Set `COMPANY_BRAIN_TEST_REDIS_URL` to an isolated Redis test instance to run the
Ask queue integration tests.
To run pytest from the repository root, pass `-c backend/pytest.ini`.

### Docker

Run from the repository root:

```sh
docker build -t company-brain-backend-test backend
docker run --rm company-brain-backend-test sh -c "python -m pip install -r requirements-dev.txt && python -m pytest"
```

## Configuration

Settings are defined in [`core/config.py`](core/config.py) and loaded from
environment variables. Locally they are also read from the repository root
`.env` (copy [`.env.example`](../.env.example)). Real environment variables take
precedence over `.env`.

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | Yes, when the database is used | PostgreSQL URL, `postgresql://user:password@host:5432/database` |

Choose the host for where the backend runs:

| Environment | Where the value is set | Host |
| --- | --- | --- |
| Local (uvicorn on your machine) | Repository root `.env` | `localhost` |
| Docker Compose | Derived from `POSTGRES_*` or overridden by `COMPOSE_DATABASE_URL` in repository root `.env` | `db` |
| LXC deployment | `/etc/company-brain/backend.env` | `10.0.3.124` |

Use the settings in code with `from core.config import get_settings`.
Settings load on first use, so the API and `/docs` start without a database.
A missing or invalid `DATABASE_URL` raises a validation error that does not
include the password.

## PostgreSQL sessions

The shared synchronous engine and request-scoped session dependency are in
[`database/session.py`](database/session.py). See [database setup and checks](database/README.md)
for usage, transaction ownership, and a read-only `SELECT 1` check against the
existing development database. Installing the pinned requirements supplies
SQLAlchemy and Psycopg 3 with its bundled PostgreSQL client libraries.

## Database migrations

Alembic uses the backend's `DATABASE_URL` and `Base.metadata`.
Run from `backend/` after installing requirements and configuring the database.
On Linux/macOS, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic history
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "Add customer table"
.\.venv\Scripts\python.exe -m alembic downgrade -1
```

Models inherit `database.base.Base`; import their modules in `models/__init__.py`.
Review generated revisions before applying them; downgrades can remove data.
Omit `--autogenerate` for a handwritten revision. From the repository root,
pass `-c backend/alembic.ini`.

Revision `0001` creates only `alembic_version`, without domain tables.
Revision `0044_support_guide_revisions` adds `support_guide_revisions`, keyed
by `(guide_id, version)`. Markdown bodies are stored as text with their original
relative links; `source_path` is relative to the guide root (for example,
`current/loan-device-policy-v2.md`). Effective dates are inclusive, and a
published revision requires an effective start. Archived and draft revisions
can coexist with published revisions.
Revision `0036_customers` adds `customers` with the stable string `customer_id`
from `customers.csv` as its primary key. Organisation name, support email and
site are required. All four fields reject null and blank values.
Revision `0045_devices` adds `devices`, keyed by the supplied string
`device_id`. Each device requires a customer and all listed laptop fields;
`customer_id` references `customers.customer_id`. Device statuses are limited
to `active`, `in_repair` and `retired`. Reverting the revision drops only the
device registry.
Revision `0038_support_agreements` adds `support_agreements`, keyed by the
supplied string `agreement_id` from `agreement-index.csv`. Each agreement
requires a customer (`customer_id` references `customers.customer_id`), a
title, a support plan and a validity period; a customer can have several
agreements. Validity dates are inclusive: an agreement applies on every day
from `valid_from` through `valid_until`, and `valid_until` cannot be earlier
than `valid_from`. The original PDF is stored unchanged in the required
`pdf_content` column (PostgreSQL `BYTEA`), which rejects empty documents.
The ORM defers loading it until it is accessed. Reverting the revision drops
only the support agreement table.
Revision `0041_support_tickets` adds `support_tickets`, keyed by the supplied
string `ticket_id` from `support-tickets.json`. Each ticket requires a customer
(`customer_id` references `customers.customer_id`), an `opened_at` timestamp,
a title, a description and a status. `device_id` is optional and references
`devices.device_id`; account or password tickets have none. `resolution` is
null for unresolved tickets and otherwise cannot be blank. `opened_at` is
timezone-aware (`timestamptz`): PostgreSQL stores the instant, so a source
time such as `2026-11-20T17:30:00+02:00` keeps its meaning. Status strings are
kept exactly as supplied. Reverting the revision drops only the ticket table.
Migrations are manual and do not run during API startup.

## Import sample data

Imports are explicit commands; the API never runs them on startup. Run them
from `backend/` after `alembic upgrade head`, with `DATABASE_URL` set.

### Customers

```sh
python -m commands.import_customers path/to/customers.csv
```

The file must be UTF-8 CSV with the headers `customer_id`, `organisation_name`,
`support_email` and `site`. Rows are upserted by `customer_id`: new customers
are created, changed values are updated, and customers missing from the file
are kept. The whole file is validated first. Any invalid row stops the import
with its row number and reason, and nothing is saved.

```text
Customer import complete: 3 created, 0 updated, 0 unchanged.
Customer import failed: row 3: organisation_name is required. No changes were saved.
```

Tests: `tests/test_customer_import.py` runs on SQLite with no setup.
`tests/test_customer_import_postgresql.py` repeats import, re-import, update and
rollback checks on PostgreSQL in a temporary schema when
`COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` is set. GitHub Actions runs both
against a PostgreSQL 17 service.

In Docker Compose, copy the file into the backend container first:

```sh
docker compose cp path/to/customers.csv backend:/tmp/customers.csv
docker compose exec backend python -m commands.import_customers /tmp/customers.csv
```

### Support agreements

Import customers first. Then pass the sample pack root:

```sh
python -m commands.import_agreements path/to/ember-island-company-brain
```

The command reads `data/agreement-index.csv` from the pack root (use `--index`
for another file relative to the root). The index must be UTF-8 CSV with the
headers `agreement_id`, `customer_id`, `title`, `support_plan`, `valid_from`,
`valid_until` and `pdf_path`. Dates use `YYYY-MM-DD`, end dates are inclusive,
and `valid_until` cannot be earlier than `valid_from`. Each `pdf_path` must be
relative to the pack root and stay inside it; the referenced file must be a PDF.

The whole index and every PDF are validated before anything is written.
Agreements are upserted by `agreement_id` with their original PDF bytes:
new agreements are created, changed metadata or documents are updated, and
agreements missing from the index are kept. An unknown customer, missing PDF
or invalid row stops the import with its row number and reason, and nothing
is saved.

```text
Agreement import complete: 4 created, 0 updated, 0 unchanged.
Agreement import failed: row 5: PDF file not found: agreements/agr-003-2026.pdf. No changes were saved.
```

Tests: `tests/test_agreement_import.py` runs on SQLite with no setup.
`tests/test_agreement_import_postgresql.py` checks stored `BYTEA` content,
re-imports, changed PDFs and rollback on PostgreSQL in a temporary schema when
`COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` is set.

In Docker Compose, copy the pack into the backend container first:

```sh
docker compose cp path/to/ember-island-company-brain backend:/tmp/pack
docker compose exec backend python -m commands.import_agreements /tmp/pack
```

### Devices

Import customers first, then run:

```sh
python -m commands.import_devices path/to/laptops.csv
```

The file must be UTF-8 CSV with the headers `device_id`, `customer_id`,
`manufacturer`, `model`, `serial_number`, `operating_system`, `site` and
`status`. Status must be `active`, `in_repair` or `retired`. Rows are upserted
by `device_id`: changed values update the matching device, and devices absent
from the file are kept. Every row and customer reference is validated before
writing; errors report the row and reason, and the whole import is rolled back.

Tests: `tests/test_device_import.py` runs on SQLite with no setup.
`tests/test_device_import_postgresql.py` checks PostgreSQL import, repeat import,
and rollback in a temporary schema when
`COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` is set.

In Docker Compose, copy the laptop file into the backend container first:

```sh
docker compose cp path/to/laptops.csv backend:/tmp/laptops.csv
docker compose exec backend python -m commands.import_devices /tmp/laptops.csv
```

### Support tickets

Import customers and laptops first. Then pass the ticket JSON file or the
sample pack root (which reads `data/support-tickets.json`):

```sh
python -m commands.import_tickets path/to/ember-island-company-brain
```

The file must be a UTF-8 JSON array of objects with exactly the fields
`ticket_id`, `customer_id`, `device_id`, `opened_at`, `title`, `description`,
`status` and `resolution`. `device_id` and `resolution` may be `null` (no laptop,
or not resolved yet); other fields must be non-blank strings. `opened_at` must
be an ISO 8601 timestamp with a UTC offset; it is stored as the same instant in
UTC. A ticket with status `resolved` must have a resolution. Duplicate IDs are
rejected.

The customer must exist, and a given laptop must exist and belong to that same
customer (`ticket_reference_error` in `services/ticket_import.py`). The whole
file is validated before anything is written. Tickets are upserted by
`ticket_id`, and tickets missing from the file are kept. An error reports the
record position and ticket ID, and nothing is saved. A missing or unreadable
file is reported as an import error, not a traceback.

```text
Ticket import complete: 9 created, 0 updated, 0 unchanged.
Ticket import failed: record 5 (HD-220): device LT-1042 belongs to CUST-002, not CUST-003. No changes were saved.
```

Tests: `tests/test_ticket_import.py` runs on SQLite with no setup.
`tests/test_ticket_import_postgresql.py` checks stored instants, null values,
re-import, invalid relationships and rollback on PostgreSQL in a temporary
schema when `COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` is set.

In Docker Compose, copy the pack into the backend container first:

```sh
docker compose cp path/to/ember-island-company-brain backend:/tmp/pack
docker compose exec backend python -m commands.import_tickets /tmp/pack
```

### Support guides

```sh
python -m commands.import_guides path/to/guides
```

The path is the `guides/` directory (with `current/`, `archive/` and `drafts/`)
or a sample pack root that contains it. Every `.md` file is one revision and
must start with YAML front matter:

```yaml
---
id: GUIDE-101          # stored as guide_id
title: Loan device policy
version: "2.0"         # quoted, so 2.0 stays text
status: published      # published, archived or draft
effective_from: 2026-11-16   # required when published
effective_until: 2026-12-31  # optional
---
```

The front matter is stored as columns, and the Markdown after it is stored
unchanged, including relative links such as `(after-hours-support.md)`. Each
file's path relative to the guides directory (`current/after-hours-support.md`)
is kept in `source_path`, so the guide API resolves links to guide IDs without
the original files. Revisions are upserted by `id` + `version`; revisions not in
the directory are kept, so a later version is added next to the earlier ones.

Dates must be plain `YYYY-MM-DD` values; a YAML timestamp such as
`2026-11-16 09:00` is rejected. A symlinked guide must point to a file inside
the guides directory.

The whole directory is validated first. Invalid or missing metadata, an
unreadable file, a duplicate `id` + `version`, or two published revisions of one guide starting on
the same day stop the import, name the file, and save nothing. A relative link
to a `.md` file that matches no guide is printed as a warning and does not stop
the import.

```text
Guide import complete: 8 created, 0 updated, 0 unchanged.
Guide import failed: current/broken.md: status must be one of published, archived, draft, not 'live'. No changes were saved.
```

Tests: `tests/test_guide_import.py` runs on SQLite with no setup.
`tests/test_guide_import_postgresql.py` checks import, repeat import, update,
rollback and full-text search on PostgreSQL when
`COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1` is set.

In Docker Compose, copy the directory into the backend container first:

```sh
docker compose cp path/to/guides backend:/tmp/guides
docker compose exec backend python -m commands.import_guides /tmp/guides
```

### Searchable source passages

Guide and agreement imports refresh passages in the same transaction. To
backfill previously imported documents, run from `backend/`:

```sh
alembic upgrade head
python -m commands.backfill_source_passages
```

With Compose, prefix both commands with `docker compose exec backend`. The
backfill replaces any existing passages.

PostgreSQL full-text search indexes guide sections and PDF pages. Citations
keep the exact guide revision and heading anchor or the original agreement
PDF URL and its one-based page number.

Import and backfill warn when PDF text is missing, unreadable, or capped at
64,000 characters per page. `pdf_text_status` is `pending` before backfill,
`available` for complete text, `partial` for incomplete text, or `unavailable`
when no searchable text was extracted. The agreement API serves the original
PDF.

### Optional loan inventory and shift handovers

After applying `alembic upgrade head` and importing the customers, devices
and tickets, run the following command from `backend/`.

```sh
python -m commands.import_operational_evidence path/to/ember-island-company-brain
```

If the sample pack is already at `/tmp/pack` in the Compose backend container,
run `docker compose exec backend python -m commands.import_operational_evidence /tmp/pack`.

The command reads `optional/loan-inventory.csv` and the
`optional/shift-handover-*.txt` files. Inventory uses the UTC offset on each
row's `last_checked_at`. Handovers use the Europe/Helsinki time in the TXT
header and are linked to an imported ticket by ID. The customer and device in
the TXT must match that ticket. An unknown ticket or mismatched reference
reports the filename and ticket ID and rolls back the whole import.

Re-importing the sample reports four unchanged inventory observations and one
unchanged handover. Observations are keyed by loan device and timestamp.
Handovers are keyed by ticket and timestamp. A later timestamp adds a new
record and repeated imports keep the original records.

Ask evidence retrieval accepts questions such as “What do the inventory export
and shift handover for HD-230 on 20 November 2026 say about pickup?” The 15:45
inventory reports historical stock and the 17:55 handover records what the
duty technician still needs to confirm. Ask gets up to four observations from
the handover's Helsinki day, recorded by the time of the handover. Each
passage links to the stored source by ID and timestamp. The guide and
agreement demo can run without the optional import.

The PostgreSQL tests in `tests/test_evidence_retrieval_postgresql.py` verify
the timestamps, repeat imports, unknown tickets, and citation URLs in an
isolated schema with `COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1`.
