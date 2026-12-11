# Deployed RAG workflow verification

[Issue #99](https://github.com/AriTeilWork/Company_Brain/issues/99) · [Sample pack and scenarios](https://github.com/AriTeilWork/Company_Brain/wiki/Example-%E2%80%90-Files-&-Materials)

## Prepare the deployment

1. Load the Ember Island sample pack using the [core workflow checklist](https://github.com/AriTeilWork/Company_Brain/wiki/Core-workflow-verification). Apply migrations, backfill [searchable source passages](../backend/README.md#searchable-source-passages), and import the [loan inventory and shift handover](../backend/README.md#optional-loan-inventory-and-shift-handovers).
2. Use the [Ask configuration](ask-api.md#configuration-and-expiry) to enable Ask on LXC 2 with loopback Redis and a dedicated worker token. This run used `ASK_JOB_TIMEOUT_SECONDS=120` so the backend deadline arrived before the desktop wait limit. Start the [Ollama worker](../worker/README.md#run) with `qwen2.5:3b` through the [verified HTTPS tunnel](deployment.md#verify-the-connection-from-the-worker).
3. Set `COMPANY_BRAIN_API_BASE_URL` to the assigned gateway URL ending in `/api/v1/` and [launch Avalonia](../desktop/README.md#api). Open **Ask**, submit each question below, and wait for the final result. Click each citation and compare the answer with the cited page or heading.

## Questions and source checks

| Check | Enter in Ask | What to verify |
| --- | --- | --- |
| Reference incident | For LT-1042 at 17:30 on Friday 2026-11-20 (Europe/Helsinki), the laptop will not start and the employee has no usable work device. Using the agreement in force and after-hours support guide GUIDE-103, is a loan laptop included, how should the eligible case be escalated after hours, and what still needs to be confirmed about stock and pickup? Cite the agreement and the after-hours guide. | `AGR-002-2026B` page 1 covers one loan laptop for an eligible failed company laptop and duty technician handling for urgent after-hours failures. `GUIDE-103` confirms staffed hours and the eligibility check. The duty technician still needs to confirm stock and arrange pickup. |
| Current pickup point | What location does the Pickup and return section of the current Loan device policy give for loan laptops? | `GUIDE-101` v2.0 says Office B. The sample pack's archived v1.0 names Office A and draft v3.0 proposes Office C. Both should be absent from the current-policy answer and citations. |
| Unsupported question | What is the serial number of the available loan laptop? | Avalonia displays **There is not enough evidence to answer this question.** The inventory snapshot supplies loan IDs and observed status at 15:45. A serial number for a currently available unit cannot be verified from it. |

Use these paths on the assigned gateway to open the corresponding sources. Avalonia uses the version and fragment to select the guide heading.

| Source | Gateway path | Passage to check |
| --- | --- | --- |
| `AGR-002-2026B`, page 1 | `/api/v1/agreements/AGR-002-2026B/pdf#page=1` | **Loan laptop coverage** and **After-hours handling**. The agreement was valid on 20 November 2026. |
| `GUIDE-103` v1.0 | `/api/v1/guides/GUIDE-103?version=1.0#check-the-agreement` | **Check the agreement** gives weekday staffed hours of 08:00–16:00 Helsinki time. The following **Escalate eligible cases** section describes the internal duty queue and what to record. |
| `GUIDE-101` v2.0 | `/api/v1/guides/GUIDE-101?version=2.0#pickup-and-return` | **Pickup and return** names Office B and explains the standard hours and possible separate handover. |

## Check the worker outage and recovery

1. Stop the demo worker process. Keep the gateway, FastAPI, Redis, and Ollama running.
2. Submit the three questions from the table in separate windows and wait for **Waiting for a worker…**.
3. While Ask is waiting, use another Avalonia window to look up `LT-1042` under **Devices**. The device and its customer, `CUST-002`, should load. Keep the Ask windows open so they continue polling.
4. Wait for **The question timed out. Try again.** and verify that **Retry** is visible for each question. Start the worker again and submit the **Current pickup point** question from the table. Verify that a new answer completes.

## Results on 11 December 2026

The run used the actual Avalonia views and view models in headless mode against the deployed gateway. The agreement citation downloaded the original PDF and handed it to the viewer callback. Its SHA-256 matched the sample file, and page 1 was rendered and checked separately.

| Component | Revision or configuration |
| --- | --- |
| FastAPI on LXC 2 | `a3b90e5841ddc94c3c93aa74a17e5c57f1963b56` verified over SSH. [Deployment run](https://github.com/AriTeilWork/Company_Brain/actions/runs/48591560239) |
| PostgreSQL migration | `0048_operational_evidence`. The sample had 23 guide passages, 4 agreement passages, 4 inventory observations, and 1 shift handover after setup. |
| Avalonia and worker | Built or run from `34e86b9d40ea57417f8fcbfc984de38104e55067`. The local worker used `qwen2.5:3b` over the CA-verified HTTPS tunnel. |
| Redis | Redis 8.0.2 on LXC 2, listening on loopback. `PING` returned `PONG`. |

| Check | Observed result |
| --- | --- |
| Reference incident with the agreement and guide requested | Answered in 6.5–7.5 s across two runs. Explained loan eligibility and duty technician handling, and said stock and pickup remained to be confirmed. Opened page 1 of `AGR-002-2026B` and **Check the agreement** in `GUIDE-103` v1.0 from the result. |
| Current pickup point after worker restart | Answered **Office B** in 2.3–3.4 s across two worker restarts. The `GUIDE-101` v2.0 citation opened **Pickup and return**. The current guide endpoint returned v2.0. The explicit archive request returned v1.0 and the explicit draft request returned HTTP 404. |
| Unsupported question | Displayed insufficient evidence in 4.3 s with zero citations. The worker reported `insufficient_evidence`. |
| Worker offline | All three questions showed a timeout and **Retry** in 120.2–121.1 s. The device lookup loaded `LT-1042` for `CUST-002` while each Ask request was still pending. A separate outage probe confirmed server status `failed` / `job_timeout` with zero worker attempts. |

### Findings from the first run

- The initial `POST /api/v1/ask` returned HTTP 503 with `Ask is disabled`. LXC 2 lacked Redis and the existing guide and agreement records lacked searchable passages. Installed loopback Redis, enabled Ask, backfilled the existing passages, and imported the sample inventory and shift handover before the live run.
- **Missing guide citation.** The question “At 17:30 on Friday 2026-11-20 (Europe/Helsinki), laptop LT-1042 will not start, and the employee has no usable work device. Is a loan laptop included, who handles the request after hours, and what must be confirmed about stock and pickup?” returned the expected practical advice in 11.9 s with a single `AGR-002-2026B` citation. A read-only rerun of retrieval with the same question included `GUIDE-103` in the candidate passages.
- **Wrong section citation.** The question “According to the Loan device policy GUIDE-101, where is the current pickup point for a loan laptop?” answered Office B in 4.3 s and opened `/api/v1/guides/GUIDE-101?version=2.0#eligibility-and-stock`. Office B appears under **Pickup and return**. Both sections were present in the candidate passages on a read-only rerun.
- The exact incident and pickup questions in the table produced the expected citations in both recovery runs. Acceptance depends on checking the source passage as well as the answer text.

The desktop regression suite passed 130 tests with the Unix-only file mode test skipped on Windows. The worker suite passed all 12 tests.