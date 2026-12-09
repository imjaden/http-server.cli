---
title: hs web add 判重与「假成功」收口（同 cmd / 近名 / URL 推断 / duplicates）
topic: http-server.cli · hs web 服务注册
type: design
version: v1.0
date: 2026-12-09
author: ops
profile: ops
tags: [hs-web, dedupe, duplicate-detection, cli-contract]
---

# hs web add 判重与「假成功」收口（HTTP-SERVER-CL014）

## 1. 背景与现象

来源：script-miner ops 转交件 `~/CodeSpace/script-miner/cache/draft/hs-web-add-dedup-transfer-prompt.md`。
用户在 9090 导航页连加 2 次 "daily tracker" 均回「成功」却不生效，追查发现**注册表已积累 5 条近名条目**（清理前）：

| name | cmd | 问题 |
|---|---|---|
| `daily-checker` | `daily-checker server start --daemon --open` | 与下一条 cmd 逐字相同 |
| `daily-keeper` | `daily-checker server start --daemon --open` | 同 cmd 重复注册 |
| `daily.checker` | `dk server start --daemon --open` | 与 `dk` 同 cmd；近名歧义 |
| `dk` | `dk server start --daemon --open` | 同 cmd 重复注册 |
| `daily-tracker` | `hs …/daily-tracker -i index.html -o` | `url: null` + `open: cmd` ⇒ 上层把命令串当路径渲染，点开空白 |

复跑（只读）：

```bash
python3 -c "import json,os;d=json.load(open(os.path.expanduser('~/.http-server.cli/services.json')));print(json.dumps(d,ensure_ascii=False,indent=1))" | grep -A3 '"name"'
hs web list --json | python3 -c "import json,sys;d=json.load(sys.stdin)['data'];print(d['count']);[print(r['name'],'|',r['cmd']) for r in d['services']]"
```

## 2. 需求（转交件 R1–R4）

- **R1（必修）** 同 cmd（归一化）已存在 ⇒ `web add` / `web update --cmd` 拒绝，退出 2，点名既有注册并给出口 `--force` / `--merge-into <name>`。
- **R2（必修）** name 近名（归一化）冲突 ⇒ 非阻断 warning + 建议名。
- **R3（建议）** 未给 `--url` 但 cmd 含 `-p/--port <N>` ⇒ 提示可推断 URL，**不自动写入**。
- **R4（建议）** `web list --json` 增 `duplicates: [{key, names}]`，无重复为 `[]`；人读输出给一行 ⚠️ 汇总。

## 3. 设计

### 3.1 归一化口径（判据本体，落 `services.py`）

| 维度 | 口径 | 理由 |
|---|---|---|
| `normalize_cmd` | 压缩空白 + 去掉 `-o` / `-d` 两个 token，**其余 token 保序** | `-o`/`-d` 只改「开浏览器/后台」方式，不改变「是不是同一条启动命令」；保序很关键：`hs a -i b` 与 `hs b -i a` 不是同一条命令（后者 `-i` 缺值） |
| `normalize_name_key` | 小写 + 去掉 `-` / `.` / `_` | 实测近名族就是这三种分隔符在混用（`daily-checker` / `daily.checker` / `daily_checker`） |
| `duplicates_report` | 同 cmd 组 `key = <归一化 cmd>`；近名组 `key = name:<归一化名>` | 单一 `duplicates` 数组同时覆盖两类重复面，`name:` 前缀让消费方可区分 |

### 3.2 落点

- `src/http_server_cli/services.py`：新增纯函数 `normalize_cmd` / `normalize_name_key` / `find_cmd_duplicate` / `find_near_names` / `duplicates_report` / `infer_url_from_cmd`。
- `src/http_server_cli/cli.py`：`_web_add`（R1 拒绝 + `--force` + `--merge-into` + R2 warning + R3 提示）、`_web_update`（`--force` + R1 判重）、`_web_list`（R4）、`_web_help` / `_HELP`（文档面）。
- **`ServiceStore` 既有 CRUD 契约不动**（`add` / `update` / `remove` 语义、`force` 同名覆盖语义都不变）—— 拒绝与提示只在 CLI 层做，避免改动被 20+ 既有用例与外部调用方依赖的存储层行为。

### 3.3 拒/提示矩阵

| 场景 | 行为 | rc | 落点 |
|---|---|---|---|
| 同名已存在，无 `--force` | `service '<name>' already exists`（既有语义） | 2 | store.add |
| 同 cmd 已有**其他**名，无 `--force` | `已存在同名命令的注册 '<existing>'；用 --force 覆盖，或 --merge-into <existing>` | 2 | cli._web_add |
| 同 cmd 已有其他名，`--force` | 允许并列（同名则覆盖） | 0 | cli + store |
| 同 cmd 已有其他名，`--merge-into <n>` | 不新建；`--cmd/--url/--open/--domain/--port` 并入 `<n>` | 0 | cli._web_add |
| `--merge-into` 目标不存在 | `service '<n>' not found (--merge-into)` | 2 | cli._web_add |
| 近名冲突 | stderr warning + 建议名，**仍注册** | 0 | cli._web_add |
| 未给 `--url` 且 cmd 有 `-p/--port N` | stderr 提示 `http://<domain>:<port>/`，**不写入** | 0 | cli._web_add |
| `web update --cmd` 撞他人 cmd | 同上拒绝；`--force` 越过 | 2 / 0 | cli._web_update |

`--force` 的语义扩展是**加法**：原「覆盖同名旧条目」保留，新增「跳过同 cmd 判重」，两者同旗标、同语义方向（用户明确知道自己在强制）。

## 4. 验收判据（已落地）

1. 新增 23 例（`tests/test_web.py`：`TestDedupeHelpers` / `TestWebAddDedupe` / `TestWebUpdateDedupe` / `TestWebListDuplicates`）：同 cmd ⇒ rc=2 且 stderr 含既有名；`--force` 成功；近名 ⇒ warning 且 rc=0；`--merge-into` 不新建；`duplicates` 空/非空两态；URL 提示不写入。
2. 全量 `pytest tests/ -q` ⇒ **743 passed**（720 + 23；`AGENTS.md` / `features.md` 同批改数）。
3. `hs web list --json` 既有 `count` / `services` 键与形状不变，仅新增 `duplicates`。
4. 升级**只提示不删改**用户既有注册（`services.json` 是用户数据）；`registry.json` / `history.json` 语义不动。
5. 版本四同步 1.6.0 → 1.7.0：`__init__.py` / `CHANGELOG.md` / `http-server.cli.spec.yaml` / `features.md`（A12 四同步可机检）。

## 5. 非目标

- 不实现「命令型条目自动探测端口」（需真跑命令，超出 `add` 语义）。
- 不接管 tool-nav 侧入口登记（`manual-tools.json` 属 script-miner）。
- 不自动合并/删除既有条目（R1/R2 只拒绝或提示）。
- 不动 `use_domain` / `use_port` 注入逻辑（CL002 / CL003 / CL008 契约）。

## 6. 已知残余

- 近名判据只覆盖「分隔符/大小写」差异；`daily-tracker` vs `dailytracker` 会命中，但 `daily` vs `dk` 这类缩写不在判据内（缩写不可机判）—— 靠 `hs web list` 的 ⚠️ 汇总 + 人工收敛。
- `--merge-into` 只做字段并入，不做「旧名删除」（避免静默丢用户条目）；确需改名时人工 `remove` + `add`。
