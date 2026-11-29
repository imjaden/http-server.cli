# HTTP-SERVER-CL012 round-2 限定复审报告 v1.0

| 项 | 值 |
|:--|:--|
| 被审提交 | `654e2eb` `fix@cli: dashboard 重启不再被 tail -f 阻塞 + round-2 P2 文档收口`（9 文件 +77/−11） |
| 基线 | `origin/main = 17e55cf`；`git rev-list --count origin/main..HEAD` = 1；工作树 clean |
| 审判面 | OBS-013 / SEC-004 / OBS-015 / OBS-017（**限定面复审**，未通审整仓） |
| 审计时间 | 2026-11-29 18:51–19:0x CST |
| 沙箱 | 全部探针 `HS_DATA_DIR` 独立沙箱（`cache/scratch/cl012/*`），真实 `~/.http-server.cli` 零读写 |

## 一、结论

**CONDITIONAL_PASS（84 / 100，B+）** —— 代码修复正确且有实证：`/api/restart` 从「90s 无响应」变为 **0.39s 返回**，CLI 面 `hs -d` 行为实测零变化，`tail` 参数两处 `_start_locked` 调用点均透传。
4 项判据 **3 闭 1 未闭**：OBS-013 / SEC-004 / OBS-015 闭合；**OBS-017 未闭**——本批新增的 `features.md` 第 20 项末句「漂移看 `running.fingerprint` 变化」**与实现相反**（指纹 = `sha256("version|port|pid")[:8]`，每次重启即变、源码内容不参与），恰好把上一轮 OBS-018「指纹含 pid ⇒ 非源码身份」的结论写反，会把消费方引向「每次重启误报源码漂移 + 真漂移看不见」。
**建议：修后推**（一行 doc 修正，见 §五 FIX-1）。

## 二、必跑验收（真实输出）

```
$ .venv/bin/python -m pytest tests/test_dashboard.py -q -k TailGuard
collected 31 items / 30 deselected / 1 selected
tests/test_dashboard.py .                                                [100%]
======================= 1 passed, 30 deselected in 0.92s =======================

$ .venv/bin/python -m pytest tests/ -q
============================= 715 passed in 13.35s =============================
$ .venv/bin/python -m pytest tests/ --collect-only -q
========================= 715 tests collected in 0.08s =========================

$ .venv/bin/python scripts/cl005-verify.py --only A12
[PASS] A12 四同步：version=True CHANGELOG=True features=True spec=True README=True 测试模块数=22
=== 汇总：1/1 PASS（用时 0.1s）===                                   # EXIT 0

$ .venv/bin/python scripts/port-flag-verify.py
=== 结论：31/31 PASS ===     残留检查：registry 中 cl003 条目 0 条       # rc=0

$ git diff --stat 17e55cf..654e2eb
 AGENTS.md                                          |  2 +-
 CHANGELOG.md                                       |  4 +--
 ...server-cl009-svc-state-injection-design-v1.0.md | 11 ++++++
 features.md                                        |  4 +--
 src/http_server_cli/dashboard.py                   |  3 +-
 src/http_server_cli/server.py                      | 17 ++++++---
 src/http_server_cli/svc_state.py                   |  4 +++
 tests/test_dashboard.py                            | 41 +++++++++++++++++++++
 tests/test_svc_state.py                            |  2 ++
 9 files changed, 77 insertions(+), 11 deletions(-)

$ grep -n "tail" src/http_server_cli/server.py | sed -n '1,12p'
150:              tail: bool = True) -> Optional[bool]:
154:        `tail=False` 时 `daemon` 模式**不**进入 `tail -f`（供 dashboard 等无终端调用方使用，
168:        7. daemon 模式：前台 tail -f 日志，Ctrl+C 仅停止日志查看
188:                # 另一实例已就绪且仍持锁（--daemon tail / foreground）⇒ 只读幂等快径，rc=0
193:                                          tail=tail)
212:                                      tail=tail)
286:                      tail: bool = True):
288:        daemon tail / foreground 长阻塞；`finally` 由 `start()` 负责释放锁。
586:        if daemon and tail:
587:            eprint(f'Press Ctrl+C to stop log tail, service still running in background', '🔄')
589:                subprocess.run(['tail', '-f', log_path])
592:                eprint(f'Log tail stopped, service http://{domain}:{port} still running in background', 'ℹ️')
```

`tests/test_svc_state.py` 23 用例、`tests/test_dashboard.py` 31 用例（均与文档声明一致）。

## 三、4 项判据逐条

### OBS-013（🔴→✅ 闭合）dashboard `/api/restart` 真不再被 `tail -f` 阻塞

端到端实证（沙箱：沙箱服务 `57701`/`58520` → dashboard `57702`/`58521`）：

```
$ .venv/bin/python -m http_server_cli <site> -d --json --inject-svc-state -p 58520   # 起服务
$ curl -s http://127.0.0.1:58520/ | grep -o BOARD_SVC_STATE                          # BOARD_SVC_STATE（注入生效）
$ /usr/bin/time -p curl -s -m 15 -X POST http://127.0.0.1:58521/api/restart/58520
{"success": true, "command": "restart", "data": {"path": ".../site", "old_port": 58520, "new_port": 8084}}
real 0.39            # 修前实测 90.0s 无响应（CL009 r2 OBS-013）
$ curl -s -o /dev/null -w "%{http_code} %{time_total}\n" http://127.0.0.1:58521/
200 0.000433         # 重启后 dashboard 仍即时响应（单线程未被占用）
```

附带复核（不属本轮判据，仅记录现状）：
- 重启后 `inject_svc_state` 开关复原成立——新端口 `8084` 响应含单块且 `running.fingerprint=e0aca720`、`source` 同值（SEC-002 未回退）。
- **重启仍不保留原端口**（58520 → 8084，`start()` 未透传 `entry['port']`）。此子项 CL009 r2 报告已作为「附带建议」记于 OBS-013 正文，本轮判据未纳入；API 已回 `new_port`，前端可据此刷新，故不阻断。建议下笔或显式声明「重启换端口 = 预期行为」。

CLI 语义零变化（`tail` 默认 `True`，`cli.py:369` 未传该参数，实测）：

```
$ timeout 5 hs <site> -d -p 57777          →  🔄 Press Ctrl+C to stop log tail…   rc=124（仍在 tail -f，未变）
$ timeout 5 hs <site> -d --json -p 57778   →  {"success": true, …}                rc=0（json 早退分支仍在 tail 之前）
```

作断面：`grep -rn "_start_locked(" src/` 仅 2 个调用点（`server.py:189-193` 幂等快径 `idempotent_only=True` 与 `server.py:209-212` 正常路径），**两处均透传 `tail=tail`** ⇒ 无障碍面。全仓 `manager.start(` 调用方只有 `cli.py:369`（默认 True）与 `dashboard.py:403`（显式 False）⇒ 修复作用面严格限于 dashboard，无终端调用方被波及。

### SEC-004（🟡→✅ 闭合）「已知误判面」三形态与 `has_injected_block()` 实际行为一致

自建探针（`cache/scratch/cl012/`，直接 import 生产正则，非重写）：

| 形态 | 文档判定 | 实测 `has_injected_block` | 一致 |
|:--|:--|:--|:--|
| `<!-- <script id="BOARD_SVC_STATE"></script> -->` | 判为已有块（该注入却跳过） | `True` | ✅ |
| `<script data-id="BOARD_SVC_STATE" …>` | 判为已有块（**实测命中**） | `True` | ✅ |
| `<script id=BOARD_SVC_STATE …>` | **不**判为已有块 ⇒ 重复注入 | `False`；`inject_into_html` 后块出现 **2 次** | ✅ |

补充实测（文档未列、均无害）：`id` 带空格 / 单引号 / 大写 `ID` → `True`（正确）；`data-valueid=`、`my_id=` → `False`（`\b` 正确拒绝）；`<scriptx id=…>` → `True`（破标签名，非现实形态）；页面纯文本含 `id="BOARD_SVC_STATE"` → `False`（正确）。

「不改正则」理由成立：① 误跳过方向确为可见降级（无块 ⇒ 消费方按 §2-17a ④ 显示「实时状态不可用」）；② 误注入需「页面自带无引号 id 块」，`skills-governance/cli-args-reference.md:263-283` §2-17a ⑤ 明禁生成器注入运行时块，故现实路径≈0；③ 加 `type="application/json"` 共现约束确实会引入属性顺序/缺 `type` 新绕过面。**判据闭合。**

### OBS-015（🟢→✅ 闭合）`CHANGELOG`「缺 8 键」与 §2-17a ② 实际差集一致

以修前实现（`git show ca61cbd^:src/http_server_cli/svc_state.py`）键集与规格（`cli-args-reference.md:263-266`）逐键做差：

```
规格 ②:  mode, generated_at, running{version,release_date,pid,port,started_at,uptime_s,uptime_h,
         rss_mb,cpu_pct,mem_pct,fingerprint}, source{version,release_date,fingerprint},
         stale, stale_reason, restart_cmd
修前   :  mode, generated_at, running{version,release_date,pid,port,started_at,uptime_s,rss_kb,cpu_pct},
         fingerprint(16)
差集   :  uptime_h, rss_mb, mem_pct, running.fingerprint, source, stale, stale_reason, restart_cmd  → 8
```

与 `CHANGELOG.md:17` 点名完全一致（含 `source` 以整体对象计 1 键的口径）。同句另两项也复算为真：修前 `hexdigest()[:16]`（16 位 ✓）、`payload.replace('</', '<\\/')`（仅 `</` 序列 ✓）。设计件 §八 SEC-003 行同列 8 键，两处无矛盾。

### OBS-017（🟡→❌ 未闭）`features.md` 第 20 项 `stale` 句：主句正确、括号建议写反

本批新增句（`features.md:98`）：

> 本服务无 `state.json` ⇒ `stale` 恒 `false`、`stale_reason`/`restart_cmd` 恒空串，**勿据此判定源码漂移**（漂移看 `running.fingerprint` 变化）

- 主句正确：`svc_state.py:157-159` 三键硬编码，实测块内 `"stale":false`、`restart_cmd:""`。
- **括号内「漂移看 `running.fingerprint` 变化」为假**：`compute_fingerprint` = `sha256(f'{version}|{port}|{pid}')[:8]`，源码内容不参与，实测：
  ```
  f('1.6.0',8080,100) = a5b97918      f('1.6.0',8080,101) = 2f4ea535   # 仅 pid 变 ⇒ 指纹变
  ```
  后果（消费方按此实现）：每次重启/换端口都判「源码漂移」⇒ 误报；同版本号安装新源码并重启前，真漂移无信号；且块内 `source.fingerprint ≡ running.fingerprint`（同一次计算），无对照值可用。这与上一轮 **OBS-018「指纹含 pid ⇒ 非源码身份指纹」** 直接矛盾——同一笔提交里，一条 OBS 的结论被另一条 OBS 的修法写反。
- 仓内亦无源码身份通道可替代（`grep -rn "SOURCE_FILES|source_fingerprint" src/` 无命中；`mcp.py:52` 的 `_RESOURCE_FILES` 是 MCP 资源清单，与指纹无关）。

## 四、挑战项作答（5 条）

1. **回归性（非恒真断言）**：把 `tail=False` 换成 `tail=True` 后实测（`cache/scratch/cl012/probe_tail3.py` + 变异用例）：
   ```
   tail=False → 父进程 0.3s 返回，无 tail 子进程
   tail=True  → 父进程存活，子进程 'tail -f …/logs/57641.log'    ⇒ 阻塞
   变异用例（tail=True 版）→ timeout 25s 后 rc=124（挂起，无 passed/failed 行）
   ```
   ⇒ 断言有效，**但不是「必须挂（fail）」而是「必须挂起（hang）」**：该用例无超时保护，若回归发生，CI 表现为整个 job 卡死而非一条红色用例（见 §五 OBS-2）。探针清理：变异跑产生的孤儿 runner（PID 29298/28170/33012）已按 PID 精确 `kill`，无 `pkill -f`。
2. **CLI 语义**：见 §三 OBS-013 末两行——`hs <dir> -d` 仍 `tail -f`（rc=124 超时），`hs <dir> -d --json` 仍即时返回（`server.py:578-583` 的 `json` 早退在 `daemon and tail` 之前）。
3. **阻断面**：2/2 调用点透传，含最易漏的幂等快径（`server.py:193`）。
4. **文档真实性**：`data-id=` 一条**实测命中为真**（理由：`\b` 前为 `-` 属非单词字符，边界成立）——文档结论正确，但括号写法「`\b` 不成立？实测命中」把结论写成疑问句，且注释伪标签一栏写成 `<--`（漏 `!`）。均属措辞瑕疵，不构成误导（判定列正确），列 OBS-3。
5. **`tail` × `foreground` 无冲突**：dashboard 路径 `foreground=False`（`dashboard.py:403`）；`foreground` 分支在 `daemon and tail` 之后（`server.py:586/594`），`tail=False` 只是跳过 tail 段、不影响 foreground。CLI 侧 `-d` / `-f` 是两个独立 `store_true`（`cli.py:331-332`）且无互斥校验，`-d -f` 同给时先 tail 再 wait——**既有行为，与本批无关**（`tail` 默认 True）。

## 五、新问题（均为本批引入）

| 编号 | 级别 | 问题 | 证据 | 修复 |
|:--|:--|:--|:--|:--|
| FIX-1 | 🟡 **P1** | `features.md:98` 末句把实例指纹当源码漂移通道，方向写反，会致消费方每次重启误报漂移、真漂移失察 | `svc_state.py:114-121`（`version\|port\|pid`）；实测 pid 变则指纹变；上轮 OBS-018 已定「指纹含 pid ⇒ 非源码身份」 | 建议改为：「`fingerprint` 口径为 `sha256("version\|port\|pid")[:8]`（**实例标识，重启即变，不含源码内容**），不可用于判源码漂移；源码漂移请比对 `running.version`/`release_date` 与本地安装」 |
| OBS-2 | 🟢 P2 | 新用例失效模式是「挂起」而非「失败」（`tests/test_dashboard.py:245-283` 无超时；本仓零外部依赖，不宜加 `pytest-timeout`） | 变异跑 rc=124 | 可加 `faulthandler.dump_traceback_later(...)` 或把 `subprocess.run` 打桩断言「未以 `tail -f` 调用」——二选一，建议前者（保留真机语义） |
| OBS-3 | 🟢 P2 | 设计件「已知误判面」措辞瑕疵：`<-- ` 漏 `!`；`data-id` 行写「`\b` 不成立？实测命中」留疑问句，与「结论已定」的语气不符 | `documents/http-server-cl009-...-v1.0.md:136,137` | 改 `<--` → `<!--`；括号改为「`\b` 前为 `-`（非单词字符）⇒ 边界成立，故命中」 |

已存项（**非本批引入**，仅登记，不阻断）：
- 设计件 `§3.2`（`:51`）仍写 `SCHEMA_VERSION = 1` 并给出 v1 schema，与 §八（`:123`）和代码（`SCHEMA_VERSION=2`）自相矛盾——CL010 只追加 §八 未回改 §3.2，读 §3.2 的实现者会拿到旧 schema。建议并入下一笔 docs。
- 设计件 §八「验证（实测）→ 714 passed」：本批新增 1 用例后全量 715。该句是 CL010 轮次的历史实测记录（同段另有「`test_svc_state.py` 23 用例」，该数当前仍为 23），判为**历史记录，不必改**；若团队口径要求「文档内计数=当前基线」，则应与 AGENTS/CHANGELOG/features 同批改（**待确认**，默认不改）。
- schema 超集（`rss_kb`、顶层 `fingerprint` 不在 §2-17a ②）：CL009 r2 OBS-014 已记录，未变。

## 六、推送建议

**修后推**：先由 dev 出一笔 `docs@release:` 修正 `features.md:98`（FIX-1，1 行，无需改代码/测试），随后 `git push origin <被审或修后 sha>:main`（勿用 `origin main`，后续可能搭车未审笔）。
不建议以现状推送：`654e2eb` 会把写反的漂移判定口径交付给 hermes-manager 消费方，正是本轮「文档收口」要消灭的误导面。OBS-2 / OBS-3 不阻断。

## 七、探针与副作用

- 探针：`cache/scratch/cl012/{probe_tail.py,probe_tail2.py,probe_tail3.py,test_mutation_tailtimeout.py}`（`probe_tail.py`/`probe_tail2.py` 因数据目录缺 `logs/` 首轮无效，保留以证迭代；有效证据见 `probe_tail3.py`）。
- 全程 `HS_DATA_DIR` 指向 `cache/scratch/cl012/*/data`；真实 `~/.http-server.cli` 未读写；机上既有服务（8080/8081/8082）未触碰。
- 收尾：探针起的 58520/8084 服务与 58521 dashboard 已按 PID/端口回收；变异跑产生的孤儿 runner 已精确 `kill`；`git status --short` 空。

## 评分

| 维度 | 权重 | 得分 | 依据 |
|:--|:--|:--|:--|
| 代码正确性 | 30% | 27 | `tail` 参数化 + 两调用点透传 + 默认值兼容；参数语义注释到位 |
| 回归有效性 | 20% | 15 | 实证非恒真；失效模式为挂起、缺超时保护（OBS-2） |
| 文档真实性 | 25% | 19 | 3 项闭合（含键数复算、误判面探针）；FIX-1 方向写反 |
| 范围控制 / 零副作用 | 15% | 15 | 仅 dashboard 生效、CLI 零变化、沙箱干净 |
| 治理合规（四同步 / 作用域） | 10% | 8 | A12 PASS、715 三处同步；设计件 §3.2 旧 schema 遗留 |
| **合计** | 100% | **84（B+）** | CONDITIONAL_PASS |
