#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
# 本机便携工具链（若存在）优先；Docker/系统安装的 iverilog 照常使用
if [ -d "$ROOT/.toolchain/bin" ]; then
  PATH="$ROOT/.toolchain/bin:$PATH"; export PATH
fi
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"
# 按落盘权威重生成 active_dual.vh，保证冷启动后仍是同一路权威
PYTHONPATH="$ROOT" python3 -m harness.dual_book gen-header >/dev/null
RTL="rtl/period_counter.v rtl/duty_compare.v rtl/dual_lock.v rtl/deadtime_insert.v rtl/edge_stamp.v rtl/mid_reload.v rtl/dual_channel.v rtl/fault_sticky.v rtl/batch_pack.v rtl/pwm_shaper.v rtl/pwm_top.v"
iverilog -g2012 -I rtl -o "$OUT/dualbook.vvp" $RTL tb/tb_pwm_dualbook.v
vvp "$OUT/dualbook.vvp" | tee "$OUT/dualbook.log"
grep -q "TB_PASS" "$OUT/dualbook.log"
# 双路权威契约：RTL 逐样本记录与 harness.dual_book 模型/翻面不变量对拍
PYTHONPATH="$ROOT" python3 -m harness.dual_book verify --log "$OUT/dualbook.log"
echo "DUALBOOK_SCRIPT_PASS"
