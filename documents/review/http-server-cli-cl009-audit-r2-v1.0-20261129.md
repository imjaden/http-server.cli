# http-server.cli CL009 实现审计报告 r2（round-2 限定复审 · 首轮 FAIL 收敛验收）

- 件号：`documents/review/http-server-cli-cl009-audit-r2-v1.0-20261129.md`（Style B 限定复审）
- 编号：**HTTP-SERVER-CL009 / CL010**
- 被审对象：`ca61cbd` `fix@cli: CL009 首轮审计收敛 — 幂等判据改块标签/schema 补 §2-17a 全键集/dashboard 重启复原 (HTTP-SERVER-CL010)`；前序 `28ba919`（首轮实现）、`b6f7ddd`（round-1 报告）
- 基线：`cc8f65b`；工作树 clean；**ahead 3（三笔均未 push）**
- 规范真值：`~/CodeSpace/hermes-manager/skills-governance/cli-args-reference.md` §2-17a（:252 起，只读）
- 首轮报告：`documents/review/http-server-cli-cl009-audit-v1.0-20261128.md`（FAIL 79/B-）
- 设计件：`documents/http-server-cl009-svc-state-injection-design-v1.0.md` §八（含本轮收敛记录）
- 审计人：Security Reviewer（review profile）· 2026-11-29 16:48–17:10 CST（限定复审 ≈ 20 min）
- 环境：macOS 27.2.1 · `.venv` Python 3.11.15
- 探针沙箱：全部 `HS_DATA_DIR=<mktemp>`；真实 `~/.http-server.cli` 零读写；未改 `src/` `tests/` `AGENTS.md`；未 push

## ① 结论

**PASS（90/100，Rating A-）—— 4/4 项全部真实闭合，可推送。**

本批 4 项收敛（1×P0 + 3×P1）逐条复验成立，且都是**判据级**修复而非补断言：P0 的幂等判据从「body 含 id 子串」改为「`<script … id="BOARD_SVC_STATE"` 标签本体」正则（`svc_state.py:41-42`）；转义从 `</` → `<` 全量 `\u003c`（`svc_state.py:168`）；schema 补齐 §2-17a ② 全键集且指纹截 8 位（`svc_state.py:130-157,110-117`）；dashboard 重启用**函数入口捕获的 entry** 复原两参数（`dashboard.py:377,402-404`）。未发现本批改动引入的新 P0/P1。

记 1 项 P2（判据残余误判面未落文档）与 4 项 🟢/OBS，其中 **OBS-013 为既有缺陷**（`/api/restart` 因 `daemon+json=False` 进入 `tail -f` 永久阻塞，实测 90s 无响应；重启本身成功、参数已复原）—— 零本批引入，不阻断，建议下一笔 `fix@cli` 单独收。

## 一、数据验证（全部亲自实跑）

| 项 | 复跑命令 | 实测输出 | 判定 |
|:--|:--|:--|:--|
| 工作树 / 未推笔数 | `git status --porcelain`；`git rev-list --count origin/main..HEAD` | 空 / **3** | ✅ 与派发件一致 |
| 变更面 | `git diff --stat 28ba919..ca61cbd` | **11 files, +448/−52** | ⚠️ 派发件写「9 文件 +191/−52」；差额为 `documents/review/…-audit-v1.0-…md`（+202）与 `review-log.md`（+55）两件记账。代码面实测 `git diff --numstat`：`svc_state.py` +65/−29、`dashboard.py` +5/−2、`cli.py` +4/−2、`tests/test_svc_state.py` +75/−12、`AGENTS.md` +1/−1（口径差异已登记，不影响判定） |
| 单元测试（本模块） | `.venv/bin/python -m pytest tests/test_svc_state.py -q` | `23 passed in 4.16s` | ✅ 期望 23 |
| 全量测试 | `.venv/bin/python -m pytest tests/ -q` | `714 passed in 12.70s` | ✅ 与 `AGENTS.md:8` 一致 |
| 收集数 | 同上 `--collect-only -q` | `714 tests collected` | ✅ 与全量同数 |
| 四同步 harness | `.venv/bin/python scripts/cl005-verify.py --only A12` | `[PASS] A12 四同步：version=True CHANGELOG=True features=True spec=True README=True 测试模块数=22` | ✅ |
| 端口面 harness | `.venv/bin/python scripts/port-flag-verify.py` | `=== 结论：31/31 PASS ===`（registry cl003 残留 0 条） | ✅ |
| P0 复现命令 | `.venv/bin/python -c "…inject_into_html(…getElementById…).count(b'id=\"BOARD_SVC_STATE\"')"` | **1**（修前 `28ba919` 实测 **0**） | ✅ |
| 测试函数数 | `grep -c 'def test_' tests/test_svc_state.py` | 23 | ✅ 与 pytest 收集数一致 |
| 版本 | `.venv/bin/hs version` | `http-server v1.6.0` | ✅ |
| 复审探针套件 | `HS_DATA_DIR=… .venv/bin/python cache/review-prep/cl009-r2-probe.py` | `=== 汇总：30/30 PASS ===` / EXIT 0 | ✅ |

> 修前/修后对照的做法：`git show 28ba919:src/http_server_cli/svc_state.py` 取出旧模块独立加载（不切工作树），同一输入下旧版 count=**0**、新版 count=**1** —— 证明修复针对的就是 P0 本体，而非改断言。

## ② 4 项逐条判定

### SEC-001（P0）幂等判据：**已闭** ✅

判据改为块标签本体（`svc_state.py:41-42`）：

```
_BLOCK_TAG_RE = re.compile(rb'<script[^>]*\bid\s*=\s*["\']BOARD_SVC_STATE["\']', re.I)
```

10 形态矩阵（探针 A1–A10 全 PASS，命令见 §一「复审探针套件」）：

| 形态 | 期望 | 实测 |
|:--|:--|:--|
| `<script id="…" type="application/json">`（注入自身形态） | 判为已有块 | True ✅ |
| `<SCRIPT ID="…">`（大小写） | 判为已有块 | True ✅ |
| `type` 在前（属性顺序） | 判为已有块 | True ✅ |
| 单引号 `id='…'` | 判为已有块 | True ✅ |
| `id  =  "…"`（等号空格） | 判为已有块 | True ✅ |
| 标签内换行 | 判为已有块 | True ✅ |
| id 值小写（`re.I` 溢出到值） | 判为已有块 | True ✅ |
| 页面 JS `getElementById("BOARD_SVC_STATE")` | **不**判为已有块 | False ✅（P0 本体） |
| HTML 注释 `<!-- BOARD_SVC_STATE -->` | 不判为已有块 | False ✅ |
| 属性值内出现（`getElementById('…')` 在 data-x） | 不判为已有块 | False ✅ |

真实进程端到端（runner 18923，`HS_DATA_DIR` 沙箱，页面自带一行 `getElementById`）：`block_count = 1`、二次请求 `block_count_2nd_request = 1`、`Content-Length: 601` 与实测字节 `601` 一致、`Cache-Control: no-store`。**消费方与生产者已解耦。**

### SEC-002（P1）dashboard 重启丢开关：**已闭** ✅

`_handle_restart` 在函数入口捕获 entry（`dashboard.py:377`），`registry.remove`（`:393`）之后仍用该 entry 取 `inject_svc_state` / `index_page`（`:402-404`）。时序陷阱经**真实 Registry**（非 mock）验证：

- E1：`add(inject_svc_state=True, index_page='sub/x.html')` → `find` → `remove` 后**捕获的 entry 两参数仍在**、registry 已空（`before=True after_remove_entry=True registry_empty=True`）。
- E2：真实 `registry.remove` + 真实 `_handle_restart` 代码路径 → `start()` 实收 `{'daemon': True, 'json': False, 'inject_svc_state': True, 'index_page': 'sub/x.html'}`。
- E3：升级前旧条目（无 `inject_svc_state` 键）→ 兜底 `False` / `index.html`，不抛。
- 端到端：`hs <site> -p 18951 --inject-svc-state` → `POST /api/restart/18951` → 重启后 registry 条目 `{'port': 8085, 'inject_svc_state': True, 'index_page': 'index.html', 'pid': 38094}`、新端口响应 `post_block = 1`（单块、`pid` 为新进程）。

**其它重启路径完备性**：dashboard POST 白名单仅 `/api/kill/<p>`、`/api/kill-all`、`/api/restart/<p>`（`dashboard.py:301-317`），无 `/api/start`；`kill-all`（`:349`）与 `prune` 只删条目不重启；`manager.start` 在 dashboard 内仅此一处调用（`grep` 唯一命中 `:402`）；CLI 侧静态服务无 `restart` 子命令（`restart` 仅存在于 dashboard/mcp 自身）。**无遗漏路径。**

### SEC-003（P1）schema / 指纹 / 转义：**已闭** ✅

- **键集**：top-level ⊇ §2-17a ② 全 7 键（缺集 `set()`）；`running` ⊇ 全 11 键（缺集 `set()`）；`source` 恰为 `{version, release_date, fingerprint}`。实跑 1 次 HTTP 响应实测：`top_keys = ['fingerprint','generated_at','mode','restart_cmd','running','source','stale','stale_reason']`、`running_keys` 12 键全在。
- **指纹**：`8` 位，且 `fingerprint == running.fingerprint == source.fingerprint`（实测 `5edcd877`）。
- **转义**：`payload.replace('<', '\\u003c')`（源码 `'\\u003c'` = 字面 6 字符 `\u003c`，非 Unicode 转义）对 `ensure_ascii=True` 的输出只做一次替换 ⇒ 无反斜杠二次转义。对抗样本（`version='<img src=x onerror=alert(1)>'`、`started_at='</script><script>alert(1)</script>'`、`stale_reason='version</script>'`）实测：`payload 内 '<' 计数 = 0`、`块内 '</script' 计数 = 1`（仅收尾标签）、`'\\\\u003c' 不在 payload`、`json.loads` 原样还原两条恶意串、字面量 `\u003c` 文本不被二次改写。
- **`stale`/`source` 语义**：见 §三-3。

### OBS-011 / OBS-012（P1）文档基线 + help：**已闭** ✅

- `AGENTS.md:8` 写 `714 passed`，实测 `714 passed` / `714 collected` 三项自洽；`features.md` 22 模块 714 用例、`CHANGELOG.md` Notes 714、`spec.yaml` 同步（A12 PASS）。
- `hs help` 实跑含 `--inject-svc-state 为 HTML 响应注入 BOARD_SVC_STATE 服务状态块`（`cli.py:214-216`），`hs . --help` 同项亦在（argparse 面）。

## ③ 新发现问题（仅限本批改动引入）

| # | 级别 | 标题 | 位置 | 说明 |
|:--|:--|:--|:--|:--|
| HM-CL009-SEC-004 | 🟡 P2 | 幂等判据残余误判面未落文档/用例 | `svc_state.py:41-42` | 三处边缘形态未记录（探针 A11–A13）：① 注释内伪标签 `<-- <script id="BOARD_SVC_STATE"></script> -->` 判为「已有块」⇒**该注入却跳过**；② `data-id="BOARD_SVC_STATE"`（`\bid` 前为 `-`）同上；③ 无引号 `id=BOARD_SVC_STATE` 未命中 ⇒ 若页面真带块则**重复注入**。方向分析：③（重复块）后果更重——消费方 `getElementById` 取首个块，可能读到的正是页面自带的陈旧静态块；但触发 ③ 需「生成器/页面自带块 + 无引号属性」同时成立，而 §2-17a ⑤ 明禁生成器注入运行时块，故现实路径为零。建议在设计件 §八「已知误判面」加 3 行 + 在 `has_injected_block` docstring 补一句「有意不覆盖无引号属性」，**不必改正则**（加 `type="application/json"` 共现约束会引入属性顺序/缺 `type` 的新绕过，得不偿失）。 |
| HM-CL009-OBS-015 | 🟢 P3 | `CHANGELOG.md` SEC-003 条目写「缺 6 键」，同句实列 8 项 | `CHANGELOG.md:17`（`git diff 28ba919..ca61cbd -- CHANGELOG.md`） | 实缺为 8（top 4：`source`/`stale`/`stale_reason`/`restart_cmd`；running 4：`uptime_h`/`rss_mb`/`mem_pct`/`fingerprint`，已用旧模块实测键集核对）。该笔误**源自 round-1 报告同一行**，本批沿袭；设计件 §八（`:120`）写「共 8 键」= 正确值。建议随下一笔文档修正。 |
| HM-CL009-OBS-016 | 🟢 P3 | `SCHEMA_VERSION = 2` 未进 payload | `svc_state.py:35` | 常量仅作文档/注释标记，块内无版本字段 ⇒ 消费方无法运行时分支。§2-17a ② 本身未定义版本键，故**不算偏离规范**；但「新增键需升版」的可执行性依赖于消费方读 CHANGELOG，建议设计件注一句「版本经文档契约而非报文传递」。 |

### 非本批（记录，不阻断）

| # | 级别 | 标题 | 证据 | 归属 |
|:--|:--|:--|:--|:--|
| HM-CL009-OBS-013 | 🟡 P1（既有） | `/api/restart` 不返回响应：`_start_locked` 在 `daemon=True and json=False` 时进入 `subprocess.run(['tail','-f', log])` 永久阻塞（`server.py:579-582`），而 dashboard 重启正是 `daemon=True, json=False` | 干净沙箱：`POST /api/restart/18951` 实测 **90.0s 无响应**（`curl -m 20` → `http=000`），同时重启已完成（条目 `8085`、`inject_svc_state=True`、新端口单块）；dashboard.log 留有 `🔄 Press Ctrl+C to stop log tail, service still running in background` | 与 `ca61cbd` 无关（该调用 `json=False` 在 `28ba919` 前即存在）。另：重启不保留原端口（18951 → 默认 8080 族取 8085），亦为既有行为。建议单开 `fix@cli`：dashboard 路径改传 `json=True` 或 `tail` 加可中断/超时，并把原端口透传。 |
| HM-CL009-OBS-014 | 🟢 P2 | schema 为 §2-17a ② **超集**而非严格相等 | 额外键：`running.rss_kb`、top-level `fingerprint`（探针 D4） | additive 方向，规范消费方不受影响；round-1 的缺陷描述是「缺键」，未禁止超集。设计件 §八 已记「超集，覆盖转交件 §2.3 最小集」⇒ 接受，仅登记。 |
| HM-CL009-OBS-017 | 🟢 P2 | `stale` 恒 `false` 未在面向消费方的文档明示 | `svc_state.py:153-155`；设计件 §八 有「无外部 state 文件 ⇒ stale 恒 false」 | 见 §三-3 结论：设计件已述、`features.md`/`CHANGELOG` 未述；建议 features 第 20 项补半句「本服务无 state.json ⇒ `stale_reason` 恒空、`restart_cmd` 恒空，勿据此判源码漂移」。 |
| HM-CL009-OBS-018 | 🟢 P3 | 指纹含 `pid` ⇒ 非源码身份指纹 | `compute_fingerprint` = `sha256("version|port|pid")[:8]` | 本服务无外部 state 文件，无漂移判定场景，故无害；若未来接 `state.json`，「源码身份」须改为 `version|release_date` 派生，届时需升 `SCHEMA_VERSION`。 |

## 三、对派发件「重点挑战」5 问的逐条回答

1. **判据与消费方耦合 / 误判方向**：已解耦，`getElementById` 不再抑制注入（P0 回归用例 `test_page_js_referencing_id_does_not_suppress_injection` + 我的独立探针双证）。残余误判面见 SEC-004：误跳过（A11/A12）→ 消费方只剩「实时状态不可用」空态，是**可用性降级且可见**；误注入（A13）→ 重复块，消费方可能读到陈旧静态块，是**静默数据错误**，方向更重但现实路径为零（详见 SEC-004）。
2. **转义充分性**：`payload` 内已无任何裸 `<`，`</script` 在整块中仅出现 1 次（收尾），`JSON.parse` 侧拿到的是原文 `<`；`json.dumps(ensure_ascii=True)` 不转义反斜杠，随后的 str 替换只插一次 6 字符 `\u003c`，实测字面量 `\u003c` 文本亦保持原样（B4/B6）—— **无二次转义**。
3. **schema 语义**：`stale=False` / `stale_reason=""` / `restart_cmd=""` 恒值**可接受**：§2-17a ③ 的 fail-open 禁令针对「存在 state.json 但缺失/损坏/pid 不符」；本服务无该通道，`mode="live"` 下不存在「比不了」的事实，报 `false` 不是掩盖而是「无漂移对象」。但 `source ≡ running`（同指纹）使消费方「版本漂移检测」**永远为假**，这是**语义真空而非通过**，必须在面向消费方的文档明示（OBS-017），否则跨仓消费方会误以为「已校验同步」。设计件 §八 已有一句「identity 一致时消费方无需 stale 分支」，`features.md` 缺 ⇒ 建议补。
4. **metrics 降级**：`pid=None` / 不存在 pid / `ps` 抛 `OSError` / `ps` 输出列数不足 四种注入下，`{rss_kb, rss_mb, cpu_pct, mem_pct}` **四键恒存在且全 `null`**（C1/C2/C4/C5），不抛异常；活体 pid 下 `rss_mb == round(rss_kb/1024, 1)` 成立（实测 `rss_kb=21600 → rss_mb=21.1`），`pmem` 经 `ps -o pcpu=,rss=,pmem=` 采集并 `round(…,1)`。零外部依赖、口径写入模块 docstring（`svc_state.py:65-70`）。
5. **dashboard 路径完备性**：仅 `/api/restart` 一条重启路径（见 SEC-002 判定），`kill-all` / `prune` 不重启、无 `/api/start` ⇒ **无开关丢失面**。附带发现既有 `tail -f` 阻塞（OBS-013），与本批无关。

## 四、Positives

- P0 修复切在**判据本体**（标签正则）而非下游补丁，并同步补了「消费方视角」回归用例——把 round-1 最贵的教训固化成了测试。
- 转义从「只处理 `</`」升级为「所有 `<`」：一条规则消掉整类绕过（`</ScRiPt`、`</ script`、`<!--` 截断等），比逐种子加固更稳。
- dashboard 修法正确识别了 `registry.remove` 时序陷阱，并在代码注释里点明「entry 在函数入口捕获」，防后人改回。
- 文档面四处同步（CHANGELOG / features / spec / 设计件 §八）+ `AGENTS.md:8` 基线 + `hs help` 一次到位。

## 五、维度评估

| 维度 | 权重 | 得分 | 依据 |
|:--|:--|:--|:--|
| 功能正确性 | 30% | 28 | 4 项全闭；真实进程 e2e 单块、pid/port/指标实值、`Content-Length` 自洽 |
| 安全性（注入/转义/降级） | 25% | 23 | `<` 全转义 + 4 路 null 降级；`textContent` 侧仍属消费方责任（规范 ④），无本仓新增注入面 |
| 测试充分性 | 20% | 18 | 23 例含 P0/P1 回归；缺口：A11–A13 边缘形态未固化（SEC-004） |
| 文档一致性 | 15% | 12 | 四处同步 + help 到位；`CHANGELOG`「缺 6 键」（OBS-015）、`stale` 语义未在 features 明示（OBS-017） |
| 可维护性 / 架构 | 10% | 9 | 判据封装 `has_injected_block()`、schema 常量集中；`json=False` 与 `tail -f` 的耦合宜后续解（OBS-013） |

**合计 90 / 100 — A-**

## 六、推送判定

**结论：可推（PASS）。** 本批三笔均无阻断项，工作树 clean，`origin/main..HEAD = 3`。

建议 ops 推送 **`ca61cbd` / `b6f7ddd` / `28ba919` 三笔**（顺序即现有链，等价于 `git push origin ca61cbd:main`，勿用 `origin main` 以免搭车未审笔）。

推送前**无需额外动作**（无待修 P0/P1、无未提交改动、harness 全绿）；以下为**非阻断**建议，可待后续笔：

> 本复审报告 + `review-log.md` 追加为 `audit@review` 一笔，落在 `ca61cbd` 之上；若要连报告一并推，`git push origin HEAD:main`（等价于「三笔 + 报告笔」）。

1. `fix@cli`：dashboard 重启改传 `json=True`（或 `tail` 可中断）并透传原端口，收 OBS-013（既有 P1）。
2. `docs@release`：`CHANGELOG` 6→8 键（OBS-015）、`features.md` 第 20 项补 `stale` 恒空语义（OBS-017）、设计件 §八 补「已知误判面」3 行（SEC-004）。

## 七、Tracking

| ID | 级别 | 状态 |
|:--|:--|:--|
| HM-CL009-SEC-001 | 🔴 P0 | **Closed（round-2 验证）** |
| HM-CL009-SEC-002 | 🟡 P1 | **Closed** |
| HM-CL009-SEC-003 | 🟡 P1 | **Closed**（含 8 键 / 8 位指纹 / 全 `<` 转义） |
| HM-CL009-OBS-011 | 🟡 P1 | **Closed**（714 = 实测） |
| HM-CL009-OBS-012 | 🟡 P1 | **Closed**（`hs help` 已登记） |
| HM-CL009-SEC-004 | 🟡 P2 | Open（记录误判面，建议下笔 docs） |
| HM-CL009-OBS-013 | 🟡 P1（既有，非本批） | Open（`/api/restart` tail-f 阻塞 + 端口回退） |
| HM-CL009-OBS-014 | 🟢 P2 | 记录（schema 超集） |
| HM-CL009-OBS-015 | 🟢 P3 | 记录（CHANGELOG 6 键笔误） |
| HM-CL009-OBS-016 | 🟢 P3 | 记录（`SCHEMA_VERSION` 不进报文） |
| HM-CL009-OBS-017 | 🟢 P2 | 记录（`stale` 语义需对消费方明示） |
| HM-CL009-OBS-018 | 🟢 P3 | 记录（指纹含 pid，未来接 state.json 时需改） |

探针件（仅在 `cache/`，不入库）：`cache/review-prep/cl009-r2-probe.py`（30 断言，EXIT 0）、`cache/review-prep/cl009-r2-e2e.sh`。
