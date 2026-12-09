import json
import os
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from redis import Redis

from api.v1 import ask
from core.config import get_ask_settings
from services.ask_queue import AskQueue


WORKER_A = "worker-a-" + "a" * 36
WORKER_B = "worker-b-" + "b" * 36


@pytest.fixture
def ask_redis(monkeypatch):
    url = os.environ.get("COMPANY_BRAIN_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set COMPANY_BRAIN_TEST_REDIS_URL to run tests against Redis.")
    monkeypatch.setenv("ASK_ENABLED", "true")
    monkeypatch.setenv("ASK_REDIS_URL", url)
    monkeypatch.setenv("ASK_WORKER_TOKENS", json.dumps({"a": WORKER_A, "b": WORKER_B}))
    monkeypatch.setenv("ASK_LEASE_SECONDS", "90")
    monkeypatch.setenv("ASK_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("ASK_JOB_TIMEOUT_SECONDS", "10")
    monkeypatch.setenv("ASK_RESULT_TTL_SECONDS", "5")
    get_ask_settings.cache_clear()
    prefix = f"company-brain:test-ask:{uuid4().hex}"
    monkeypatch.setattr(ask, "AskQueue", lambda redis, settings: AskQueue(redis, settings, prefix=prefix))
    with Redis.from_url(url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1) as redis:
        try:
            yield redis, prefix
        finally:
            get_ask_settings.cache_clear()
            keys = list(redis.scan_iter(match=f"{prefix}:*"))
            if keys:
                redis.delete(*keys)


@pytest.fixture
def make_pdf():
    def build(*page_texts: str | None, password: str | None = None) -> bytes:
        writer = PdfWriter()
        for page_text in page_texts:
            page = writer.add_blank_page(width=250, height=100)
            if page_text is None:
                continue
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 12 68 Td ({page_text}) Tj ET".encode("ascii"))
            page.replace_contents(stream)

        if password is not None:
            writer.encrypt(password)
        with BytesIO() as output:
            writer.write(output)
            return output.getvalue()

    return build
