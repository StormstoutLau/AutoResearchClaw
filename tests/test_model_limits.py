"""P-240 (W-1): model limits registry — parse, cache, fallback, override."""

from __future__ import annotations

import io
import json
import urllib.request

import pytest

from researchclaw.llm import limits
from researchclaw.llm.limits import (
    ModelLimits,
    UNKNOWN_LIMITS,
    input_budget_tokens,
    output_ladder,
    parse_models_payload,
    prompt_budget_chars,
)

PAYLOAD = {
    "object": "list",
    "data": [
        {
            "id": "halogen-qwen3.8-flash-next",
            "object": "model",
            "context_length": 1_048_576,
            "max_tokens_cap": 65_536,
            "max_tokens_default": 8_192,
        }
    ],
}


class _Resp(io.BytesIO):
    def __enter__(self):  # noqa: ANN204
        return self

    def __exit__(self, *exc):  # noqa: ANN002
        return False


def _urlopen_returning(payload: dict):
    def fake_urlopen(req, timeout=0):  # noqa: ANN001
        return _Resp(json.dumps(payload).encode())

    return fake_urlopen


@pytest.fixture(autouse=True)
def _fresh_cache():
    limits.clear_cache()
    yield
    limits.clear_cache()


class TestParsePayload:
    def test_reads_openai_style_fields(self) -> None:
        lim = parse_models_payload(PAYLOAD, "halogen-qwen3.8-flash-next")
        assert lim is not None
        assert lim.context_length == 1_048_576
        assert lim.max_output_tokens == 65_536
        assert lim.default_output_tokens == 8_192
        assert lim.source == "endpoint"

    def test_accepts_vllm_max_model_len(self) -> None:
        payload = {"data": [{"id": "m", "max_model_len": 131_072,
                             "max_tokens_cap": 16_384}]}
        lim = parse_models_payload(payload, "m")
        assert lim is not None
        assert lim.context_length == 131_072
        assert lim.max_output_tokens == 16_384
        # No advertised default -> the pipeline default is kept, clamped.
        assert lim.default_output_tokens == 8_192

    def test_unknown_model_or_shape_returns_none(self) -> None:
        assert parse_models_payload(PAYLOAD, "other") is None
        assert parse_models_payload({"data": "nope"}, "m") is None
        assert parse_models_payload(None, "m") is None


class TestResolve:
    def test_endpoint_wins_and_is_cached(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        def fake_urlopen(req, timeout=0):  # noqa: ANN001
            calls.append(req.full_url)
            return _Resp(json.dumps(PAYLOAD).encode())

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        first = limits.resolve_limits("halogen-qwen3.8-flash-next", "http://x/v1")
        second = limits.resolve_limits("halogen-qwen3.8-flash-next", "http://x/v1")

        assert first == second
        assert first.context_length == 1_048_576
        assert len(calls) == 1
        assert calls[0].endswith("/v1/models")

    def test_unreachable_endpoint_falls_back(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def boom(req, timeout=0):  # noqa: ANN001
            raise OSError("offline")

        monkeypatch.setattr(urllib.request, "urlopen", boom)
        lim = limits.resolve_limits("m", "http://x/v1")
        assert lim.context_length == 0
        assert lim.max_output_tokens == 32_768
        assert lim.source == "fallback"

    def test_override_beats_the_endpoint(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            urllib.request, "urlopen", _urlopen_returning(PAYLOAD)
        )
        lim = limits.resolve_limits(
            "halogen-qwen3.8-flash-next", "http://x/v1",
            override={"context_length": 200_000, "max_output_tokens": 40_000},
        )
        assert lim.context_length == 200_000
        assert lim.max_output_tokens == 40_000
        assert lim.source == "override"


class TestDerivedBudgets:
    def test_unknown_endpoint_keeps_legacy_ladder(self) -> None:
        assert output_ladder(UNKNOWN_LIMITS) == [8_192, 32_768]

    def test_large_cap_adds_the_third_rung(self) -> None:
        lim = ModelLimits(1_048_576, 65_536, 8_192)
        assert output_ladder(lim) == [8_192, 32_768, 65_536]

    def test_small_cap_stops_the_ladder(self) -> None:
        lim = ModelLimits(64_000, 16_384, 8_192)
        assert output_ladder(lim) == [8_192]

    def test_input_budget_is_unknown_without_context(self) -> None:
        assert input_budget_tokens(UNKNOWN_LIMITS) == 0
        assert prompt_budget_chars(UNKNOWN_LIMITS) == 140_000

    def test_input_budget_caps_at_250k_tokens(self) -> None:
        assert input_budget_tokens(ModelLimits(1_048_576, 65_536, 8_192)) == 250_000
        assert input_budget_tokens(ModelLimits(100_000, 32_768, 8_192)) == 25_000
        assert prompt_budget_chars(ModelLimits(100_000, 32_768, 8_192)) == 75_000


class TestConfigParsing:
    def test_llm_limits_block_is_parsed(self) -> None:
        from researchclaw.config import _parse_llm_config

        cfg = _parse_llm_config({
            "limits": {"context_length": 200_000, "max_output_tokens": 40_000},
        })
        assert dict(cfg.limits_override) == {
            "context_length": 200_000,
            "max_output_tokens": 40_000,
        }

    def test_empty_limits_block_is_empty(self) -> None:
        from researchclaw.config import _parse_llm_config

        assert _parse_llm_config({}).limits_override == ()
