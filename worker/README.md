# Ollama worker

The worker claims Ask jobs over HTTPS, sends the question and its evidence to
local Ollama, then submits a structured result using the job's lease token.
It uses Python 3.11 or later and the standard library. It connects only to
the worker API and loopback Ollama.

## Run

Install [Ollama](https://ollama.com/download) and Python. On Windows, quit any
running Ollama instance before starting it with these PowerShell settings.

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
ollama serve
```

In another terminal, pull the model. The first download needs internet access.

```powershell
ollama pull qwen2.5:3b
```

Enable the API and configure a dedicated worker token as described in the
[Ask API documentation](../docs/ask-api.md). Open the
[worker HTTPS tunnel](../docs/deployment.md#verify-the-connection-from-the-worker)
if required by the deployment. Then run the worker from the repository root.

```powershell
$env:COMPANY_BRAIN_WORKER_URL = 'https://127.0.0.1:18443'
$env:COMPANY_BRAIN_WORKER_CA_FILE = 'D:\certs\worker-ca.pem'
$env:COMPANY_BRAIN_WORKER_TOKEN = '<dedicated worker token>'
$env:OLLAMA_MODEL = 'qwen2.5:3b'
python -m worker.ollama_worker
```

If the certificate chains to a system-trusted CA,
`COMPANY_BRAIN_WORKER_CA_FILE` can be omitted. The worker verifies the
certificate and hostname and keeps bearer credentials on the configured origin.

| Environment variable | Default |
| --- | --- |
| `COMPANY_BRAIN_WORKER_URL` | `https://127.0.0.1:18443` |
| `COMPANY_BRAIN_WORKER_TOKEN` | Required |
| `COMPANY_BRAIN_WORKER_CA_FILE` | System trust store |
| `OLLAMA_URL` | `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Required |
| `WORKER_POLL_INTERVAL` | 2 seconds when idle or the API is temporarily unavailable |
| `WORKER_INFERENCE_TIMEOUT` | 60 seconds, capped to reserve WORKER_HTTP_TIMEOUT for result submission before lease expiry |
| `WORKER_HTTP_TIMEOUT` | 10 seconds for claim and result requests |

Use `--once` to process at most one available job. A stopped Ollama instance,
a transient inference failure or a timeout is reported as retryable. A missing
model, malformed output or an invalid citation ends the job with the corresponding
failure code. The Ask queue bounds retries and expires abandoned leases.

If the model's first load takes longer than the lease, warm it in Ollama
before starting the worker or increase `ASK_LEASE_SECONDS` on the API and
`WORKER_INFERENCE_TIMEOUT` on the worker together.

## Verify the worker

With the sample guides and agreements loaded, submit the
[example Ask request](../docs/ask-api.md#desktop-and-web-clients) and run the worker
with `--once`. Poll the result with the job's poll token and open the
cited sources. For an unsupported question, repeat with
“What is the serial number of the available loan laptop?” and check for
`insufficient_evidence`.

Run the worker tests with `python -m unittest discover -s worker/tests -v`.
