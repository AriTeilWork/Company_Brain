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

The search uses the `english` PostgreSQL GIN expressions from the source
passage migration. Loan and after-hours questions use indexed phrase queries.
Other questions use PostgreSQL plain-text query parsing. Matches are ranked
within each search by `ts_rank_cd` and tied by source key. A contract question
requires a match from the applicable agreement.
Guide text matches are collected before the revision join, with the result limit
applied after the publication and effective-date rules.

To reproduce the measurement, set `COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1`
and `COMPANY_BRAIN_BENCHMARK_RETRIEVAL=1` with an isolated PostgreSQL 17 test
database. From `backend`, run
`python -m pytest -s -q tests/test_evidence_retrieval_postgresql.py -k benchmark`.
It prints Recall@8 for the sample incident, warm-service latency, and
`EXPLAIN (ANALYZE, BUFFERS)` for the passage searches. The benchmark adds
synthetic background passages in a disposable schema and leaves the planner's
settings at their defaults.
