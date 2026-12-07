"""P-322: ACP operability — auth policy plumbing and live auth probe."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from researchclaw import health
from researchclaw.config import RCConfig, validate_config
from researchclaw.llm.acp_client import ACPClient, ACPConfig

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


def _client(policy: str = "skip") -> ACPClient:
    client = ACPClient(ACPConfig(agent="claude", auth_policy=policy))
    client._resolve_acpx = lambda: "acpx"  # type: ignore[method-assign]
    return client


def _capture_run(monkeypatch) -> list[list[str]]:  # noqa: ANN001
    calls: list[list[str]] = []

    def _run(cmd, **kwargs):  # noqa: ANN001, ANN003
        calls.append(list(cmd))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("researchclaw.llm.acp_client.subprocess.run", _run)
    return calls


def test_session_and_warmup_forward_auth_policy(monkeypatch) -> None:  # noqa: ANN001
    calls = _capture_run(monkeypatch)
    client = _client("skip")

    client._ensure_session()

    assert calls
    assert all("--auth-policy" in cmd and "skip" in cmd for cmd in calls)


def test_prompt_paths_forward_auth_policy(monkeypatch) -> None:  # noqa: ANN001
    client = _client("fail")
    captured: list[list[str]] = []

    def _run(cmd, **kwargs):  # noqa: ANN001, ANN003
        captured.append(list(cmd))
        return SimpleNamespace(returncode=0, stdout="OK", stderr="")

    monkeypatch.setattr(client, "_run_acp_with_heartbeat", _run)

    client._send_prompt_cli("acpx", "hi")
    client._send_prompt_via_file("acpx", "hi")

    assert len(captured) == 2
    assert all("--auth-policy" in cmd and "fail" in cmd for cmd in captured)


def test_empty_policy_omits_flag(monkeypatch) -> None:  # noqa: ANN001
    calls = _capture_run(monkeypatch)
    client = _client("")

    client._ensure_session()

    assert calls
    assert all("--auth-policy" not in cmd for cmd in calls)


def test_config_parses_auth_policy(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        AC_CONFIG + "    auth_policy: SKIP\n",
        encoding="utf-8",
    )

    config = RCConfig.load(path, check_paths=False)

    assert config.llm.acp.auth_policy == "skip"


def test_validate_config_rejects_unknown_auth_policy(tmp_path: Path) -> None:
    data = yaml.safe_load(AC_CONFIG)
    data["llm"]["acp"]["auth_policy"] = "sometimes"

    result = validate_config(data, check_paths=False)

    assert not result.ok
    assert any("auth_policy" in error for error in result.errors)


def test_check_acp_auth_passes_on_round_trip(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(health.shutil, "which", lambda name: "C:/bin/claude")
    monkeypatch.setattr(
        "researchclaw.llm.acp_client.ACPClient.chat",
        lambda self, messages, **kwargs: SimpleNamespace(content="ARC_ACP_OK"),
    )

    result = health.check_acp_auth("claude", auth_policy="skip")

    assert result.status == "pass"
    assert "auth_policy=skip" in result.detail


def test_check_acp_auth_reports_missing_credentials(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(health.shutil, "which", lambda name: "C:/bin/claude")

    def _raise(self, messages, **kwargs):  # noqa: ANN001, ANN003
        raise RuntimeError(
            "ACP prompt failed (exit 1): [error] RUNTIME: Authentication required"
        )

    monkeypatch.setattr("researchclaw.llm.acp_client.ACPClient.chat", _raise)

    result = health.check_acp_auth("claude")

    assert result.status == "fail"
    assert "authentication" in result.detail.lower()
    assert "credential" in result.fix.lower()


def test_check_acp_auth_timeout_is_a_warning(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(health.shutil, "which", lambda name: "C:/bin/claude")

    def _raise(self, messages, **kwargs):  # noqa: ANN001, ANN003
        raise RuntimeError("ACP prompt timed out after 90s")

    monkeypatch.setattr("researchclaw.llm.acp_client.ACPClient.chat", _raise)

    result = health.check_acp_auth("claude")

    assert result.status == "warn"


def _stub_checks(monkeypatch, names: tuple[str, ...]) -> None:  # noqa: ANN001
    def _pass(*args, **kwargs):  # noqa: ANN001, ANN003
        return health.CheckResult("stub", "pass", "ok")

    for name in names:
        monkeypatch.setattr(health, name, _pass)


def test_doctor_probe_is_opt_in(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    path = tmp_path / "config.yaml"
    path.write_text(AC_CONFIG, encoding="utf-8")
    _stub_checks(monkeypatch, (
        "check_python_version", "check_yaml_import", "check_config_valid",
        "check_acp_agent", "check_sandbox_python", "check_matplotlib",
        "check_experiment_mode", "check_cli_agent",
    ))
    probed: list[int] = []
    monkeypatch.setattr(
        health, "check_acp_auth",
        lambda *a, **k: probed.append(1) or health.CheckResult("acp_auth", "pass", "ok"),
    )

    without = health.run_doctor(path)
    with_probe = health.run_doctor(path, acp_probe=True)

    assert "acp_auth" not in [c.name for c in without.checks]
    assert "acp_auth" in [c.name for c in with_probe.checks]
    assert probed == [1]
