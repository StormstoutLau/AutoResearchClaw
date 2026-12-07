"""P-319: ACP session isolation, usage, output constraints and independence.

Covers S-1..S-5 from the P-295 register using a fake transport; the live
Claude Code/acpx smoke is run separately.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw import health
from researchclaw.evidence.llm_trace import TRACE_NAME, TracingLLM
from researchclaw.llm import create_llm_client
from researchclaw.llm.acp_client import ACPClient, ACPConfig
from researchclaw.llm.client import LLMResponse


def _rc_config(**acp_overrides):  # noqa: ANN003
    acp = SimpleNamespace(
        agent="claude",
        cwd=".",
        acpx_command="",
        session_name="researchclaw",
        timeout_sec=30,
        max_turns=1,
    )
    for key, value in acp_overrides.items():
        setattr(acp, key, value)
    return SimpleNamespace(llm=SimpleNamespace(acp=acp, provider="acp"))


# ── S-1 session isolation ────────────────────────────────────────────────


def test_session_name_is_run_scoped() -> None:
    first = ACPClient.from_rc_config(_rc_config(), run_id="run-alpha")
    second = ACPClient.from_rc_config(_rc_config(), run_id="run-beta")
    again = ACPClient.from_rc_config(_rc_config(), run_id="run-alpha")

    assert first.config.session_name.startswith("researchclaw-")
    assert len(first.config.session_name.rsplit("-", 1)[-1]) == 8
    assert first.config.session_name != second.config.session_name
    assert first.config.session_name == again.config.session_name


def test_session_name_without_run_id_keeps_prefix() -> None:
    client = ACPClient.from_rc_config(_rc_config())
    assert client.config.session_name == "researchclaw"


def test_executor_cwd_override_is_applied() -> None:
    client = ACPClient.from_rc_config(
        _rc_config(cwd="."), run_id="r1", cwd="/tmp/run-dir",
    )
    assert client.config.cwd == "/tmp/run-dir"


def test_configured_acpx_name_resolves_through_path(monkeypatch) -> None:
    monkeypatch.setattr(
        "researchclaw.llm.acp_client.shutil.which",
        lambda name: "C:/npm/acpx.cmd" if name == "acpx" else None,
    )
    client = ACPClient(ACPConfig(acpx_command="acpx"))
    assert client._resolve_acpx() == "C:/npm/acpx.cmd"


# ── S-2 usage ────────────────────────────────────────────────────────────


def test_chat_reports_size_and_latency() -> None:
    client = ACPClient(ACPConfig())
    captured: list[str] = []

    def _send(prompt: str) -> str:
        captured.append(prompt)
        return "OK"

    client._send_prompt = _send  # type: ignore[assignment]
    response = client.chat([{"role": "user", "content": "hello"}])

    assert response.content == "OK"
    assert response.prompt_chars == len(captured[0])
    assert response.response_chars == 2
    assert response.elapsed_sec > 0


def test_trace_records_characters(tmp_path: Path) -> None:
    inner = SimpleNamespace(
        chat=lambda messages, **kwargs: LLMResponse(
            content="done", model="acp:claude", prompt_chars=120,
            response_chars=4, elapsed_sec=1.5,
        )
    )
    TracingLLM(inner, tmp_path).chat([{"role": "user", "content": "hi"}])

    row = json.loads((tmp_path / TRACE_NAME).read_text(encoding="utf-8"))
    assert row["prompt_chars"] == 120
    assert row["response_chars"] == 4
    assert row["elapsed_sec"] == 1.5


# ── S-3/S-4 output and tool constraints ─────────────────────────────────


def test_chat_injects_json_and_length_constraints() -> None:
    client = ACPClient(ACPConfig())
    captured: list[str] = []
    client._send_prompt = lambda prompt: (captured.append(prompt), "{}")[1]  # type: ignore[assignment]

    client.chat(
        [{"role": "user", "content": "give json"}],
        json_mode=True,
        max_tokens=64,
    )

    prompt = captured[0]
    assert "Do NOT use tools" in prompt
    assert "one JSON object" in prompt
    assert "256 characters" in prompt


def test_chat_without_options_still_forbids_tools() -> None:
    client = ACPClient(ACPConfig())
    captured: list[str] = []
    client._send_prompt = lambda prompt: (captured.append(prompt), "ok")[1]  # type: ignore[assignment]

    client.chat([{"role": "user", "content": "hello"}])

    assert "Do NOT use tools" in captured[0]
    assert "one JSON object" not in captured[0]


# ── S-5 independence annotation ─────────────────────────────────────────


def test_health_marks_acp_reviewer_not_independent(monkeypatch) -> None:
    monkeypatch.setattr(health.shutil, "which", lambda name: "C:/bin/claude")

    result = health.check_acp_agent("claude")

    assert result.status == "pass"
    assert "independent_reviewer=false" in result.detail


# ── factory wiring ──────────────────────────────────────────────────────


def test_create_llm_client_passes_run_scope(monkeypatch) -> None:
    captured: dict[str, object] = {}
    sentinel = object()

    def fake_from_rc_config(cls, config, *, run_id="", cwd=None):  # noqa: ANN001
        captured.update(run_id=run_id, cwd=cwd)
        return sentinel

    monkeypatch.setattr(
        ACPClient, "from_rc_config", classmethod(fake_from_rc_config),
    )

    result = create_llm_client(
        _rc_config(), run_id="run-42", cwd="/tmp/run-42",
    )

    assert result is sentinel
    assert captured == {"run_id": "run-42", "cwd": "/tmp/run-42"}
