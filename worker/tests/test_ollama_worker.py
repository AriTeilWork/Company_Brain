import json
import os
import ssl
import unittest
from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from uuid import uuid4

from worker.ollama_worker import InvalidResponse, Job, Settings, Worker, _validated_answer, main


PASSAGE = {"passage_id": "guide:GUIDE-101:2.0:1", "text": "Check current availability before promising pickup."}
ANSWER = {"status": "answered", "answer": "Confirm availability first.", "cited_passage_ids": [PASSAGE["passage_id"]]}
ENV = {"COMPANY_BRAIN_WORKER_TOKEN": "test-only-worker-token-example-1234", "OLLAMA_MODEL": "test-model"}


def model_response(answer) -> dict:
    return {"done": True, "message": {"content": json.dumps(answer)}}


class WorkerTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, ENV, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.worker = Worker(Settings.from_env())
        self.job = Job(uuid4(), "lease-secret", datetime.now(timezone.utc) + timedelta(seconds=90),
                       "Can I promise pickup?", [PASSAGE])

    def test_claim_infer_and_complete(self):
        claim = {
            "job_id": str(self.job.job_id), "lease_token": self.job.lease_token,
            "lease_expires_at": self.job.lease_expires_at.isoformat(),
            "question": self.job.question, "evidence": self.job.evidence,
        }
        with patch("worker.ollama_worker._post_json", side_effect=[(200, claim), (200, model_response(ANSWER)), (204, None)]) as post:
            self.assertTrue(self.worker.run_once())
        _, claim_url, claim_body, claim_headers, _ = post.call_args_list[0].args
        self.assertEqual(claim_url, "https://127.0.0.1:18443/api/v1/worker/jobs/claim")
        self.assertIsNone(claim_body)
        self.assertEqual(claim_headers, {"Authorization": f"Bearer {ENV['COMPANY_BRAIN_WORKER_TOKEN']}"})
        _, model_url, prompt, model_headers, _ = post.call_args_list[1].args
        self.assertEqual(model_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(model_headers, {})
        self.assertEqual(prompt["model"], ENV["OLLAMA_MODEL"])
        self.assertFalse(prompt["stream"])
        content = prompt["messages"][1]["content"]
        self.assertIn(f"Passage ID: {PASSAGE['passage_id']}\n{PASSAGE['text']}", content)
        self.assertTrue(content.endswith(f"Question: {self.job.question}"))
        _, result_url, outcome, result_headers, _ = post.call_args_list[2].args
        self.assertTrue(result_url.endswith(f"/{self.job.job_id}/result"))
        self.assertEqual(result_headers, {**claim_headers, "X-Worker-Lease-Token": self.job.lease_token})
        self.assertEqual(outcome, ANSWER)

    def test_no_job_does_not_call_ollama(self):
        with patch("worker.ollama_worker._post_json", return_value=(204, None)) as post:
            self.assertFalse(self.worker.run_once())
        self.assertEqual(post.call_count, 1)

    def test_ollama_failures_have_defined_outcomes(self):
        cases = (
            (URLError(ConnectionRefusedError()), "model_unavailable", True),
            (HTTPError("http://localhost", 404, "Model missing", {}, None), "model_unavailable", False),
            (URLError(TimeoutError()), "inference_timeout", True),
            (InvalidResponse("Malformed JSON"), "invalid_model_output", False),
            (HTTPError("http://localhost", 500, "Inference failed", {}, None), "inference_error", True),
        )
        for error, code, retryable in cases:
            with self.subTest(code=code), patch("worker.ollama_worker._post_json", side_effect=error):
                self.assertEqual(self.worker.infer(self.job), {"status": "failed", "error_code": code, "retryable": retryable})

    def test_model_timeout_reserves_the_configured_api_timeout(self):
        with patch.dict(os.environ, {"WORKER_HTTP_TIMEOUT": "7"}):
            worker = Worker(Settings.from_env())
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=12)
        job = Job(self.job.job_id, self.job.lease_token, expires, self.job.question, self.job.evidence)
        with (
            patch("worker.ollama_worker.datetime") as clock,
            patch("worker.ollama_worker._post_json", return_value=(200, model_response(ANSWER))) as post,
        ):
            clock.now.return_value = now
            self.assertEqual(worker.infer(job), ANSWER)
        self.assertEqual(post.call_args.args[-1], 5)

    def test_inference_does_not_start_when_only_result_submission_fits(self):
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=self.worker.settings.api_timeout)
        job = Job(self.job.job_id, self.job.lease_token, expires, self.job.question, self.job.evidence)
        with (
            patch("worker.ollama_worker.datetime") as clock,
            patch("worker.ollama_worker._post_json", return_value=(200, model_response(ANSWER))) as post,
        ):
            clock.now.return_value = now
            self.assertEqual(self.worker.infer(job), {
                "status": "failed", "error_code": "inference_timeout", "retryable": True,
            })
        post.assert_not_called()

    def test_accepts_insufficient_evidence_and_rejects_bad_citations(self):
        inadequate = {"status": "insufficient_evidence"}
        self.assertEqual(_validated_answer(model_response(inadequate), {PASSAGE["passage_id"]}), inadequate)
        for citations in (["unknown:1"], [PASSAGE["passage_id"]] * 2, [], [{}]):
            with self.subTest(citations=citations), self.assertRaises(InvalidResponse):
                _validated_answer(model_response({**ANSWER, "cited_passage_ids": citations}), {PASSAGE["passage_id"]})

    def test_submits_model_failures_and_insufficient_evidence(self):
        unknown = {**ANSWER, "cited_passage_ids": ["unknown"]}
        for response, outcome in (
            ((200, model_response({"status": "insufficient_evidence"})), {"status": "insufficient_evidence"}),
            ((200, model_response(unknown)), {"status": "failed", "error_code": "invalid_model_output", "retryable": False}),
            (TimeoutError(), {"status": "failed", "error_code": "inference_timeout", "retryable": True}),
        ):
            with self.subTest(outcome=outcome), patch.object(self.worker, "claim", return_value=self.job), patch(
                "worker.ollama_worker._post_json", side_effect=[response, (204, None)]
            ) as post:
                self.assertTrue(self.worker.run_once())
                self.assertEqual(post.call_args.args[2], outcome)

    def test_truncated_ollama_response_becomes_invalid_model_output(self):
        with patch.object(self.worker.ollama, "open", side_effect=IncompleteRead(b"partial")):
            self.assertEqual(self.worker.infer(self.job), {
                "status": "failed", "error_code": "invalid_model_output", "retryable": False,
            })

    def test_rejected_answer_is_reported_as_invalid_output(self):
        rejection = HTTPError("https://localhost", 422, "Invalid citation", {}, None)
        with patch("worker.ollama_worker._post_json", side_effect=[rejection, (204, None)]) as post:
            self.worker.complete(self.job, ANSWER)
        self.assertEqual(post.call_args.args[2], {
            "status": "failed", "error_code": "invalid_model_output", "retryable": False,
        })

    def test_stale_lease_is_not_resubmitted(self):
        stale = HTTPError("https://localhost", 409, "Lease expired", {}, None)
        with patch("worker.ollama_worker._post_json", side_effect=stale) as post:
            self.worker.complete(self.job, ANSWER)
        self.assertEqual(post.call_count, 1)

    def test_rejects_plaintext_gateway_and_nonlocal_ollama(self):
        for name, value in (
            ("COMPANY_BRAIN_WORKER_URL", "http://localhost"),
            ("COMPANY_BRAIN_WORKER_URL", "https://localhost:invalid"),
            ("OLLAMA_URL", "http://192.0.2.1:11434"),
            ("OLLAMA_URL", "http://local\nhost:11434"),
        ):
            with self.subTest(name=name, value=value), patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                Settings.from_env()

    def test_certificate_failure_exits_even_in_polling_mode(self):
        failure = URLError(ssl.SSLCertVerificationError("Untrusted certificate"))
        with patch.object(Worker, "run_once", side_effect=failure) as poll, self.assertLogs(level="ERROR"):
            self.assertEqual(main([]), 1)
        self.assertEqual(poll.call_count, 1)
