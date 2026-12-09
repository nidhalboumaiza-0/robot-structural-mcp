"""Verifica que ninguna herramienta cambie de nombre, título, anotaciones, descripción o esquema.

Uso:  .venv\\Scripts\\python.exe tests\\offline\\snapshot_test.py
"""

from __future__ import annotations

import asyncio
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from scripts.snapshot_tools import SNAPSHOT_PATH, collect_snapshot  # noqa: E402


def _diff_mode(expected: list[dict], actual: list[dict], mode: str) -> list[str]:
    exp_by_name = {t["name"]: t for t in expected}
    act_by_name = {t["name"]: t for t in actual}
    errors: list[str] = []
    if set(exp_by_name) != set(act_by_name):
        missing = sorted(set(exp_by_name) - set(act_by_name))
        extra = sorted(set(act_by_name) - set(exp_by_name))
        errors.append(f"[{mode}] conjunto de herramientas distinto: faltan={missing}, sobran={extra}")
    for name in sorted(set(exp_by_name) & set(act_by_name)):
        if exp_by_name[name] != act_by_name[name]:
            exp_txt = json.dumps(exp_by_name[name], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            act_txt = json.dumps(act_by_name[name], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            diff = "\n".join(difflib.unified_diff(exp_txt, act_txt, fromfile=f"expected:{name}", tofile=f"actual:{name}", lineterm=""))
            errors.append(f"[{mode}] cambio en '{name}':\n{diff}")
    return errors


def main() -> int:
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    actual = asyncio.run(collect_snapshot())
    assert len(actual["normal"]) == 111, f"Se esperaban 111 herramientas en normal, hay {len(actual['normal'])}"
    assert len(actual["read_only"]) == 43, f"Se esperaban 43 herramientas en read_only, hay {len(actual['read_only'])}"
    errors = _diff_mode(expected["normal"], actual["normal"], "normal") + _diff_mode(expected["read_only"], actual["read_only"], "read_only")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"snapshot_test: 2/2 correctas (normal={len(actual['normal'])}, read_only={len(actual['read_only'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
