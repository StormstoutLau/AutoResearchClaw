"""P-240 (W-5): one ``llm_calls.jsonl`` row per successful call."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path

import pytest

from researchclaw.cost_tracker import get_global_tracker
from researchclaw.llm import telemetry
from researchclaw.llm.client import LLMClient, LLMConfig
from researchclaw.llm.limits import clear_cache

MODELS_PAYLOAD = {
    "data": [{
        "id": "fake-model",
        "context_length": 1_000_000,
        "max_tokens_cap": 65_536,
        "max_tokens_default": 8_192,
    }],
}
CHAT_PAYLOAD = {
    "choices": [{"message": {"content": "ok"}, "finish_reason": "length"}],
    "usage": {"prompt_tokens": 123, "completion_tokens": 45, "total_tokens": 168},
    "model": "fake-model",
}


class _Resp(io.BytesIO):
    def __enter__(self):  # noqa: ANN204
        return self

    def __exit__(self, *exc):  # noqa: ANN002
        return False


def _install_fake_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req, timeout=0):  # noqa: ANN001
        payload = MODELS_PAYLOAD if req.full_url.endswith("/models") else CHAT_PAYLOAD
        return _Resp(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)


@pytest.fixture
def run_dir(tmp_path: Path):
    clear_cache()
    tracker = get_global_tracker()
    tracker.reset()
    tracker.begin_run(run_dir=tmp_path, run_id="run-1")
    tracker.set_stage("10")
    yield tmp_path
    tracker.reset()
    clear_cache()


def _client() -> LLMClient:
    return LLMClient(
        LLMConfig(
            base_url="http://127.0.0.1:1/v1",
            api_key="local",
            primary_model="fake-model",
            max_tokens=8_192,
        )
    )


class TestCallTelemetry:
    def test_successful_call_writes_one_row(
        self, run_dir: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _install_fake_endpoint(monkeypatch)
        client = _client()

        client.chat([{"role": "user", "content": "hi"}], max_tokens=32_768)

        rows = telemetry.load_calls(run_dir)
        assert len(rows) == 1
        row = rows[0]
        assert row["run_id"] == "run-1"
        assert row["stage"] == "10"
        assert row["model"] == "fake-model"
        assert row["prompt_tokens"] == 123
        assert row["completion_tokens"] == 45
        assert row["total_tokens"] == 168
        assert row["max_tokens"] == 32_768
        assert row["finish_reason"] == "length"
        assert row["truncated"] is True
        assert row["context_length"] == 1_000_000
        assert row["elapsed_sec"] >= 0
        assert row["schema_version"] == telemetry.SCHEMA_VERSION

    def test_role_is_recorded(
        self, run_dir: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _install_fake_endpoint(monkeypatch)
        _client().chat(
            [{"role": "user", "content": "hi"}], max_tokens=64, role="reviewer",
        )
        assert telemetry.load_calls(run_dir)[0]["role"] == "reviewer"

    def test_no_run_dir_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        tracker = get_global_tracker()
        tracker.reset()
        _install_fake_endpoint(monkeypatch)
        try:
            _client().chat([{"role": "user", "content": "hi"}], max_tokens=64)
        finally:
            tracker.reset()
        assert not (tmp_path / telemetry.LLM_CALLS_FILENAME).exists()
        assert telemetry.load_calls(tmp_path) == []

    def test_rows_accumulate(
        self, run_dir: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _install_fake_endpoint(monkeypatch)
        client = _client()
        for _ in range(3):
            client.chat([{"role": "user", "content": "hi"}], max_tokens=64)
        assert len(telemetry.load_calls(run_dir)) == 3
