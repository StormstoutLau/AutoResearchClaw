"""Tests for content-hash write grants (P-256 / R-253c)."""

from __future__ import annotations

import json

import pytest

from researchclaw.runtime.grant import (
    DENIED_NAME,
    GRANT_NAME,
    GrantDenied,
    granted_write_files,
    verify_grant,
    write_grant,
    write_granted,
)


def _denied_codes(stage_dir) -> list[str]:
    path = stage_dir / DENIED_NAME
    if not path.is_file():
        return []
    return [
        json.loads(line)["code"]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_granted_write_files_records_and_writes(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    written = granted_write_files(
        stage_dir, root, {"main.py": "print(1)\n", "data.py": "x = 1\n"},
        attempt=2,
    )
    assert written == ["data.py", "main.py"]
    assert (root / "main.py").read_text(encoding="utf-8") == "print(1)\n"
    grant = json.loads((stage_dir / GRANT_NAME).read_text(encoding="utf-8"))
    assert grant["attempt"] == 2
    assert set(grant["files"]) == {"main.py", "data.py"}
    assert verify_grant(stage_dir, root)["ok"] is True


def test_path_outside_root_is_denied(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    grant = write_grant(stage_dir, root, {"ok.py": "x = 1\n"})
    with pytest.raises(GrantDenied) as exc:
        write_granted(
            root / ".." / "evil.py", "x = 2\n",
            root=root, grant=grant, stage_dir=stage_dir,
        )
    assert exc.value.code == "path_outside_root"
    assert not (root.parent / "evil.py").exists()


def test_digest_mismatch_is_denied(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    grant = write_grant(stage_dir, root, {"main.py": "print(1)\n"})
    with pytest.raises(GrantDenied) as exc:
        write_granted(
            root / "main.py", "print(2)\n",
            root=root, grant=grant, stage_dir=stage_dir,
        )
    assert exc.value.code == "digest_mismatch"
    assert not (root / "main.py").exists()
    assert _denied_codes(stage_dir) == ["digest_mismatch"]


def test_verify_detects_tampering(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    granted_write_files(stage_dir, root, {"main.py": "print(1)\n"})
    (root / "main.py").write_text("print(2)\n", encoding="utf-8")
    report = verify_grant(stage_dir, root)
    assert report["ok"] is False
    assert [item["path"] for item in report["mismatches"]] == ["main.py"]
    assert "grant_digest_drift" in _denied_codes(stage_dir)


def test_verify_detects_missing_file(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    granted_write_files(stage_dir, root, {"main.py": "print(1)\n"})
    (root / "main.py").unlink()
    report = verify_grant(stage_dir, root)
    assert report["ok"] is False
    assert report["missing"] == ["main.py"]
    assert "grant_file_missing" in _denied_codes(stage_dir)


def test_repair_batch_can_refresh_grant(tmp_path) -> None:
    stage_dir = tmp_path / "stage-10"
    root = stage_dir / "experiment"
    granted_write_files(stage_dir, root, {"main.py": "print(1)\n"})
    granted_write_files(stage_dir, root, {"main.py": "print(2)\n"})
    assert (root / "main.py").read_text(encoding="utf-8") == "print(2)\n"
    assert verify_grant(stage_dir, root)["ok"] is True
