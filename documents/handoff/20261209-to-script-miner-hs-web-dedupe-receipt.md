---
title: 回执 · hs web add 近名/同命令重复注册判重 + 假成功回执（HTTP-SERVER-CL014 已落地）
topic: http-server.cli → script-miner（hs web 判重转交件回执）
type: receipt
version: v1.0
date: 2026-12-09
status: closed
author: ops
target_repo: script-miner
source: script-miner cache/draft/hs-web-add-dedup-transfer-prompt.md（2026-12-09）
---

# 回执 · `hs web add` 判重与假成功收口

## 一 结论

**R1 / R2 / R3 / R4 全部落地**，笔 `HTTP-SERVER-CL014`（提交 `e79be57` feat + `e289670` docs@agents），版本 **1.6.0 → 1.7.0**。
**未改动任何他仓文件**；`services.json` 既有条目只提示、不删除。

## 二 逐条落地（对应来件 §2）

| 需求 | 落地 | 判据（可复跑） |
|---|---|---|
| **R1** 同 cmd 判重 | `web add` / `web update --cmd`：cmd 归一化（压空白 + 去 `-o`/`-d`，其余 token **保序**）后撞既有注册 ⇒ 退出 2，stderr 点名既有名；出口 `--force`（覆盖同名 + 跳过判重）/ `--merge-into <name>`（**不新建**，参数并入既有条目） | `HS_DATA_DIR=<tmp> hs web add daily-keeper --cmd 'dk  server  start --daemon --open -o'` ⇒ `rc=2` + `已存在同名命令的注册 'daily-checker'` |
| **R2** 近名 warning | name 归一化（忽略 `-`/`.`/`_`/大小写）冲突 ⇒ 仅 stderr `⚠️ 近名冲突…建议改名或 --merge-into`，**rc=0 照常注册** | `hs web add daily.checker --cmd '…'` ⇒ 注册成功 + 一行 warning |
| **R3** URL 推断提示 | 未给 `--url` 且 cmd 含 `-p/--port <N>`（1024-65535）⇒ 提示 `http://<domain>:<port>/`，**不写入**（实测落盘 `url: null`） | `hs web add a --cmd 'dk serve -p 8099'` ⇒ stderr 含 `http://localhost:8099/`，`web show a` 的 url 仍为 null |
| **R4** `duplicates` | `hs web list --json` 增 `data.duplicates = [{key,names}]`；同 cmd 组 key=归一化 cmd、近名组 key=`name:<归一化名>`；无重复 `[]`；`count`/`services` 键与形状不变；人读多一行 ⚠️ 汇总 | 真实数据只读实测：`dk server start --daemon --open → [daily.checker, dk]`、`name:dailychecker → [daily-checker, daily.checker]` |

## 三 来件 §3 验收（AC）对照

1. ✅ 新用例 23 例（`tests/test_web.py` 四组）：同 cmd ⇒ rc=2 且 stderr 含既有名；`--force` 成功且**不删既有条目**；近名 ⇒ warning 且 rc=0；`--merge-into` 不新建。
2. ✅ 升级只提示不删改用户注册（`services.json` 未由本次任何代码路径写入既有条目）。
3. ✅ `duplicates` 无重复为 `[]`；`count` / `services` 键不变（本仓 `macosx-monitor` 读 `daily.checker` 的 url、`tool-nav` 读文本面均不受影响）。
4. ✅ 文档：`hs web help` 增 `--force` / `--merge-into` / 近名 / URL 提示四条说明 + `hs help` Web 节一行；`CHANGELOG.md` 新增 `## 1.7.0 (2026-12-09)`；分量仍为 hm-style 分组帮助。
5. ✅ 回归：`hs web add/update/remove/show` 既有契约不变（`web` 退出码矩阵 13 行中 12 行 ✔，见 §四 说明），`use_domain` / `use_port` 注入不动，`registry.json`（端口台账）语义不动。

## 四 验证实测（本仓今日）

```bash
.venv/bin/python -m pytest tests/ -q                 # 743 passed（720 + 23；--collect-only 同 743）
.venv/bin/python scripts/port-flag-verify.py         # 31/31 PASS，EXIT 0
.venv/bin/python scripts/port-residual-verify.py     # 12/13 PASS（唯一红为 A4-修前反证 抽样 1 次 < 须 ≥3，与本笔无关；A7 子 harness 31/31 rc=0）
.venv/bin/python scripts/cl005-verify.py             # 16/21：A11「实测 743 / AGENTS 期望 743」✔、A12 四同步 ver=1.7.0 模块 22/22 用例 743/743 ✔、A13 残留 0 ✔
```

未绿项归因（均非本笔）：`A14` CL005 基线过期（已登记 **CL013**）；`A3-1` 采样时 8090 被 dashboard 占用；`A4`/`A16` 与本轮改动前（12-06 同机实测）逐字同红；`A10` 级联 `A4-修前反证` 抽样。

## 五 给贵侧的两点提醒

1. **来件 §4 的数据清理仍有效**，但判重落地后**不会再自然产生同类重复**；存量 5→3 条中剩下的两组（`daily-checker`/`daily.checker` 近名、`dk`/`daily.checker` 同 cmd）现在会持续出现在 `hs web list` 的 ⚠️ 汇总里，建议由贵侧按业务口径择一保留（本仓**不代删用户条目**）。
2. `tool-nav` 若要用 `duplicates` 折叠展示：键名稳定（同 cmd 组为归一化命令串、近名组带 `name:` 前缀），但**不要**把 `key` 当展示文案直接渲染（含空格/路径）。
