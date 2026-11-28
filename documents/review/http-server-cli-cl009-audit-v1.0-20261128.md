# http-server.cli CL009 实现审计报告 v1.0（SVC_STATE 注入钩子）

- 件号：`documents/review/http-server-cli-cl009-audit-v1.0-20261128.md`（Style B 首轮实现审计）
- 编号：**HTTP-SERVER-CL009**
- 被审对象：`28ba919` `feat@cli: SVC_STATE 注入钩子 --inject-svc-state + dir index_pages 兼容修复 (HTTP-SERVER-CL009)`；基线 `cc8f65b`；工作树 clean；**ahead 1（未 push）**
- 需求来源：`~/CodeSpace/hermes-manager/documents/handoff/handoff-http-server-svc-state-injection-20261108.md`（只读，未改动）
- 规范真值：`~/CodeSpace/hermes-manager/skills-governance/cli-args-reference.md` §2-17a（:242 起）
- 设计件：`documents/http-server-cl009-svc-state-injection-design-v1.0.md`（A1–A4 / B1–B3 / §六 边界）
- 审计人：Security Reviewer（review profile）· 2026-11-28 20:24–20:42 CST
- 环境：macOS 27.2.1 · `.venv` Python 3.11.15 · 附带 3.9.6（`/usr/bin/python3`）与 3.14（homebrew）做 `index_pages` 三分支核对
- 探针沙箱：全部 CLI 探针 `HS_DATA_DIR=<scratch>/cl009/data`；端到端托管对象为 hermes-manager `web/` 的**只读副本**（`cache/scratch/cl009/website`），8081/8083 在跑服务全程未重启、未触碰

## 0 结论（前置）

**FAIL（79/100，Rating B-）—— 1 项 🔴 P0 阻断 push。**

字面判据 H1–H4 在三类页面上全绿（§1 表），但 P0 使功能在**唯一必然的下一步**（消费方接入）静默失效：

> `inject_into_html` 用「body 含字符串 `BOARD_SVC_STATE`」判"已有块"（`svc_state.py:142`）。消费方按转交件 §5 渲染该块时必然写出 `document.getElementById("BOARD_SVC_STATE")`（hermes-manager 现网 `web/1acl/index.html:107` 对 `BOARD_DOCS` 正是这个写法）⇒ 注入被跳过 ⇒ H1「含且仅含一个」退化为 **0**，页面永远显示「实时状态不可用」，且**无任何告警/日志**。我用真页面副本复现：注入前 1 块，加一行消费者取块代码后 **0 块**。

| 级别 | 编号 | 一句话 | 位置 |
|:--|:--|:--|:--|
| 🔴 P0 | HM-CL009-SEC-001 | 幂等判据用子串 ⇒ 消费方接入即静默失效（H1 归 0） | `svc_state.py:142` |
| 🟡 P1 | HM-CL009-SEC-002 | dashboard 重启丢开关（且丢 `index_page`），违背「开关持久化」承诺 | `dashboard.py:401` |
| 🟡 P1 | HM-CL009-SEC-003 | schema 与 §2-17a ② 实质偏差未收敛（缺 6 键 + fingerprint 位宽/位置），消费方按规范渲染会读空 | `svc_state.py:101-123` |
| 🟡 P1 | HM-CL009-OBS-011 | `AGENTS.md` 测试数仍写 `691 passed`，违反本仓「数字变动同批改本行」 | `AGENTS.md:8` |

修复面很小（幂等判据 2 行 + 1 条回归用例；dashboard 透传 2 行；文档 2 处），**round-2 限定复审预算 ≈ 20 分钟**（§六 给了范围）。

## 一、数据验证（全部亲自复算，不采信自述）

| 项 | 复跑命令 | 实测结果 | 判定 |
|:--|:--|:--|:--|
| 工作树 / 未推笔数 | `git status --short`；`git rev-list --count origin/main..HEAD` | 空 / **1** | ✅ 与派发件一致 |
| 全量测试 | `.venv/bin/python -m pytest tests/ -q` | **711 passed** in 11.73s | ✅ 与 features/CHANGELOG 一致 |
| 收集数 | 同上 `--collect-only` | 711 tests collected | ✅ |
| 测试模块数 | `git ls-files 'tests/test_*.py' \| wc -l` | **22** | ✅ 与 features「22 个测试模块」一致 |
| 版本 | `.venv/bin/hs version` | `http-server v1.6.0` | ✅（`hs help` 页首 `1.6.0(20261128)` 同源） |
| 设计件用例数声明 | `grep -c 'def test_' tests/test_svc_state.py` | **20** | ✅ 与设计 §3.1 / CHANGELOG 一致 |
| 四同步 harness | `scripts/cl005-verify.py --only A12` | `[PASS] A12 … 测试模块数=22` | ✅ |
| 端口面 harness | `scripts/port-flag-verify.py` | **31/31 PASS**（A14-1 `v1.6.0`） | ✅ |
| 残留面 harness | `scripts/port-residual-verify.py`（`env -u HS_DATA_DIR`） | **12/13 PASS**；仅 `A4-修前反证` 0/12 复现 | ✅ 独立判定不阻断（OBS-010） |
| **H1**（转交件字面口径） | 只读副本托管 `--index 1acl/index.html --inject-svc-state`；`curl -s http://127.0.0.1:18104/1acl/index.html \| grep -o BOARD_SVC_STATE \| wc -l` | **1** | ✅ |
| **H2** | 同上取块 `json.loads`；`lsof -ti :18104` | `mode=live`、`pid=49075`、`port=18104`、**pid 与 lsof 一致**、version 1.6.0 | ✅ |
| **H3**（不写盘） | 请求前后 `cmp` 磁盘文件；`grep -c BOARD_SVC_STATE <file>` | 字节完全相同 / **0** | ✅ |
| **H4**（未启用） | 不带开关起服务：GET 200 无块；`Range: bytes=0-9` | 200 / **206 + 10 字节** | ✅ |
| 注入点位置 | 块偏移 vs `rfind('</body>')` | 位于**最后一个** `</body>` 之前 | ✅ |
| Range 与注入（A4） | 注入态带 `Range` 请求 | **200** 全量 20039B + `Cache-Control: no-store` | ✅ |
| HEAD 一致性 | `curl -X HEAD` 的 `Content-Length` vs GET 实长 | 20040 / 20040（**注入后长度**，非原文件长） | ✅ 易错点做对 |
| 子页批量注入 | `history/projects/guide.html` | 各 **1** 块 | ✅ |
| 非 HTML | `.js` / `.css` | 200、**0** 块 | ✅ |
| 旧 registry 条目（缺键） | 手工删键后 `hs start --inject-svc-state` | 打印「未生效…需 kill 后重启」，**无 KeyError/崩溃** | ✅ |
| 幂等命中告警（正向） | 运行中未注入 + 请求开关 | stderr 显式告警 + 端口复用不重启 | ✅ |
| 幂等命中（反向） | 运行中已注入 + 不带开关 | **无任何提示**；信息块也不显示注入态 | ⚠️ OBS-002 |
| kill → 重启切换 | `hs kill` 后不带开关重启 | 块数 **0**；反向（带开关）为 1 | ✅ 模式可真切回 |
| dashboard 重启 | `dashboard.py:401` 代码路径（未实跑 UI） | `manager.start(path=path, daemon=True, json=False)` —— **不传 `inject_svc_state`** | 🔴 P1 SEC-002 |
| `index_pages` 三分支 | 3.11 `hasattr=False`；3.9 `False`；**3.14 `('index.html','index.htm')`** | 3.9/3.11 旧码必 `AttributeError`（真缺陷）；3.14 下 `-i main.html` 的 `GET /` 现返回 `main.html`（旧码返回 `index.html`） | ✅ 修复成立；行为变化见 OBS-006 |
| 注入开销 | 同页面 30 次中位耗时（注/不注） | 0.82ms → **3.93ms**（p95 3.24→8.64ms），单线程 `HTTPServer` 串行 | ✅ 与设计 §六 一致（OBS-003） |
| 写盘路径审计 | `git show HEAD -- src/ \| grep -nE "open\(\|.write"` | 仅既有 `log_path` 的 `open(...,'w')`；注入路径全 `f.read()` + `BytesIO` | ✅ H3 结构性成立 |
| 注入内容 XSS | `render_block({... '</script><img src=x onerror=...>', '</SCRIPT >'})` | 原始 `</script` 计数 **0**、`<\/script` 转义、`json.loads` 还原原文、块纯 ASCII | ✅ |
| 指标失败不伪造 | `ps` 指向不存在 pid | `{'rss_kb': None, 'cpu_pct': None}`，键位保留 | ✅ |
| 他仓零改动 | `git -C ~/CodeSpace/hermes-manager status --short` | 空 | ✅ |
| 实值零入库 | `git show HEAD -- CHANGELOG/features/spec/README*` 搜 pid/端口/RSS/fingerprint 实值 | 0 命中 | ✅ |
| 真实 registry 完整性 | 探针前后 `shasum ~/.http-server.cli/registry.json` | 均为 `1454de97…`（7 条，内容不变）。**收尾复核**（20:40）：条目集合与 pid 全等，仅 8082 的 `last_access_at` 由在跑服务自身记账 +10min（外部会话访问所致，非本轮探针） | ✅ |
| 在跑服务未受扰 | `lsof -ti :8081 / :8083` 前后 | 16293 / 63634 全程存活 | ✅ |

## 二、需求件与规范真值的语义冲突（不沉默放过）

| # | 冲突 | 事实（实证） | 收敛口径（建议） |
|:--|:--|:--|:--|
| C1 | **字段集**：§2-17a ② 规定 `{running:{…uptime_h, rss_mb, cpu_pct, mem_pct, fingerprint}, source, stale, stale_reason, restart_cmd}`；转交件 §2.3 收窄为 `{running:{…uptime_s, rss_kb, cpu_pct}, fingerprint}` | 实现 **逐字对齐转交件**（`svc_state.py:109-123`，`test_svc_state.py:80-84` 断言该键集）；距规范缺 `uptime_h`/`mem_pct`/`rss_mb`/`running.fingerprint`/`source`/`stale`/`stale_reason`/`restart_cmd` | **以 §2-17a 为真值补齐 additive 键**（全可算：`uptime_h`、`mem_pct` 取 `ps -o pmem=`、`rss_mb`=rss/1024、`source` 启动时冻结、`stale=false`/`stale_reason=""`/`restart_cmd=""`），并升 `SCHEMA_VERSION=2`；转交件回执登记「§2.3 = 最小集，实现取超集」。约 20 行 + 5 断言。**替代口径**：坚持 §2.3 为契约则 §2-17a 矩阵只能标 ⚠️ 不得 ✅（且须书面登记），不接受「既不补也不登记」 |
| C2 | **fingerprint 位宽**：§2-17a ②「一律截 8 位」vs 用户 A3 `[:16]` | `svc_state.py:98` 与 `test_svc_state.py:97,157` 均 16 | fingerprint 只作等值比较，位宽不影响正确性；但跨仓一致性判据（§2-15 身份通道 / `hm check pagedocs`）若假定 8 位会格式漂移。**建议改 `[:8]`**（一行 + 两处断言）；因 A3 是用户裁定，覆盖需用户点头 → 列「待决」 |
| C3 | **「每次 HTML 响应」vs A4 忽略 Range** | 不矛盾：200 全量仍是 HTML 响应，A4 已由用户裁定；实测注入态带 Range 得 200 全量 | 但导出一条**未裁决边界**：目录列表（`list_directory` 生成 HTML，实测 200 `text/html` + **0 块**）与非 `.html/.htm` 后缀的 HTML 响应不注入。建议写入 spec 场景「注入面 = 文件后缀命中」，防未来 `hm check` 按字面判失败（OBS-004） |
| C4 | **H1「含且仅含一个」vs 幂等实现** | 已证为真冲突：`svc_state.py:142` 子串判定 ⇒ 页面自身引用 id 时块数 **0**（§0） | 判据改为匹配标签本身：`r'<script[^>]*id=["\']BOARD_SVC_STATE["\']'`（忽略大小写） |

## 三、发现项

### 🔴 阻断（P0）

**HM-CL009-SEC-001 — 幂等判据用子串，消费方接入即静默失效**

- 位置：`src/http_server_cli/svc_state.py:142`（`if BLOCK_ID.encode('ascii') in body: return body`）
- 证据链：
  1. 纯函数：含 `document.getElementById("BOARD_SVC_STATE")` 的页面 → 注入块 **0**；仅注释提及 `<!-- BOARD_SVC_STATE -->` → **0**；正常页面 → 1。
  2. HTTP 端到端（真页面副本，只读仓）：托管 `web/` 副本 → `/1acl/index.html` **1 块**；按转交件 §5 加一行 `var svc = document.getElementById("BOARD_SVC_STATE");` → **0 块**。
  3. 同仓先例：hermes-manager 现网 `web/1acl/index.html:107` 取 `BOARD_DOCS` 用的正是 `getElementById("BOARD_DOCS")` ⇒ 消费方几乎必然复制该写法。
  4. 该页 `sections.service` 文案现已含「SVC_STATE」字样，若后续把「BOARD_SVC_STATE」写进文档文案（大概率为描述该通道），同样触发。
- 复跑（两条，任一即复现）：
  ```
  # 1) 纯函数
  .venv/bin/python -c "from http_server_cli import svc_state as s; \
  b=b'<html><body><script>document.getElementById(\"BOARD_SVC_STATE\");</script></body></html>'; \
  print(s.inject_into_html(b,'<script id=\"BOARD_SVC_STATE\"></script>').count(b'id=\"BOARD_SVC_STATE\"'))"
  期望：1   实测：0
  # 2) 端到端：在只读副本页面加一行 getElementById("BOARD_SVC_STATE") 后
  curl -s http://127.0.0.1:<port>/1acl/index.html | grep -o '<script id="BOARD_SVC_STATE"' | wc -l
  期望：1   实测：0
  ```
- 修复（建议）：
  ```python
  _BLOCK_RE = re.compile(rb'<script[^>]*\bid\s*=\s*["\']BOARD_SVC_STATE["\']', re.I)
  if _BLOCK_RE.search(body): return body
  ```
  + 回归用例两条：①「页面 JS 引用 id」仍注入且**仅 1 块**；②「真正的既有块」不重复注入。`test_injection_is_idempotent`（`test_svc_state.py:129-134`）只覆盖 ②，故 711 全绿未拦住。
- 另注：`svc_state.py:12` 与 CHANGELOG 均把该行为写成不变式，修复后需同步措辞（「body 已含该块」而非「已含该字符串」）。

### 🟡 建议修复（P1）

**HM-CL009-SEC-002 — dashboard 重启丢注入开关**

- 位置：`src/http_server_cli/dashboard.py:401`（`self.manager.start(path=path, daemon=True, json=False)`）
- 后果：`POST /api/restart/<port>` 重启后服务**静默退回未注入**；registry 里的 `inject_svc_state` 无人消费 ⇒ CHANGELOG:13「开关持久化」与设计 §3.4「重启保留」不成立。同一路径也丢 `index_page`（既有缺陷，同类）。
- 复跑：`grep -n "manager.start(path=path" src/http_server_cli/dashboard.py` ⇒ 参数表无 `inject_svc_state`/`index_page`。期望：`inject_svc_state=entry.get('inject_svc_state', False), index_page=entry.get('index_page')`。
- 备注：本仓无 `hs restart` 顶层子命令，故 `hs kill` + `hs start` 重开可切模式（已实测 ✅）；**唯一从 registry 复原的路径就是这条**，所以它必须透传。

**HM-CL009-SEC-003 — schema 与 §2-17a ② 的实质偏差未收敛**

- 位置：`src/http_server_cli/svc_state.py:101-123`、`:98`；spec `http-server.cli.spec.yaml:1211-1268`（svc-01/svc-02 未声明字段集）
- 后果：消费方若按 §2-17a 渲染（`state.stale`、`running.rss_mb`、`restart_cmd`），读到的是 `undefined` —— 与规范 ④「不得空白面板」相悖，且 §2-17a ③ 的一致性判定（stale/restart_cmd）完全无处可写。CHANGELOG:5「对接 §2-17a」属超出实现的表述。
- 复跑：`curl -s <注入页> | python3 -c "…json…" | python3 -m json.tool` ⇒ 键集为 `{mode, generated_at, running{8 键}, fingerprint}`，缺 §二 C1 列的 8 个键。期望：与 §2-17a ② 键集一致（additive）。
- 收敛口径见 §二 C1/C2；若用户坚持转交件最小集，则本条降为 🟢，但须在转交件回执与 §10 矩阵登记偏差（不得标 ✅）。

**HM-CL009-OBS-011 — `AGENTS.md` 测试基线未同批更新**

- 位置：`AGENTS.md:8`（`期望 691 passed（--collect-only 同数；数字变动同批改本行）`）
- 后果：本仓自设规则被本批违反；后续会话会把 711 当失败信号。`hm check quality` 之外无自动闸门。
- 复跑：`grep -n "passed" AGENTS.md` ⇒ 691；`pytest -q` ⇒ 711。期望：同批改为 711。

### 🟢 记录项（P2，非阻断）

| # | 内容 | 位置 | 复跑 / 期望 | 处置 |
|:--|:--|:--|:--|:--|
| OBS-001 | 注入响应**缺** `Accept-Ranges`（非注入 200 有 `Accept-Ranges: bytes`）；同一 URL 两种头部形态不一致 | `handler.py:182-188` | `curl -sI <注入页>` vs 非注入页 | 建议显式 `Accept-Ranges: none` 或统一省略 |
| OBS-002 | 幂等命中信息块**不回显注入态**，且反向（运行中已注入 + 不带开关）静默；用户只能 curl 页面才知道模式 | `server.py:320-340` | `hs start <dir>`（服务已注入运行）⇒ 无提示 | 建议信息块加一行 `🔍 注入: on/off` + 双向告警 |
| OBS-003 | 每请求一次 `ps`：中位 +3.1ms；单线程 `HTTPServer` ⇒ 串行化（高并发下放大） | `svc_state.py:47-72` | 30 次中位 0.82→3.93ms | 记录（设计 §六 已声明）；建议 1s TTL 缓存或 `resource.getrusage` |
| OBS-004 | 目录列表（无 index）生成的 HTML 不注入 —— 与 §2-17a ①「每次 HTML 响应」字面不符 | `handler.py:112` `list_directory` | `curl -s <无 index 目录>/ \| grep -c BOARD_SVC_STATE` ⇒ 200 + 0 | 建议写入 spec 边界（§二 C3） |
| OBS-005 | `hs status --json` / `hs list` 未回显 `inject_svc_state`（设计 §六 记「记录」）；与 OBS-002 叠加后模式**不可观察** | `cli.py` status/list | `hs status <port> --json` ⇒ 键集无该字段 | 建议 additive 暴露（1 行），优先级高于原判 |
| OBS-006 | `index_pages` 修复的 **3.12+ 分支无测试覆盖**（`.venv` 为 3.11，`getattr` 永远回落默认元组）；且 3.12+ 下 `-i <file>` 现对目录请求生效（旧码返回 `index.html`）—— 属行为变化，CHANGELOG 只写了 AttributeError | `handler.py:106-111`；`CHANGELOG.md:14` | 3.14 实测：`-i main.html` 的 `GET /` → `MAIN`（旧码 → `INDEX`） | 接受该修复（语义正确且 `-i` 本就表「首页」）；建议 monkeypatch `index_pages` 补 3.12 分支用例 + CHANGELOG 补一行行为变化 |
| OBS-007 | 新设计件 frontmatter 缺 `title`，`hm check quality` 报 ❌ | `documents/http-server-cl009-svc-state-injection-design-v1.0.md:1-9` | `hm check quality <repo根>` ⇒ `missing title: …cl009…design-v1.0.md` | 一行补齐（同批顺手） |
| OBS-008 | 注入块向**任意客户端**暴露 pid / 版本 / RSS；`--bind` 到非 loopback（如现网 `jaden.local`）时跨 LAN 可见 | `svc_state.py:109-123` | `curl -s <注入页> \| grep -o '"pid":[0-9]*'` | 契约要求 pid（H2），属既定取舍；建议 README/help 注明，后续与 `--inject-scope` 一并收窄 |
| OBS-009 | `port-residual-verify.py` 硬编码 `~/.http-server.cli/registry.json` 而 `hs` 继承 `HS_DATA_DIR` ⇒ 环境带该变量时 A4/A5/A10/A11 **假 FAIL**（我首跑 8/13），并违反 AGENTS「harness 一律 HS_DATA_DIR 沙箱」 | `scripts/port-residual-verify.py:30-36,165` | 带 `HS_DATA_DIR` 跑 ⇒ 8/13；`env -u HS_DATA_DIR` ⇒ 12/13 | 建议脚本自设 `HS_DATA_DIR=<tmp>` 并改读沙箱 registry（消除对真实数据的 backup/restore 依赖） |
| OBS-010 | `A4-修前反证` **flaky**：本轮 0/12（ops 报 1/12；CL008 轮曾 13/13 通过） | `scripts/port-residual-verify.py:289-315` | 三次独立运行口径漂移 ⇒ 负载敏感 | **独立判定：不阻断本批**（该探针跑 `PYTHONPATH=/tmp/hs-cl004-prefix`，基线 `ef125b3`，**零 CL009 代码**；同轮其余 12 条断言全 PASS）。建议确定性化（固定交错/注入延迟）而非反复重跑——按 0/12 的分布，重跑到 ≥3 次的期望收益近 0，预算 3 轮 ≈ 5 分钟不建议花 |
| OBS-012 | `hs help` 未登记 `--inject-svc-state`（`-f/--foreground` 同样缺，属既有形态；`--json/--url` 在「选项」段有） | `cli.py:1690-1700` 附近 help 文本 | `hs help \| grep inject` ⇒ 空 | 建议 start 条目追加 `--inject-svc-state`（§8 help 规范：选项面应可见）；`hs start --help` 实际打印全局 help，argparse 的 `help=` 字符串对用户不可见 |

## 四、Positives

- **响应层注入做在正确的层**：`send_head` 分支 + `io.BytesIO` 内存流，`f.read()` 后即 `close`；全仓审计无任何注入路径写盘（H3 是结构性成立，不只靠测试）。
- **HEAD 陷阱处理正确**：`Content-Length` 用注入后长度（20040↔20040），避免了「HEAD 声明原文件长、GET 返回注入长」的经典错位。
- **转义与编码双重到位**：`ensure_ascii=True` + `</`→`<\/`，用 `</script><img src=x onerror=…>` 与 `</SCRIPT >` 两个对抗样本验证：块内无原始 `</script`、JSON 可还原、块纯 ASCII（与页面 charset 无关）。
- **失败不伪装**：`ps` 不可用 / pid 不存在 ⇒ 两键 `null` 且键位保留，`uptime_s` 不可解析 ⇒ `null`，无编造数值、无异常外泄。
- **旧 registry 条目安全降级**：全仓仅以 `entry.get('inject_svc_state', False)` 读取（`server.py:332`），我手工删键后实测「告警 + 不崩」。
- **幂等命中不假成功**：运行态与请求态不一致时走 stderr 显式告警（非退出码欺骗），方向正确（只差反向与信息块回显，OBS-002）。
- **`index_pages` 修复命中真缺陷且保守**：3.9/3.11 实测 `hasattr(...)=False`（旧码必抛 `AttributeError`），修复无新依赖、保留 `list_directory` 兜底；`-i` 语义在 3.12+ 得到修正（OBS-006 已记行为变化）。
- **零新增依赖**：资源指标走 `ps -p <pid> -o pcpu=,rss=`，符合本仓「对外主张零外部依赖」。
- **测试面向判据映射**（H1–H4 各有用例）、CLI/registry 透传有测；711 全绿、22 模块、A12/port-flag 双绿。

## 五、维度评估

| 维度 | 评分 | 备注 |
|:--|:--|:--|
| 合理性 | 78 | A1–A4 忠实落地、注入层选点正确、`index_pages` 修得干净；扣分主要在幂等判据与 H1 语义错位（P0），以及 schema 只对齐需求件不对齐规范真值 |
| 严格性 | 74 | 20 用例命中判据面，但漏「消费方取块」这一必然路径；`index_pages` 新分支（3.12+）在 3.11 环境下不可达 ⇒ 无覆盖；`AGENTS.md` 基线未同批更新；dashboard 重启路径无测 |
| 安全性 | 85 | 无注入/XSS/越权/写盘缺陷，转义与降级路径经对抗样本验证；扣分为 pid/版本/RSS 对任意客户端可见（契约要求，但未文档化）与单线程 + 每请求 `ps` 的可放大性 |
| **总分** | **79 / 100（B-）** | 含 1 项 🔴 ⇒ 按本仓评级封顶不得判 PASS |

## 六、push 判定与 round-2 复审范围

**不 push**（B2：PASS 才推；本轮 FAIL）。

round-2 复审范围（严格限定，勿重开已绿面）：

1. HM-CL009-SEC-001 修复：判据改匹配标签 + 两条回归用例（「页面引用 id 仍注入且仅 1 块」/「既有块不重复注入」）；`svc_state.py:12` 与 CHANGELOG 措辞同步。
2. HM-CL009-SEC-002 修复：`dashboard.py:401` 透传 `inject_svc_state`（建议顺带 `index_page`）；至少一条断言（可 mock `manager.start` 校验 kwargs）。
3. HM-CL009-SEC-003 收敛：按下表之一执行并在件内写明——
   - (a) 补齐 §2-17a ② 键集（`uptime_h`/`mem_pct`/`rss_mb`/`running.fingerprint`/`source`/`stale`/`stale_reason`/`restart_cmd`）+ 升 `SCHEMA_VERSION=2`；fingerprint 位宽待用户裁定（8 vs 16）；
   - (b) 维持转交件最小集，但在转交件回执与 §10 矩阵登记 ⚠️ 偏差（须书面）。
4. `AGENTS.md:8` 691→711；设计件 frontmatter 补 `title`；CHANGELOG 补 `-i` 行为变化一行（可同批）。
5. 回归面复跑：`pytest -q`（期望 713 = 711 + 2 新用例，若加更多则同批改 features/AGENTS/CHANGELOG 三处数字）、`cl005-verify --only A12`、`port-flag-verify`（31/31）。

## 七、Tracking

| Issue | Title | Severity | Priority | Status |
|:--|:--|:--|:--|:--|
| HM-CL009-SEC-001 | 幂等判据用子串 ⇒ 消费方接入即静默失效（H1 归 0） | 🔴 | P0 | Open（阻断 push） |
| HM-CL009-SEC-002 | dashboard 重启丢 `inject_svc_state`（与 `index_page`） | 🟡 | P1 | Open |
| HM-CL009-SEC-003 | schema 与 §2-17a ② 偏差未收敛（缺 6 键 / 位宽 16 vs 8 / 位置不同） | 🟡 | P1 | Open（需用户裁定 C2） |
| HM-CL009-OBS-011 | `AGENTS.md` 测试基线 691 未同批更新 | 🟡 | P1 | Open（一行） |
| HM-CL009-OBS-001 | 注入响应缺 `Accept-Ranges` | 🟢 | P2 | 记录 |
| HM-CL009-OBS-002 | 幂等信息块不回显注入态；反向静默 | 🟢 | P2 | 记录 + 建议 |
| HM-CL009-OBS-003 | 每请求 `ps`（+3.1ms）单线程串行 | 🟢 | P2 | 记录（设计已声明） |
| HM-CL009-OBS-004 | 目录列表 HTML 不注入（§2-17a ① 字面张力） | 🟢 | P2 | 记录 + 建议写入 spec |
| HM-CL009-OBS-005 | `status --json` 未回显开关（模式不可观察） | 🟢 | P2 | 建议 additive |
| HM-CL009-OBS-006 | `index_pages` 3.12+ 分支无测试；`-i` 行为变化未入 CHANGELOG | 🟢 | P2 | 记录 + 建议 |
| HM-CL009-OBS-007 | 设计件 frontmatter 缺 `title`（`hm check quality` ❌） | 🟢 | P2 | 记录（一行） |
| HM-CL009-OBS-008 | 注入块对任意客户端暴露 pid/版本/RSS | 🟢 | P2 | 记录（契约要求） |
| HM-CL009-OBS-009 | `port-residual-verify` 非沙箱 ⇒ 带 `HS_DATA_DIR` 时假 FAIL | 🟢 | P2 | 记录 + 建议（harness 沙箱化） |
| HM-CL009-OBS-010 | `A4-修前反证` flaky（0/12），与 CL009 无关 | 🟢 | P3 | 独立判定不阻断；建议确定性化 |
| HM-CL009-OBS-012 | `hs help` 未登记 `--inject-svc-state` | 🟢 | P2 | 记录 + 建议 |

---

审计人：Security Reviewer（review profile）· 2026-11-28 20:42 CST · 全部结论基于本轮亲自复跑的命令输出，未采信 ops 自述
