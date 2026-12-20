"""P-401 Stage 09 experiment-plan truncation recovery and diagnostics.

Pins:
- three-domain ``experiment_design`` prompt declares a 16384 output budget;
- primary call starts at >=16384 and retries once at 32768 when truncated;
- truncated partial YAML never reaches ensure_methods/identifiability/metric
  contract gates;
- exhaustion returns PAUSED + E_PLAN_TRUNCATED + explicit plan_meta metadata;
- recovery switch off restores legacy behavior;
- strict YAML retry uses 16384 and classifies truncation as exhaustion;
- generation metadata is written to plan_meta on success and failures.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from researchclaw.config import RCConfig
from researchclaw.pipeline.stages import StageStatus
from researchclaw.prompts import PromptManager

_COMPLETE_PLAN_YAML = """\
objectives:
  - detect change points
datasets:
  - synthetic
baselines:
  - arima
proposed_methods:
  - proposed
ablations:
  - ablation_a
metrics:
  - f1
controls:
  positive:
    condition_ref: proposed
    expected_direction: increase
  negative:
    condition_ref: ablation_a
    expected_direction: no_effect
ground_truth:
  definition: annotated change points
  ambiguity_rule: +-3 rows
metric_definition:
  name: f1
  primary_metric: f1
  direction: maximize
power:
  seeds: 5
"""

_PARTIAL_PLAN_YAML = """\
objectives:
  - detect change points
datasets:
  - synthetic
baselines:
  - arima
proposed_methods:
  - proposed
regime_factors:
  - volatility
"""


def _config(tmp_path: Path) -> RCConfig:
    return RCConfig.from_dict(
        {
            "project": {"name": "rc-test", "mode": "docs-first"},
            "research": {
                "topic": "change point detection",
                "domains": ["ml"],
                "daily_paper_count": 2,
                "quality_threshold": 8.2,
            },
            "runtime": {"timezone": "UTC"},
            "notifications": {
                "channel": "local",
                "on_stage_start": True,
                "on_stage_fail": False,
                "on_gate_required": True,
            },
            "knowledge_base": {"backend": "markdown", "root": str(tmp_path / "kb")},
            "llm": {
                "provider": "openai-compatible",
                "base_url": "http://localhost:1234/v1",
                "api_key_env": "RC_TEST_KEY",
                "api_key": "inline-test-key",
                "primary_model": "fake-model",
                "fallback_models": [],
            },
            "experiment": {"mode": "sandbox"},
        },
        project_root=tmp_path,
        check_paths=False,
    )


class _ScriptedTruncationLLM:
    """Scripted LLM returning configurable finish_reason/truncated responses."""

    def __init__(
        self,
        replies: list[dict[str, Any]],
        *,
        raise_on_call: int | None = None,
    ) -> None:
        self.replies = list(replies)
        self.raise_on_call = raise_on_call
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, str]], **kwargs: Any):
        from researchclaw.llm.client import LLMResponse

        call_no = len(self.calls) + 1
        self.calls.append({"messages": messages, "kwargs": dict(kwargs)})
        if self.raise_on_call == call_no:
            raise RuntimeError("provider rejected retry budget")
        reply = self.replies[min(call_no - 1, len(self.replies) - 1)]
        return LLMResponse(
            content=reply["content"],
            model="fake-model",
            finish_reason=reply.get("finish_reason", "stop"),
            truncated=reply.get("truncated", False),
            completion_tokens=reply.get("completion_tokens", 100),
        )


def _reply(
    content: str,
    *,
    finish_reason: str = "stop",
    truncated: bool = False,
    completion_tokens: int = 100,
) -> dict[str, Any]:
    return {
        "content": content,
        "finish_reason": finish_reason,
        "truncated": truncated,
        "completion_tokens": completion_tokens,
    }


def _run_stage9(tmp_path: Path, llm: Any):
    from researchclaw.adapters import AdapterBundle
    from researchclaw.pipeline.stage_impls import _experiment_design as ed

    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    stage_dir = run_dir / "stage-09"
    stage_dir.mkdir(parents=True, exist_ok=True)
    prior = run_dir / "stage-08"
    prior.mkdir(parents=True, exist_ok=True)
    (prior / "hypotheses.md").write_text(
        "# Hypotheses\n\nH1: hidden-state monitors detect change points.\n",
        encoding="utf-8",
    )
    result = ed._execute_experiment_design(
        stage_dir, run_dir, _config(tmp_path), AdapterBundle(), llm=llm,
    )
    return result, stage_dir


@pytest.mark.parametrize("domain", ["ml", "hep_ph", "biology_metabolic"])
def test_experiment_design_prompt_declares_16384_budget(domain: str) -> None:
    pm = PromptManager(domain=domain)
    assert pm.max_tokens("experiment_design") == 16384


def test_primary_call_uses_16384_and_success_writes_plan_meta(tmp_path: Path) -> None:
    llm = _ScriptedTruncationLLM(
        [_reply(_COMPLETE_PLAN_YAML, completion_tokens=4321)]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert result.status == StageStatus.DONE
    assert llm.calls[0]["kwargs"].get("max_tokens") == 16384
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "ok"
    assert meta["attempts"] == 1
    assert meta["max_tokens_tried"] == [16384]
    assert meta["finish_reason"] == "stop"
    assert meta["truncated"] is False
    assert meta["completion_tokens"] == 4321
    assert meta["truncation_detected"] is False
    assert meta["truncation_recovered"] is False
    assert "metric_definition" in meta["received_keys"]


def test_truncation_retries_once_at_32768_and_records_recovered_meta(
    tmp_path: Path,
) -> None:
    llm = _ScriptedTruncationLLM(
        [
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=8192,
            ),
            _reply(_COMPLETE_PLAN_YAML, completion_tokens=10082),
        ]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert result.status == StageStatus.DONE
    assert [c["kwargs"].get("max_tokens") for c in llm.calls] == [16384, 32768]
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "truncated_recovered"
    assert meta["attempts"] == 2
    assert meta["max_tokens_tried"] == [16384, 32768]
    assert meta["finish_reason"] == "stop"
    assert meta["truncated"] is False
    assert meta["completion_tokens"] == 10082
    assert meta["truncation_detected"] is True
    assert meta["truncation_recovered"] is True
    assert (stage_dir / "exp_plan.yaml").exists()


@pytest.mark.parametrize(
    "reply_kwargs",
    [
        {"finish_reason": "length", "truncated": True},
        {"finish_reason": "length", "truncated": False},
        {"finish_reason": "stop", "truncated": True},
    ],
)
def test_truncation_detection_uses_truncated_or_finish_reason_length(
    tmp_path: Path, reply_kwargs: dict[str, Any]
) -> None:
    llm = _ScriptedTruncationLLM(
        [
            _reply(_PARTIAL_PLAN_YAML, **reply_kwargs),
            _reply(_COMPLETE_PLAN_YAML),
        ]
    )
    result, _stage_dir = _run_stage9(tmp_path, llm)
    assert result.status == StageStatus.DONE
    assert [c["kwargs"].get("max_tokens") for c in llm.calls] == [16384, 32768]


def test_truncation_exhaustion_is_paused_plan_truncated_and_bypasses_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import researchclaw.plan.exp_plan as exp_plan

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ensure_methods must not run on truncated output")

    monkeypatch.setattr(exp_plan, "ensure_methods", _boom)
    llm = _ScriptedTruncationLLM(
        [
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=16384,
            ),
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=32768,
            ),
        ]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert result.status == StageStatus.PAUSED
    assert result.decision == "plan_truncated"
    assert result.error is not None
    assert result.error.startswith("E_PLAN_TRUNCATED")
    assert "E_IDENTIFIABILITY_GAPS" not in result.error
    assert "E_METRIC_CONTRACT_INVALID" not in result.error
    assert [c["kwargs"].get("max_tokens") for c in llm.calls] == [16384, 32768]
    assert not (stage_dir / "exp_plan.yaml").exists()

    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "truncated_exhausted"
    assert meta["error_code"] == "E_PLAN_TRUNCATED"
    assert meta["attempts"] == 2
    assert meta["max_tokens_tried"] == [16384, 32768]
    assert meta["finish_reason"] == "length"
    assert meta["truncated"] is True
    assert meta["completion_tokens"] == 32768
    assert meta["truncation_detected"] is True
    assert meta["truncation_recovered"] is False


def test_recovery_switch_off_restores_legacy_single_call_and_gate_attribution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from researchclaw.pipeline.stage_impls import _experiment_design as ed

    monkeypatch.setattr(ed, "EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED", False)
    llm = _ScriptedTruncationLLM(
        [
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=8192,
            ),
        ]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert len(llm.calls) == 1
    assert llm.calls[0]["kwargs"].get("max_tokens") == 16384
    assert result.status == StageStatus.PAUSED
    assert result.decision == "unidentifiable_design"
    assert result.error is not None and result.error.startswith("E_IDENTIFIABILITY_GAPS")
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "unidentifiable_design"
    assert "attempts" not in meta


def test_recovery_switch_off_success_does_not_write_plan_meta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from researchclaw.pipeline.stage_impls import _experiment_design as ed

    monkeypatch.setattr(ed, "EXPERIMENT_DESIGN_TRUNCATION_RECOVERY_ENABLED", False)
    llm = _ScriptedTruncationLLM([_reply(_COMPLETE_PLAN_YAML)])
    result, stage_dir = _run_stage9(tmp_path, llm)
    assert result.status == StageStatus.DONE
    assert len(llm.calls) == 1
    assert not (stage_dir / "plan_meta.json").exists()


def test_strict_yaml_retry_truncation_is_classified_as_exhausted(
    tmp_path: Path,
) -> None:
    llm = _ScriptedTruncationLLM(
        [
            _reply("not yaml at all — just prose"),
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=16384,
            ),
        ]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert result.status == StageStatus.PAUSED
    assert result.decision == "plan_truncated"
    assert result.error is not None and result.error.startswith("E_PLAN_TRUNCATED")
    assert [c["kwargs"].get("max_tokens") for c in llm.calls] == [16384, 16384]
    assert not (stage_dir / "exp_plan.yaml").exists()
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "truncated_exhausted"
    assert meta["error_code"] == "E_PLAN_TRUNCATED"
    assert meta["finish_reason"] == "length"
    assert meta["truncated"] is True
    assert meta["truncation_detected"] is True


def test_strict_yaml_retry_success_records_ok_meta(tmp_path: Path) -> None:
    llm = _ScriptedTruncationLLM(
        [
            _reply("not yaml at all — just prose"),
            _reply(_COMPLETE_PLAN_YAML),
        ]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)
    assert result.status == StageStatus.DONE
    assert [c["kwargs"].get("max_tokens") for c in llm.calls] == [16384, 16384]
    plan = yaml.safe_load((stage_dir / "exp_plan.yaml").read_text(encoding="utf-8"))
    assert plan["metric_definition"]["primary_metric"] == "f1"
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "ok"


def test_truncation_retry_provider_error_is_explicit_paused(
    tmp_path: Path,
) -> None:
    llm = _ScriptedTruncationLLM(
        [
            _reply(
                _PARTIAL_PLAN_YAML,
                finish_reason="length",
                truncated=True,
                completion_tokens=16384,
            ),
        ],
        raise_on_call=2,
    )
    result, stage_dir = _run_stage9(tmp_path, llm)

    assert result.status == StageStatus.PAUSED
    assert result.decision == "plan_truncated"
    assert result.error is not None and result.error.startswith("E_PLAN_TRUNCATED")
    assert not (stage_dir / "exp_plan.yaml").exists()
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "truncated_retry_error"
    assert meta["error_code"] == "E_PLAN_TRUNCATED"
    assert meta["attempts"] == 1
    assert meta["max_tokens_tried"] == [16384, 32768]
    assert "provider rejected" in meta["retry_error"]


def test_complete_plan_gate_failure_still_carries_generation_meta(
    tmp_path: Path,
) -> None:
    incomplete = _COMPLETE_PLAN_YAML.split("controls:")[0]
    llm = _ScriptedTruncationLLM(
        [_reply(incomplete, completion_tokens=900)]
    )
    result, stage_dir = _run_stage9(tmp_path, llm)
    assert result.status == StageStatus.PAUSED
    assert result.decision == "unidentifiable_design"
    meta = json.loads((stage_dir / "plan_meta.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "unidentifiable_design"
    assert meta["attempts"] == 1
    assert meta["max_tokens_tried"] == [16384]
    assert meta["truncated"] is False
    assert meta["completion_tokens"] == 900
