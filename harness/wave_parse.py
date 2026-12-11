from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def sim_banner() -> str:
    p = RUNS / "sim.log"
    if not p.exists():
        return "尚未跑波形巡检"
    text = p.read_text(encoding="utf-8", errors="replace")
    if "TB_PASS" in text:
        return "波形巡检已绿"
    return "波形巡检未过"


def dual_banner() -> str:
    p = RUNS / "dualbook.log"
    if not p.exists():
        return "尚未跑双路巡检"
    text = p.read_text(encoding="utf-8", errors="replace")
    return "双路巡检已绿" if "TB_PASS dual book" in text else "双路巡检未过"


def _dual_names() -> set[str]:
    try:
        from harness import dual_book
    except Exception:  # 缺依赖时退回空集，不影响既有基线
        return set()
    return {spec["name"] for spec in dual_book.SCENARIOS}


def scenario_rows() -> list[list[str]]:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    base_ok = "已绿" in sim_banner()
    dual_ok = "已绿" in dual_banner()
    dual_names = _dual_names()
    rows: list[list[str]] = []
    for i, n in enumerate(names, 1):
        # 双路四套样本的核验状态取自独立双路巡检，不与基线波形混用。
        ok = dual_ok if n in dual_names else base_ok
        rows.append([str(i), n, "可核" if ok else "待跑"])
    return rows
