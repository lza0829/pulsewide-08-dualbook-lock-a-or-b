"""双路占空簿权威唯一事实源（single source of truth）。

题面给了两种权威裁定：

- **以甲为准 ``dual_lock_a``**：甲乙两路都装且占空设定互相不一致时，占空比较
  只采纳甲路的高拍档位，乙路设定无权单独更改状态灯；
- **以乙为准 ``dual_lock_b``**：双路冲突时全部只采纳乙路的高拍档位，甲路设定
  不得越权干预。

仅装载单路设定时原有通过规矩维持不变：装哪一路就照哪一路算，权威身份随之落到
该路，两侧权威下都必须保持绿灯。

本模块负责：

1. 权威选择的持久化（``data/state/dual_lock.json``），冷启动后仍读同一侧；
2. 生成 ``rtl/active_dual.vh`` 供 ``tb/tb_pwm_dualbook.v`` 按落盘权威接线；
3. 与试验台采样约定逐拍一致的相位模型，给出四套样本在各权威路下的高拍数与灯色；
4. 解析 ``data/runs/dualbook.log`` 的 DUAL_CASE / DUAL_HEADER 做逐样本对拍；
5. 翻面契约：拨到另一侧后，主冲突样本与互换位置冲突样本的亮灭结论双双对调；
6. 三页互证：双路旁听页的权威身份、占空对照按权威路的高拍描述、终局并读的灯色
   必须绑定同一路权威。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
STATE_FILE = ROOT / "data" / "state" / "dual_lock.json"
HEADER = ROOT / "rtl" / "active_dual.vh"
VERIFY_JSON = RUNS / "dualbook_verify.json"
DUAL_LOG = RUNS / "dualbook.log"

# 试验台时序：周期 20 拍、死区 0；先走 3 拍稳定期再开使能，窗内数 40 拍高电平。
PERIOD = 20
DEAD = 0
SETTLE = 3
WINDOW = 40

AUTH_A = "dual_lock_a"  # 以甲为准
AUTH_B = "dual_lock_b"  # 以乙为准
AUTHORITIES: tuple[str, ...] = (AUTH_A, AUTH_B)
LOCK_OF: dict[str, int] = {AUTH_A: 1, AUTH_B: 0}
AUTHORITY_LABELS: dict[str, str] = {
    AUTH_A: "以甲为准",
    AUTH_B: "以乙为准",
}
AUTHORITY_RULES: dict[str, str] = {
    AUTH_A: "双路占空冲突时只采纳甲路高拍档位，乙路设定无权单独更改状态灯。",
    AUTH_B: "双路占空冲突时只采纳乙路高拍档位，甲路设定不得越权干预。",
}

# 四套样本，name 与 data/fixtures/scenario_names.txt 末尾四路同名对应。
#   loaded=1 表示该路设定已装入；两路都装且档位不一致即为双路冲突。
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "dual_conflict",
        "cid": 0,
        "name": "双路冲突甲宽乙窄",
        "a": 5, "b": 1, "a_loaded": 1, "b_loaded": 1,
        "role": "主冲突样本：甲路五档通过、乙路一档判灭，两口径必须亮出相反灯色",
    },
    {
        "id": "dual_conflict_alt",
        "cid": 1,
        "name": "双路冲突偏位不同",
        "a": 6, "b": 2, "a_loaded": 1, "b_loaded": 1,
        "role": "偏差拍位不同的另一组冲突：甲路六档通过、乙路二档判灭",
    },
    {
        "id": "dual_swap",
        "cid": 2,
        "name": "双路互换甲乙对调",
        "a": 1, "b": 5, "a_loaded": 1, "b_loaded": 1,
        "role": "把主冲突甲乙设定互换位置：甲路一档判灭、乙路五档通过",
    },
    {
        "id": "single_route",
        "cid": 3,
        "name": "单路对照甲路独装",
        "a": 5, "b": 0, "a_loaded": 1, "b_loaded": 0,
        "role": "只装甲路设定的单路对照：两侧权威下都保持绿灯，原有通过规矩不变",
    },
]
SCENARIO_BY_ID = {s["id"]: s for s in SCENARIOS}
CONFLICT_IDS = ("dual_conflict", "dual_conflict_alt", "dual_swap")
FLIP_PAIR_IDS = ("dual_conflict", "dual_swap")


# --------------------------------------------------------------------------- #
# 高拍带与相位模型
# --------------------------------------------------------------------------- #
def expected_band() -> tuple[int, int]:
    """从占空夹具读合法高拍带（expect_high_band=lo-hi）。"""
    path = ROOT / "data" / "fixtures" / "duty_expect.txt"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            for tok in line.split():
                if tok.startswith("expect_high_band="):
                    lo, hi = tok.split("=", 1)[1].split("-")
                    return int(lo), int(hi)
    except (OSError, ValueError):
        pass
    return 8, 14


def in_band(highs: int) -> bool:
    lo, hi = expected_band()
    return lo <= highs <= hi


def highs_for(duty: int, wlen: int = WINDOW) -> int:
    """周期精确参考模型：复刻 pwm_top 走一拍的周期计数 / 占空比较 / 死区插入。"""
    count = 0
    prev_raw = 0
    gap = 0
    rg = fg = 0
    out_high = 0

    def step(enable: int) -> None:
        nonlocal count, prev_raw, gap, rg, fg, out_high
        raw = 1 if count < duty else 0
        if raw and not prev_raw:
            nrg, nfg, ngap = 1, 0, DEAD
        elif (not raw) and prev_raw:
            nrg, nfg, ngap = 0, 1, DEAD
        elif gap != 0:
            nrg, nfg, ngap = rg, fg, gap - 1
        else:
            nrg, nfg, ngap = 0, 0, 0
        if (rg and gap != 0) or (fg and gap != 0):
            nout_high = 0
        else:
            nout_high = raw
        if enable:
            if count >= PERIOD - 1:
                count = 0
            else:
                count += 1
        prev_raw, rg, fg, gap = raw, nrg, nfg, ngap
        out_high = nout_high

    for _ in range(SETTLE):
        step(0)
    highs = 0
    for _ in range(wlen):
        step(1)
        if out_high:
            highs += 1
    return highs


def effective(spec: dict[str, Any], authority: str) -> dict[str, Any]:
    """复刻 dual_lock：返回 (采用档位, 权威是否甲路, 是否双路冲突)。"""
    lock_a = LOCK_OF[authority] == 1
    a_loaded, b_loaded = bool(spec["a_loaded"]), bool(spec["b_loaded"])
    conflict = a_loaded and b_loaded and (spec["a"] != spec["b"])
    if a_loaded and b_loaded:
        duty = spec["a"] if lock_a else spec["b"]
        route_a = lock_a
    elif a_loaded:
        duty = spec["a"]
        route_a = True
    elif b_loaded:
        duty = spec["b"]
        route_a = False
    else:
        duty = 0
        route_a = lock_a
    return {"duty": duty, "route_a": route_a, "conflict": conflict,
            "route": "甲路" if route_a else "乙路"}


def sample_view(spec: dict[str, Any], authority: str) -> dict[str, Any]:
    eff = effective(spec, authority)
    highs = highs_for(eff["duty"])
    passed = in_band(highs)
    return {
        "id": spec["id"],
        "cid": spec["cid"],
        "name": spec["name"],
        "role": spec["role"],
        "duty_a": spec["a"],
        "duty_b": spec["b"],
        "a_loaded": bool(spec["a_loaded"]),
        "b_loaded": bool(spec["b_loaded"]),
        "authority": authority,
        "route": eff["route"],
        "route_a": int(eff["route_a"]),
        "conflict": bool(eff["conflict"]),
        "duty_eff": eff["duty"],
        "highs": highs,
        "pass": passed,
        "lamp": "通过" if passed else "判灭",
    }


# --------------------------------------------------------------------------- #
# 权威选择与持久化
# --------------------------------------------------------------------------- #
def env_authority() -> str | None:
    for key in ("PULSE_DUAL_AUTHORITY", "DUAL_AUTHORITY"):
        value = os.environ.get(key)
        if value in AUTHORITIES:
            return value
    return None


def _persist(authority: str) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "authority": authority,
        "label": AUTHORITY_LABELS[authority],
        "rule": AUTHORITY_RULES[authority],
        "cold_start": "冷启动后重读本文件，保持同一路双路权威",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def get_authority() -> tuple[str, str]:
    """返回 (权威 id, 来源 env|file|default)，每次重读以便外部拨杆即时生效。

    头文件缺失（全新检出）时就地生成一次，使「冷启动后仍锁定同一路权威」第一
    次读取即成立；但头文件**存在却与落盘权威不符**时不修复——那正对应「双路
    权威钩尚未接入改写」，必须如实报为不可核验，交终局并读拦下绿灯。
    """
    env = env_authority()
    if env is not None:
        auth, source = env, "env"
    else:
        auth, source = "", ""
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            cal = data.get("authority")
            if cal in AUTHORITIES:
                auth, source = cal, "file"
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        if not auth:
            try:
                _persist(AUTH_A)
            except OSError:
                return AUTH_A, "default"
            auth, source = AUTH_A, "default"
    if not HEADER.exists():
        try:
            write_header(auth)
        except OSError:
            pass
    return auth, source


def set_authority(authority: str) -> str:
    if authority not in AUTHORITIES:
        raise ValueError(f"未知双路权威: {authority!r}，可选 {AUTHORITIES}")
    _persist(authority)
    write_header(authority)
    return authority


def write_header(authority: str | None = None) -> str:
    """把权威写成 rtl/active_dual.vh，供双路试验台前置读取。"""
    if authority is None:
        authority, _src = get_authority()
    HEADER.write_text(
        "// 本文件由 harness.dual_book 按 data/state/dual_lock.json 生成，勿手改\n"
        "`ifndef ACTIVE_DUAL_VH\n"
        "`define ACTIVE_DUAL_VH\n"
        f"`define DUAL_LOCK_A {LOCK_OF[authority]}\n"
        f'`define DUAL_AUTHORITY "{authority}"\n'
        "`endif\n",
        encoding="utf-8",
    )
    return str(HEADER)


def authority_options() -> list[dict[str, str]]:
    return [
        {"id": a, "label": AUTHORITY_LABELS[a], "rule": AUTHORITY_RULES[a]}
        for a in AUTHORITIES
    ]


def header_authority() -> str | None:
    """读 rtl/active_dual.vh 里写死的运行期权威 id（供核验身份）。"""
    try:
        text = HEADER.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'`define\s+DUAL_AUTHORITY\s+"([^"]+)"', text)
    return m.group(1) if m else None


def identity_status() -> dict[str, Any]:
    """可核验的权威路身份：落盘选择与生成头文件必须指向同一路。"""
    auth, source = get_authority()
    head = header_authority()
    header_ok = head == auth
    return {
        "authority": auth,
        "label": AUTHORITY_LABELS[auth],
        "source": source,
        "header_authority": head,
        "header_ok": header_ok,
        "verifiable": bool(header_ok),
        "detail": (
            f"权威路 {auth}（{AUTHORITY_LABELS[auth]}，来源 {source}）；"
            f"运行期头文件 {head or '缺失'}"
        ),
    }


# --------------------------------------------------------------------------- #
# 翻面台账与页面视图
# --------------------------------------------------------------------------- #
def ledger(authority: str) -> dict[str, dict[str, Any]]:
    return {s["id"]: sample_view(s, authority) for s in SCENARIOS}


def flip_view() -> dict[str, Any]:
    """翻面台账：两侧权威各自的亮灭结论与对调关系。"""
    by_auth = {a: ledger(a) for a in AUTHORITIES}
    pair = {}
    for sid in FLIP_PAIR_IDS:
        a_pass = by_auth[AUTH_A][sid]["pass"]
        b_pass = by_auth[AUTH_B][sid]["pass"]
        pair[sid] = {
            "name": SCENARIO_BY_ID[sid]["name"],
            "under_a": "通过" if a_pass else "判灭",
            "under_b": "通过" if b_pass else "判灭",
            "flips": a_pass != b_pass,
        }
    conflict_distinct = all(
        by_auth[AUTH_A][sid]["pass"] != by_auth[AUTH_B][sid]["pass"]
        for sid in CONFLICT_IDS
    )
    single_green = all(
        by_auth[a]["single_route"]["pass"] for a in AUTHORITIES
    )
    swap_ok = all(pair[sid]["flips"] for sid in FLIP_PAIR_IDS)
    return {
        "by_authority": by_auth,
        "pair": pair,
        "conflict_distinct": conflict_distinct,
        "single_green": single_green,
        "swap_on_flip": swap_ok,
        "rule": "拨到另一侧权威后，主冲突样本与互换位置冲突样本的亮灭结论双双对调；"
                "同一冲突样本两侧权威绝不亮出同一种灯色；单路对照两侧皆绿。",
    }


def duty_rows(authority: str) -> list[list[str]]:
    """占空对照页按权威路给出的高拍描述（三页绑定的中间一环）。"""
    rows: list[list[str]] = []
    for spec in SCENARIOS:
        v = sample_view(spec, authority)
        rows.append([
            f"高拍·{v['name']}",
            f"权威 {v['route']} 写入{v['duty_eff']} → 高拍 {v['highs']}，{v['lamp']}",
        ])
    return rows


def page_view(authority: str | None = None) -> dict[str, Any]:
    source = "request"
    if authority is None:
        authority, source = get_authority()
    samples = [sample_view(s, authority) for s in SCENARIOS]
    flip = flip_view()
    return {
        "title": "双路权威台账",
        "authority": authority,
        "authority_label": AUTHORITY_LABELS[authority],
        "authority_source": source,
        "options": authority_options(),
        "cold_start_rule": "冷启动后仍锁定所选的那一路权威（读落盘选择）。",
        "samples": samples,
        "flip": flip,
        "single_green": flip["single_green"],
        "conflict_distinct": flip["conflict_distinct"],
        "ok": bool(flip["conflict_distinct"] and flip["single_green"] and flip["swap_on_flip"]),
    }


# --------------------------------------------------------------------------- #
# 日志解析与逐样本对拍
# --------------------------------------------------------------------------- #
CASE_RE = re.compile(
    r"DUAL_CASE label=(\w+) dual=(\d) lock_a=(\d) a_loaded=(\d) b_loaded=(\d) "
    r"duty_a=(\d+) duty_b=(\d+) authority=(\d) conflict=(\d) duty_eff=(\d+) highs=(\d+)"
)
HEADER_RE = re.compile(r"DUAL_HEADER authority=(\S+) lock_a=(\d)")


def parse_log(text: str) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    header = None
    for line in text.splitlines():
        m = HEADER_RE.search(line)
        if m:
            header = {"authority": m.group(1), "lock_a": int(m.group(2))}
            continue
        m = CASE_RE.search(line)
        if m:
            (label, dual, lock_a, a_loaded, b_loaded, duty_a, duty_b,
             authority, conflict, duty_eff, highs) = m.groups()
            cases.append({
                "label": label, "dual": int(dual), "lock_a": int(lock_a),
                "a_loaded": int(a_loaded), "b_loaded": int(b_loaded),
                "duty_a": int(duty_a), "duty_b": int(duty_b),
                "authority": int(authority), "conflict": int(conflict),
                "duty_eff": int(duty_eff), "highs": int(highs),
                "pass": in_band(int(highs)),
            })
    return {"header": header, "cases": cases}


def check_log_contract(text: str) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    parsed = parse_log(text)
    cases = parsed["cases"]
    header = parsed["header"]
    want_auth, want_src = get_authority()

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("双路簿试验台 TB_PASS", "TB_PASS dual book" in text,
        "tb_pwm_dualbook.v 自检通过" if "TB_PASS dual book" in text
        else "日志缺少 TB_PASS dual book")
    add("DUAL_HEADER 与落盘权威一致",
        bool(header and header["authority"] == want_auth
             and header["lock_a"] == LOCK_OF[want_auth]),
        f"头文件 {header}；落盘 {want_auth}（{want_src}）")

    # 逐样本 × 两侧权威对拍：采用档位 / 权威路 / 冲突标记 / 高拍数都要与模型一致。
    by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for c in cases:
        by_key[(c["label"], c["lock_a"])] = c
    for spec in SCENARIOS:
        for auth in AUTHORITIES:
            lock = LOCK_OF[auth]
            row = by_key.get((spec["id"], lock))
            eff = effective(spec, auth)
            highs = highs_for(eff["duty"])
            if row is None:
                add(f"日志样本存在 {spec['id']}/{auth}", False, "缺少该样本记录")
                continue
            match = (
                row["duty_eff"] == eff["duty"]
                and row["authority"] == int(eff["route_a"])
                and row["conflict"] == int(eff["conflict"])
                and row["highs"] == highs
                and row["pass"] == in_band(highs)
            )
            add(f"逐样本对拍 {spec['id']}/{auth}", match,
                f"日志 duty_eff={row['duty_eff']} 权威甲路={row['authority']} "
                f"冲突={row['conflict']} 高拍={row['highs']}；模型 duty={eff['duty']} "
                f"权威甲路={int(eff['route_a'])} 冲突={int(eff['conflict'])} 高拍={highs}")

    # 冷启动现场：不拨锁，直接按头文件落盘权威裁定主冲突样本。
    cold = next((c for c in cases if c["label"] == "dual_cold"), None)
    want = effective(SCENARIO_BY_ID["dual_conflict"], want_auth)
    add("冷启动现场按落盘权威裁定",
        bool(cold and cold["authority"] == int(want["route_a"])
             and cold["duty_eff"] == want["duty"]
             and cold["highs"] == highs_for(want["duty"])),
        f"冷启动记录 {cold}；期望权威甲路={int(want['route_a'])} duty={want['duty']}")

    # 同一冲突样本两侧权威灯色必须相反。
    for sid in CONFLICT_IDS:
        a = by_key.get((sid, 1))
        b = by_key.get((sid, 0))
        ok = bool(a and b and a["pass"] != b["pass"])
        add(f"冲突样本两侧灯色相反 {sid}", ok,
            f"锁甲 lamp={'通过' if a and a['pass'] else '判灭'}；"
            f"锁乙 lamp={'通过' if b and b['pass'] else '判灭'}")

    # 单路对照两侧权威都必须保持绿灯。
    s_a = by_key.get(("single_route", 1))
    s_b = by_key.get(("single_route", 0))
    add("单路对照两侧权威皆保持绿灯",
        bool(s_a and s_b and s_a["pass"] and s_b["pass"]),
        f"锁甲 {'通过' if s_a and s_a['pass'] else '判灭'}；"
        f"锁乙 {'通过' if s_b and s_b['pass'] else '判灭'}")

    # 翻面后主冲突与互换样本结论双双对调。
    for sid in FLIP_PAIR_IDS:
        a = by_key.get((sid, 1))
        b = by_key.get((sid, 0))
        add(f"翻面对调 {sid}", bool(a and b and a["pass"] != b["pass"]),
            f"锁甲={'通过' if a and a['pass'] else '判灭'} → "
            f"锁乙={'通过' if b and b['pass'] else '判灭'}")

    return checks


def run_verify(log_path: Path | str | None = None, write: bool = True) -> dict[str, Any]:
    log_path = Path(log_path) if log_path else DUAL_LOG
    checks = check_log_contract(
        log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    )
    if not log_path.exists():
        checks.append({"name": "双路簿仿真日志存在", "ok": False, "detail": f"缺少 {log_path}"})
    passed = all(c["ok"] for c in checks)
    auth, source = get_authority()
    try:
        log_label = str(log_path.relative_to(ROOT))
    except ValueError:
        log_label = str(log_path)
    report = {
        "ok": passed,
        "authority": auth,
        "authority_label": AUTHORITY_LABELS[auth],
        "authority_source": source,
        "log": log_label,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": checks,
    }
    if write:
        RUNS.mkdir(parents=True, exist_ok=True)
        VERIFY_JSON.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def consistency_check() -> dict[str, Any]:
    """旁听页 / 占空对照 / 终局并读三处绑定同一路权威的一致性结论。"""
    auth, source = get_authority()
    ident = identity_status()
    pv = page_view(auth)
    verify = None
    if VERIFY_JSON.exists():
        try:
            verify = json.loads(VERIFY_JSON.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            verify = None
    clauses = [
        {"name": "旁听页与占空对照读同一路权威",
         "ok": pv["authority"] == auth and ident["authority"] == auth,
         "detail": f"权威={auth}（{AUTHORITY_LABELS[auth]}，来源 {source}）"},
        {"name": "运行期头文件与落盘权威一致",
         "ok": ident["verifiable"],
         "detail": ident["detail"]},
        {"name": "双路簿日志按当前权威复核",
         "ok": bool(verify and verify.get("ok") and verify.get("authority") == auth),
         "detail": (f"日志权威={verify.get('authority')} 当前={auth}"
                    if verify else "尚未跑 run_dualbook.sh")},
        {"name": "同一冲突样本两侧权威灯色相反",
         "ok": pv["conflict_distinct"],
         "detail": "；".join(
             f"{s['name']}={s['lamp']}" for s in pv["samples"] if s["conflict"]
         )},
        {"name": "单路对照两侧权威皆保持绿灯",
         "ok": pv["single_green"],
         "detail": "单路对照在锁甲/锁乙下均为通过"},
        {"name": "翻面后主冲突与互换样本结论双双对调",
         "ok": pv["flip"]["swap_on_flip"],
         "detail": "；".join(
             f"{pair['name']} {pair['under_a']}↔{pair['under_b']}"
             for pair in pv["flip"]["pair"].values()
         )},
    ]
    consistent = all(c["ok"] for c in clauses)
    return {"consistent": consistent, "authority": auth,
            "authority_label": AUTHORITY_LABELS[auth], "source": source,
            "clauses": clauses}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="双路占空簿权威契约核验")
    parser.add_argument("command", nargs="?", default="verify", choices=["verify", "gen-header"])
    parser.add_argument("--log", default=None, help="dualbook.log 路径")
    parser.add_argument("--no-write", action="store_true", help="不写 dualbook_verify.json")
    args = parser.parse_args(argv)
    if args.command == "gen-header":
        path = write_header()
        print(f"dual authority header written: {path}")
        return 0
    report = run_verify(args.log, write=not args.no_write)
    print(f"双路权威核验：{'PASS' if report['ok'] else 'FAIL'}"
          f"（当前权威 {report['authority_label']}={report['authority']}）")
    for chk in report["checks"]:
        print(f"  [{'PASS' if chk['ok'] else 'FAIL'}] {chk['name']} —— {chk['detail']}")
    if not report["ok"]:
        raise SystemExit(1)
    print("DUALBOOK_CONTRACT_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
