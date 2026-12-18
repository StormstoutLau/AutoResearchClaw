"""P-393: Stage 10 contract guards (segmented detail, data entry, probe repair)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from researchclaw.config import CodeAgentConfig
from researchclaw.pipeline import code_agent
from researchclaw.pipeline.code_agent import CodeAgent
from researchclaw.pipeline import codegen_evidence as evidence
from researchclaw.pipeline.contract_registry import declaration_mentions_loader
from researchclaw.pipeline.integration_probe import run_probe
from researchclaw.pipeline.stage_impls import _code_generation as cg


# --------------------------------------------------------------- S-1 segmented blueprint
SKELETON = """```yaml
files:
  - name: config.py
    generation_order: 1
    dependencies: []
    purpose: Config
    max_lines: 60
  - name: data.py
    generation_order: 2
    dependencies: [config.py]
    purpose: Data
    max_lines: 200
```"""

DETAILS_OK = """```yaml
files:
  - name: config.py
    required_symbols:
      - name: SEED
  - name: data.py
    functions:
      - name: get_dataset
        signature: (config) -> dict
```"""


def _resp(content: str, *, truncated: bool = False):
    return SimpleNamespace(
        content=content,
        truncated=truncated,
        finish_reason="length" if truncated else "stop",
        model="fake",
    )


def _agent(tmp_path: Path) -> CodeAgent:
    class _PM:
        def sub_prompt(self, name, **kwargs):  # noqa: ANN001
            return SimpleNamespace(system="sys", user="plan", version="test")

        def system(self, name):  # noqa: ANN001
            return "sys"

    return CodeAgent(
        llm=None,
        prompts=_PM(),
        config=CodeAgentConfig(
            review_max_rounds=0,
            hard_validation=False,
            exec_fix_max_iterations=0,
        ),
        stage_dir=tmp_path,
    )


def test_segmented_detail_retry_then_adopt(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    calls: list[str] = []

    def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
        calls.append(user)
        if "Elaborate ONLY" not in user:
            return _resp(SKELETON)
        if "could not be parsed as YAML" in user:
            return _resp(DETAILS_OK)
        return _resp("not yaml at all")

    agent._chat = fake_chat  # type: ignore[assignment]
    blueprint, _ = agent._segmented_blueprint("sys", "prompt", budget=65536)

    assert blueprint is not None
    assert len(calls) == 3
    files = {f["name"]: f for f in blueprint["files"]}
    assert files["data.py"]["functions"][0]["name"] == "get_dataset"
    detail = agent._codegen_diag["blueprint_segmentation_detail"]
    assert detail["adopted"] is True
    assert detail["detail_retries"] == 1
    assert detail["detail_failures"] == []
    assert detail["missing_files"] == []


def test_segmented_detail_unparseable_fails_closed(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    calls: list[str] = []

    def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
        calls.append(user)
        if "Elaborate ONLY" in user:
            return _resp("not yaml at all")
        return _resp(SKELETON)

    agent._chat = fake_chat  # type: ignore[assignment]
    blueprint, text = agent._segmented_blueprint("sys", "prompt", budget=65536)

    assert blueprint is None
    assert text == ""
    assert len(calls) == 3  # skeleton + detail + one retry
    detail = agent._codegen_diag["blueprint_segmentation_detail"]
    assert detail["adopted"] is False
    assert detail["detail_retries"] == 1
    assert detail["detail_failures"] == ["config.py", "data.py"]
    assert detail["missing_files"] == ["config.py", "data.py"]


def test_segmented_detail_partial_merge_fails_closed(tmp_path: Path) -> None:
    agent = _agent(tmp_path)

    def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
        if "Elaborate ONLY" in user:
            return _resp(
                "```yaml\nfiles:\n  - name: config.py\n    functions: []\n"
                "    required_symbols:\n      - name: SEED\n```"
            )
        return _resp(SKELETON)

    agent._chat = fake_chat  # type: ignore[assignment]
    blueprint, _ = agent._segmented_blueprint("sys", "prompt", budget=65536)

    assert blueprint is None
    detail = agent._codegen_diag["blueprint_segmentation_detail"]
    assert detail["missing_files"] == ["data.py"]


def test_segmented_detail_guard_rollback_keeps_skeleton(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(code_agent, "BLUEPRINT_DETAIL_GUARD_ENABLED", False)
    agent = _agent(tmp_path)

    def fake_chat(system, user, **kwargs):  # noqa: ANN001, ANN003
        if "Elaborate ONLY" in user:
            return _resp("not yaml at all")
        return _resp(SKELETON)

    agent._chat = fake_chat  # type: ignore[assignment]
    blueprint, _ = agent._segmented_blueprint("sys", "prompt", budget=65536)

    assert blueprint is not None
    assert len(blueprint["files"]) == 2


# --------------------------------------------------------------- S-2 data entry
def _dataloader_blueprint() -> dict:
    return {
        "files": [
            {"name": "config.py", "generation_order": 1},
            {
                "name": "data.py",
                "generation_order": 2,
                "functions": [
                    {
                        "name": "load_dataset",
                        "signature": "(cfg) -> dict[str, torch.utils.data.DataLoader]",
                        "pseudocode": "return {'train': DataLoader(...)}",
                    },
                ],
            },
        ],
    }


def test_declaration_mentions_loader_is_explicit_only() -> None:
    assert declaration_mentions_loader(
        {"name": "load_dataset", "signature": "(cfg) -> dict[str, DataLoader]"}
    )
    assert declaration_mentions_loader({"name": "load_dataset"}) is False


def test_ensure_data_entry_injects_for_dataloader_load_dataset(monkeypatch) -> None:
    blueprint = _dataloader_blueprint()
    assert evidence.ensure_data_entry_contract(blueprint) is True
    names = [fn["name"] for fn in blueprint["files"][1]["functions"]]
    assert names == ["load_dataset", "get_dataset"]
    assert evidence.ensure_data_entry_contract(blueprint) is False

    monkeypatch.setattr(evidence, "DATA_ENTRY_CANONICAL_GUARD_ENABLED", False)
    legacy = _dataloader_blueprint()
    assert evidence.ensure_data_entry_contract(legacy) is False


def _write_probe_project(root: Path, data_code: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.py").write_text("class Config:\n    seed = 0\n", encoding="utf-8")
    (root / "data.py").write_text(data_code, encoding="utf-8")
    (root / "models.py").write_text(
        "class Model:\n    def forward(self, x):\n        return x\n\n\n"
        "def train_model(config, dataset):\n"
        "    return Model(), {'loss': 0.0}\n",
        encoding="utf-8",
    )
    (root / "monitors.py").write_text(
        "class Monitor:\n"
        "    def __init__(self, config):\n"
        "        self.config = config\n\n"
        "    def fit_calibration(self, model, dataset):\n"
        "        self.cal = dataset['X']\n\n"
        "    def score(self, model, dataset):\n"
        "        return dataset['X'][:, 0]\n",
        encoding="utf-8",
    )
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    pass\n", encoding="utf-8"
    )
    return root


_LOADER_PLUS_GET = '''
import numpy as np


class DataLoader:
    pass


def load_dataset(cfg):
    return {"train": DataLoader()}


def get_dataset(config):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(128, 4))
    y = rng.normal(size=128)
    return {
        "X": X,
        "y_next": y,
        "cal_mask": np.ones(128, dtype=bool),
        "test_mask": np.ones(128, dtype=bool),
    }
'''


def test_probe_prefers_get_dataset_over_load_dataset(tmp_path: Path) -> None:
    root = _write_probe_project(tmp_path / "exp", _LOADER_PLUS_GET)
    result = run_probe(root)

    assert result.ok, result.error
    step_names = [step["step"] for step in result.steps]
    assert "data:get_dataset" in step_names
    assert "data:load_dataset" not in step_names


def test_probe_broken_canonical_not_masked_by_load_dataset(tmp_path: Path) -> None:
    broken = '''
import numpy as np


def load_dataset(cfg):
    rng = np.random.default_rng(0)
    return {"X": rng.normal(size=(128, 4)), "y_next": rng.normal(size=128)}


def get_dataset(config):
    return {"not_x": 1}
'''
    root = _write_probe_project(tmp_path / "exp", broken)
    result = run_probe(root)

    assert result.ok is False
    assert result.failed_step == "dataset_shape"
    assert "no 'X'" in result.error
    step_names = [step["step"] for step in result.steps]
    assert "data:get_dataset" in step_names
    assert "data:load_dataset" not in step_names


# --------------------------------------------------------------- S-3 probe repair
_DATA_SOURCE = '''
import numpy as np


def load_dataset(cfg):
    return {}


def get_dataset(config):
    return {"X": np.zeros((128, 2)), "y_next": np.zeros(128)}
'''


def test_probe_symbols_for_dataset_shape_targets_data_entry() -> None:
    probe = SimpleNamespace(
        files=["data.py"], code="dataset_shape", target="data.py",
    )
    assert cg._probe_symbols_for_target(
        probe, "data.py", {"data.py": _DATA_SOURCE},
    ) == ["get_dataset", "load_dataset"]
    assert cg._probe_symbols_for_target(probe, "data.py") == []


def test_probe_should_retry_only_compiled_invalid_candidates(monkeypatch) -> None:
    assert cg._probe_should_retry_after_rejections(0, 1, 1) is True
    assert cg._probe_should_retry_after_rejections(0, 1, 3) is False
    assert cg._probe_should_retry_after_rejections(0, 0, 1) is False
    assert cg._probe_should_retry_after_rejections(1, 0, 3) is True

    monkeypatch.setattr(cg, "PROBE_REPAIR_RESILIENCE_ENABLED", False)
    assert cg._probe_should_retry_after_rejections(0, 1, 1) is False


def test_probe_candidate_rejected_trace_recorded(tmp_path: Path) -> None:
    cg._probe_repair_reject_trace(
        tmp_path,
        target="data.py",
        round_no=1,
        reason="continuation_invalid",
        error="unindent does not match any outer indentation level",
        continuation_used=True,
    )
    lines = (tmp_path / "repair_trace.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[-1])
    assert row["phase"] == "probe_candidate_rejected"
    assert row["file"] == "data.py"
    assert row["attempt"] == 1
    assert row["max_attempts"] == cg.PROBE_REPAIR_ROUNDS
    assert row["reason"] == "continuation_invalid"
    assert row["rejected"] == ["data.py"]
    assert row["continuation_used"] is True
    assert "unindent" in row["error_summary"]


def test_request_repair_response_marks_continuation(monkeypatch) -> None:
    def fake_chat(llm, system, user, **kwargs):  # noqa: ANN001, ANN003
        return SimpleNamespace(
            content="partial\n", truncated=True, finish_reason="length",
            model="fake", prompt_tokens=1, completion_tokens=2, total_tokens=3,
        )

    def fake_cont(llm, system, prompt, partial, max_tokens=0):  # noqa: ANN001
        return SimpleNamespace(
            content="rest\n", truncated=False, finish_reason="stop",
            model="fake", prompt_tokens=1, completion_tokens=2, total_tokens=3,
        )

    monkeypatch.setattr(cg, "_chat_with_prompt", fake_chat)
    monkeypatch.setattr(cg, "_chat_continuation", fake_cont)
    resp = cg._request_repair_response(object(), "sys", "user", max_tokens=100)

    assert resp.content == "partial\nrest\n"
    assert resp.continuation_used is True
