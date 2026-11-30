"""A-6 checker: the probe must not add/remove files in the project directory."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys


def snapshot(root: pathlib.Path) -> set[str]:
    return {
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file()
    }


def main() -> int:
    project = pathlib.Path(sys.argv[1]).resolve()
    probe = sys.argv[2]
    out = project.parent / "a6_probe.json"

    before = snapshot(project)
    proc = subprocess.run(
        [sys.executable, probe, "--project", str(project), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    after = snapshot(project)
    payload = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps({
        "ok": before == after and payload["ok"],
        "probe_ok": payload["ok"],
        "added": sorted(after - before),
        "removed": sorted(before - after),
        "probe_exit": proc.returncode,
        "elapsed_sec": payload["elapsed_sec"],
        "budget_sec": 180,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
