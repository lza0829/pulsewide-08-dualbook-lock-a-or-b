from __future__ import annotations

import subprocess
from pathlib import Path

from harness import dual_book, dual_slot, duty_table, synth_parse, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

_NOISE = (
    "TB_PASS",
    "TB_FAIL",
    "SIM_PASS",
    "SIM_FAIL",
    "SYNTH_PASS",
    "CONJ_PASS",
    "HOOKS_PASS",
    "DUALBOOK_SCRIPT_PASS",
    "DUALBOOK_CONTRACT_PASS",
    "NEIGHBOR_CONTRACT_PASS",
    "Yosys",
    "End of script",
    "Time spent",
    "Logfile hash",
    "CPU:",
    "MEM:",
    "$ne",
    "$not",
    "$reduce",
    "$sub",
    "opt_merge",
    "opt_expr",
    "Number of ",
    "Executing ",
    "Printing ",
    "Removed ",
    "Wire ",
    "Module ",
    "Dumping ",
    "Generating ",
)


def _run(script: str) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def _clean_lines(log: str, fallback: list[str]) -> list[str]:
    """只留可读短句；丢掉仿真/综合工具原文与结构包痕迹。"""
    out: list[str] = []
    for ln in (log or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in "{[":
            continue
        if s.startswith(("DUAL_", "NEIGH_", "EDGE_", "VCD", "$dump", "```")):
            continue
        if s.startswith("     $") or s.startswith("$"):
            continue
        if any(tok in s for tok in _NOISE):
            continue
        if "=" in s and any(k in s for k in ("period", "duty", "expect_")):
            # 设定行留给表格，不进正文行
            continue
        out.append(s)
    return out[-6:] if out else list(fallback)


def _authority_lines(pv: dict) -> list[str]:
    return [
        f"当前双路权威：{pv['authority_label']}（{pv['authority']}，来源 {pv['authority_source']}）；"
        f"{pv['cold_start_rule']}",
        "同一冲突样本两侧权威灯色相反：" + ("是" if pv["conflict_distinct"] else "否")
        + "；单路对照两侧皆绿：" + ("是" if pv["single_green"] else "否") + "。",
    ]


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    return {
        "title": "脉册开场",
        "summary": f"已装夹具 {len(names)} 套，覆盖占空、死区、中途改册、双路权威与合装",
        "lines": [
            "本册主骨是周期占空与死区，不是片选移位，也不是起止位成帧。",
            "夹具只作现象样本；通关要仿真、综合晒单与页面对拍同时站住。",
            "甲乙双路同时装占空时由权威钩裁定：只认甲或只认乙，单路装载照旧。",
        ],
        "table": {
            "headers": ["序号", "夹具"],
            "rows": [[str(i), n] for i, n in enumerate(names, 1)],
        },
        "ok": True,
    }


def period_view() -> dict:
    return {
        "title": "周期刻度",
        "summary": "一圈从零数到期末再回绕",
        "lines": [
            "周期长度决定高低轮换的一圈有多长。",
            "改周期听边由策略空桩决定，题面不点名路径。",
        ],
        "table": {
            "headers": ["刻度", "对外观感"],
            "rows": [["回绕", "期末回到起点"], ["使能", "关掉则停在原地"]],
        },
        "ok": True,
    }


def run_duty() -> dict:
    ok, log = _run("run_duty.sh")
    ok_dual, log_dual = _run("run_dualbook.sh")
    pv = dual_book.page_view()
    rows = duty_table.duty_rows()
    # 占空对照额外给出按权威路的高拍描述，供双路旁听页与终局并读三页绑定对拍。
    rows.extend(dual_book.duty_rows(pv["authority"]))
    passed = ok and ok_dual and pv["ok"]
    return {
        "title": "占空对照",
        "summary": (
            f"占空夹具已跑通，双路冲突按「{pv['authority_label']}」只认一路高拍"
            if passed else "占空对照未过"
        ),
        "lines": [
            *_authority_lines(pv),
            *_clean_lines(
                log,
                ["高电平拍数已与设定对上"] if ok else ["占空高拍数未对上设定"],
            ),
            *_clean_lines(
                log_dual,
                [f"四套双路样本按「{pv['authority_label']}」逐一对拍"] if ok_dual
                else ["双路权威簿未过"],
            ),
        ],
        "table": {"headers": ["设定", "说明"], "rows": rows},
        "authority": pv["authority"],
        "authority_label": pv["authority_label"],
        "authority_source": pv["authority_source"],
        "options": pv["options"],
        "cold_start_rule": pv["cold_start_rule"],
        "samples": pv["samples"],
        "flip": pv["flip"],
        "dual": pv,
        "ok": passed,
    }


def edges_view() -> dict:
    return {
        "title": "高低边沿",
        "summary": "高脚与低脚对外可核，死区时可同低",
        "lines": [
            "上升沿会记一记戳。",
            "死区空隙里高低可以同时安静。",
        ],
        "table": {
            "headers": ["边沿", "观感"],
            "rows": [["升高", "高脚亮起"], ["降低", "高脚落下"], ["空隙", "高低都安静"]],
        },
        "ok": True,
    }


def run_dead() -> dict:
    ok, log = _run("run_dead.sh")
    return {
        "title": "死区空隙",
        "summary": "死区夹具已跑通" if ok else "死区空隙未过",
        "lines": _clean_lines(
            log,
            ["高低同低的空隙拍数已核"] if ok else ["死区空隙拍数未核过"],
        ),
        "table": {"headers": ["设定", "说明"], "rows": duty_table.dead_rows()},
        "ok": ok,
    }


def run_mid() -> dict:
    ok, log = _run("run_mid.sh")
    return {
        "title": "中途改册",
        "summary": "中途改册激励已跑通" if ok else "中途改册未过",
        "lines": _clean_lines(
            log,
            ["中途改动已按激励走完一圈"] if ok else ["中途改册激励未过"],
        ),
        "ok": ok,
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    log_check = dual_slot.verify_neighbor_log()
    ident = dual_slot.authority_identity()
    ok = ok_n and probe["ok"] and log_check["ok"] and ident["ok"]
    key = [c for c in log_check["checks"] if c["name"].startswith(("甲路", "乙路"))]
    return {
        "title": "双路旁听",
        "summary": (
            f"甲乙两路私有标记分开核对、权威路可核验为「{ident['authority_label']}」"
            if ok else "双路旁听未过：权威路身份不可核验或双线程读串了"
        ),
        "lines": [
            f"甲路私有读：{' '.join(probe['a'])}",
            f"乙路私有读：{' '.join(probe['b'])}",
            f"双线程并行重读 {probe['rounds']} 轮："
            f"{'序列各自独立无串扰' if probe['stress_ok'] else '发生串扰'}",
            f"权威路身份：{ident['authority_label']}（{ident['authority']}，来源 {ident['authority_source']}）；"
            f"{'可核验' if ident['verifiable'] else '头文件对不上，不可核验'}",
            f"权威路在主冲突样本上：{ident['authority_route']} 高拍 {ident['authority_highs']}，{ident['authority_lamp']}",
            *[f"{'通过' if c['ok'] else '未过'}：{c['name']}" for c in key],
            *_clean_lines(log, ["双路激励已分开核对"] if ok_n else ["双路激励未过"]),
        ],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["激励脚本", "通过" if ok_n else "失败"],
                ["私有标记并行读", "分开" if probe["ok"] else "串了"],
                ["权威路身份", f"{ident['authority_label']}·可核验" if ident["verifiable"] else "不可核验"],
                ["权威路高拍", f"{ident['authority_highs']}（{ident['authority_lamp']}）"],
            ],
        },
        "authority": ident["authority"],
        "authority_label": ident["authority_label"],
        "authority_source": ident["authority_source"],
        "authority_route": ident["authority_route"],
        "authority_lamp": ident["authority_lamp"],
        "authority_highs": ident["authority_highs"],
        "authority_verifiable": ident["verifiable"],
        "ok": ok,
    }


def batch_view() -> dict:
    ok, log = _run("run_batch.sh")
    return {
        "title": "合装名册",
        "summary": "合装基线已跑" if ok else "合装名册未过",
        "lines": _clean_lines(
            log,
            ["合装名册基线已齐"] if ok else ["合装名册基线未过"],
        ),
        "ok": ok,
    }


def wave_view() -> dict:
    ok_sim, log = _run("run_sim.sh")
    # 双路波形巡检是独立于综合晒单的另一项核验，必须干净过关。
    ok_dual, dual_log = _run("run_dualbook.sh")
    verify = dual_book.run_verify()
    clean = ok_sim and ok_dual and verify["ok"]
    lines = _clean_lines(
        log, ["基线高低轮换已能对上夹具"] if ok_sim else ["基线波形巡检未过"],
    )
    lines.append(
        f"双路波形巡检：{'全部可核' if ok_dual and verify['ok'] else '存在未过项'}；"
        f"契约 {sum(1 for c in verify['checks'] if c['ok'])}/{len(verify['checks'])} 项通过。"
    )
    return {
        "title": "波形巡检",
        "summary": ("基线波形与双路四套样本均已绿" if clean else "波形巡检未过"),
        "lines": lines,
        "table": {
            "headers": ["序号", "夹具", "状态"],
            "rows": wave_parse.scenario_rows(),
        },
        "ok": clean,
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    st = synth_parse.synth_status()
    clean = ok and not st["latch_hit"]
    return {
        "title": "综合晒单",
        "summary": "综合无锁存痕迹" if clean else "综合晒单未过或仍见锁存痕迹",
        "lines": st["lines"]
        or _clean_lines(
            log,
            ["综合晒单已干净"] if clean else ["综合晒单仍见异常"],
        ),
        "ok": clean,
    }


def run_suite() -> dict:
    # 先核对当前可核验的权威路身份，再重跑生成链：若双路权威钩尚未接入改写
    # （头文件与落盘权威对不上），此刻就判不可核验，绝不靠重生成把它掩盖过去而违规亮绿。
    ident_ok = pv_identity_ok()
    ok_c, _log_c = _run("run_conj.sh")
    ok_h, _log_h = _run("run_hooks.sh")
    ok_d, _log_d = _run("run_dualbook.sh")
    # 终局并读不得借用另一套权威放行：三页必须绑定同一路权威。
    cons = dual_book.consistency_check()
    pv = dual_book.page_view()
    nbr = neighbor_view()
    duty = _duty_authority_fields()
    bind_ok = (
        nbr["authority"] == pv["authority"] == duty["authority"] == cons["authority"]
    )
    ok = ok_c and ok_h and ok_d and cons["consistent"] and bind_ok and ident_ok
    lamp = next(
        (s["lamp"] for s in pv["samples"] if s["id"] == "dual_conflict"), "未知"
    )
    return {
        "title": "终局并读",
        "summary": (
            f"仿真与综合合取已过，三页绑定同一权威「{pv['authority_label']}」，"
            f"主冲突样本灯色 {lamp}"
            if ok else "终局并读未齐或三页权威未绑定同一路"
        ),
        "lines": [
            "波形与综合合取已齐" if ok_c else "波形与综合合取未齐",
            "中途与旁路钩子已核" if ok_h else "中途与旁路钩子未核",
            f"双路权威簿：{'已过' if ok_d else '未过'}；主冲突样本灯色 {lamp}",
            f"旁听页权威={nbr['authority']}；占空对照权威={duty['authority']}；"
            f"终局权威={pv['authority']}；绑定{'一致' if bind_ok else '分歧'}",
            f"权威路身份{'可核验' if ident_ok else '不可核验'}；"
            + "；".join(f"{c['name']}={'过' if c['ok'] else '不过'}" for c in cons["clauses"]),
            wave_parse.sim_banner(),
        ],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["波形与综合合取", "通过" if ok_c else "失败"],
                ["中途与旁路钩子", "通过" if ok_h else "失败"],
                ["双路权威簿", "通过" if ok_d else "失败"],
                ["三页绑定同一权威", "通过" if bind_ok else "失败"],
                ["权威路身份可核验", "通过" if ident_ok else "失败"],
                ["主冲突样本灯色", lamp],
                ["波形条幅", wave_parse.sim_banner()],
            ],
        },
        "authority": pv["authority"],
        "authority_label": pv["authority_label"],
        "authority_source": pv["authority_source"],
        "lamp": lamp,
        "consistency": cons,
        "ok": ok,
    }


def _duty_authority_fields() -> dict:
    """占空对照页当前写出的权威（不重跑仿真，只读同一份台账）。"""
    pv = dual_book.page_view()
    return {"authority": pv["authority"], "authority_label": pv["authority_label"]}


def pv_identity_ok() -> bool:
    return dual_book.identity_status()["verifiable"]


def dual_book_view() -> dict:
    pv = dual_book.page_view()
    return {
        "title": "双路权威拨杆",
        "summary": f"当前{dual_book.AUTHORITY_LABELS[pv['authority']]}，落盘并即时生效",
        "lines": [*_authority_lines(pv)],
        "table": {
            "headers": ["样本", "甲路写入", "乙路写入", "权威路", "高拍", "灯色"],
            "rows": [
                [s["name"], s["duty_a"], s["duty_b"], s["route"], s["highs"], s["lamp"]]
                for s in pv["samples"]
            ],
        },
        "authority": pv["authority"],
        "authority_label": pv["authority_label"],
        "authority_source": pv["authority_source"],
        "options": pv["options"],
        "cold_start_rule": pv["cold_start_rule"],
        "samples": pv["samples"],
        "flip": pv["flip"],
        "dual": pv,
        "ok": pv["ok"],
    }


def set_dual_authority(body: dict) -> dict:
    authority = (body or {}).get("authority", "")
    dual_book.set_authority(authority)  # 未知权威抛 ValueError，交后端转 400
    pv = dual_book.page_view(authority)
    return {
        "title": "双路权威拨杆",
        "summary": f"已拨到「{pv['authority_label']}」，落盘并即时生效",
        "lines": [*_authority_lines(pv)],
        "table": {
            "headers": ["样本", "甲路写入", "乙路写入", "权威路", "高拍", "灯色"],
            "rows": [
                [s["name"], s["duty_a"], s["duty_b"], s["route"], s["highs"], s["lamp"]]
                for s in pv["samples"]
            ],
        },
        "authority": pv["authority"],
        "authority_label": pv["authority_label"],
        "authority_source": pv["authority_source"],
        "options": pv["options"],
        "cold_start_rule": pv["cold_start_rule"],
        "samples": pv["samples"],
        "flip": pv["flip"],
        "dual": pv,
        "ok": pv["ok"],
    }


def guide_view() -> dict:
    return {
        "title": "入门导读",
        "summary": "先看脉册夹具，再跑波形与综合，最后看终局并读",
        "lines": [
            "本观测面只给可读摘要和表格，不展示原始结构包。",
            "主骨是脉宽发生：周期、占空、死区；不要做成片选移位或起止位成帧。",
            "题面只写现象与合取终点，不点名空桩目录。",
        ],
        "ok": True,
    }
