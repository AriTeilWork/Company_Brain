# Services

Place business logic used by API handlers here. Customer list filtering,
ordering and pagination are implemented in `customer_service.py`.

## Ask evidence retrieval

`retrieve_evidence(session, question, ...)` returns record links, up to two
agreement pages, up to six guide sections, and structured reasons for missing
evidence. It accepts explicit `device_id`, `customer_id`, and `incident_at`
inputs. In free text it recognizes the sample `LT-…` and `CUST-…` IDs and
ISO or English calendar dates. Agreement validity uses the Helsinki incident
day. Guide selection uses the current Helsinki day by default.

Indexed text matches are collected before the guide revision join. Eligible
matches are ranked by `ts_rank_cd` and tied by source key. Contract questions
require a match from the applicable agreement.

To reproduce the measurement, set `COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1`
and `COMPANY_BRAIN_BENCHMARK_RETRIEVAL=1` with an isolated PostgreSQL 17 test
database. From `backend`, run
`python -m pytest -s -q tests/test_evidence_retrieval_postgresql.py -k benchmark`.
The benchmark runs in a disposable schema and reports Recall@8, service latency,
and `EXPLAIN (ANALYZE, BUFFERS)` using default planner settings.
