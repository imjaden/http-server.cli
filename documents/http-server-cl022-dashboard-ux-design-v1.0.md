---
title: HS Dashboard 展示逻辑调整设计（v1.0）
topic: dashboard
type: design
status: active
version: 1.0
date: 2026-12-21
author: http-server.cli-ops
closed_loop: HTTP-SERVER-CL022
tags: [design, dashboard, web-registry, stale-registry, rename]
---

# HS Dashboard 展示逻辑调整（v1.0）

## 1. 需求（用户原话口径）

1. 标题 `HTTP Server Dashboard` → `HS Dashboard`；`<title>` 三段：`HS Dashboard · v{major}.{minor} · {YYYYMMDD}`。
2. 顶部 Tab 按钮按页签切换：Instances 显示 Refresh / Kill All；Webs 显示 Refresh / Add；`div#panel-webs` 只保留 `div.table-wrap`；页签选择刷新后保留（缓存或 URL 标识）。
3. 分析 Status = `No response` 的原因：此时 Close 是否有效。
4. Web 编辑面板允许改 `name`。
5. Web 表列：`Name / CMD / Port / Open / Action`；Port 展示与点击同 Instance（`{port} ↗📋`）；点击 Name 弹框展示 `hs web show <name> --json` 输出，弹框逻辑同 Instance Info。

## 2. 根因：Status 恒为 🔴 无响应（缺陷，非实例问题）

- dashboard 进程持有 `serve()` 时创建的 `ServerManager`（`server.py:198`），其 `Registry` 快照 `_data` 在构造时抓取（`registry.py:127`），mtime 缓存只在**新建** `Registry` 时才重读；
- `/api/servers` 每次调用新建 `ServerManager`（`dashboard.py:174`）⇒ 列表是新鲜的；
- `/api/status`、`/api/ping`、`/api/log`、`/api/kill`、`/api/kill-all`、`/api/restart` 过去共用 `self.manager.registry` ⇒ dashboard 启动后新注册的实例全都查不到；
- 前端拿到 `alive=true` + `status_code=null` 落入 🔴 无响应分支（`dashboard.html:439-446`）；
- Close 走 `/api/kill/<port>` → 同一旧快照 → 404 `端口 N 未注册` ⇒ 点击无效、行仍在。
- 附带隐患：旧快照 `save()` 会用陈旧 `_data` 整文件覆盖 registry，可能抹掉启动后其他进程新增的登记。

## 3. 定案（D1–D7，用户「全采推荐」）

| 编号 | 议题 | 定案 |
|:--|:--|:--|
| D1 | 标题取值 | 服务端替换占位符 `{{TITLE}}`（`_render_html()`，`/` 与 `/en` 同）；值 = `_dashboard_title()` = `HS Dashboard · v{major}.{minor} · {YYYYMMDD}`；版本取 `__version__`，日期取 `__release_date__`；日期畸形时退化为两段。`__release_date__` 由 `tests/test_packaging_metadata.py::test_release_date_matches_changelog_section` 与 CHANGELOG 版本节钉死。 |
| D2 | status/ping/kill/restart 的 registry 口径 | 每个请求新建 `Registry()` / `ServerManager()`（mtime 缓存 ⇒ 便宜），不再读 `serve()` 时的快照。`restart` 用新 `ServerManager` 启动，避免旧快照 save 抹掉新增登记。 |
| D3 | 工具栏按钮 | `#btn-refresh` 改调 `refreshAll()`（按页签刷）；`#btn-kill-all` 仅 Instances 显示；`#btn-web-add` 从 panel-webs 挪到 `.header-toolbar`、仅 Webs 显示。`#panel-webs` 只含 `div.table-wrap`。 |
| D4 | 页签记忆 | URL hash（`#instances` / `#webs`）：`switchTab` 用 `history.replaceState` 写 hash，加载时 `initialTab()` 读 hash；语言切换链接自动带当前 hash（`syncLangLinks()`）。 |
| D5 | Web 改名 | `ServiceStore.update(..., new_name=)`：校验格式、重名冲突 ValueError、保留 `created_at`、与其它字段同一次落盘。CLI `hs web update <name> --rename <new>`（冲突/非法 exit 2）。API `/api/web/update` 接 `new_name`（非法 400、重名 409）。前端编辑态 name 可改，改了才带 `new_name`。 |
| D6 | Web 表 5 列 | 列序 `Name / CMD / Port / Open / Action`（URL 列去掉，仍在编辑面板）；Port = `{port} ↗` 链接 + 📋 复制，链接目标 `s.url`，空则 `http://127.0.0.1:{port}`，`use_port=false` 或空 port 显示 `—` 不可点。 |
| D7 | Name 弹框 | 点击 Name → 弹框「Web JSON（hs web show 输出）」：首行 `hs web show <name> --json` + `JSON.stringify` 当前行（`/api/web/list` 已归一化含 `domain_risk`，与 `hs web show --json` 同键集），按钮「复制指令 / 好」；不新增 API。 |

## 4. 判据

1. `hs dashboard restart` 后：`/api/status/<启动后新注册端口>` `found=true`、`/api/ping` 返 200、`POST /api/kill/<port>` 200 且 registry 记录被删、端口释放。
2. `curl -s 127.0.0.1:8180/ | grep -c 'HS Dashboard · v1.7 · 20261213'` ≥ 1，`/en` 同，HTML 无 `{{TITLE}}` 残留。
3. 浏览器：切 Instances/Webs 工具栏按钮随之切换；`#panel-webs` 子节点仅 `DIV.table-wrap`；选中 Webs 后刷新仍停在 Webs 且 URL 带 `#webs`；语言链接带同一 hash。
4. Web 表表头 `NAME CMD PORT OPEN ACTION`；Port 单元格含 `↗` 链接与 📋；点击 Name 弹框含 `hs web show <name> --json` 与 JSON。
5. 编辑改 `name` 保存 → 列表出现新名、旧名消失；`hs web show 旧名 --json` 报 not found；重名 409、非法名 400；`--rename` 可与 `--cmd` 同一次落盘。
6. 全量测试 `832 passed`（新增 21 例：dashboard 14 + web 改名 6 + 打包日期守卫 1）；`AGENTS.md` 期望数与实际同轴。
