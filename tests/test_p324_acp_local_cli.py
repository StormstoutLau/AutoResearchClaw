"""P-324: local ACP CLI — env passthrough and answer-preserving strip."""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

import yaml

from researchclaw import health
from researchclaw.config import RCConfig, validate_config
from researchclaw.llm.acp_client import ACPClient, ACPConfig
from researchclaw.utils.thinking_tags import strip_thinking_tags

AC_CONFIG = """\
project:
  name: demo
research:
  topic: ACP test
runtime:
  timezone: UTC
notifications:
  channel: test
knowledge_base:
  root: kb
llm:
  provider: acp
  acp:
    agent: claude
"""

AC_ENV = {
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:15721",
    "ANTHROPIC_AUTH_TOKEN": "PROXY_MANAGED",
}

AC_ENV_YAML = (
    "    env:\n"
    "      ANTHROPIC_BASE_URL: http://127.0.0.1:15721\n"
    "      ANTHROPIC_AUTH_TOKEN: PROXY_MANAGED\n"
)

# Exact shape acpx 0.23.0 emits for one-line thinking plus a one-line answer.
LIVE_RAW = (
    '[thinking] The user is asking me to reply with exactly "ARC_ACP_OK". '
    "Simple.\n"
    "ARC_ACP_OK\n\n"
    "[done] end_turn\n"
)


def _write_config(tmp_path: Path, extra: str = "") -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(AC_CONFIG + extra, encoding="utf-8")
    return path


def test_config_parses_acp_env(tmp_path: Path) -> None:
    config = RCConfig.load(_write_config(tmp_path, AC_ENV_YAML), check_paths=False)

    assert config.llm.acp.env == tuple(sorted(AC_ENV.items()))


def test_validate_config_rejects_non_mapping_env(tmp_path: Path) -> None:
    data = yaml.safe_load(AC_CONFIG)
    data["llm"]["acp"]["env"] = "ANTHROPIC_BASE_URL=x"

    result = validate_config(data, check_paths=False)

    assert not result.ok
    assert any("llm.acp.env" in error for error in result.errors)


def test_from_rc_config_forwards_env(tmp_path: Path) -> None:
    config = RCConfig.load(_write_config(tmp_path, AC_ENV_YAML), check_paths=False)

    client = ACPClient.from_rc_config(config, run_id="p324")

    assert client.config.env == AC_ENV


def test_empty_env_keeps_inheritance() -> None:
    client = ACPClient(ACPConfig(agent="claude"))

    assert client._subprocess_env() is None


def test_every_run_call_receives_env(monkeypatch) -> None:  # noqa: ANN001
    calls: list[dict] = []

    def _run(cmd, **kwargs):  # noqa: ANN001, ANN003
        calls.append(kwargs)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("researchclaw.llm.acp_client.subprocess.run", _run)
    client = ACPClient(ACPConfig(agent="claude", env=dict(AC_ENV)))
    client._resolve_acpx = lambda: "acpx"  # type: ignore[method-assign]

    client._ensure_session()
    client.close()

    assert len(calls) == 3  # sessions ensure + warm-up + close
    for kwargs in calls:
        assert kwargs["env"]["ANTHROPIC_BASE_URL"] == AC_ENV["ANTHROPIC_BASE_URL"]
        assert "PATH" in kwargs["env"]  # inherited, not replaced


class _FakePopen:
    def __init__(self, cmd, **kwargs):  # noqa: ANN001, ANN003
        self.cmd = cmd
        self.kwargs = kwargs
        self.returncode = 0
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("")
        self.stderr = io.StringIO("")

    def wait(self, timeout=None):  # noqa: ANN001
        return 0

    def kill(self) -> None:
        return None


def test_prompt_popen_receives_env(monkeypatch) -> None:  # noqa: ANN001
    created: list[_FakePopen] = []

    def _popen(cmd, **kwargs):  # noqa: ANN001, ANN003
        proc = _FakePopen(cmd, **kwargs)
        created.append(proc)
        return proc

    monkeypatch.setattr("researchclaw.llm.acp_client.subprocess.Popen", _popen)
    client = ACPClient(ACPConfig(agent="claude", env=dict(AC_ENV)))
    client._session_ready = True

    client._send_prompt_cli("acpx", "hi")

    assert created
    assert created[0].kwargs["env"]["ANTHROPIC_AUTH_TOKEN"] == "PROXY_MANAGED"


def test_check_acp_auth_forwards_env(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(health.shutil, "which", lambda name: "C:/bin/claude")
    seen: dict[str, str] = {}

    def _chat(self, messages, **kwargs):  # noqa: ANN001, ANN003
        seen.update(self.config.env)
        return SimpleNamespace(content="ARC_ACP_OK")

    monkeypatch.setattr("researchclaw.llm.acp_client.ACPClient.chat", _chat)

    result = health.check_acp_auth("claude", env=dict(AC_ENV))

    assert result.status == "pass"
    assert seen == AC_ENV


def _stub_checks(monkeypatch, names: tuple[str, ...]) -> None:  # noqa: ANN001
    def _pass(*args, **kwargs):  # noqa: ANN001, ANN003
        return health.CheckResult("stub", "pass", "ok")

    for name in names:
        monkeypatch.setattr(health, name, _pass)


def test_doctor_probe_forwards_config_env(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    path = _write_config(tmp_path, AC_ENV_YAML)
    _stub_checks(monkeypatch, (
        "check_python_version", "check_yaml_import", "check_config_valid",
        "check_acp_agent", "check_sandbox_python", "check_matplotlib",
        "check_experiment_mode", "check_cli_agent",
    ))
    probed: dict = {}

    def _probe(agent, **kwargs):  # noqa: ANN001, ANN003
        probed.update(kwargs)
        return health.CheckResult("acp_auth", "pass", "ok")

    monkeypatch.setattr(health, "check_acp_auth", _probe)

    health.run_doctor(path, acp_probe=True)

    assert probed["env"] == AC_ENV


def test_strip_keeps_one_line_answer_after_thinking() -> None:
    assert strip_thinking_tags(LIVE_RAW) == "ARC_ACP_OK"


def test_strip_removes_indented_continuations() -> None:
    raw = (
        "[thinking] First line\n"
        "           second line\n"
        "           third line\n"
        "Answer line\n\n"
        "[done] end_turn\n"
    )

    assert strip_thinking_tags(raw) == "Answer line"


def test_strip_leaves_indented_text_outside_thinking() -> None:
    raw = " " * 11 + "code sample\n"

    assert strip_thinking_tags(raw) == raw


def test_acp_chat_returns_live_answer(monkeypatch) -> None:  # noqa: ANN001
    client = ACPClient(ACPConfig(agent="claude"))
    monkeypatch.setattr(ACPClient, "_send_prompt", lambda _s, _p: LIVE_RAW)

    content = client.chat([{"role": "user", "content": "ping"}]).content

    assert content == "ARC_ACP_OK"
