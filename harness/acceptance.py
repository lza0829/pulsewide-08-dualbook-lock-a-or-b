"""交付验收：双路权威旁听 + 两件独立核验 + 翻面契约 + 冷启动持久化。

跑法（scripts/verify_task.sh 会调用）：

    PYTHONPATH=. python3 -m harness.acceptance [--json data/runs/acceptance.json]

分组的强制项：

* 独立核验一：波形巡检（``run_sim.sh`` 基线 + ``run_dualbook.sh`` 双路簿）自行过关；
* 独立核验二：综合晒单无锁存（``run_synth.sh``）自行过关，不借波形结论放行；
* 三页绑定（pages）：双路旁听页的权威身份、占空对照相对该权威的高拍描述、
  终局并读的灯色三者必须绑定同一路权威；旁听页与终局并读一旦分歧即判负；
  权威路身份不可核验（双路权威钩没接进改写）时，终局并读绝不能违规亮绿；
* 四套样本：主冲突、偏位不同冲突、甲乙互换冲突、单路对照全部复现；
  同一冲突样本按甲算与按乙算必须一绿一灭，绝不亮出同一种灯色；单路对照保持绿灯；
* 翻面契约：拨到另一侧后，主冲突样本与互换位置冲突样本的亮灭结论双双对调；
* 冷启动：另起干净进程（``-I``、无权威环境变量）读落盘选择，仍是同一路权威；
* 旁路旁听：第三条旁路已定型的单路结果不被串改；双线程并行读取维持原貌、不合并。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from harness import dual_book, dual_slot, suite

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
ACCEPTANCE_JSON = RUNS / "acceptance.json"


def _run_script(script: str, extra_env: dict[str, str] | None = None,
                timeout: int = 300) -> tuple[bool, str]:
    env = os.environ.copy()
    env.pop("PULSE_DUAL_AUTHORITY", None)
    env.pop("DUAL_AUTHORITY", None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / script)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout, env=env,
    )
    text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def _tail(text: str, n: int = 3) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return " | ".join(lines[-n:])


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, group: str, name: str, ok: bool, detail: str,
            skipped: bool = False) -> None:
        self.checks.append({"group": group, "name": name, "ok": bool(ok),
                            "detail": detail, "skipped": skipped})

    def group_ok(self, group: str) -> bool:
        return all(c["ok"] for c in self.checks if c["group"] == group)

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)


def _names_check(rep: Report) -> None:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    missing = [s["name"] for s in dual_book.SCENARIOS if s["name"] not in names]
    dup = len(names) != len(set(names))
    rep.add("names", "四套双路样本均已登记夹具名册",
            not missing and not dup,
            f"名册 {len(names)} 条；缺 {missing or '无'}；重复 {'有' if dup else '无'}")


def _independent_checks(rep: Report) -> None:
    ok_sim, log_sim = _run_script("run_sim.sh")
    rep.add("independent", "独立核验一 · 波形巡检基线", ok_sim, _tail(log_sim))
    ok_dual, log_dual = _run_script("run_dualbook.sh")
    rep.add("independent", "独立核验一 · 双路波形巡检", ok_dual, _tail(log_dual))
    ok_synth, log_synth = _run_script("run_synth.sh")
    rep.add("independent", "独立核验二 · 综合晒单无锁存", ok_synth, _tail(log_synth))


def _baseline_checks(rep: Report) -> None:
    for script, label in (
        ("run_duty.sh", "占空对照"),
        ("run_dead.sh", "死区空隙"),
        ("run_mid.sh", "中途改册"),
        ("run_batch.sh", "合装名册"),
    ):
        ok, log = _run_script(script)
        rep.add("baseline", f"{label}基线保持不变", ok, _tail(log))


def _sample_matrix_check(rep: Report) -> None:
    """四套样本 × 两侧权威：冲突灯色相反、单路保持绿灯。"""
    pv = dual_book.page_view()
    flip = pv["flip"]["by_authority"]
    auth_a, auth_b = dual_book.AUTH_A, dual_book.AUTH_B
    for spec in dual_book.SCENARIOS:
        sid = spec["id"]
        a = flip[auth_a][sid]
        b = flip[auth_b][sid]
        if spec["a_loaded"] and spec["b_loaded"] and spec["a"] != spec["b"]:
            # 双路冲突：两侧必须一绿一灭。
            ok = a["pass"] != b["pass"]
            rep.add("samples", f"双路冲突样本两侧灯色相反 · {spec['name']}", ok,
                    f"锁甲 {a['lamp']}（高拍 {a['highs']}）；锁乙 {b['lamp']}（高拍 {b['highs']}）")
        else:
            # 单路对照：两侧权威都必须保持绿灯（原有通过规矩不变）。
            ok = a["pass"] and b["pass"]
            rep.add("samples", f"单路对照两侧皆绿 · {spec['name']}", ok,
                    f"锁甲 {a['lamp']}；锁乙 {b['lamp']}（高拍 {a['highs']}）")
        # 权威路必须只采纳选中的那一路高拍。
        want_route = "甲路" if spec["a_loaded"] else "乙路"
        rep.add("samples", f"权威钩只采纳选中路高拍 · {spec['name']}/{auth_a}",
                a["route"] == want_route and a["duty_eff"] == (spec["a"] if spec["a_loaded"] else spec["b"]),
                f"权威路={a['route']} 采用档位={a['duty_eff']}")
    # 四套样本齐全。
    ids = {s["id"] for s in dual_book.SCENARIOS}
    need = {"dual_conflict", "dual_conflict_alt", "dual_swap", "single_route"}
    rep.add("samples", "四套样本齐全（主冲突/偏位不同/互换/单路对照）",
            need <= ids, " + ".join(sorted(ids)))


def _pages_check(rep: Report, tag: str) -> None:
    prefix = "翻面后三页绑定" if tag == "flip" else "三页绑定"
    pv = dual_book.page_view()
    nbr = suite.neighbor_view()
    duty = suite.run_duty()
    suite_view = suite.run_suite()
    ident = dual_slot.authority_identity()
    want = pv["authority"]

    rep.add("pages", f"{prefix} · 旁听页权威身份与终局同源",
            nbr.get("authority") == want and nbr.get("authority_verifiable") is True,
            f"旁听页权威={nbr.get('authority')} 可核验={nbr.get('authority_verifiable')}；"
            f"终局权威={want}")
    rep.add("pages", f"{prefix} · 占空对照与旁听页同权威字段",
            duty.get("authority") == want and duty.get("authority_label") == pv["authority_label"],
            f"占空={duty.get('authority')} 旁听={nbr.get('authority')}")
    # 主冲突样本灯色三页一致：旁听页写的权威灯色 == 终局灯色 == 台账灯色。
    lamp = next((s["lamp"] for s in pv["samples"] if s["id"] == "dual_conflict"), "未知")
    rep.add("pages", f"{prefix} · 主冲突灯色旁听页/终局一致",
            nbr.get("authority_lamp") == lamp == suite_view.get("lamp") is not None,
            f"旁听页={nbr.get('authority_lamp')} 终局={suite_view.get('lamp')} 台账={lamp}")
    # 占空对照按权威路的高拍描述必须能追到台账高拍。
    sample = next(s for s in pv["samples"] if s["id"] == "dual_conflict")
    duty_rows = duty.get("table", {}).get("rows", [])
    target = next((r for r in duty_rows if r and r[0] == f"高拍·{sample['name']}"), None)
    want_desc = f"权威 {sample['route']} 写入{sample['duty_eff']} → 高拍 {sample['highs']}，{sample['lamp']}"
    rep.add("pages", f"{prefix} · 占空对照高拍描述贴合权威路",
            bool(target and target[1] == want_desc),
            f"占空行={target} 期望={want_desc}")
    # 终局并读必须读同一份一致性结论且为真。
    rep.add("pages", f"{prefix} · 终局并读三页一致结论为真",
            bool(suite_view.get("ok")) and suite_view.get("authority") == want,
            f"终局 ok={suite_view.get('ok')} 权威={suite_view.get('authority')}")
    cons = dual_book.consistency_check()
    rep.add("pages", f"{prefix} · 一致性条款全过",
            cons["consistent"] and cons["authority"] == want,
            f"{cons['authority_label']}（{cons['authority']}）；"
            + "；".join(f"{c['name']}={'过' if c['ok'] else '不过'}" for c in cons["clauses"]))
    rep.add("pages", f"{prefix} · 权威路身份可核验（头文件已接入改写）",
            ident["verifiable"], ident["detail"])


def _flip_check(rep: Report) -> str:
    """拨到另一侧，核对翻面契约，再把权威拨回原侧。"""
    original, _src = dual_book.get_authority()
    other = (dual_book.AUTH_B if original == dual_book.AUTH_A else dual_book.AUTH_A)
    before = {s["id"]: s for s in dual_book.page_view(original)["samples"]}

    dual_book.set_authority(other)
    after_pv = dual_book.page_view()
    after = {s["id"]: s for s in after_pv["samples"]}

    rep.add("flip", "拨杆落到另一侧并落盘",
            after_pv["authority"] == other,
            f"{original} → {after_pv['authority']}（来源 {after_pv['authority_source']}）")
    for sid in dual_book.FLIP_PAIR_IDS:
        name = dual_book.SCENARIO_BY_ID[sid]["name"]
        rep.add("flip", f"翻面结论对调 · {name}",
                before[sid]["pass"] != after[sid]["pass"],
                f"{before[sid]['lamp']} → {after[sid]['lamp']}")
    # 冲突样本两侧绝不亮同一种灯色：每条冲突样本在翻面后灯色必须改变。
    for sid in dual_book.CONFLICT_IDS:
        name = dual_book.SCENARIO_BY_ID[sid]["name"]
        rep.add("flip", f"冲突样本不亮同色 · {name}",
                before[sid]["pass"] != after[sid]["pass"],
                f"锁{original[-1].upper()} {before[sid]['lamp']}；锁{other[-1].upper()} {after[sid]['lamp']}")
    rep.add("flip", "翻面后单路对照仍绿",
            after["single_route"]["pass"],
            f"单路对照 {after['single_route']['lamp']}（高拍 {after['single_route']['highs']}）")

    # 冷启动仿真：另起 shell 重跑双路簿，试验台读到的运行期权威必须是落盘的新权威。
    ok_dual, log_dual = _run_script("run_dualbook.sh")
    header_line = next(
        (ln.strip() for ln in log_dual.splitlines() if ln.strip().startswith("DUAL_HEADER")),
        "",
    )
    rep.add("flip", "翻面后重跑仿真读到的权威与落盘一致",
            ok_dual and f"authority={other}" in header_line
            and f"lock_a={dual_book.LOCK_OF[other]}" in header_line,
            f"{header_line or '缺少 DUAL_HEADER'}；脚本 {'通过' if ok_dual else '未过'}")
    rep.add("flip", "翻面后双路契约仍全过", ok_dual, _tail(log_dual))
    _pages_check(rep, "flip")

    dual_book.set_authority(original)
    ok_back, log_back = _run_script("run_dualbook.sh")
    back_header = next(
        (ln.strip() for ln in log_back.splitlines() if ln.strip().startswith("DUAL_HEADER")),
        "",
    )
    rep.add("flip", "权威拨回原侧并重跑仿真",
            ok_back and f"authority={original}" in back_header,
            f"{back_header or '缺少 DUAL_HEADER'}；脚本 {'通过' if ok_back else '未过'}")
    return original


def _cold_start_check(rep: Report, authority: str) -> None:
    """干净进程（-I、无权威环境变量）独立读取落盘权威。"""
    env = os.environ.copy()
    env.pop("PULSE_DUAL_AUTHORITY", None)
    env.pop("DUAL_AUTHORITY", None)
    code = (
        "import sys; sys.path.insert(0, %r);"
        "from harness import dual_book as d;"
        "auth, src = d.get_authority();"
        "ident = d.identity_status();"
        "print(auth, src, ident['verifiable'])"
    ) % str(ROOT)
    proc = subprocess.run([sys.executable, "-I", "-c", code], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=60, env=env)
    out = (proc.stdout or "").strip()
    parts = out.split()
    again = parts[0] if parts else ""
    source = parts[1] if len(parts) > 1 else ""
    verifiable = parts[2] if len(parts) > 2 else ""
    rep.add("cold", "冷启动新进程读到同一路权威",
            again == authority and source == "file" and verifiable == "True",
            f"新进程读到 {out or '空'}；期望 {authority} 来源 file、身份可核验")


def _neighbor_check(rep: Report) -> None:
    ok_script, log = _run_script("run_neighbor.sh")
    report = dual_slot.verify_neighbor_log()
    probe = dual_slot.probe_parallel()
    rep.add("neighbor", "双路旁听激励脚本", ok_script, _tail(log))
    rep.add("neighbor", "第三条旁路单路结果未被串改（甲跟 p / 乙跟 n）",
            report["ok"],
            "；".join(f"{c['name']}={'过' if c['ok'] else '不过'}" for c in report["checks"]))
    rep.add("neighbor", "旁路标记双线程并行读取维持原貌、不合并", probe["ok"],
            f"双线程 {probe['rounds']} 轮重读，{'无串扰' if probe['stress_ok'] else '有串扰'}；"
            f"甲={probe['a']} 乙={probe['b']}")


def _identity_gate_check(rep: Report) -> None:
    """权威钩未接入改写时，终局并读绝不能违规亮绿。

    临时把 rtl/active_dual.vh 改成与落盘权威相反的一侧（模拟「钩子没接进改写」），
    此刻 ``identity_status().verifiable`` 必须为假，终局并读不得报绿；随后恢复。
    """
    ident = dual_book.identity_status()
    if not ident["verifiable"]:
        # 当前已是不可核验状态：此时终局并读必须判负。
        view = suite.run_suite()
        rep.add("gate", "权威身份不可核验时终局并读不亮绿",
                view.get("ok") is False, f"终局 ok={view.get('ok')}；{ident['detail']}")
        return
    real = dual_book.HEADER.read_text(encoding="utf-8")
    wrong = dual_book.AUTH_B if ident["authority"] == dual_book.AUTH_A else dual_book.AUTH_A
    try:
        dual_book.HEADER.write_text(
            "// 人为制造「钩子未接入改写」：头文件与落盘权威相反\n"
            f"`define DUAL_LOCK_A {dual_book.LOCK_OF[wrong]}\n"
            f'`define DUAL_AUTHORITY "{wrong}"\n',
            encoding="utf-8",
        )
        bad_ident = dual_book.identity_status()
        view = suite.run_suite()
        rep.add("gate", "钩子未接入改写时权威身份判为不可核验",
                bad_ident["verifiable"] is False, bad_ident["detail"])
        rep.add("gate", "权威身份不可核验时终局并读不亮绿",
                view.get("ok") is False,
                f"终局 ok={view.get('ok')}（若为 true 即违规亮绿）")
    finally:
        dual_book.HEADER.write_text(real, encoding="utf-8")
    rep.add("gate", "恢复头文件后权威身份重新可核验",
            dual_book.identity_status()["verifiable"] is True,
            dual_book.identity_status()["detail"])


def _http_smoke(rep: Report) -> None:
    """对页面互证做一次 HTTP 级冒烟；本进程缺 fastapi 时记跳过。"""
    try:
        from fastapi.testclient import TestClient  # type: ignore
    except Exception as exc:  # noqa: BLE001
        rep.add("http", "控制面 HTTP 冒烟（本机无 fastapi，跳过）", True,
                f"未安装后端依赖：{exc.__class__.__name__}；Docker 镜像内会实测",
                skipped=True)
        return
    backend = str(ROOT / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from app.main import app  # type: ignore

    client = TestClient(app)
    pv = dual_book.page_view()
    edges = client.get("/api/dual")
    duty = client.post("/api/duty")
    nbr = client.post("/api/neighbor")
    bad = client.post("/api/dual/authority", json={"authority": "not_an_authority"})
    body = edges.json()
    nbr_body = nbr.json()
    ok = (
        edges.status_code == 200 and duty.status_code == 200
        and nbr.status_code == 200 and bad.status_code == 400
        and body.get("authority") == pv["authority"]
        and nbr_body.get("authority") == pv["authority"]
        and nbr_body.get("authority_verifiable") is True
        and duty.json().get("authority") == pv["authority"]
        and "raw" not in json.dumps(body)
    )
    rep.add("http", "控制面双路权威页与拨杆可走 HTTP", ok,
            f"GET /api/dual={edges.status_code} POST /api/duty={duty.status_code} "
            f"POST /api/neighbor={nbr.status_code} 未知权威={bad.status_code}；"
            f"权威={body.get('authority')}")


def run() -> dict:
    rep = Report()
    _names_check(rep)
    _independent_checks(rep)
    _baseline_checks(rep)
    _neighbor_check(rep)
    _sample_matrix_check(rep)
    _pages_check(rep, "base")
    _cold_start_check(rep, dual_book.get_authority()[0])
    original = _flip_check(rep)
    _cold_start_check(rep, original)
    _identity_gate_check(rep)
    _http_smoke(rep)

    groups = {}
    for group in ("names", "independent", "baseline", "neighbor", "samples",
                  "pages", "cold", "flip", "gate", "http"):
        items = [c for c in rep.checks if c["group"] == group]
        groups[group] = {
            "ok": all(c["ok"] for c in items),
            "passed": sum(1 for c in items if c["ok"] and not c.get("skipped")),
            "skipped": sum(1 for c in items if c.get("skipped")),
            "total": len(items),
        }
    auth = dual_book.get_authority()[0]
    result = {
        "ok": rep.ok,
        "authority": auth,
        "authority_label": dual_book.AUTHORITY_LABELS[auth],
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "groups": groups,
        "checks": rep.checks,
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    ACCEPTANCE_JSON.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="脉宽交付验收")
    parser.add_argument("command", nargs="?", default="run", choices=["run"])
    parser.add_argument("--json", default=None, help="验收结论输出路径")
    args = parser.parse_args(argv)
    result = run()
    if args.json:
        Path(args.json).write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(f"交付验收：{'PASS' if result['ok'] else 'FAIL'}"
          f"（当前权威 {result['authority_label']}={result['authority']}）")
    for group, stat in result["groups"].items():
        if stat.get("skipped") == stat["total"]:
            status = "SKIP"
        else:
            status = "PASS" if stat["ok"] else "FAIL"
        extra = f"（跳过 {stat['skipped']}）" if stat.get("skipped") else ""
        print(f"  [{status}] {group} {stat['passed']}/{stat['total']}{extra}")
    for chk in result["checks"]:
        if not chk["ok"]:
            print(f"  [FAIL] {chk['group']} · {chk['name']} —— {chk['detail']}")
    if not result["ok"]:
        raise SystemExit(1)
    print("ACCEPTANCE_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
