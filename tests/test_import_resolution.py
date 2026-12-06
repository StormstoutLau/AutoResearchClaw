"""P-296: stale imports after a module rename must fail fast.

B station run b/g7-baseline-p294 (2026-12-05): ``config.py`` existed but
``main.py``, ``monitors_ext.py`` and ``training.py`` imported
``experiment_config``; import smoke only warned, the probe failed at
``import_modules`` and both probe-repair rounds were spent on other files.
"""
from __future__ import annotations

from pathlib import Path

from researchclaw.pipeline.codegen_evidence import import_resolution_issues
from researchclaw.pipeline.stage_impls import _code_generation


CONFIG = "class Config:\n    seed = 0\n"
MAIN_STALE = (
    "from experiment_config import Config\n\n\n"
    "def main():\n    return Config.seed\n"
)


class TestImportResolutionIssues:
    def test_stale_local_import_is_reported(self) -> None:
        issues = import_resolution_issues(
            {"config.py": CONFIG, "main.py": MAIN_STALE},
        )
        assert issues
        assert "main.py" in issues[0]
        assert "experiment_config" in issues[0]
        assert "config.py" in issues[0]

    def test_existing_local_import_is_fine(self) -> None:
        files = {
            "config.py": CONFIG,
            "main.py": "from config import Config\n\n\ndef main():\n    return 0\n",
        }
        assert import_resolution_issues(files) == []

    def test_missing_third_party_is_not_reported(self) -> None:
        files = {
            "main.py": "from definitely_not_installed_xyz import Thing\n",
        }
        assert import_resolution_issues(files) == []

    def test_symbol_not_defined_locally_is_not_reported(self) -> None:
        files = {
            "config.py": CONFIG,
            "main.py": "from experiment_config import Missing\n",
        }
        assert import_resolution_issues(files) == []


class TestSmokeMissingLocalModule:
    def test_renamed_local_module_fails_smoke(self, tmp_path: Path) -> None:
        (tmp_path / "main.py").write_text(MAIN_STALE, encoding="utf-8")
        (tmp_path / "config.py").write_text(CONFIG, encoding="utf-8")
        failures, warnings = _code_generation._smoke_modules(
            {"main.py": MAIN_STALE, "config.py": CONFIG}, tmp_path,
        )
        assert failures
        assert "main.py" in failures[0]
        assert "experiment_config" in failures[0]
        assert warnings == []

    def test_unrelated_missing_package_stays_warning(self, tmp_path: Path) -> None:
        code = "import definitely_not_installed_xyz\n"
        (tmp_path / "main.py").write_text(code, encoding="utf-8")
        failures, warnings = _code_generation._smoke_modules(
            {"main.py": code}, tmp_path,
        )
        assert failures == []
        assert warnings and "import smoke" in warnings[0]


class TestLateWriteImportGuard:
    """P-297: a late write must not introduce a stale local import."""

    def test_merge_rejects_file_that_introduces_stale_import(self) -> None:
        original = {
            "config.py": CONFIG,
            "main.py": "from config import Config\n\n\ndef main():\n    return 0\n",
        }
        merged = _code_generation._merge_repair_files(
            original, {"main.py": MAIN_STALE},
        )
        assert merged == original

    def test_merge_accepts_file_that_fixes_stale_import(self) -> None:
        fixed = "from config import Config\n\n\ndef main():\n    return Config.seed\n"
        original = {"config.py": CONFIG, "main.py": MAIN_STALE}
        merged = _code_generation._merge_repair_files(original, {"main.py": fixed})
        assert merged["main.py"] == fixed

    def test_new_contract_issues_flags_introduced_import(self) -> None:
        before = {
            "config.py": CONFIG,
            "main.py": "from config import Config\n\n\ndef main():\n    return 0\n",
        }
        after = {"config.py": CONFIG, "main.py": MAIN_STALE}
        problems = _code_generation._new_contract_issues(before, after, None)
        assert any(problem.startswith("[imports]") for problem in problems)
