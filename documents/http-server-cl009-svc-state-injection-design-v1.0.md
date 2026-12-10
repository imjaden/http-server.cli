---
title: SVC_STATE 注入钩子设计（v1.0）
topic: SVC_STATE 注入钩子
type: design
version: 1.0
date: 2026-11-28
author: ops
project: http-server.cli
tracking: HTTP-SERVER-CL009
source: hermes-manager/documents/handoff/handoff-http-server-svc-state-injection-20261108.md
---

# HTTP-SERVER-CL009 · SVC_STATE 注入钩子设计（v1.0）

## 一、需求来源与边界

hermes-manager 转交件（2026-11-08）要求：托管 `web/` 的 http-server runner 在 **http 模式每次 HTML 响应**时注入
`<script id="BOARD_SVC_STATE" type="application/json">{…}</script>`，供 1acl Task 板「服务状态」tab 消费
（`skills-governance/cli-args-reference.md` §2-17a）。

边界（对应转交件 §4）：
- 不改 hermes-manager 仓；本仓只提供注入通道。
- 不改 §2-17 文档三件套形态；不把运行时数值写进任何入库文件。
- 消费方（把 `sections.service` 改为渲染该块）属对方仓另一笔。

## 二、决策记录（用户 2026-11-28「全采推荐」）

| 编号 | 决策 | 结论 |
|:--|:--|:--|
| A1 | 开关落位 | `hs start --inject-svc-state`（per-service，registry 持久化，**默认关**） |
| A2 | 注入范围 | 首版全量：served dir 下所有 `.html` / `.htm` 响应；`--inject-scope` 留作后续扩展 |
| A3 | fingerprint 口径 | `sha256("version|port|pid")[:16]`（换代即变，不含 started_at） |
| A4 | 与 Range 的交互 | 注入响应**忽略 Range**，一律 200 全量 + `Cache-Control: no-store` |
| B1 | 版本 | 功能新增 → **1.6.0**，四同步（__init__ / CHANGELOG / spec.yaml / features.md） |
| B2 | 闭环 | HTTP-SERVER-CL009 |
| B3 | 端到端验收 | 本仓起服务只读托管对方目录做 H1/H2 实测，验完 kill；对方渲染改动另行处理 |

## 三、实现

### 3.1 模块划分

| 文件 | 变更 |
|:--|:--|
| `src/http_server_cli/svc_state.py`（新增） | schema 构造 / 渲染 / 注入 / ps 采样，纯函数可单测 |
| `src/http_server_cli/handler.py` | `send_head` 命中 `.html` + 开关时改走 `_send_injected_html`；修 `index_pages` 兼容性缺陷 |
| `src/http_server_cli/runner.py` | 新增 `--inject-svc-state`，把 `inject_svc_state` + `svc_started_at` 传给 `create_handler` |
| `src/http_server_cli/server.py` | `start()` / `_start_locked()` 透传开关 → Popen 参数 + registry 字段；幂等命中显式告警 |
| `src/http_server_cli/registry.py` | 条目新增 `inject_svc_state`（旧条目缺键按 false） |
| `src/http_server_cli/cli.py` | `hs start` 参数面新增 `--inject-svc-state` |
| `tests/test_svc_state.py`（新增） | 20 用例：H1~H4 + schema / 转义 / 幂等 / Range / registry / CLI 透传 |

### 3.2 schema（`SCHEMA_VERSION = 1`）

```json
{ "mode": "live",
  "generated_at": "2026-11-28T18:55:01",
  "running": { "version": "1.6.0", "release_date": "2026-11-28",
               "pid": 12345, "port": 8083, "started_at": "2026-11-28T18:55:00",
               "uptime_s": 1, "rss_kb": 21004, "cpu_pct": 0.0 },
  "fingerprint": "9f1c…(16 hex)" }
```

- `version` / `release_date` 取包常量 `__version__` / `__release_date__`（单一真源）。
- `rss_kb` / `cpu_pct` 每次响应实时采（`ps -p <pid> -o pcpu=,rss=`，零外部依赖）；采样失败置 `null`，**键位不缺失**。
- 新增键需升 `SCHEMA_VERSION`（转交件 §2.3 约束）。

### 3.3 注入规则

1. 命中条件：`inject_svc_state` 开 且 响应文件后缀 `.html` / `.htm`。
2. 位置：最后一个 `</body>` 之前；无 `</body>` 则追加尾部。
3. 幂等：body 已含 `BOARD_SVC_STATE` 则不重复注入（保证「含且仅含一个」）。
4. 转义：JSON 内 `</` → `<\/`；块整体 `ensure_ascii=True`（纯 ASCII ⇒ 与页面 charset 无关）。
5. 只在响应层改写：内存流返回，**不写盘** ⇒ `file://` 直开同名文件无块（H3）。
6. 注入响应：`Content-Length` 重算、保留 `Last-Modified`、加 `no-store`、忽略 `Range`（A4）。
7. 未命中（非 HTML / 开关关）完全走旧路径，Range 206 语义不变（H4）。

### 3.4 开关生命周期

- 开启只在启动时生效（runner 进程参数固化）；registry 记 `inject_svc_state` 供 `hs list` 面追溯与重启保留。
- **幂等命中**（同目录已运行）时不改运行态：若请求开注入而登记为关，stderr 打印
  「`--inject-svc-state` 未生效：<port> 上的服务以未注入模式运行，如需启用请先 `hs kill <port>` 再重启」。

## 四、验收判据映射

| 转交件判据 | 本仓落点 |
|:--|:--|
| H1 含且仅含一个块 | `test_h1_h2_single_parseable_block_with_runtime_pid`、`test_directory_request_injects_index` |
| H2 JSON 可解析 + `mode=live` + pid 一致 | 同上（`running.pid == os.getpid()`，`running.port == 实际监听端口`） |
| H3 `file://` 直开无块 | `test_h3_disk_file_never_contains_block`（请求前后磁盘字节完全相同） |
| H4 未启用仍 200、交互不受影响 | `test_h4_disabled_serves_original_page`、`test_range_still_works_when_disabled` |
| 附加 | `</` 转义 / 注入幂等 / 非 HTML 不注入 / 注入响应忽略 Range / registry + CLI 透传 |

全量：`711 passed`（691 基线 + 20 新增）。

## 五、附带修复（本批暴露）

`send_head` 目录分支直接读 `self.index_pages` —— 该属性由 Python **3.12** 的 stdlib 引入，本仓 `requires-python >= 3.7`、
生产 venv 为 3.11，`GET /任何目录/` 会抛 `AttributeError`。改为按「实例 `index_page` + `('index.html','index.htm')`」自拼候选列表，
由 `test_directory_request_injects_index` 固化。**这是既有缺陷，非本批引入**，但因 H1 的目录请求验收路径必经该分支，随批修复。

## 六、已知边界（不在本批）

- `--inject-scope` 前缀收窄未实现（A2：首版全量；如后续只需 `1acl/` 注入再加，约 20 行）。
- 每请求一次 `ps`（约 2–3ms，实测 20 用例端到端 4.17s 无压力）；若后续高频访问可加 100ms 级内存缓存。
- `hs status --json` 暂未回显 `inject_svc_state`（registry 有字段，可后续 additive 暴露）。

## 七、回退

- 关闭注入：不带 `--inject-svc-state` 重启服务即可；或 `hs kill <port>` 后按旧参数重启。
- 代码回退：`git revert <CL009 提交>`（新模块为独立文件，handler 侧仅一个分支 + 一个方法，回退无残留）。

## 八、CL010 修订（首轮审计 FAIL 后的收敛，2026-11-29）

首轮审计（`documents/review/http-server-cli-cl009-audit-v1.0-20261128.md`，FAIL 79/100 B-）提出 1×P0 + 3×P1，
本批按用户裁定「全采推荐」（C1 补 §2-17a ② 全键集 / C2 fingerprint 8 位）收敛：

| 项 | 缺陷实质 | 收敛做法 |
|:--|:--|:--|
| SEC-001（P0） | 幂等判据 `BLOCK_ID in body` 是**子串**语义：消费方按 §5 接 `getElementById("BOARD_SVC_STATE")` 后页面永远被判「已有块」⇒ H1 在真实接入后必失效且无告警 | 改为块标签本体正则 `has_injected_block()`（`<script[^>]*\bid\s*=\s*["']BOARD_SVC_STATE["']`，`re.I`）；补两条回归（JS 引用 / 注释提及 均仍注入） |
| SEC-002（P1） | dashboard `/api/restart` 走 `manager.start(path, daemon, json)`，`inject_svc_state` 与 `index_page` 双丢 ⇒ 重启静默退回默认态 | 用**函数入口捕获的 entry** 复原两参数（`registry.remove` 之后 find 已空） |
| SEC-003（P1） | schema 只落转交件 §2.3 最小集：缺 `uptime_h` / `rss_mb` / `mem_pct` / `running.fingerprint` / `source` / `stale` / `stale_reason` / `restart_cmd` 共 8 键，指纹 16 位，仅转义 `</` 序列 | 补齐 §2-17a ② 全键集 + `SCHEMA_VERSION=2`；指纹 `[:8]`；JSON 内所有 `<` → `\u003c`（比只转义 `</` 更严，`JSON.parse` 原样还原） |
| OBS-011（P1） | `AGENTS.md` 基线仍写 `691 passed`（违反本仓「数字变动同批改本行」） | 改 `714 passed`；`hs help` 顺带登记 `--inject-svc-state`（OBS-012） |

**schema 现状（`SCHEMA_VERSION=2`）**：
`mode` / `generated_at` /
`running{version, release_date, pid, port, started_at, uptime_s, uptime_h, rss_kb, rss_mb, cpu_pct, mem_pct, fingerprint}` /
`source{version, release_date, fingerprint}` / `stale` / `stale_reason` / `restart_cmd` / `fingerprint`。
无外部 state 文件 ⇒ `stale` 恒 false、`source` 与 `running` 同源（identity 一致时消费方无需 stale 分支）。

**判据口径变更（重要）**：H1「含且仅含一个块」的**检测方式**必须是块标签而非 id 子串 ——
消费方实现（`getElementById`）与生产者判据必须解耦，否则接入即互相破坏。这是本批最贵的教训。

### 已知误判面（round-2 SEC-004，**只记录不改正则**）

| 形态 | 判定 | 方向 | 现实路径 |
|:--|:--|:--|:--|
| 注释内伪标签 `<!-- <script id="BOARD_SVC_STATE"></script> -->` | 判为「已有块」 | 该注入却跳过（可见降级：页面显示「实时状态不可用」） | 页面手写注释遗留，极罕见 |
| `data-id="BOARD_SVC_STATE"` | 同上（`\bid` 之前是 `-`（非单词字符）⇒ 词边界成立，故命中） | 同上 | 组件库常用 `data-*`，但同名概率低 |
| 无引号 `id=BOARD_SVC_STATE` | **不**判为已有块 ⇒ 若页面真带块则重复注入 | 静默数据错误（消费方取首个块，可能读到陈旧静态块） | §2-17a ⑤ 明禁生成器注入运行时块 ⇒ 路径为零 |

不改正则的理由：加 `type="application/json"` 共现约束会引入**属性顺序 / 缺 `type`** 的新绕过面，得不偿失；
方向权衡上，误跳过是**可见降级**，误注入需「页面自带块 + 无引号属性」同时成立，现实路径为零。

**验证（实测）**：`pytest tests/ -q` → 714 passed（`test_svc_state.py` 23 用例）；P0 复现命令 → 1（修前 0）；
A12 四同步 PASS；`port-flag-verify` 31/31 PASS。
