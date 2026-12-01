"""Tests for the P-247 static silent-failure scan (E4)."""

from __future__ import annotations

from researchclaw.pipeline.metric_scan import has_hard_findings, scan_source


class TestScanSource:
    def test_clean_source_has_no_findings(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except RuntimeError as exc:
        raise RuntimeError("eval failed") from exc
"""
        assert scan_source(code) == []

    def test_broad_pass_handler_is_a_hard_finding(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except Exception:
        pass
"""
        findings = scan_source(code)
        assert [f.code for f in findings] == ["silent_except_pass"]
        assert findings[0].severity == "fail"
        assert has_hard_findings(findings) is True

    def test_bare_pass_handler_is_a_hard_finding(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except:
        pass
"""
        assert has_hard_findings(scan_source(code)) is True

    def test_narrow_pass_handler_is_a_warning(self) -> None:
        code = """
try:
    import optional_backend
except ImportError:
    pass
"""
        findings = scan_source(code)
        assert [f.code for f in findings] == ["silent_except_pass"]
        assert findings[0].severity == "warn"
        assert has_hard_findings(findings) is False

    def test_return_zero_is_a_hard_finding(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except Exception:
        return 0.0
"""
        findings = scan_source(code)
        assert [f.code for f in findings] == ["silent_fallback_return"]
        assert findings[0].severity == "fail"
        assert has_hard_findings(findings) is True

    def test_return_none_is_a_hard_finding(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except Exception:
        return None
"""
        findings = scan_source(code)
        assert findings[0].code == "silent_fallback_return"
        assert has_hard_findings(findings) is True

    def test_non_zero_constant_is_ignored(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except Exception:
        return -1
"""
        assert scan_source(code) == []

    def test_multiline_handler_is_not_flagged(self) -> None:
        code = """
def evaluate(model):
    try:
        return run_eval(model)
    except Exception:
        log_error()
        return 0.0
"""
        assert scan_source(code) == []

    def test_syntax_error_returns_empty(self) -> None:
        assert scan_source("def broken(:\n") == []
