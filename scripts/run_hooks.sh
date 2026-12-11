#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
# 本机便携工具链（若存在）优先；Docker/系统安装的 iverilog/yosys 照常使用
if [ -d "$ROOT/.toolchain/bin" ]; then
  PATH="$ROOT/.toolchain/bin:$PATH"; export PATH
fi
"$ROOT/scripts/run_mid.sh"
"$ROOT/scripts/run_neighbor.sh"
echo "HOOKS_PASS"
