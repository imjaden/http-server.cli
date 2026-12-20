---
title: hs dashboard 双页签与指令型菜单项设计（v1.0）
topic: dashboard
type: design
status: active
version: 1.0
date: 2026-12-20
author: http-server.cli-ops
closed_loop: HTTP-SERVER-CL020
tags: [design, dashboard, tool-nav, web-registry, instances]
---

# hs dashboard 双页签 + 指令型菜单项（v1.0）

## 1. 需求（用户原话口径）

1. `hs dashboard` 指令按 tool-nav 菜单项规范改造，使 tool-nav 能加一条 `HS Dashboard` 菜单项。
2. web 页出 `Instances({instance-count})` / `Webs({web-count})` 两个页签；Webs 页签是 `hs web list` 的增删改查；Instances 页签支持把 hs 启动的指令**保存为 hs web 实例**。
3. `http://127.0.0.1:8180/` 的实例管理表 7 列：`Info / Port / Status / CPU / Memory / Last Access / Action`：
   - Info 两行 `Index: {index-page}` `Folder: {folder-path}`，点击弹框展示 `hs <path> -i <index> -p <port> -d --json` 输出的 JSON；
   - Port 展示 `{Port} ↗📋`，点 ↗ 新页签访问；
   - Status 单行 `{emoji} {text}`，超出截断 + `…`；Action 同规则；
   - Last Access 形如 `12/20 18:17:14`。

## 2. 定案（D1–D8，用户「全采推荐」拍板）

| 编号 | 议题 | 定案 |
|:--|:--|:--|
| D1 | Info 弹框 JSON 来源 | **复用 `/api/status/<port>` 服务端组装**（不 shell 子进程），键集补成与 `hs <path> -i <index> -p <port> -d --json` 的 `data` 同构：`url/port/path/pid/started_at/index_page/stats/duration` + 展示字段 `last_access_display`。加用例钉住同构。 |
| D2 | Status 列语义 | **四态**（由可测信号定义）：🟢 运行中（HEAD 2xx/3xx）／🟡 异常响应（HEAD ≥400）／🔴 无响应（pid 活但 HEAD 失败）／⚫ 已停止（pid 死）。原「健康」列并入。 |
| D3 | Action 动作集 | **四个**：`⏹ 关闭`（带文字）`🔄 重启` `📋 复制指令` `💾 存为 Web`（后three 为图标按钮 + tooltip）。「存为 Web」入口落在这里。 |
| D4 | Instances 范围与计数 | 只列 `alive=true`；`Instances(N)` = 存活数。stale 记录不进展表、不计数；不含 dashboard 自身(8180)/mcp(8181)（`RESERVED_PORTS`）。 |
| D5 | Webs CRUD 复用方式 | 后端加 `/api/web/{list,add,update,remove}`，**进程内调 `ServiceStore`**（与 `hs web` 同库同口径），不 shell。撞同 cmd → HTTP 409 + 既有名；字段全集 = `cmd/url/open/use_domain/use_port/port`。 |
| D6 | 「存为 Web」预填 | name = 目录 basename；cmd = `hs <path> -i <index> -p <port>[-d]`（`mode=daemon` 才带 `-d`）；url = 实例 url（含非默认 index）；open=url；use_port=true + port；use_domain=false；路径用绝对路径（与 registry 一致）。 |
| D7 | tool-nav 指令契约 | 新增 **`hs dashboard --url [--json] [-p N]`**：未起则后台起（等就绪 ≤10s）→ 输出 url；`--json` 输出 `{"success":true,"data":{"url","port","pid","state":"running|started","elapsed_ms"}}`。**不带 `--url` 的 `--json` 语义原样保留**（查服务列表）。命令首 token `hs` 已在 tool-nav 白名单（CL555）。 |
| D8 | 双语维护 | 保留 `dashboard.html` + `dashboard.en.html` 双文件，新增文案集中在每份脚本顶部的 `var T = {…}` 字典（两份只差这一块 + 少量静态标签）。 |

## 3. API 面（新增）

| 端点 | 方法 | 入参 | 返回 |
|:--|:--|:--|:--|
| `/api/web/list` | GET | — | `{success,command:'web-list',data:{count,services[],duplicates[]}}`（与 `hs web list --json` 同字段，含 `domain_risk`） |
| `/api/web/add` | POST JSON | `{name,cmd,url?,open?,use_domain?,use_port?,port?,force?}` | 200 `{success,data:{service}}`；名/命令非法 400；同 cmd 撞车 409 `{success:false,error,existing}` |
| `/api/web/update` | POST JSON | `{name, cmd?, url?, open?, use_domain?, use_port?, port?}` | 200 `{success,data}`；不存在 404；非法 400 |
| `/api/web/remove` | POST JSON | `{name}` | 200 `{success,data:{name}}`；不存在 404 |

已有端点改动（向后兼容，仅**加键**）：
- `/api/servers` 每行加 `last_access_display`；
- `/api/status/<port>` 加 `url`、`last_access_display`（`url` 口径 = `_build_instance_url()`，与 `hs start --json` 相同）。

## 4. CLI 面（新增）

```
hs dashboard --url [--json] [-p N]    # 确保面板在跑并输出地址；--json 走统一信封（command=dashboard-url）
```
- 失败（超时/端口不可用）→ `--json` 出 `{success:false,error}` + exit 1；纯文本走 stderr + exit 1。
- 实现：`dashboard.ensure_dashboard(port, wait_s=10.0)`，复用 `_spawn_dashboard_daemon()`（与 `serve(daemon=True)` 共用）。

## 5. 页面契约（`dashboard.html` / `dashboard.en.html`）

- 页签：`Instances(<span id="instances-count">)` / `Webs(<span id="webs-count">)`；切页签不重载。
- Instances 表列头固定英文：`Info | Port | Status | CPU | Memory | Last Access | Action`。
- Info 单元格：两行（`Index: …` / `Folder: …`，等宽字体、单行省略号），点击 → 弹框：指令行 + `JSON.stringify(/api/status data, null, 2)` + 折叠日志（`/api/log/<port>`）。
- Port 单元格：`<port> ↗`（`target=_blank`）+ 📋 复制完整 URL。
- Status/Action：`.status-cell, .action-cell { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }`；状态徽标同样单行省略。
- 表格 `min-width: 1020px` + `.table-wrap{overflow-x:auto}`：窄窗口横向滚动，保证 Status/Action 不被压成不可用。
- Last Access：服务端 `_fmt_last_access(ISO) → MM/DD HH:MM:SS`（空值 `-`），前端直接渲染 `last_access_display`。
- Webs 表列头：`Name | Cmd | URL | Open | Port | Action`（✏️ 编辑 / 🗑️ 删除）；顶部 `➕ 新增`。
- 表单弹框字段：`name / cmd / url / open(select) / use_domain / use_port / port / force(仅新增)`，全角提示两行（cmd 口径、domain 注入限制）。

## 6. 验收判据（对应待实施清单）

1. `hs dashboard --url --json`：未起 → `state=started` 且 `data.url` 可用（实测 182ms）；已起 → `state=running`；无 `--url` 的 `--json` 输出逐字不变。
2. `/api/web/list` 的 `count` == `hs web list --json` 的 `count`（实测 18 == 18）；add 撞同 cmd 409 且错误里含既有名；update 未知 404。
3. 实例行：Info 两行可点弹框（JSON 键含 `url/last_access_display/duration/…`）；Port 有 ↗ 与 📋；Status 四态文案齐；Action 四个按钮可达；Last Access 形如 `12/20 18:17:14`。
4. 「存为 Web」：对 8080 行点 💾 → 预填 `macosx / hs … -i macosx-manager.html -p 8080 / http://127.0.0.1:8080/macosx-manager.html / url / use_port+8080`（实测一致）；提交后 `Webs(19)`，删除后回 `Webs(18)`。
5. 测试：`tests/test_dashboard.py` 31 → 53 例，全量 `pytest` 800 passed；`AGENTS.md:8` / `features.md:154` 同批改 800。
6. tool-nav 菜单项：`manual-tools.json` 加 `id=hs_dashboard / title="HS Dashboard" / htmlPath="hs dashboard --url --json" / group=站点 / openMode=embed` —— 落点在 script-miner 仓，**走转交件不代改**。

## 7. 非目标（本轮不做）

- 不改 `hs dashboard` 现有 `-o / -d / --json` 语义；不加主题切换（`light-dark-theme-design` 仍 🚧）。
- 不做 Webs 页签的搜索/排序 UI（18 条量级，`hs web list --sort-by cmd+url` 仍走 CLI）。
- 不把 Instances 与 Webs 合成一张表：Instances = 运行事实，Webs = 启动模板。
