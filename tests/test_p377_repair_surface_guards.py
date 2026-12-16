"""P-377 (G-1/G-2): structural preservation for symbol replacement + class-anchor edits."""

from __future__ import annotations

import ast
from types import SimpleNamespace

import pytest

from researchclaw.pipeline import patch_edit
from researchclaw.pipeline.stage_impls import _code_generation as cg

_BASE_SOURCE = '''\
import torch.nn as nn


class BaseMonitor(nn.Module):
    threshold = 0.0

    def __init__(self, feature_dim, config):
        super().__init__()
        self.feature_dim = int(feature_dim)

    def forward(self, x):
        return x

    def _as_batch(self, x):
        return x

    def _bool_mask(self, mask, t, device):
        return mask
'''

_FULL_REPLACEMENT = '''\
class BaseMonitor(nn.Module):
    threshold = 0.0

    def __init__(self, feature_dim, config):
        super().__init__()
        self.feature_dim = int(feature_dim)

    def forward(self, x):
        return x * 2

    def _as_batch(self, x):
        return x

    def _bool_mask(self, mask, t, device):
        return mask

    def score(self, dataset=None):
        return None
'''


def _class_methods(code: str, cls_name: str) -> list[str]:
    tree = ast.parse(code)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            return [
                child.name
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
    raise AssertionError(f"class {cls_name} not found")


# ---------------------------------------------------------------- G-1


def test_replace_symbol_accepts_preserved_surface_and_additions() -> None:
    merged = cg._replace_symbol(_BASE_SOURCE, "BaseMonitor", _FULL_REPLACEMENT)
    assert merged is not None
    assert "return x * 2" in merged
    assert "def score" in merged
    compile(merged, "methods.py", "exec")


def test_replace_symbol_rejects_method_loss() -> None:
    replacement = _FULL_REPLACEMENT.replace(
        "    def score(self, dataset=None):\n        return None\n", "",
    ).replace(
        "    def _bool_mask(self, mask, t, device):\n        return mask\n", "",
    )
    assert cg._replace_symbol(_BASE_SOURCE, "BaseMonitor", replacement) is None


def test_replace_symbol_rejects_base_class_loss() -> None:
    replacement = _FULL_REPLACEMENT.replace(
        "class BaseMonitor(nn.Module):", "class BaseMonitor:",
    )
    assert cg._replace_symbol(_BASE_SOURCE, "BaseMonitor", replacement) is None


def test_replace_symbol_rejects_class_attribute_loss() -> None:
    replacement = _FULL_REPLACEMENT.replace("    threshold = 0.0\n", "")
    assert cg._replace_symbol(_BASE_SOURCE, "BaseMonitor", replacement) is None


def test_replace_symbol_keeps_function_replacement_behaviour() -> None:
    source = "def helper(x):\n    return x\n"
    merged = cg._replace_symbol(
        source, "helper", "def helper(x):\n    return x + 1\n",
    )
    assert merged is not None
    assert "return x + 1" in merged


def test_probe_symbol_repair_rejects_surface_regression(monkeypatch) -> None:
    bare = (
        "```python\n"
        "class BaseMonitor:\n"
        "    def __init__(self, config=None, model=None, dataset=None):\n"
        "        self.config = config\n"
        "```\n"
    )
    monkeypatch.setattr(
        cg, "_request_repair_response",
        lambda *a, **k: SimpleNamespace(content=bare),
    )
    pm = SimpleNamespace(
        sub_prompt=lambda *a, **k: SimpleNamespace(system="", user=""),
    )
    assert cg._probe_symbol_repair(
        object(), pm, "methods.py", _BASE_SOURCE, "BaseMonitor",
        "monitor_inputs:BaseMonitor",
    ) is None


# ---------------------------------------------------------------- G-2


_CLASS_SOURCE = '''\
class Runner:
    def __init__(self):
        self.value = 1

    def first(self):
        return self.value

    def second(self):
        return self.value
'''


def test_patch_edit_insert_after_dotted_class_method() -> None:
    reply = (
        "@@INSERT runner.py after=Runner.first\n"
        "---NEW---\n"
        "def inserted(self):\n"
        "    return self.value + 1\n"
        "@@END\n"
    )
    result = patch_edit.apply_edits(
        _CLASS_SOURCE, patch_edit.parse_edit_reply(reply), file_name="runner.py",
    )
    assert _class_methods(result.text, "Runner") == [
        "__init__", "first", "inserted", "second",
    ]
    assert "    def inserted(self):" in result.text


def test_patch_edit_insert_after_unique_bare_method_anchor() -> None:
    reply = (
        "@@INSERT runner.py after=first\n"
        "---NEW---\n"
        "def inserted(self):\n"
        "    return self.value + 1\n"
        "@@END\n"
    )
    result = patch_edit.apply_edits(
        _CLASS_SOURCE, patch_edit.parse_edit_reply(reply), file_name="runner.py",
    )
    assert "inserted" in _class_methods(result.text, "Runner")


def test_patch_edit_bare_method_anchor_ambiguous_raises() -> None:
    source = (
        "class A:\n    def run(self):\n        return 1\n\n"
        "class B:\n    def run(self):\n        return 2\n"
    )
    reply = (
        "@@INSERT x.py after=run\n---NEW---\ndef extra(self):\n    return 3\n"
        "@@END\n"
    )
    with pytest.raises(patch_edit.PatchError) as excinfo:
        patch_edit.apply_edits(
            source, patch_edit.parse_edit_reply(reply), file_name="x.py",
        )
    assert excinfo.value.code == "anchor_missing"


def test_patch_edit_insert_after_top_level_still_works() -> None:
    source = "def a():\n    return 1\n\n\ndef b():\n    return 2\n"
    reply = (
        "@@INSERT x.py after=a\n---NEW---\ndef c():\n    return 3\n@@END\n"
    )
    result = patch_edit.apply_edits(
        source, patch_edit.parse_edit_reply(reply), file_name="x.py",
    )
    assert "def c():" in result.text
    assert result.text.index("def c()") < result.text.index("def b()")


def test_probe_block_edit_repair_supports_class_method_anchor(monkeypatch) -> None:
    source = (
        "class BaseMonitor:\n"
        "    def forward(self, x):\n"
        "        return x\n\n"
        "    def _bool_mask(self, mask, t, device):\n"
        "        return mask\n"
    )
    reply = (
        "@@INSERT methods.py after=BaseMonitor._bool_mask\n"
        "---NEW---\n"
        "def _new_helper(self, x):\n"
        "    return x\n"
        "@@END\n"
    )
    monkeypatch.setattr(
        cg, "_chat_with_prompt",
        lambda *a, **k: SimpleNamespace(content=reply),
    )
    pm = SimpleNamespace(system=lambda name: "")
    patched = cg._probe_block_edit_repair(
        object(), pm, "methods.py", source, "issues",
    )
    assert patched is not None
    assert "_new_helper" in _class_methods(patched, "BaseMonitor")
    compile(patched, "methods.py", "exec")
