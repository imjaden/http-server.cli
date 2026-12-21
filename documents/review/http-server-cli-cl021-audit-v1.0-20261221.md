# HTTP-SERVER-CL021 `hs history` 记录启动命令行（cmd 字段）— 审计报告 v1.0

- 审计日期：2026-12-21
- 被审提交：`36a900a` / `e0b0f57` / `b2d51d4` / `34bdb66` / `9d6621a`（`origin/main=150633e..HEAD`，共 5 笔）
- 来源：script-miner 2026-12-21 转交件（SCRIPT-MINER-CL572）
- 审计面：限定面（只审 CL021 五条 + 六项挑战），未通审整仓
- Tracking ID：HM-DESIGN-SEC-CL021

---

## ① 结论

**PASS — 96/100（等级 A）**

CL021 五项（R1–R5）全部闭合，六项重点挑战实测通过，无 🔴 P0 / 🟡 P1 缺陷。`HS_HISTORY_CMD` env 只影响 `cmd` 字段、不污染启动参数与 `--url` 输出；旧记录读取补 `""` 且磁盘 sha256 前后一致（零改写）；conftest 补打 `history.HISTORY_PATH` 后全量 pytest 前后真实 `~/.http-server.cli/history.json` sha256 恒等。唯一 🟢 P2 为路径表观不一致（见 ③）。

**建议 ops 推送 `36a900a..9d6621a`。**

---

## ② 五项逐条（闭/未闭 + 证据）

### R1 — `HistoryStore.add(...)` 增 `cmd: str = ''`，落盘真实写入 — ✅ 闭

- `src/http_server_cli/history.py:36` 签名 `cmd: str = ''`；`:68` 新记录 `'cmd': cmd or ''`；`:84` `save()` → `write_json(HISTORY_PATH, ...)`。
- 实测落盘（沙箱 `HS_DATA_DIR`，真子进程）：

```text
start rc=0
cmd = 'hs start /tmp/hs-cl021-e2e.pvAGW4/site -i index.html -p 57210'
```

- 缺省空串用例 `test_add_without_cmd_defaults_to_empty_string` 通过；`records()[0]['cmd'] == ''`。

### R2 — 启动调用链透传 + 非 CLI 来源标注 — ✅ 闭

- 透传链实测：`_cmd_start` → `manager.start(cmd=)` → `_start_locked(cmd=)` → `history.add(cmd=)`（`cli.py:416` / `server.py:257,277,609`）。FakeManager 捕获 `cmd == 'hs start /tmp/proj -i index.html -p 8099 -d -o --inject-svc-state'`，与期望串逐字一致。
- 非 CLI 来源三处落位：
  - dashboard 重启 `cmd='dashboard:restart'`（`dashboard.py:439`，实测 `test_dashboard_restart_records_source` 断言 `start.call_args.kwargs['cmd']`）。
  - mcp 子进程 `HS_HISTORY_CMD='mcp:hs_start'`（`mcp.py:234`，实测 `test_mcp_start_subprocess_tagged`）。
  - `hs web <名>` 经 `HS_HISTORY_CMD`（`cli.py:2273`），子进程 `hs start` 沿用（`cli.py:402` 取 env 优先，`test_cmd_start_prefers_env_source` 实测 `cmd == 'hs web demo'`）。
- 无凭据写入：命令串来源仅 `argv` / 布尔开关 / 固定字面量（`dashboard:restart` / `mcp:hs_start` / 服务名），无 env 值、无密钥。

### R3 — 向后兼容 — ✅ 闭

- 沙箱手写旧记录（无 `cmd` 键）＋ 一条 `cmd: null`，跑 `hs history --json` 与 `hs history`：

```text
"cmd": ""   （无键旧记录 → 补空串）
"cmd": ""   （cmd:null → 补空串，人读无 Cmd: 行）
```

- 磁盘 sha256 前后恒等 `73f536fc06b32d6fa031c80edb03cf5760026b0a0e069ccad72283eb8909ff34` ⇒ **旧文件零改写**（不迁移、不写回）。
- JSON 信封既有键与形状不变（只增 `cmd` 键，`set(record)` 断言含原七键 + `cmd`）。

### R4 — 用例（真实写入 + 隔离）— ✅ 闭

- `tests/test_history.py` 17 例全绿（原 6 + 新 11）。
- `test_cli_start_e2e_writes_cmd`（`test_history.py:263-298`）为**真子进程**：`subprocess.run([sys.executable, '-m', 'http_server_cli', 'start', ...])`，无 `subprocess` mock、无 `Popen` patch；`HS_DATA_DIR` 沙箱落盘，`finally` 段 `hs kill` 回收。
- 我另起独立沙箱复现：运行中 `lsof -nP -iTCP:57210 -sTCP:LISTEN` 见 `python3.1 21929 ... LISTEN`，`kill` 后 `lsof` 空 ⇒ **无端口残留**。

### R5 — 四同步 + 版本不 bump — ✅ 闭

```text
__version__         = 1.7.3（src/http_server_cli/__init__.py:28，未 bump）✅
spec.yaml version   = 1.7.3（:2）✅
CHANGELOG Unreleased = Added 含 CL021 条目（:15-20）✅
features.md         = 模块 23→24、用例 800→811（:157「24 个测试模块，811 个测试用例」）✅
AGENTS.md:8         = 期望 811 passed ✅（9d6621a 用户批件已落）
```

门禁 `cl005-verify.py --only A11,A12`：**2/2 PASS**（A11 811/811；A12 四同步 version=True CHANGELOG=True features=True 模块 24/24 用例 811/811 spec=True README=True）。

---

## ③ 新问题（仅本批引入）

- 🟢 **P2 — cmd 串路径与记录 path 表观不一致（macOS `/tmp` 符号链接）**：`_history_cmd_string` 用 `os.path.abspath`（保留用户输入的 `/tmp/...`），而记录 `path` 字段存 `os.path.realpath`（`/private/tmp/...`）。同一记录人读时 `Cmd: hs start /tmp/foo ...` 与 `port:/private/tmp/foo` 首段不同。非功能/安全缺陷（cmd 语义本就是「用户敲了什么」），仅影响肉眼一致性。建议（可选）：cmd 串改用 `realpath` 对齐，或在 CHANGELOG 注明「cmd 反映输入路径、path 反映实路径」。—— 不阻塞推送。
- 无 🟡 P1 / 🔴 P0 缺陷。

---

## ④ 推送判定

**建议 ops 推送 `36a900a..9d6621a`**（5 笔，`git rev-list --count origin/main..HEAD` = 5，`origin/main` 未动）。

- 审计前后 `git status --porcelain` 恒为空；本批未改 `src/` `tests/` `scripts/` `AGENTS.md`（沙箱探针均落 `/tmp`，已 `rm -rf` 清理，端口 57210 无残留）。
- 报告落盘（本件）不 commit、不 push，留给 ops 收尾。

---

## 附录 · 必跑命令真实输出

```text
$ $PY -m pytest tests -q -n0 2>&1 | tail -3
============================= 811 passed in 28.06s =============================

$ $PY -m pytest tests/test_history.py -q -n0 2>&1 | tail -2
============================== 17 passed in 2.82s ==============================

$ HS_VERIFY_PY=$PY $PY scripts/cl005-verify.py --only A11,A12
[PASS] A11 全量 pytest（py3.12 -n 4）：811 passed｜实测 811 / AGENTS 期望 811
[PASS] A12 四同步（单源 ver=1.7.3）：version=True CHANGELOG=True features=True(模块 24/24, 用例 811/811) spec=True README=True
=== 汇总：2/2 PASS ===

$ git diff --stat 150633e..HEAD
 11 files changed, 440 insertions(+), 16 deletions(-)

$ git status --porcelain
（空）
```

### 挑战实测摘要

| 挑战 | 结果 |
|:--|:--|
| 1 旧记录（无 cmd 键 / cmd:null）读取不炸、补 `""`、磁盘零改写 | ✅ sha256 前后恒等 |
| 2 端到端非 mock（真子进程 `hs start`）、端口回收 | ✅ lsof kill 后空 |
| 3 真实 history.json 全量 pytest 前后 sha256 恒等 | ✅ `5047736a…386` 前后同值 |
| 4 HS_HISTORY_CMD 只影响 cmd、不动启动参数/--url | ✅ kwargs 仅 cmd 一字段 diff |
| 5 shlex.quote 空格转义、无凭据、dashboard 三参数透传 | ✅ 引号包裹 + `tail=False`/`inject_svc_state`/`index_page` 保留 |
| 6 文档 file:line 与实测一致 | ✅ 全部命中（cli.py:329/402、history.py:12/68、dashboard.py:439、mcp.py:234、server.py:257/277/609） |
