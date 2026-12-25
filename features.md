# http-server — Features

> 零依赖 Python HTTP 服务 CLI。一键启动本地静态文件服务，忘记端口。
>
> 文件命名: 固定为 `features.md`，小写，无版本号。
>
> 适用: 风格 B 文件（无版本号，持续更新），存放在项目根目录。
>
> 功能契约事实源: `http-server.cli.spec.yaml`（OpenSpec 格式，review 审计依据）。

## CLI 命令

1. `hs start [path]` — 启动服务，选项: `-o` 打开浏览器 / `-d` 分离运行（前台跟随日志，外壳自愈）/ `-f` 前台 / `-i <file>` 首页 / `-p <port>` 指定端口（1024-65535；被占用即失败退出，不漂移）/ `--tail-grace <sec>` 自愈容忍秒数（0-3600，默认 30）✅ — `documents/hs-cli-design-v1.0-20260624.md`
2. `hs .` — 快捷启动当前目录（等价 `hs start .`）✅
3. `hs <name>` — 书签名称启动（自动解析为 `hs start <path>`）✅
4. `hs list [--port|--path|--short] [--json]` — 列出运行中服务 ✅
5. `hs status <port|path|name> [--json]` — 查询单服务状态（`name` 为 web 注册名；服务未起时打印注册信息 + ❌ not running；别名 `state`/`show`/`info`；`--json` 含 `data.name`/`data.names`）✅ — HTTP-SERVER-CL025
6. `hs kill <port|path|name> [--json]` — 关闭服务 ✅
7. `hs kill-all [--json]` — 一键关闭所有 ✅
8. `hs history [--json]` — 历史启动记录（含 `cmd` 启动命令行 / 来源；旧记录读取补空串）✅ — HTTP-SERVER-CL021
9. `hs search <keyword> [--json]` — 模糊搜索实例 ✅
10. `hs version [--json]` — 版本号 ✅
11. `hs help` — 帮助信息 ✅
12. `hs --url` — 启动后仅输出完整 URL（与 --json 互斥）✅ — `documents/url-flag-design-v2.0-20250715.md`
13. 全局 `--json` 标志 — 所有管理命令（list/status/kill/kill-all/history/search/config/set/version）均支持 ✅
14. `hs prompt [<skill>]` — 输出技能使用说明（AI 对接）✅
15. `hs prune [-n|--dry-run] [--json]` — 清理 registry 中 pid 已不存活的沉积登记（默认命令不删记录）✅ — HTTP-SERVER-CL006
16. 参数面加固 — 写 / 破坏性命令遇未知 flag 或多余位置参数 → **exit 2 且不执行副作用**（`hs prune --bogus` 不删、`hs <dir> --prot 8080` 不起服务）；`-h/--help`·`-v/--version` 任意位置识别；裸 `hs` 打印用法 exit 2（不再静默起服务）✅ — HTTP-SERVER-CL007
17. `hs prune` 汇总行 — 末尾输出「已删 N / 保留 N」（`--json` 增 `kept`，additive）✅ — HTTP-SERVER-CL007
18. `hs start --inject-svc-state` — 开启后在每次 HTML 响应中注入 `BOARD_SVC_STATE` 服务状态块（§2-17a；默认关）✅ — HTTP-SERVER-CL009
19. `hs start -d` 外壳自愈 — 日志跟随改自有实现（**不再拉 `tail` 子进程**，轮转/重建自动切新文件）；看门狗在服务退出 / 父会话结束 / 目标目录或日志消失后按 `--tail-grace`（默认 30s）退出，`kill` 外壳（SIGTERM/SIGHUP）亦优雅退出；启动就绪门（runner 未绑上端口即崩）⇒ rc=1、不登记、不留外壳 ✅ — HTTP-SERVER-CL019

## 书签系统

1. `hs bookmark add <name> [path] [-i index] [--force] [--json]` — 注册书签 ✅
2. `hs bookmark update <name> [path] [-i index] [--json]` — 更新书签 ✅
3. `hs bookmark list [--json]` — 列出所有书签 ✅
4. `hs bookmark show <name> [--json]` — 查看书签详情 ✅
5. `hs bookmark remove <name> [--json]` — 删除书签 ✅
6. (path, index_page) 组合键唯一 — 同项目不同页面可注册多个书签；`--force` 覆盖组合键冲突（不覆盖 name 冲突）✅
7. 通配符 index 解析 — `-i 'snapshots/*.html'` 存原始 pattern，运行时取 `max(mtime)` ✅
8. 损坏检测 — 非空文件 JSON 解析失败抛出 `DataCorruptionError` ✅
9. 关联文档: `documents/bookmark-feature-design-v1.1-20250715.md` / `documents/bookmark-multi-page-design-v1.1-20260819.md`

## Web 服务注册（hs web）

1. `hs web add <name> --cmd '<cmd>' [--url <url>] [--open cmd|url|both|none] [--domain]` — 注册任意 CLI 启动命令（跨项目，如 `dk server start --daemon --open`）✅ — HTTP-SERVER-CL001
2. `hs web update <name> [--cmd] [--url] [--open] [--domain|--no-domain]` — 更新（`--url ''` / `--no-domain` 清除）✅
3. `hs web list [--json]` — 列出所有注册 ✅
4. `hs web show <name> [--json]` — 查看详情 ✅
5. `hs web remove <name> [--json]` — 删除 ✅
6. `hs web <name> [--no-probe]` — 执行：url 可达→直接访问（幂等，不执行 cmd）；不可达/无 url→执行启动命令；`--no-probe` 跳过探测强制重启 ✅
7. open 策略 — `url`（默认，web 统一开浏览器）/ `cmd`（命令自带 -o）/ `both` / `none` ✅
8. url 可选 — 固定端口填 url（启动后 wait 就绪再 open）；动态端口不填（启动前未知端口，直接透传）✅
9. `--domain` 布尔 — 执行时把 config.domain 注入 cmd 末尾（`cmd ... --domain "<domain>"`，如 `dk server start --daemon --open` → 追加 `--domain "jaden.local"`）；json 输出含 `cmd_effective` ✅ — HTTP-SERVER-CL002
10. 名称校验复用 bookmark 规则 `[a-zA-Z0-9][a-zA-Z0-9._-]*` + web 子命令名（add/update/list/show/remove/help）冲突拦截 ✅ — SEC-022-1
11. 损坏检测 — 非空 JSON 语法错 / 合法 JSON 非 dict / services 非 list → `DataCorruptionError`（SEC-022-2）；bookmark 同规则 ✅
12. `hs web add/update --port <N> | --no-port` — 端口注入声明（执行期在 `--domain` 之后追加 `--port <N>`）；用法错误（越界 / 互斥）退出 2 ✅ — HTTP-SERVER-CL003 + CL004
13. 全局薄壳 `~/.local/bin/web` 转发 — 达成 `web <name>` 语法 ✅
14. 推广 — skills/hs-web（命令速查 + 其他模块接入指南 + 真实实例 daily.checker/jaden.tech/线上站点），`hs prompt hs-web` 输出，镜像 ~/.hermes/profiles/ops/skills/devops/hs-web/ ✅ — HTTP-SERVER-CL002
15. `hs web` 退出码三态 — 用法错误 2（缺必填 / 子命令名冲突 / 名已存在 / 非法 url·open / 无更新参数）/ 运行期失败 1（名不存在 / services 损坏 / 执行命令退出码非 0）/ 成功与已运行幂等 0 ✅ — HTTP-SERVER-CL005
16. 退出码三态扩展（O7/O8 收口，HTTP-SERVER-CL005）— `hs set` / `hs search` 用法错误 → 2（缺参 / 越界 / 非数字 / domain 字符集 / 未知键 / 缺 keyword）；`hs dashboard` / `hs mcp` 的 `stop`・`restart` 未运行 → 1（`status` 查询仍 0）；`--json` 一律先给可解析失败信封 ✅
17. 锁常量可调（O10 收口，HTTP-SERVER-CL005）— `HS_LOCK_TTL` / `HS_LOCK_WAIT` / `HS_LOCK_POLL` / `HS_LOCK_WRITE_GRACE` 环境变量覆盖，非法值退回默认 ✅
18. `HS_DATA_DIR` 数据目录覆盖（O11 收口，HTTP-SERVER-CL005）— 数据目录可由环境变量指向任意路径（测试/CI 隔离）；子进程继承，daemon 登记不回写真实 `~/.http-server.cli` ✅
19. `--domain` 源头防呆 + 存量风险标记（HTTP-SERVER-CL008）— `hs web add/update` 检测到 `use_domain=true` + hs 型 cmd → fail-closed（exit 2）；`--force-domain` 逃生开关；`hs web list/show` 对 hs 型 + use_domain=true 条目打 `⚠️` 风险标记；JSON 信封新增 `domain_risk` 字段 ✅
20. Help 打印规范化（hm-style grouped help）— `hs help` + 子命令 help（web/dashboard/mcp/bookmark）统一 `=`-rule + `📖` 标题 + 【功能概述】 + `── 分组 ──` 两行条目 + `── 选项 ──` + `📋 示例:`；危险命令 ⚠️ 标记；对齐治理规范 §8 ✅
21. 关联文档: HTTP-SERVER-CL001 review (documents/review/http-server-cli-web-registration-audit-v1.0-20260827.md) / HTTP-SERVER-CL002 review (documents/review/http-server-cli-cl002-web-domain-promo-audit-v1.0-20260827.md, documents/review/http-server-cli-cl002-sec023-1-domain-validation-rereview-v1.1-20260827.md)
22. 同 cmd 判重（HTTP-SERVER-CL014）— cmd 归一化（压空白 + 去 `-o`/`-d`，其余保序）后与既有注册相同 ⇒ `web add` / `web update --cmd` 退出 2 并点名既有注册；`--force` 覆盖同名并跳过判重，`--merge-into <name>` 不新建、参数并入既有条目 ✅
23. 近名 warning（HTTP-SERVER-CL014）— name 归一化（忽略 `-`/`.`/`_`/大小写）冲突仅 stderr warning + 建议，非阻断（rc=0）✅
24. URL 推断提示（HTTP-SERVER-CL014）— 未给 `--url` 且 cmd 含 `-p/--port <N>`（1024-65535）时提示 `http://<domain>:<port>/`，不写入 ✅
25. `hs web list --json` 增 `duplicates`（HTTP-SERVER-CL014）— `[{key,names}]`，同 cmd 组 key=归一化 cmd、近名组 key=`name:<归一化名>`；无重复为 `[]`；`count`/`services` 键不变；人读多一行 ⚠️ 汇总 ✅

## HTTP 服务

1. 零外部依赖 — 仅 Python 3.12 标准库 ✅
2. Range 请求支持 — 206 Partial Content，视频拖动进度条可用 ✅ — dev skill: `~/.hermes/profiles/dev/skills/software-development/http-server-cli-dev/references/range-request-support.md`
3. MIME 类型自动识别 — 基于文件扩展名 ✅
4. 智能首页 — 无 index.html 时自动重定向到最近修改的 html ✅
5. 自定义首页 — `-i <file>` 指定任意首页文件（支持子目录路径如 `build/index.html`）✅
6. HTML 文件路径友好 — `hs /path/file.html` 自动提取目录作为服务目录 ✅

## 服务管理

1. 自动端口分配 — 默认 8080，冲突自动递增 ✅
2. 指定端口 — `hs start -p <port>`（CLI 优先于 config.port 且一次性不回写；被占用 / 保留端口 8180/8181 fail-closed 不漂移）✅ — HTTP-SERVER-CL003
3. 端口检测 — macOS 以 lsof LISTEN 集合为准（真实监听者，含 127.0.0.1 / LAN 绑定）；非 macOS 或 lsof 不可用时回退 IPv4 + IPv6 双栈 bind 探测（开 `SO_REUSEADDR`，残留态 `TIME_WAIT` 不误判）✅ — HTTP-SERVER-CL004（原 `documents/ports-detect-design-v1.1-20250716.md`）
4. 进程资源监控 — CPU%、内存 MB、运行时长 ✅
5. 进程组管理 — daemon 模式 `os.killpg` 防孤儿进程 ✅
6. 原子写入 — 防多进程并发脏读 ✅
7. 智能历史 — `hs history` 自动过滤系统临时目录 ✅
8. 文件路径 kill — `hs kill ~/my-site` 按路径关闭 ✅
9. HTML 文件 kill — `hs kill file.html` 自动解析父目录 ✅
10. 退出码三态 — 0 成功（含幂等）/ 1 运行期失败（路径不存在、端口不可用、`hs kill` 未注册端口）/ 2 用法错误 ✅ — HTTP-SERVER-CL003
11. 未识别参数告警（**只读命令**口径）— stderr 提示「未识别参数（已忽略）」+ 近形引导（stdout / JSON 信封零污染）；**写命令已升级为 fail-closed**（见服务管理 19）✅ — HTTP-SERVER-CL003 / CL007
12. 顶层 `-p` 归位 — `hs -p 8099 [path]` 不再误报 `Unknown command` ✅ — HTTP-SERVER-CL003
13. 顶层取值型 flag 归位 — `hs -i <CWD 存在的文件> -p <N> <dir>` 按参数形态优先重组（`-i` 与 `<dir>` 均保留；`-o/-d/-f` 不受影响）✅ — HTTP-SERVER-CL004
14. 启动竞态防护 — 同目录并发启动 ≤1.0s 宽限 + 归属校验（token 精确匹配 `runner.py` + 目录）；判 stale 先终止进程组再清登记，防孤儿进程与误杀；stale 文案三态一律 stderr ✅ — HTTP-SERVER-CL004
15. 目录级启动锁 — 同目录并发启动临界区互斥（`~/.http-server.cli/locks/<sha1(路径)[:16]>.json`，O_CREAT|O_EXCL 原子获取 + finally 释放 + 归属校验仅删本进程锁）；stale 四判据（不可解析且写入龄≥1.0s / pid 死 / pid 复用 / 龄>30s）+ 负龄不判 stale；等待 ≤3.0s 就绪即幂等、超时 fail-closed；用法错误（路径不存在 / `-p` 越界）优先于锁 ✅ — HTTP-SERVER-CL005
16. 输出通道契约 — `eprint()` → stderr、`print_msg()` → stdout；63 处调用点逐点固化（stdout 23 / stderr 38 / 三态分叉 2）；机器模式 stdout 仅 JSON 信封或单行 URL ✅ — HTTP-SERVER-CL005
17. 同端口多记录选择口径 — `Registry.find(port=)` 按「存活优先 + 最近 `started_at`」选条，`hs status` / `hs kill` 与 `hs list` 结论一致；访问记账（`touch` + 60s 刷盘）只写存活实例记录 ✅ — HTTP-SERVER-CL006
18. status/list 不误导 — 陈旧记录显式 `Status:  stale-record`；端口被他人占用 = `Port:  occupied by PID <n>（非本记录）`、空闲 = `Port:  free`，不再出现「❌ stopped + Port: in use」矛盾组合；`--json` 增 `record_status` / `occupants` / `stale_count`（additive）✅ — HTTP-SERVER-CL006
19. 参数面 fail-closed — 写 / 破坏性命令（start / kill / kill-all / prune / web 写子命令 / mcp / dashboard / bookmark 写子命令 / set）遇未知 flag → stderr 报错 + exit 2，**不执行任何副作用**；写命令 + `--json` 出 `{"success": false, "error": "unrecognized arguments: ..."}` 信封；`list`/`status`/`history`/`config`/`search` 等只读命令保持告警放行 ✅ — HTTP-SERVER-CL007
20. SVC_STATE 注入（`--inject-svc-state`）— HTML 响应在 `</body>` 前注入 `<script id="BOARD_SVC_STATE" type="application/json">` 运行时块（§2-17a ② 全键集，`SCHEMA_VERSION=2`：mode/generated_at/running{version,release_date,pid,port,started_at,uptime_s,uptime_h,rss_kb,rss_mb,cpu_pct,mem_pct,fingerprint}/source{}/stale/stale_reason/restart_cmd/fingerprint，指纹 8 位）；只在响应层注入不写盘、`file://` 直开无块；注入响应忽略 Range（200 全量 + `no-store`）；开关持久化到 registry，dashboard 重启复原开关，幂等命中未注入服务时显式告警；幂等判据为块标签本体 ⇒ 页面自身 JS 引用同 id 不影响注入；本服务无 `state.json` ⇒ `stale` 恒 `false`、`stale_reason`/`restart_cmd` 恒空串，**勿据此判定源码漂移**；另注 `fingerprint` 口径为 `sha256("version|port|pid")[:8]` = **实例标识（重启即变、不含源码内容）**，同样不可用于判源码漂移 —— 源码漂移请比对 `running.version`/`release_date` 与本地安装 ✅ — HTTP-SERVER-CL009 / CL010

## 数据持久化

1. `registry.json` — 运行中服务注册（port/path/pid/domain/daemon/started_at/last_access_at/index_page/inject_svc_state）✅
2. `history.json` — 历史记录（started_at/ended_at/memory_mb/cmd）✅
3. `config.json` — 默认配置（port/domain）✅
4. `bookmarks.json` — 书签持久化 ✅
5. `services.json` — Web 服务注册持久化（name/cmd/url/open/created_at）✅
6. `logs/` — 按端口分日志文件 ✅
7. 数据目录: `~/.http-server.cli/`

## Web Dashboard

1. 图形化管理面板 — 端口 8180，`hs dashboard -o` 打开 ✅ — `documents/hs-dashboard-design-v2.0-20260629.md`
2. `hs dashboard [stop|status|restart] [--json]` — 管理仪表盘 ✅
3. 中英文语言切换 — 🇨🇳 `/?lang=zh` ↔ 🇺🇸 `/en`，右上角悬浮 pill ✅
4. 工具栏 — 60s 倒计时自动刷新 / 刷新按钮 / 按页签切换按钮（Instances: 刷新+全部关闭；Webs: 刷新+新增）✅
5. 双页签 — `Instances(N)`（运行实例）/ `Webs(N)`（`hs web` 注册表增删改查）✅ — `documents/http-server-cl020-dashboard-tabs-design-v1.0.md`
5a. Instances 表 7 列 — Info（`Index:` / `Folder:` 两行，点击弹框看该实例 JSON）| Port（`{port} ↗📋`）| Status（🟢/🟡/🔴/⚫ 四态，单行截断）| CPU | Memory | Last Access（`MM/DD HH:MM:SS`）| Action（⏹ 关闭 🔄 📋 💾 存为 Web）✅
5b. 存为 Web 实例 — 从实例行预填 name/cmd/url/port 提交为 `hs web` 注册 ✅
5c. `hs dashboard --url [--json]` — 确保面板在跑并输出地址（tool-nav 指令型菜单项契约）✅
5d. `<title>` 三段 `HS Dashboard · v{major.minor} · {YYYYMMDD}`（版本 `__version__` + 日期 `__release_date__`，服务端替换 `{{TITLE}}`）；页头 h1 只显示简名 `HS Dashboard` ✅
5d2. 弹框回车 = 点主按钮（Web 编辑/新增/存为 Web 的 INPUT 上 Enter 即保存；输入法组词态与 SELECT 不触发）✅ — `documents/http-server-cl023-dashboard-enter-h1-design-v1.0.md`
5e. 页签记忆 — URL hash `#instances` / `#webs`（刷新保留、可书签；语言切换链接带同一 hash）✅
5f. Web 表 5 列 `Name / CMD / Port / Open / Action` — Port `{port} ↗📋`（链到 `s.url`，空则 `http://127.0.0.1:{port}`）；Name 点击弹框看该注册 JSON（`hs web show <名> --json` 同键集）；编辑可改 name ✅ — `documents/http-server-cl022-dashboard-ux-design-v1.0.md`
5g. `hs web update <name> --rename <new>` — 改名与其它字段同一次落盘（保留 created_at；重名/非法 exit 2；API `new_name` 冲突 409）✅
5h. registry 请求期新鲜读取 — `/api/status|ping|log|kill|kill-all|restart` 每请求新建 Registry/ServerManager（修 dashboard 启动后新注册实例恒 🔴 无响应 + Close 404 的缺陷）✅
5i. dashboard v2.0 单表格页面（**1.8.0 起默认入口**）— `/`｜`/en` 默认 v2.0（`?tab=instances|webs` 外链页签；`/v2`、`/v2/en` 为别名；zh 链接带 `lang=zh`）；v1.0 退到 `/v1`｜`/v1/en` 保留；六区块照单表格页面结构规范 v1.0；header 内 `Web｜Instance` 外链切页签（一页一张表）；table-desc 1 行可展开；footer 恰 3 行（数据生成+分钟前 / 数据源 note / 版本行 + `v1.0↔v2.0` 切换）；取 行数 pill/搜索/CSV 导出/全屏/空态，不做 分栏/列可见性/拖拽/选择/分页/Cmd+F/排序 ✅ — `documents/http-server-cl024-dashboard-v2-single-table-design-v1.0.md`
6. 健康检查探活 — `/api/ping/<port>` 驱动 Status 四态（健康列已并入 Status）✅
7. 搜索过滤框 — 实例 >10 时自动显示，实时按端口/路径关键字过滤 ✅
8. 状态弹框 — 端口/路径/PID/内存/启动时间/日志路径/最近访问 + 最近 50 行日志 ✅
9. 一键复制 URL — 📋 按钮 ✅
10. 全局异常捕捉 — `window.onerror` 覆盖层弹框显示完整 stack trace ✅
11. REST API — list / status / kill / kill-all / ping / log / info / web list·add·update·remove ✅

## MCP 集成

1. `hs mcp` — 启动 MCP Server（后台 SSE），AI Agent 集成 ✅ — `documents/hs-mcp-design-v1.0-20260624.md`
2. `hs mcp stop [--json]` — 停止 MCP 服务 ✅
3. `hs mcp status [--json]` — 查看 MCP 状态 ✅
4. `hs mcp --config` — 输出 mcpServers 接入配置（stdio，Claude Code/Cursor/Hermes 一行接入）✅
5. JSON-RPC 2.0 协议 — stdio/SSE 传输，11 个工具（6 管理：hs_list/status/start/kill/kill_all/config；5 数据：hs_bookmark_list/add/remove、hs_history、hs_search）✅
6. MCP Resources 3 项（只读）— hs://registry / hs://bookmarks / hs://config ✅
7. 零外部依赖 — 纯标准库实现 MCP 协议 ✅

## AI 对接

1. `hs prompt [<skill>]` — 输出 skills/ 使用说明（hs-cli/hs-bookmark/hs-mcp/hs-dashboard/ai-interchange/hs-web，--brief/--json）✅ — `documents/hs-ai-integration-design-v1.0-20260825.md`
2. skills/ai-interchange — AI 互通数据对接方法论（三通道框架 + hs 实证 + 验收清单），供其他项目核对复用 ✅ — CL-SEC21
3. skills/hs-web — 跨项目 web 服务注册推广（命令速查 + 其他模块接入指南 + 真实实例），`hs prompt hs-web` 输出，镜像 ~/.hermes/profiles/ops/skills/devops/hs-web/ ✅ — HTTP-SERVER-CL002
4. 批次二（暂缓）— hs export / hs doctor 🚧

## 配置管理

1. `hs config [--json]` — 查看当前配置 ✅
2. `hs set port <value>` — 修改默认端口（1024-65535）✅
3. `hs set domain <value>` — 修改绑定域名 ✅

## 测试

1. 24 个测试模块，853 个测试用例（853 passed）✅ — `documents/test-design-spec-v1.2-20260702.md`
2. `conftest.py` — autouse 数据隔离 + monkeypatch 路径注入 ✅
3. 集成测试模式 — mock `_COMMANDS` / `ensure_storage`，set `sys.argv`，catch `SystemExit` ✅

## 构建 & 发布

1. `release-local.sh` — 本地安装（`--editable` / `--versions`）✅
2. `release-pypi.sh` — PyPI 发布（`--production` / `--versions`）✅
3. `scripts/review-dispatch.sh` — 审查/审计派发件模板（编号+项目+步骤+日期 → 派发壳/日志/用量三路径唯一推导；提示词非空 + usage-file 非空自校验；生成物过 `bash -n`）✅ — HTTP-SERVER-CL005
4. `setup.py` — 入口点 `hs = http_server_cli.cli:main` ✅

## 待定/规划

1. `hs mcp` 支持更多传输协议（如 Streamable HTTP）🚧
2. `hs dashboard` 暗色/亮色主题切换 🚧 — `documents/light-dark-theme-design-v1.0-20260706.md`
3. `hs dashboard` GitHub Corner 链接 🚧 — `documents/github-corner-link-design-v1.0-20260706.md`
4. GitHub CI/CD 流水线 🚧 — `documents/github-ci-cd-design-v1.1-20260701.md`
