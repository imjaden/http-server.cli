---
title: 回执 · hs history 记录启动命令行（cmd 字段，HTTP-SERVER-CL021 已落地）
topic: http-server.cli → script-miner（SCRIPT-MINER-CL572 转交件回执）
version: v1.0
type: receipt
author: ops
status: closed
date: 2026-12-21
target_repo: script-miner
source: script-miner 2026-12-21 只读实测转交（SCRIPT-MINER-CL572）
---

# 回执 · `hs history` 记录启动命令行（`cmd` 字段）

## 一 结论

来件 §2 五条全部落地，编号 **HTTP-SERVER-CL021**；本仓三笔本地提交，**未 push**
（`git rev-list --count origin/main..HEAD` = 3，见 §五）。只改本仓
`src/` + `tests/` + 四同步文档（`CHANGELOG.md` / `features.md`），未碰任何他仓、
未重启任何在用服务、未改 `AGENTS.md`（见 §四 待人工批件）。

## 二 落地对照

| 来件条目 | 落地 | 位置 |
|---|---|---|
| 1. `HistoryStore.add(...)` 增可选 `cmd: str = ''`，新记录 dict 含 `cmd` 键 | 已做：参数 `cmd=''`，新记录追加 `'cmd': cmd or ''`；另加读取面纯函数 `normalize_record()`（旧记录缺键/空值补 `''`，浅拷贝、不改写磁盘） | `src/http_server_cli/history.py:12`（`normalize_record`）、`history.py:32-34`（`records()` 逐条归一）、`history.py:36`（`add` 签名）、`history.py:68`（`'cmd'` 落盘） |
| 2. 启动调用点传命令/来源 | 采用 **a) 调用链传归一化 argv + 来源标签**：`cli._history_cmd_string()` 拼 `hs start <abs> -i <index> -p <port> [-d] [-f] [-o] [--inject-svc-state]`（只含启动语义参数，不含 `--json`/`--url`/`--tail-grace`），经 `_cmd_start` → `ServerManager.start(cmd=…)` → `_start_locked(cmd=…)` → `history.add(cmd=…)`；非 CLI 来源单独标注：dashboard 重启 = `dashboard:restart`（`dashboard.py:439`），mcp 子进程 = `mcp:hs_start`（`mcp.py:234`），`hs web <名>` = `hs web <名>`（`cli.py:2273` 经 `HS_HISTORY_CMD` env 传入，子进程 `hs start` 沿用） | `cli.py:329`（helper）、`cli.py:402`（`_cmd_start` 取 env 或归一）、`server.py:207/352/257/277/609`（透传）、`dashboard.py:439`、`mcp.py:234` |
| 3. 向后兼容 | 旧记录（盘上无 `cmd` 键）读取不报错：`records()` 逐条归一补 `''`、`hs history --json` 每条记录多 `cmd` 键，既有键与形状不变（只增键）；人读输出仅在该记录有 cmd 时多一行 `Cmd:` | `history.py:12-34`、`cli.py:649-661`（json 分支复用归一后的 records）、`cli.py:686-687` |
| 4. 用例 | 新增 11 例（`tests/test_history.py`）：cmd 落盘/缺省空串/旧记录补 `''`（records 与 `--json` 双取）/人读 `Cmd:` 行/`normalize_record` 不改 store/`_cmd_start` 归一命令串/env 来源优先/`ServerManager.start(cmd=)` 真实落盘/dashboard 重启记 `dashboard:restart`/mcp 子进程带来源 env/**端到端 `hs start` 子进程写入**（`HS_DATA_DIR` 沙箱，跑真 runner，收尾 `hs kill` 回收） | `tests/test_history.py:83-298` |
| 5. 四同步 | `CHANGELOG.md` `## Unreleased` → `### Added` 加 CL021 条目；`features.md` 模块 23→24、用例 800→811；版本**不 bump**（保 1.7.3，与 CL020 同批并入 Unreleased，待 1.8.0 聚合）⇒ `__version__` / `CHANGELOG` 1.7.3 节 / `spec.yaml version` 仍等值 | `CHANGELOG.md:15-21`、`features.md:20/108/157` |

顺带修复（本批必需，非顺手改动）：`tests/conftest.py` 之前漏打 `http_server_cli.history.HISTORY_PATH`
（`history.py` 用 `from utils import HISTORY_PATH` 按值绑定）⇒ 既有 history / start 用例会读写真实
`~/.http-server.cli/history.json`（本轮基线跑前实测该文件 mtime 被刷新、条目被 `test_history` 清空重写）。
已补打点（`tests/conftest.py:41-48`），本批两次全量跑前后真实 `history.json` sha256 一致
（`5047736a…386` 前后同值），隔离生效。**真实数据里既有历史测试残留（56 条，多为 `/private/var/folders` 临时路径）
未清理**（不在本件范围，`hs history` 读取面本就过滤临时目录；如需清理请用户点名）。

### 取舍说明（a vs b）

- 选 a（传归一化 argv）为主：CLI 入口单一出口（`_cmd_start`），人读最直观；不用去 registry 回查（b 需要
  先知道启动是否新起、且 `hs web` 非 hs 型 cmd 根本不经 `history`）。
- 来源覆盖：`hs web` / `mcp` 走 env `HS_HISTORY_CMD`（单变量、仅当值非空才覆盖，未设时行为完全不变）；
  dashboard 重启直接传 `cmd='dashboard:restart'`。env 只承载命令串，不含任何凭据。
- 归一化不写回写盘：旧记录不迁移（避免动用户数据文件）。

## 三 验收实测（2026-12-21）

```bash
cd ~/CodeSpace/http-server.cli
PY=/opt/homebrew/Caskroom/miniconda/base/envs/py3.12/bin/python3.12
$PY -m pytest tests -q -n0 2>&1 | tail -3
# ============================= 811 passed in 28.51s =============================
```

新用例（`tests/test_history.py -q -n0`）：`17 passed in 2.94s`（原 6 例 + 新 11 例）。

沙箱实测（`HS_DATA_DIR` 临时目录 + scratch 站点，非 `/tmp` 路径以便人读可见；跑完 `hs kill`）：

```text
$ HS_DATA_DIR=$SB/data PYTHONPATH=src $PY -m http_server_cli start "$SITE" -i index.html -p 57209 --json
start rc=0
$ HS_DATA_DIR=$SB/data PYTHONPATH=src $PY -m http_server_cli history --json
{
  "success": true,
  "command": "history",
  "data": {
    "count": 1,
    "records": [
      {
        "port": 57209,
        "path": ".../hs-cl021-demo-J0Mp/site",
        "started_at": "2026-12-21T13:41:53",
        "ended_at": null,
        "memory_mb": 0,
        "domain": "localhost",
        "bookmark": null,
        "cmd": "hs start .../hs-cl021-demo-J0Mp/site -i index.html -p 57209"
      }
    ]
  },
  "error": null
}
$ HS_DATA_DIR=$SB/data PYTHONPATH=src $PY -m http_server_cli history
📊 Total 1 history records:

  57209:.../hs-cl021-demo-J0Mp/site
    Start: 2026-12-21T13:41:53  End: running  Memory: 0 MB
    Cmd: hs start .../hs-cl021-demo-J0Mp/site -i index.html -p 57209
kill rc=0
```

门禁（如实记录，红项仅因 AGENTS.md 受保护未改）：

```text
$ HS_VERIFY_PY=$PY $PY scripts/cl005-verify.py --only A11,A12
[FAIL] A11 全量 pytest：811 passed｜实测 811 / AGENTS 期望 800
[FAIL] A12 四同步：version=True CHANGELOG=True features=False(模块 24/24, 用例 811/800) spec=True README=True
```

`hm check cli` 未跑：本批未改 help 文本（无 help 面改动）。

## 四 待人工批件

- **`AGENTS.md:8` 期望测试数 800 → 811**（无人值守无法审批，本轮未改、未换路径改；需用户批准后单笔 `docs@agents:` 提交）
  - old: `- 改完跑全量测试：`.venv/bin/python -m pytest tests/ -q`，期望 `800 passed`（`--collect-only` 同数；数字变动同批改本行）。`
  - new: `- 改完跑全量测试：`.venv/bin/python -m pytest tests/ -q`，期望 `811 passed`（`--collect-only` 同数；数字变动同批改本行）。`
  - 影响：未批前 `scripts/cl005-verify.py` 的 **A11 / A12** 报红（A11 实测 811 vs 期望 800；A12 features 用例 811 vs AGENTS 期望 800），其余三项（version / CHANGELOG / spec / README）已绿。

## 五 提交与未推状态

| 笔 | sha | subject |
|---|---|---|
| 1 | `36a900a` | feat@cli: hs history 记录启动命令行 cmd 字段（CLI 归一化命令串 / hs web 与 mcp 来源 / dashboard:restart）(HTTP-SERVER-CL021) |
| 2 | `e0b0f57` | test@cli: CL021 用例 800->811 — cmd 字段写入/旧记录补空串/CLI 端到端/dashboard 与 mcp 来源；conftest 补打 HISTORY_PATH 隔离 (HTTP-SERVER-CL021) |
| 3 | `b2d51d4` | docs@release: CL021 四同步 — CHANGELOG Unreleased 条目、features 模块 23->24 用例 800->811 (HTTP-SERVER-CL021) |
| 4 | 本回执件 | docs@handoff: CL021 回执落 documents/handoff/ |

- **未 push**：本地 `git rev-list --count origin/main..HEAD` = 4（本件提交前为 3），`origin/main` 未动。
- 全部提交 path-scoped（`git commit --only <paths>`），无 `git add -A`；每笔前 `gitleaks protect --staged` = `no leaks found`。
- draft：`cache/draft/TODO-20261221.md` 已登记 `HTTP-SERVER-CL021`（`hm loop list` 可见；checkbox 未手改，等 `hm loop verify`）。
