# 脉宽（pulsewide）

模块级可综合 Verilog · PWM 周期/占空/死区观测栈。

- 观测页 http://127.0.0.1:8300 （Docker 前端容器，nginx 代理 `/api/`）
- 控制面 http://127.0.0.1:13300
- `docker compose up -d --build`
- 页面只展示可读摘要与表格，不出现原始结构包。

## 双路占空簿权威（两面可拨，选择落盘冷启动保持）

- **以甲为准 `dual_lock_a`**（出厂默认）：甲乙两路同时装入且占空设定互相不一致时，
  终局并读与占空对照只采纳甲路的高拍档位，乙路设定无权单独更改状态灯。
- **以乙为准 `dual_lock_b`**：双路冲突时全部只采纳乙路的高拍档位，甲路设定不得越权。
- 只装载单路设定时原有通过规矩不变：装哪一路就照哪一路算，两侧权威下都保持绿灯。
- 同一份双路冲突样本在两侧权威下必一绿一灭，绝不亮出同一种灯色；拨到另一侧后，
  主冲突样本与甲乙互换位置冲突样本的亮灭结论双双对调。
- 权威选择写 `data/state/dual_lock.json`，每次读取都重读；新进程/服务重启后仍锁定
  同一路权威（环境变量 `PULSE_DUAL_AUTHORITY` 可临时覆盖）。运行期 `rtl/active_dual.vh`
  由该选择生成，双路试验台按它裁定。
- **三页绑定**：双路旁听页标明的权威身份、占空对照相对该权威路的高拍描述、终局并读
  的灯色三者必须指向同一路权威；旁听页与终局并读一旦分歧即算错误。双路权威钩若尚未
  接入改写，旁听页写不出可核验的权威路身份，终局并读绝不违规亮绿。

## 四套样本

| 样本 | 甲路写入 | 乙路写入 | 以甲为准 | 以乙为准 |
| --- | --- | --- | --- | --- |
| 双路冲突甲宽乙窄 | 5 | 1 | 通过 | 判灭 |
| 双路冲突偏位不同 | 6 | 2 | 通过 | 判灭 |
| 双路互换甲乙对调 | 1 | 5 | 判灭 | 通过 |
| 单路对照甲路独装 | 5 | —（未装） | 通过 | 通过 |

## 一键总验收

```sh
sh scripts/verify_task.sh
```

串联：波形与综合合取（`run_conj.sh`，两项独立核验互不替代）、中途/双路/权威钩子
（`run_hooks.sh`）、双路权威簿契约（`run_dualbook.sh`）、四套样本矩阵与翻面不变量、
干净进程冷启动持久化、三页绑定与「钩子未接入不得违规亮绿」闸门、旁路双线程并行读取、
前端构建与 HTTP 冒烟。逐条结果写入 `data/runs/acceptance.json`，全部通过打印
`TASK_ACCEPTANCE_PASS` 并以退出码 0 结束。

单独复核：

```sh
PYTHONPATH=. python3 -m harness.dual_book verify
PYTHONPATH=. python3 -m harness.dual_slot verify
```

## 本地直跑页面（不经 Docker）

```sh
cd frontend && npm install && npm run build && cd ..
PYTHONPATH=/workspace:/workspace/backend \
  python3 -m uvicorn app.main:app --host 127.0.0.1 --port 13300
# 打开 http://127.0.0.1:13300 —— 后端在 frontend/dist 存在时直接托管页面与 /api
```

前端开发模式（热更新，5173 端口代理 `/api` 到 13300）：

```sh
cd frontend && npm run dev
```

无系统 EDA 工具时，可把 Debian 官方 `iverilog`/`yosys` 及其依赖的 deb 解压到
`.toolchain/`（布局见 `.toolchain/bin` 下的包装器），所有脚本会自动前置该路径。
