# Changelog

## Unreleased

_（待发版：随手追加，不冻结。发版时把本节条目剪到新版本节，并把新节标 `Released:`。）_

## 1.9.0 (2026-12-25)

Released: Unreleased

### Added
- **`hs status` 认 web 注册名，输出里带上服务名，并接受 `state` / `show` / `info` 三个别名**（HTTP-SERVER-CL025）— 之前 `hs status daily-tracker` 回 `ℹ️ No matching service found`（`status` 只认端口或路径，按名字找只在 bookmark 里找），想知道「我注册的那个 web 服务现在跑没跑、在哪个端口」只能先 `hs web list` 再回头看端口：
  - **按 web 名查**：`hs status <web名>` 与 `hs status <端口>` 输出逐字节一致（名称解析优先级 **端口 > web 注册名 > 书签名 > 路径**）；没有固定端口的条目（`use_port=false` 且 url 里也没端口）明确提示「no fixed port」并指路 `hs list`，**不猜端口**。
  - **注册了但没起**：按名命中注册、运行态却查不到记录时，打印注册信息（Name / Port / Url / Cmd）+ `❌ not running`，不再回「No matching service found」。
  - **输出带名字**：人读输出多一行 `Name:`（同端口多条注册用 `, ` 连接，按名查询时用户输入的名排在首位）；`--json` 的 `data` 追加 `name`（主名，无则 `null`）与 `names`（全量数组，无则 `[]`），既有键不变。
  - **别名**：`hs state` / `hs show` / `hs info` 等价于 `hs status`（别名表映射，不新增命令函数；`--json` 信封 `command` 仍是 `status`）；`hs help` 补 `(别名 state/show/info)` 与「注册条目详情看 `hs web show <name>`，`hs show` 是运行态查询」一句消歧。
  - `hs web help` 的 `show <name>` 行同步注明同名歧义。测试 842 → 853（新增 11 例）。

## 1.8.0 (2026-12-22)

Released: PyPI 1.8.0 · tag v1.8.0 · CI https://github.com/imjaden/http-server.cli/actions/runs/51024698405

### Changed
- **`hs dashboard` 现在一打开就是新版面板（v2.0 成为默认入口）**（HTTP-SERVER-CL024）— 之前要手动敲 `/v2` 才看得到新版，默认地址仍是旧版双页签页；现在 `hs dashboard --url` 给的就是新版（单表格版式、`Web｜Instance` 外链页签、页脚可切回旧版），旧版退到 `/v1`（英文 `/v1/en`）仍可用。

### Added
- **管理面板从「只能看」变成「能改」，并能被工具导航当菜单项点开**（HTTP-SERVER-CL020）— 之前 `hs dashboard` 只能手输地址打开，面板里既改不了服务注册（要回终端敲 `hs web add/update`），也看不到「这个实例是哪条指令起的」。现在：
  - **两个页签**：`Instances(N)` 列正在跑的服务（7 列：Info / Port / Status / CPU / Memory / Last Access / Action），`Webs(N)` 是 `hs web list` 的增删改查（改完立刻落到同一份注册表，等价 `hs web add/update/remove`）。
  - **实例能一键存成 Web 注册**：每行 `💾` 把这条启动指令连同名字/URL/端口预填好，确认即入库，下次一条命令就能起。
  - **点 Info 看该实例的 JSON**（就是 `hs <path> -i <index> -p <port> -d --json` 那份数据），Tab 上的 `↗` 直接新页签打开，`📋` 复制地址；
  - **Status 四态**（🟢 运行中 / 🟡 异常响应 / 🔴 无响应 / ⚫ 已停止）取代原来「健康 + 状态」两列；Last Access 显示成 `12/20 18:17:14`。
  - 新增 **`hs dashboard --url [--json]`**：面板没起就自动拉起（实测 182ms 就绪）并输出地址，tool-nav 的「指令型菜单项」因此可以直接挂一条 `HS Dashboard`（命令 `hs dashboard --url --json`，无需 `-o`）。原有 `hs dashboard --json`（查服务列表）语义不变。
  - 后端新增 `/api/web/list|add|update|remove`；`/api/status/<port>` 补 `url` / `last_access_display`（只加键，不删旧键）。
- **`hs dashboard` 新增 v2.0 页面（单表格版式，v1.0 保留）**（HTTP-SERVER-CL024）— 照「单表格页面结构规范 v1.0」的六区块（header / 一行说明 / 表格 / 三行页脚）重排，标题右侧用 `Web｜Instance` 外链直接切页签（一个地址一张表，可中键新窗打开），页脚第三行可 `v1.0｜v2.0` 互切；头部补搜索框、📥 导出 CSV、⛶ 全屏，页脚给「数据生成时间（N分钟前）/ 数据源说明 / 版本」。旧版 v1.0 页面保留在 `/v1`（英文 `/v1/en`）。
- **面板两处顺手改**（HTTP-SERVER-CL023）— ① Web 编辑/新增面板里按回车就等于点「保存」（输入法选词时的回车不会误提交）；② 页面大标题只显示 `HS Dashboard`，浏览器标签页标题仍是 `HS Dashboard · v1.7 · 20261213`。
- **`hs dashboard` 面板用起来更顺手，且不再把新起的实例显示成「无响应」**（HTTP-SERVER-CL022）—
  - **修了一个会让人以为服务挂了的缺陷**：面板一直用自己启动那一刻的服务登记快照，启动之后新起的服务在它眼里「查不到」⇒ 列表里显示 🔴 无响应，点「关闭」也只拿到「未注册」而关不掉（且旧快照落盘时可能抹掉新登记）。现在每个请求都读最新登记：新起的实例状态正常、关闭立刻生效。
  - **标题**：页面标题为 `HS Dashboard · v1.7 · 20261213`（版本与发布日期跟着发版走，不用手改）。
  - **按页签换按钮**：Instances 页显示「刷新 / 全部关闭」，Webs 页显示「刷新 / 新增」；Webs 页只剩表格。
  - **记住上次看的页签**：刷新浏览器仍停在原页签（地址带 `#webs` / `#instances`，可书签可分享，语言切换也保持）。
  - **Web 注册表更好用**：列收成 `Name / CMD / Port / Open / Action`，Port 一格能点开、能复制链接；点 Name 直接看这条注册的 JSON（等于 `hs web show <名> --json`）；编辑时可以直接改名字。
  - **`hs web update <旧名> --rename <新名>`**：改名与其它字段同一次落盘，保留创建时间；重名或非法名报错（exit 2）。
- **历史记录能看出「当时是哪条指令起的」**（HTTP-SERVER-CL021）— 之前 `hs history` 只有「哪个目录 / 哪个端口 / 什么时候」，要分析「用哪些启动指令起过本地 web 服务」得去翻 `~/.zsh_history`（面板 / cron / MCP 里起的还看不到）。现在每条新记录多一个 `cmd` 字段：
  - CLI 启动写归一化命令串：`hs start <绝对路径> -i <index> -p <端口> [-d] [-o] [-f] [--inject-svc-state]`（只含启动语义参数，不含 `--json` / `--url` / `--tail-grace`）；
  - `hs web <名>` 起的记成 `hs web <名>`（来源经 `HS_HISTORY_CMD` 传入，子进程 `hs start` 沿用）；MCP 起的记成 `mcp:hs_start`；dashboard 面板点「重启」记成 `dashboard:restart`；
  - `hs history` 人读输出多一行 `Cmd:`（仅该记录有 cmd 时），`--json` 每条记录多 `cmd` 键（只增键，既有键与形状不变）；
  - 旧记录（盘上无 `cmd` 键）读取时补空串 `""`、不报错，不迁移也不改写旧文件。
  - 顺带修了测试隔离：`tests/conftest.py` 补打 `history.HISTORY_PATH`（`from utils import HISTORY_PATH` 按值绑定，之前 history 用例会读写真实 `~/.http-server.cli/history.json`）。

## 1.7.3 (2026-12-13)

Released: PyPI 1.7.3 · tag v1.7.3 · CI https://github.com/imjaden/http-server.cli/actions/runs/49079855808

### Fixed
- **装上就能用的前提被写错了（Python 版本）** — 之前包元数据声明 `Python >=3.7`、还列了 3.7 / 3.8 的 classifier，但代码在运行时用了 `list[dict]` 这类新式注解（`bookmark.py:166`、`services.py:313`、`mcp.py:31` 等，未加 `from __future__ import annotations`）⇒ 在 3.7 / 3.8 上 `pip install` 会成功、而 `hs` 一跑就 `TypeError: 'type' object is not subscriptable`。现在元数据与 README 一并改为 **Python 3.9+**，classifier 只保留 3.9–3.13；并补 3 条打包守卫用例（下限 ≥3.9、classifier 不得低于下限、spec / CHANGELOG / 包内版本三处一致），任意一处漏改即红。

## 1.7.2 (2026-12-12)

Released: PyPI 1.7.2 · tag v1.7.2 · CI https://github.com/imjaden/http-server.cli/actions/runs/49071553010

### Fixed
- **`hs start -d` 外壳不自愈、残留 `tail` 孤儿（HTTP-SERVER-CL019）** — 对接 script-miner 缺陷转交件（CL496：一次验证后留 3 个 `hs start` 外壳 + 8 条 `tail -f`，空转约 29 小时；其中一条外壳最后输出即 `OSError: [Errno 48] Address already in use`）：
  - **日志跟随去子进程**：新增 `src/http_server_cli/logtail.py`，用进程内自有跟随（增量读 + 轮转/重建自动切新文件 ≈ `tail -F`）替代 `subprocess.run(['tail','-f',log])` ⇒ 结构上不可能残留 `tail` 孤儿
  - **启动就绪门**：`Popen` 后等 runner 打印 `Starting HTTP server on`（≤2s）；窗口内 runner 退出（典型端口冲突 TOCTOU）⇒ `rc=1`、stderr 带日志末行、**不登记、不进跟随、不留外壳**（旧实现打印 ✅ 后靠 tail 僵死）
  - **看门狗**：服务退出 / 父会话结束（`os.getppid()` 变化）/ 目标目录或日志文件消失 / SIGTERM·SIGHUP 均使外壳退出；异常条件须连续满 `--tail-grace` 秒（新增 flag，0-3600，默认 30，0=立即），日志轮转的瞬时缺口不误杀
  - **跟随边界**：日志在进入跟随前已被删/轮转 ⇒ 按「日志缺失」计时退出（旧实现在此 `FileNotFoundError` 打穿外壳：traceback + 登记遗留）；`copytruncate` 截断后自动回卷重跟
  - **foreground**：裸 `proc.wait()` 改为同一看门狗；父会话/目录消失、SIGTERM/SIGHUP（`kill <pid>`、终端挂断）时优雅停服（SIGTERM→SIGKILL 进程组）并清登记
  - **退出码**：就绪失败/跟随中服务退出 ⇒ 1；父会话消失、信号、Ctrl+C ⇒ 0（服务仍在后台，提示 `hs kill <port>`）
  - 用例 746 → 775（`tests/test_cl019_shell_selfheal.py` 27 例 + daemon 三例改写为「不得拉 tail」契约 + 发布门追补 1 例：长命令行不得被 `ps` 截断）；`scripts/cl019-verify.py` 真机核查 A1–A8（A1 用「已 bind 未 listen」制造真 TOCTOU；A4/A5/A6 收紧到 rc 与「无 traceback」）

## 1.7.1 (2026-12-09)

### Docs
- **`hs web help` 示例与注册表脱节收口（HTTP-SERVER-CL015）** — 对接 script-miner 转交件（我方 CLI002 审计 SEC-023-2 标「待 ops 清理」的 `dk` 注册项已由贵侧删除，注册表 15 → 13 条、`duplicates=[]`）：`📋 示例` 原 3 行以 `dk` 为样例（`hs web dk` 照抄 → `service 'dk' not found`）改为中性名 `site` / `panel`，并注「注册名可任取，不必等于命令名」；`--domain` 说明补「**无值 flag**（写 `--domain <值>` → 未识别参数），域名由 `hs set domain` 决定」；主帮助 `hs help` 的 Web 示例同步去 `dk`；README / README.zh 同处一并去 `dk`。用例 743 → 746（新增 3 例钉住「示例不得再出现 `web dk`」+「`--domain` 无值须写明」）。

## 1.7.0 (2026-12-09)

### Added
- **`hs web add` 判重与「假成功」收口（HTTP-SERVER-CL014）** — 对接 script-miner 转交件（9090 导航页连加 2 次 "daily tracker" 均「成功」却不生效，追查发现注册表积累 5 条近名条目：`daily-keeper`/`daily-checker` 同 cmd、`dk`/`daily.checker` 同 cmd）：
  - **同 cmd 判重（R1）**：cmd 归一化（压缩空白 + 去掉 `-o`/`-d`，其余 token **保序**）后与既有注册相同 ⇒ `web add` 与 `web update --cmd` 一律退出 2，stderr 点名既有注册并给两条出口：`--force`（覆盖同名旧条目 + 跳过判重）/ `--merge-into <name>`（**不新建**，把本次 `--cmd/--url/--open/--domain/--port` 并入既有条目）
  - **近名 warning（R2）**：name 归一化（忽略 `-`/`.`/`_`/大小写，`daily-checker` == `daily.checker` == `daily_checker`）冲突 ⇒ 仅 stderr warning + 建议名，**非阻断**（rc=0）
  - **URL 推断提示（R3）**：未给 `--url` 且 cmd 含 `-p/--port <N>`（1024-65535）时提示 `http://<domain>:<port>/`，**不自动写入**
  - **`web list --json` 增 `duplicates`（R4）**：`[{"key","names"}]`（同 cmd 组 key = 归一化 cmd；近名组 key = `name:<归一化名>`），无重复为 `[]`；`count` / `services` 键不变；人读输出在有重复时多一行 ⚠️ 汇总
  - 用户既有注册**只提示、不删除**；`registry.json`（端口台账）/ `history.json` 语义不动；用例 720 → 743

### Notes
- 归一化与判重辅助函数落 `src/http_server_cli/services.py`（`normalize_cmd` / `normalize_name_key` / `find_cmd_duplicate` / `find_near_names` / `duplicates_report` / `infer_url_from_cmd`）；`ServiceStore` 既有 CRUD 契约不变，拒/提示只在 CLI 层做。

## 1.6.0 (2026-11-28)

### Added
- **SVC_STATE 注入钩子（HTTP-SERVER-CL009 / CL010）** — 对接 hermes-manager `skills-governance/cli-args-reference.md` §2-17a：`hs start --inject-svc-state` 开启后，runner 在**每次 HTML 响应**中于 `</body>` 前注入 `<script id="BOARD_SVC_STATE" type="application/json">{…}</script>`（JSON 内所有 `<` 转义为 \u003c，见 Fixed SEC-003），供 1acl Task 板「服务状态」tab 消费；**默认关** ⇒ 页面行为与 1.5.1 完全一致
  - **schema（`SCHEMA_VERSION=2`，§2-17a ② 全键集）**：`mode` / `generated_at` / `running{version, release_date, pid, port, started_at, uptime_s, uptime_h, rss_kb, rss_mb, cpu_pct, mem_pct, fingerprint}` / `source{version, release_date, fingerprint}` / `stale` / `stale_reason` / `restart_cmd` / `fingerprint`（`sha256("version|port|pid")[:8]`，一律 8 位）
  - **只在响应层注入**：不写盘，`file://` 直开同名文件不含该块（判据 H3）
  - **注入响应忽略 Range**：字节数已变、206 语义失效 ⇒ 一律 200 全量 + `Cache-Control: no-store`
  - **开关持久化**：registry 新增 `inject_svc_state` 字段（旧条目读不到键按 false）；幂等命中（该目录已运行且未注入）时显式告警「未生效，需 kill 后重启」，防假成功
  - 新增模块 `src/http_server_cli/svc_state.py`（零外部依赖，资源指标走 `ps`）+ `tests/test_svc_state.py`（23 用例：H1~H4 + schema/转义/幂等/Range 交互/CLI 透传/dashboard 重启）

### Fixed
- **目录请求 `AttributeError: index_pages`（Python ≤3.11）** — `send_head` 目录分支直接读 `self.index_pages`，而该属性是 Python 3.12 才引入的 stdlib 类属性；3.9/3.11 下 `GET /dir/` 抛异常。改为「实例 index_page + 标准索引名」自拼候选列表，`test_directory_request_injects_index` 固化回归
- **SEC-001 幂等判据用子串（round-2 复审，首轮 P0）** — 旧实现 `BLOCK_ID in body`：消费方页面按 §5 接 `getElementById("BOARD_SVC_STATE")` 后即被判「已有块」⇒ 注入归 0 且无告警（H1 在真实接入后必失效）。改为块标签本体正则 `has_injected_block()`（`<script[^>]*\bid\s*=\s*["']BOARD_SVC_STATE["']`，大小写不敏感）；新增两条回归（页面 JS 引用 id / HTML 注释提及 id 均仍注入）
- **SEC-002 dashboard 重启丢注入开关** — `/api/restart` 走 `manager.start(path, daemon, json)` 未透传 `inject_svc_state`（`index_page` 同样丢），重启即静默退回默认态。改为从**重启前 registry 条目**复原两参数（`registry.remove` 之后 find 已为空，故用函数入口的 `entry`），`test_dashboard_restart_restores_flag` 固化
- **SEC-003 schema 与 §2-17a ② 缺口** — 首轮只落转交件 §2.3 最小集：相对 §2-17a ② 缺 8 键（`uptime_h` / `rss_mb` / `mem_pct` / `running.fingerprint` / `source` / `stale` / `stale_reason` / `restart_cmd`）、指纹 16 位、仅转义 `</` 序列。按 C1/C2 裁定补齐全键集并 `SCHEMA_VERSION=2`；`fingerprint` 收 8 位；JSON 内**所有 `<` 转义为 \u003c**（§2-17a ⑥，比只转义 `</` 更严），`JSON.parse` 侧原样还原

### Notes
- 四同步：`__init__.__version__=1.6.0`(2026-11-28) / 本节 / `http-server.cli.spec.yaml version: 1.6.0` / `features.md 22 个测试模块，720 个测试用例`；全量 `720 passed`

## 1.5.1 (2026-10-15)

### Fixed
- **web --domain 注入在 hs 型 cmd 上必挂 + 启动横幅假成功**（HTTP-SERVER-CL008）— CL007 fail-closed 升级后，`hs web` 无条件注入 `--domain` 对 hs 型 cmd 成为故障源（hs 自身无 `--domain`，注入必 exit 2）；且 cmd 失败时仍打印 `✅` 成功横幅。修正：
  - **A1 横幅修正**：cmd 退出码非 0 → stderr `❌ Service '<name>' failed (exit N)`；✅ 仅 exit_code=0；JSON 信封字段零变更
  - **A2 源头防呆**：`hs web add/update` 在 `use_domain=true` + hs 型 cmd 时 fail-closed（exit 2）；`--force-domain` 逃生开关
  - **A3 存量止血**：`hs web list/show` 对 hs 型 + use_domain=true 条目打 `⚠️` 风险标记；JSON 信封新增 `domain_risk` 字段
  - **A4 文档**：--domain 语义边界补全（hs 型 cmd domain 由 config.json 统一决定）

### Fixed（round-2 复审修订，评审 HM-CL008-SEC-001/002/003）
- **SEC-001 `_is_hs_cmd` fail-open 收口** — 旧实现依赖 `shutil.which('hs')` 比对绝对路径，PATH 无 hs 即静默放行（`~/bin/hs` / `./hs` / `HS` 既不拦也不标记）。改为 `os.path.expanduser` + `basename` 判定（大小写不敏感，覆盖 `hs`/`HS`/`./hs`/`~/bin/hs`/任意绝对路径/symlink 名），不依赖 PATH；`_web_help` 与 `skills/hs-web/SKILL.md` 同步收窄「hs 型 cmd」表述（明确不识别 `env hs` / `command hs` / `sh -c 'hs …'`）
- **SEC-002 update 按有效态判定** — 旧判据只看「本次是否传 `--domain`」，`hs web update <name> --cmd '<hs …>'` 可在既有 `use_domain=true` 条目上静默重建风险态（rc=0）。改为先算 effective（`--no-domain` 清除优先 → `--domain` → 既有态）再判定；OBS-002「`--no-domain --domain` 同给提示矛盾」随之收敛
- **SEC-003 历史 harness 白名单正则化** — 版本 1.5.0→1.5.1 未同步 `scripts/*-verify.py` 版本/计数枚举 → `cl005-verify.py::a12_sync`、`port-flag-verify.py::a14`、`port-residual-verify.py::a9_sync_greps` 复跑即红（证据链断）。三处改正则（`v\d+\.\d+\.\d+` / `^version: \d+\.\d+\.\d+` / `\d{2} 个测试模块，\d{3} 个测试用例`），一次性消除此类漂移

### Changed
- **Help 打印规范化（hm-style grouped help）**— 参考治理规范 §8（hermes-manager/skills-governance/cli-architecture-patterns.md）+ `hm help` / `dk help` 实例，`hs help` 及子命令 help（web / dashboard / mcp / bookmark）统一改造：`=`-rule + `📖 名称 · 版本(发布日) · 别名` 标题 + 【功能概述】 + `── 分组 ──` 两行条目（name+usage / description 缩进）+ `── 选项 ──` + `📋 示例:`；危险命令（kill / kill-all / prune）⚠️ 标记；`hs version` 保持机器可读格式不变

### Notes
- 新增测试模块 `tests/test_cl008_web_domain_guard.py`（31 用例，含 round-2 SEC-001/002 回归）+ `tests/test_help_format.py`（10 用例）；全量 **691 passed**
- round-2 复审面复跑：`cl005-verify.py --only A12` PASS；`port-flag-verify.py` 31/31 PASS（含 A14）；`port-residual-verify.py` 13/13 PASS（含 A9）
- 兼容性：JSON 信封字段零变更（只增 `domain_risk`）；退出码语义不变
- 设计件：`documents/http-server-cl008-web-domain-guard-design-v1.0-20261015.md`；审计件：`documents/review/http-server-cli-cl008-audit-v1.0-20261015.md`

## 1.5.0 (2026-10-13)

### Changed
- **参数面加固 — 未知 flag 不再「告警后照常执行」**（HTTP-SERVER-CL007 / 转交自 script-miner ops）— 12 分钟内两次真实触发：`hs prune --help` 被当「未知参数（已忽略）」后**照删** registry 沉积记录；裸 `hs`（想读用法）在 cwd **凭空起服务**。收紧规则：
  - **A1 fail-closed**：写 / 破坏性命令（`start` / `kill` / `kill-all` / `prune` / `web add·update·remove·<name>` / `mcp` / `dashboard` / `bookmark add·update·remove` / `set`）遇未知 flag 或多余位置参数 → stderr 报错 + **exit 2，不执行任何副作用**（`hs <dir> --prot 8080` 这类近形 typo 不再静默起服务）
  - **`-h/--help`、`-v/--version` 在任意位置识别**：`hs prune --help` 现打印用法 exit 0（原实现因顶层 `REMAINDER` 把 `--help` 吞进子命令 args，既不走全局 help 分支、又被当未知参数忽略而照常执行）
  - **A2**：裸 `hs`（无路径 / 无命令 / 无参数）→ 打印用法 **exit 2**，不再默认在当前目录起服务；显式 `hs .` / `hs <dir>` 行为不变
  - **A4 只读命令不变**：`list` / `status` / `history` / `config` / `search` / `bookmark list·show` / `web list·show` 遇未知 flag 仍告警放行（rc 不变，D6 口径）；`--json` 既有字段与退出码语义不变
  - 写命令 + `--json` 遇未知 flag：stdout 输出 `{"success": false, "command": ..., "error": "unrecognized arguments: ..."}` 信封，exit 2

### Added
- **`hs prune` 汇总行**（A3）— 输出末尾新增 `📦 Kept N registry record(s)`（已删 N / 保留 N）；`hs prune --json` 新增 additive 字段 `kept`
- 复跑 harness `scripts/cl007-verify.py`（AC A1–A4，10 断言，`HS_DATA_DIR` 沙箱）

### Notes
- 新增测试模块 `tests/test_cl007_argsurface.py`（20 用例）；全量 **650 passed**（+20）
- 兼容性：本次只收紧**异常输入**路径；合法调用与既有 JSON 字段、退出码语义均不变。历史 harness 版本断言放宽至 1.5.0（`cl005-verify.py` / `port-flag-verify.py` A14 / `port-residual-verify.py`），`port-flag-verify.py` A6 期望随 A1 收紧更新为 rc=2
- 设计件：`documents/http-server-cl007-argsurface-hardening-design-v1.0-20261013.md`
- 本仓**未 push**（用户放行后再推）

## 1.4.2 (2026-10-13)

### Fixed
- **`hs status <port>` 口径缺陷 — 陈旧 registry 记录压过存活实例**（HTTP-SERVER-CL006）— 同端口存在多条登记（历史沉积）时，`hs status` 按端口取**首条**命中、而 `hs list` 做存活过滤，导致同一端口结论自相矛盾（`hs status` 报 `❌ stopped`（陈旧 pid / 错拼 path）却又 `Port: in use`，使用者据此会误判「服务已停」）：
  - **D1 选条口径**：`Registry.find(port=)` 现按「存活优先 + 最近 `started_at`」选择，`hs status` / `hs kill` / dashboard 与 `hs list` 结论一致（`prefer_alive=False` 保留旧「首个命中」语义作逃生口）
  - **D2 记账目标**：`Registry.touch(port)` 与 60s 批量刷盘 `_flush_access_cache()` 均写入**存活实例**记录，不再把 `last_access_at` 刷到同端口陈旧沉积条上

### Added
- **`hs prune [-n|--dry-run] [--json]`**（HTTP-SERVER-CL006 / A4）— 显式清理 `registry.json` 中 pid 已不存活的沉积登记；`list` / `status` / `start` 等默认命令**不删记录**。`history.json` 为独立文件，语义不受影响
- **`hs status --json` 新增字段** `record_status`（`live` / `stale-record`）；陈旧记录且端口被他人占用时附 `occupants`（占用者 pid 列表）—— additive
- **`hs list --json` 新增字段** `stale_count`（被过滤的沉积条数）—— additive
- 复跑 harness `scripts/cl006-verify.py`（AC A1–A4，16 断言）

### Changed
- `hs list` / `hs status <port>` 输出：不再出现「`❌ stopped` + `Port: in use`」矛盾组合 —— 陈旧记录显式标注 `Status:  stale-record`；端口被他人占用时 `Port:  occupied by PID <n>（非本记录）`，端口空闲则 `Port:  free`
- 同端口多条时展示层按「存活优先 + 最近 `started_at`」保留一条；非 JSON `hs list` 末尾附沉积条数提示（`N stale registry record(s) hidden — run hs prune to clean`）
- `registry.json` 结构 `{"servers":[...]}` 不变（旧文件可读；未新增/删除字段）

### Notes
- 新增测试模块 `tests/test_cl006_status_registry.py`（25 用例）；全量 **629 passed**（+25）
- 已知环境相关红 1（修前既有，与本次改动无关）：`test_cl005_hardening.py::test_t26` 断言 `CLOCK_MONOTONIC > 1e4`（uptime 量级），本机 uptime 不足 1e4 秒
- 设计件：`documents/http-server-cl006-registry-stale-design-v1.0-20261013.md`
- 本仓**未 push**（用户放行后再推）

## 1.4.1 (2026-09-23)

### Added
- **目录级启动锁**（HTTP-SERVER-CL005）— 同一目录并发启动（含 `hs index.html` 与 `hs <dir>` 混用）在临界区互斥，杜绝「先 Popen 后登记」窗口内的重复启动与孤儿 runner：
  - 锁文件 `~/.http-server.cli/locks/<sha1(abs_path)[:16]>.json`（`O_CREAT|O_EXCL` 原子获取，`finally` 释放 + 归属校验仅删本进程锁）
  - stale 四判据：内容不可解析且写入龄 ≥1.0s · pid 非活 · pid 活但命令行非本 CLI（pid 复用）· 持锁龄 > `LOCK_TTL=30s`；**负龄不判 stale**（跨重启/时钟异常交 pid 活性兜底）
  - 等待路径 `LOCK_WAIT=3s` / `LOCK_POLL=0.2s`：期间该目录登记就绪 ⇒ 幂等命中退出 0；锁已释放 ⇒ 重试整链；超时 ⇒ fail-closed 退出 1（提示持锁 pid）
  - 用法错误优先：路径不存在 / index 非法 / `-p` 越界仍按原语义 exit 1 / 2，不被锁等待掩盖
  - 计时基准 `time.clock_gettime(CLOCK_MONOTONIC)`（跨进程可比；`time.monotonic()` 在 py3.9 实测跨进程近零且非单调，会导致活锁被误判 stale）
- **`HS_DATA_DIR` 数据目录覆盖**（HTTP-SERVER-CL005 收口 / O11）— 数据目录可用环境变量指向任意路径（测试 / CI 隔离）；子进程继承该变量，daemon 子进程的登记不再回写真实 `~/.http-server.cli`（未设时行为不变）
- **锁常量环境变量覆盖**（HTTP-SERVER-CL005 收口 / O10）— `HS_LOCK_TTL` / `HS_LOCK_WAIT` / `HS_LOCK_POLL` / `HS_LOCK_WRITE_GRACE` 可覆盖默认值（重负载 / 慢盘场景调参）；未设或非法值一律退回默认（默认行为不变）
- **派发件模板** `scripts/review-dispatch.sh`（HTTP-SERVER-CL005 / D4）— 由「编号 + 项目 + 步骤 + 日期」唯一推导 派发壳/日志/用量 三路径；派发前校验提示词非空、派发后校验 usage-file 非空，生成物先过 `bash -n`

### Fixed
- **`eprint()` 实际写 stdout**（HTTP-SERVER-CL005）— 内部打印函数名为 stderr 系列却写 stdout，导致错误/警告文案污染 `--json` 输出与下游管道；现 `eprint()` 写 stderr、查询类结果走新增的 `print_msg()`（stdout），并逐调用点固化通道契约（63 处：stdout 23 / stderr 38 / 三态分叉 2）
- **`hs web` 错误分支退出 0**（HTTP-SERVER-CL005）— `hs web add/list/show/remove/update/<name>` 的用法错误与运行期失败此前一律退出 0（假成功）；现用法错误（缺必填 / 子命令名冲突 / 名已存在 / 非法 url·open / 无更新参数）退出 2，运行期失败（名不存在 / services 文件损坏 / 执行命令退出码非 0）退出 1；并补 `hs web <name>` 的命令失败分支（修前 rc=0 且 JSON `success=true`）

- **`hs set` / `hs search` 用法错误退出 0**（HTTP-SERVER-CL005 收口 / O7）— 缺参 / 端口越界 / 端口非数字 / domain 字符集非法 / 未知配置键 / `hs search` 缺 keyword 现统一退出 `2`（`--json` 下仍先输出可解析失败信封再退出）
- **`hs dashboard` / `hs mcp` 的 `stop`・`restart` 未运行退出 0**（HTTP-SERVER-CL005 收口 / O8）— 现退出 `1`（运行期失败）；`status` 作为查询保持 `0`（文案仍在 stdout）；`--json` 失败信封不变
- **`tests/test_dashboard.py::TestDaemonMode` 泄漏 dashboard 守护进程**（HTTP-SERVER-CL005 收口 / O11）— 用例的 daemon 子进程（独立会话）在测试结束后残留为孤儿，且会在真实 `~/.http-server.cli/registry-managed.json` 留下 stale 登记；现用例 ① 就绪确认后自行回收（SIGTERM → SIGKILL 进程组）② 通过 `HS_DATA_DIR` 把子进程数据目录指向临时目录（登记写入临时目录）③ 断言「无存活进程 + 端口已释放 + 子进程登记落在临时目录」

### Changed
- 锁语义：`--daemon` tail / `foreground` 长驻期间由首实例持有锁，第二实例在该期间命中「已就绪」快径 ⇒ 幂等退出 0（不判忙、不重复启动）
- **依赖 stderr 捕获的脚本请注意**：错误/警告文案通道由 stdout 改为 stderr（stdout 仅剩命令主产物：URL、清单、JSON 信封）

### Notes
- 1.4.0（CL003 + CL004）与 1.4.1（CL005）均**尚未发布 PyPI**，可按同批发布
- 新增测试模块 `tests/test_cl005_hardening.py`（47 用例：T1–T28b + O7/O8/O9/O10 收口组）；`tests/test_dashboard.py` daemon 用例补回收 + 数据目录隔离断言；全量 **605 passed**
- 设计件：`documents/http-server-cl005-hardening-design-v1.2-20260923.md`（v1.0 / v1.1 留档）

## 1.4.0 (2026-09-22)

### Added
- `hs start -p/--port <N>`（HTTP-SERVER-CL003）— 指定启动端口，CLI 优先于 `config.port`（一次性，不回写配置）
  - fail-closed：端口被占用即报占用者（PID/路径）+ 换端口提示并退出 1，不再静默漂移
  - 保留端口 8180（dashboard）/ 8181（mcp）硬拦 + 双态提示（被占用报「正在使用，PID …」；空闲提示 `hs dashboard -p 8180`）
  - 区间 1024-65535（越界退出 2）；`-p` 直绑不受自动漂移上限 `MAX_PORT=10000` 约束
  - 已运行路径 + `-p` → 幂等命中（忽略 `-p`，stderr 注记；换端口先 `hs kill <port>`）
- `hs web add/update --port <N> | --no-port`（HTTP-SERVER-CL003）— 注册命令可声明端口注入，执行时在 `--domain` 之后追加 `--port <N>`；`services.json` 增 `use_port`/`port` 字段（旧数据缺字段按未启用兼容）
- `hs dashboard restart --port <N>`（HTTP-SERVER-CL003）— 指定端口重启面板；未给则沿用当前 entry 端口（修 1.3.x 硬编码 8180）
- `hs start --json` 信封增 `data.port`（HTTP-SERVER-CL003，additive）
- 未识别参数显式告警（HTTP-SERVER-CL003）— 全命令统一 stderr 提示「未识别参数（已忽略）」+ 近形引导（stdout / JSON 信封零污染，退出码不变）

### Fixed
- 端口探测「假占用」（HTTP-SERVER-CL004）— `is_port_in_use` 不再被残留态端口（`TIME_WAIT` / `FIN_WAIT_2`，如刚 `hs kill` 的服务）误判为占用：
  - `hs start` 未给 `-p` 时不再无提示漂移到下一端口（修复前实测：8084 被 kill 后 3 秒重启落到 8085）
  - `hs . -p <N>` 对刚释放的端口不再假拒绝；`registry._alive` / dashboard / mcp 端口判定同源修复
  - 实现：macOS 以 lsof 的 LISTEN 集合为准（只反映真实监听者，天然不受残留连接影响）；非 macOS 或 lsof 不可用时回退 socket 探测（开 `SO_REUSEADDR`）
- 顶层 `-i` 值泄漏走「路径快捷方式」（HTTP-SERVER-CL004）— `hs -i <CWD 存在的文件> -p <N> <dir>` 此前被当作目录快捷方式处理，导致 `-i` 被丢弃、`<dir>` 被当未识别参数忽略、服务落到当前目录；现取值型 flag（`-p/--port/-i/--index`）在场时优先按参数形态重组（`-o/-d/-f` 不受影响）
- `hs web add/update` 用法错误软拒绝（HTTP-SERVER-CL004）— `--port` 越界与 `--port/--no-port` 互斥此前打印错误却退出 0，现统一退出 2（对齐 CL003 退出码三态）
- 启动竞态下的孤儿 `runner` 进程（HTTP-SERVER-CL004）— 同目录 100ms 内连续两次 `hs <dir>` 时，后一次会把「已 `Popen` 但尚未 LISTEN」的前一次判为 stale 并删登记，导致进程仍在跑却无登记；现引入 ≤1.0s 启动宽限 + 归属校验（命令行 token 精确匹配 `runner.py` 与该目录，防 pid 复用误杀），判 stale 时先终止该进程组再清登记；宽限内若端口被其他进程占用则不误杀
- stale 提示污染 `--json` 输出（HTTP-SERVER-CL004）— stale 文案此前经 `eprint` 写入 stdout，`hs <dir> --json` 触发 stale 时 JSON 信封被污染（`JSONDecodeError`）；现 stale/宽限/终止三类文案在 url / json / 默认三态一律写入 stderr

### Changed
- **退出码语义收敛为三态**（HTTP-SERVER-CL003）：`0` 成功（含幂等命中）· `1` 运行期失败（路径不存在 / 端口不可用 / `hs kill <未注册端口>`）· `2` 用法错误（非法取值 / 越界 / 互斥参数）。此前「路径不存在」与 `hs kill <未注册端口>` 均返回 0（假成功），围绕 hs 写脚本时请改判退出码
  - `hs status <未注册端口>` 仍为 0（查询本身成功）
  - argparse 报错不再被吞掉：`hs dashboard -p abc` 等此前打印错误却退出 0，现退出 2
- 顶层 `-p` 归位（HTTP-SERVER-CL003）：`hs -p 8099 [path]` 不再误报 `Unknown command: 8099`，按原顺序重组给 `start`
- help / skills/hs-cli / README 中 `-d` 文案改为如实描述（服务已分离，CLI 随后**前台 tail 日志**；真正非阻塞用 `--url` 或 `--json`）

### Notes
- 1.3.1（2026-09-04）为展示名 patch 发布，**未单列 CHANGELOG 条目**（版本链承认既有漂移，F-12）
- `hs list --port` 语义不变（布尔开关，仅打印端口号）；指定启动端口请用 `hs start -p <N>`
- 端口探测「假占用」（`is_port_in_use` 裸 bind 无 SO_REUSEADDR，CL003 观察项 O1）**已在 1.4.0 内修复**（见 `### Fixed` 第一条）；实现口径由「纯 socket 探测」调整为「macOS 以 lsof LISTEN 为准 + socket 回退」（CL004 实施偏差，理由见设计件 §13）

## 1.3.0 (2026-08-27)

### Added
- `hs web` — 跨项目 Web 服务注册管理（HTTP-SERVER-CL001）：注册任意 CLI 启动命令到名称，`hs web <name>` 已运行→直接访问 / 未运行→执行启动命令
  - `hs web add <name> --cmd '<cmd>' [--url <url>] [--open cmd|url|both|none]` — 注册（open 默认 url：web 统一开浏览器；cmd：命令自带 -o；both：都试；none：不开）
  - `hs web list/show/remove/update` + 全部 `--json` 信封；url 可选——固定端口填 url（web 先探测，可达则幂等直达），动态端口不填（启动前未知端口，直接透传）
  - `hs web <name> --no-probe` — 跳过探测，强制重启
  - 存储 `~/.http-server.cli/services.json`（独立于 bookmarks.json，bookmark 管静态目录、services 管任意命令）
  - 全局薄壳 `~/.local/bin/web` 转发，达成 `web <name>` 语法
- `hs web --domain`（HTTP-SERVER-CL002）— 布尔入参，执行时把 config.domain 注入 cmd 末尾（`cmd ... --domain "<domain>"`）；update 支持 `--no-domain` 清除；json 输出含 `cmd_effective`
- 审计遗留（HTTP-SERVER-CL002 / SEC-022-1/2, OBS-3）— web 子命令名（add/update/list/show/remove/help）冲突拦截；services.json 形状校验（合法 JSON 非 dict / services 非 list → DataCorruptionError）；spec.yaml version 1.1.0→1.3.0 + version 场景输出串修正
- `hs prompt hs-web` — 跨项目 web 服务注册推广 skill（命令速查 + 其他模块接入指南 + 真实实例 daily.checker/jaden.tech/线上站点），镜像 ~/.hermes/profiles/ops/skills/devops/hs-web/（HTTP-SERVER-CL002）
- Test suite: 442 → 483 tests（+41：CL002 第一批 +17，SEC-023-1 set_domain 校验 +24）
- SEC-023-1（CL002 复核）— `hs set domain` / `Config.set_domain` 字符集校验 `[a-zA-Z0-9][a-zA-Z0-9.-]*`（拒绝空格/引号/`$`/反引号/`;`/`&` 等 shell 元字符，hs web --domain 注入 defense-in-depth）

## 1.2.0 (2026-08-25)

### Added
- `hs prompt [<skill>]` — 输出 skills/ 使用说明（AI 对接，参考 html-gen prompt）：无参列出 4 篇（hs-cli/hs-bookmark/hs-mcp/hs-dashboard）/ `<name>` 全文 / `--brief` / `--json` 信封 / 不存在报错 + 可用列表 + exit 1
- `hs mcp` 扩展 5 个数据工具（6→11）：hs_bookmark_list / hs_bookmark_add（name/path/index_page/force，布尔 flag 映射 --force）/ hs_bookmark_remove / hs_history / hs_search
- `hs mcp` MCP Resources 3 项（只读）：hs://registry / hs://bookmarks / hs://config；initialize capabilities 声明 resources；SERVER_VERSION 1.0.0→1.1.0
- `hs mcp --config` — 输出 mcpServers 接入配置片段（Claude Code / Cursor / Hermes 一行接入，stdio）+ `--json` 信封

### Notes
- 批次二暂缓：hs export / hs doctor（draft CL-SEC20 记录）
- Test suite: 378 tests（+21：test_prompt 9 / test_mcp 12）

## 1.1.0 (2026-08-23)

### Changed
- Project renamed `http-server-cli` → `http-server.cli`; GitHub repo → `imjaden/http-server.cli`
- Data directory migrated `~/.http-server-cli/` → `~/.http-server.cli/` (auto-migrate on first run, move + copy fallback)
- CLI display strings, `hs version` output, docstrings updated to `http-server.cli`
- Display name updated to `http-server` (CLI strings, `hs version` output, README h1/badges, index hero, features title); internal identifiers (repo/domain/data dir/spec/PyPI package) unchanged
- npm disambiguation note added (README + landing pages): hs is unrelated to the npm package `http-server`
- `pyproject.toml`: `readme` corrected `README.en.md` → `README.md` (file was already `README.md`)
- Spec file renamed `http-server-cli.spec.yaml` → `http-server.cli.spec.yaml`

### Added
- bookmark: unique key is now `(path, index_page)` composite; same path with different index pages can coexist
- `hs bookmark add --force`: overwrite existing bookmark with same `(path, index_page)` key
- `hs bookmark list` / `show` / `add` / `update` / `remove` support `--json` envelope output
- `hs mcp status|stop|restart` and `hs dashboard status|stop|restart` support `--json`
- Data dir migration unit tests (5 cases: migrate, skip, no-legacy, copy fallback, full failure)

### Fixed
- PyPI project description missing ("The author of this package has not provided a project description"): v1.0.8 was built with `readme = "README.en.md"` (nonexistent file) → long_description empty; now `readme = "README.md"` produces a non-empty description with GitHub + PyPI links

### Index (landing page)
- `index.html` / `index.zh.html` two-screen redesign (pages-index pattern): screen 1 = hero + install + quick start (4 core commands, each copyable) + scroll-hint; screen 2 = 5 scenario groups with per-command copy buttons + comparison table
- Dynamic two-screen hero height (`minHeight = innerHeight - 110` + resize), scroll-hint fixed bottom with fade-out
- Footer links now use platform favicons (GitHub / PyPI / site), `rel="noopener"` on all external links
- github-corner light-theme colors (dark triangle + white octocat), theme mechanism unchanged (`[data-theme=light]` + `hs-theme`)
- README badges (GitHub / PyPI favicon icons) + PyPI↔GitHub cross links
- Test suite: 352 tests (index sync +2: cmd-row count, two-screen elements)

## 1.0.8 (2026-07-01)

### Added
- `--index` wildcard (glob) support: auto-select most recently modified file
- `hs /path/to/*.html` path glob support: same most-recent-file resolution
- `hs kill /path/to/file.html`: automatically resolves to parent directory
- Dashboard URL column includes `index_page` path when non-default
- Re-open (`hs . -o`) reuses registry `index_page` in URL
- `scripts/release-local.sh` and `release-pypi.sh`: `--versions` shows editable status
- Test suite: 227 tests (added reopen with index_page, dashboard URL with index)
- `hs list` now only shows running/alive servers (filtered by `_alive` flag)
- `hs search` now only searches running/alive servers
- `hs history` filters out system temp directory entries (`/tmp/`, `/private/var/folders/`)
- `/?lang=zh` query parameter support — language toggle now works regardless of browser `Accept-Language`
- `hs dashboard -d` daemon mode logs to `~/.http-server-cli/logs/dashboard.log`
- `hs dashboard status` now prints log path in output
- GitHub CI/CD workflow: `.github/workflows/release.yml` — auto Release + PyPI on tag push
- CI/CD recommendation document: `documents/github-ci-cd-recommendation.md`

### Changed
- CLI output unified to English — all ~108 `print()`/`eprint()` calls across 5 files
- Emoji formatting: 1 space after emoji, ` -> ` arrow spacing, ` | ` pipe spacing
- README restructured: `README.md` (English) → default, `README.zh.md` (Chinese)
- Dashboard auto-language detection: `Accept-Language` header with URL query param override

### Fixed
- Language toggle BUG: clicking 🇨🇳 with English browser now correctly switches to Chinese
- `/?lang=zh` route returning 404 — `do_GET` now strips query params before routing
- Test suite expanded from 182 → 224 tests

## 1.0.7 (2026-06-24)

### Added
- `hs dashboard` — Web dashboard for GUI management of HTTP services
  - REST API: list, status, kill, kill-all, restart
  - Dark-themed inline HTML/CSS/JS, 5s auto-refresh, favicon 📊
  - `--json` one-shot query mode, `-o` auto-daemon + open browser
  - Duplicate run detection: shows status or opens browser if already running
  - Dashboard API includes managed infrastructure services (MCP SSE)
  - Managed registry integration (registry-managed.json)
- `hs dashboard` subcommands:
  - `hs dashboard stop` — stop running dashboard via managed registry
  - `hs dashboard status` — query dashboard status (port/PID/duration/CPU/memory)
  - `hs dashboard restart` — stop + restart
  - `hs dashboard help` — dashboard-specific usage
- **Dashboard v2** — Web UI 增强
  - 中英文语言切换（🇨🇳 `/` ↔ 🇺🇸 `/en`），右上角悬浮 pill
  - 工具栏 60s 倒计时自动刷新 + 🔄 Refresh 按钮 + 🛑 Kill All 按钮
  - 表格重构：URL(Port) | Status | CPU | Memory | Last Access | Action（移除 PATH/PID/STARTED）
  - URL 列用 `url` 字段渲染为 `<a target="_blank">` 超链接
  - Status 点击弹出详情弹框：端口/路径/PID/内存/启动时间/日志路径/最近访问
  - `window.onerror` + `unhandledrejection` 全局异常捕捉覆盖层
  - API `_get_server_list` 增加 `url` + `log_path` 字段
  - API `_handle_get_status` 增加 `log_path` + `last_access_at` 字段
  - 测试用例从 7 → 18 个（覆盖中英文加载/error handler/列头/API 字段）
  - 仅显示 Running 实例（`render()` 中 `servers.filter(alive)`）
  - H1 标题右侧添加 GitHub 图标，链接至 https://github.com/imjaden/http-server-cli
  - 中英文各自使用母语：CN 全中文（列标题/按钮/状态文字）、EN 全英文
  - 底部可折叠版本号（Version: 1.0.x）+ hs help 命令参考（通过 `/api/info` 获取）
  - 测试用例从 18 → 20 个（新增 footer + EN columns 测试）
  - 健康检查探活：新增 `/api/ping/{port}` HEAD 请求（2s 超时），前端 🟢/🟡/🔴 圆点
  - 搜索过滤框：表格上方 input 实时按端口/路径关键字过滤（纯前端）
  - 一键复制 URL：每行 URL 右侧 📋 按钮，clipboard.writeText + toast
  - 日志尾部查看：新增 `/api/log/{port}` tail 50 行，集成至 Status 弹框
  - 测试用例：224 个（新增 9 个：ping/log API + copy/search/health/log HTML 元素）
  - 搜索框默认隐藏，>10 个实例时自动显示
  - Footer summary 文字居中 + 宽度对齐表格
  - 自动语言检测：根据浏览器 Accept-Language 头切换 CN/EN（_detect_lang）
  - 语言切换 BUG 修复：/?lang=zh 显式参数覆盖自动检测，非英文浏览器必切中文
  - CI/CD 推荐文档 → documents/ci-cd-recommendation.md
- `hs mcp` — MCP Server for AI Agent integration
  - JSON-RPC 2.0 over SSE (default, auto-daemon) or stdio transport
  - 6 tools: hs_list, hs_status, hs_start, hs_kill, hs_kill_all, hs_config
  - SSE mode registers to managed registry; stdio mode does not
  - Duplicate run detection for SSE mode
  - Init sequence validation (rejects tools before initialize)
  - Package CLI via subprocess (方案A), zero external dependencies
- `hs mcp` subcommands:
  - `hs mcp stop` — stop MCP SSE service via managed registry
  - `hs mcp status` — query MCP status (port/PID/duration)
  - `hs mcp restart` — stop + restart
  - `hs mcp help` — mcp-specific usage
- `hs list` now merges both registries, managed services marked with 🔧
- `registry-managed.json` — separate registry for infrastructure services
  - Dashboard and MCP SSE services tracked here
  - `hs kill-all` does NOT affect managed services
- `scripts/hs-mcp-demo.py` — reusable MCP integration verification script
  - Subcommand mode: help/status/init/tools/hs_list/hs_config/all
  - Zero third-party deps, no auto-start (shows manual commands)
  - Includes AI Agent config examples (Claude Desktop, Cursor, VS Code)
- Test suite: 182 tests (registry_managed, dashboard, MCP, CLI, server)

### Changed
- `hs mcp` default transport changed from stdio to SSE (auto-daemon)
- `hs dashboard -o` now auto-daemons (no need for `-d`)
- Dashboard web layout: h1 + stats + toolbar on same line (compact flexbox)
- `_execute_hs()`: parses full JSON output first, handles multi-line `indent=2` output

### Fixed
- Dashboard API returning empty user services (Registry cached at server start;
  now creates fresh ServerManager per API request)
- MCP `_execute_hs()` failing on multi-line JSON output from `json_output()`
- Dashboard frontend JS reading `data.servers` instead of `data.data.servers`
- `hs dashboard -o` not opening browser in daemon mode (parent now opens browser)
- `hs mcp` daemon infinite subprocess chain (HS_MCP_WORKER env var)

## 1.0.6 (2026-06-23)

### Added
- `--json` flag for all commands (start/list/status/kill/kill-all/config/set/version)
  - Unified response envelope: `{ success, command, data, error }`
  - Designed for API/MCP consumption
- `-i`/`--index` flag for `hs start` to specify custom index HTML page
  - Persisted to registry, shown in `list --json` and `status --json`
- Cross-platform port detection (socket-based, no longer macOS-only)
- `CHANGELOG.md` for project version history

### Changed
- All JSON output now uses unified `json_output()` envelope function
- `hs config --json`, `hs list --json`, `hs status --json` improved format
- `hs start --json` returns `stats`, `duration`, `index_page` fields
- `hs status --json` now returns `stats` and `duration` fields

### Fixed
- Duplicate `index` variable assignment in `server.py:start()`
- Missing `include LICENSE` in MANIFEST.in
- Hardcoded TestPyPI token in release scripts

### Security
- Removed hardcoded API token from release scripts; now loaded via `.env`
