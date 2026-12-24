---
title: HS Dashboard v2.0 单表格页面改造设计（v1.0）
topic: dashboard
type: design
status: active
version: 1.0
date: 2026-12-22
author: http-server.cli-ops
closed_loop: HTTP-SERVER-CL024
tags: [design, dashboard, single-table-page, html-gen-table, v2]
---

# HS Dashboard v2.0 单表格页面改造（v1.0）

> 依据：`hermes-manager/documents/solutions/single-table-page-structure-spec-v1.0-20261221.md`
> （单表格页面结构规范 v1.0）+ `html-gen.cli/templates/layout-table.html`（html-gen table 模板，A 型）。
> 本仓**零外部依赖**、数据实时（60s 轮询），故取「自研薄壳对齐规范」路线，不运行时调 html-gen。

## 1. 需求（用户原话口径）

1. 现状作为 **dashboard v1.0** 保留；基于单表格页面结构规范 v1.0 + html-gen table 模板实现 **dashboard v2.0**。
2. 标题行中标题右侧加 `Web|Instance` **外链**实现当前 Tab 切换。
3. 底部栏加 `dashboard v1.0|2.0` 切换链接（图标按钮）。

## 2. 定案（D1–D7，用户「全采推荐」）

| 编号 | 议题 | 定案 |
|:--|:--|:--|
| D1 | 路由与页签外链 | `/v2?tab=instances\|webs`（默认 instances）；英文 `/v2/en?tab=…`；`?lang=` 复用 `_detect_lang()`。外链为真实 `<a href>`（可中键/新窗），单页只渲染一张表。 |
| D2 | 入口过渡 | 过渡期 `/` 仍是 v1.0（tool-nav 菜单项 `hs dashboard --url --json` 与既有书签零变化）；v2.0 挂 `/v2`；验收后由用户点头再切默认入口。 |
| D3 | 实现方式 | 自研薄壳（`dashboard.v2.html` / `dashboard.v2.en.html`，双文件 + `T` 字典同构）：类名/区块序照规范，视觉 token 抄 v1（深色）；JS 自渲染 `/api/servers`、`/api/status`、`/api/ping`、`/api/web/*` 实时数据。 |
| D4 | 模板特性取舍 | 取：行数 pill（`#statTotal`/`#statFilteredPill`）、搜索框（`#search-input`，放 header 右侧）、CSV 导出（`#exportBtn`）、全屏（`#fsBtn`）、空态（`#emptyState`）、表头 sticky、toast/modal/error overlay。不做：分栏 split、分栏比例、列可见性 ⚙、列宽拖拽、行选择批量、分页、Cmd+F 快速搜索、lightbox、github corner、列排序（数据 60s 即变，排序会打乱；列表按端口固定序）。 |
| D5 | footer 三行 + 切换链接 | `.wc-footer` 直接子元素恰 3 个：① `数据生成: YYYY-MM-DD HH:MM:SS（N分钟前）`（JS 现算，每次 fetch 更新）；② `.wc-footer-note`（单行截断 + title 全文 + 点击展开）；③ 版本行 `http-server.cli · 1.7.3 (20261213)` + `v1.0｜v2.0` 切换外链（当前页高亮；保留 lang 与 tab）。v1.0 侧 footer 同步加 `v2.0 →` 链接（zh/en）。 |
| D6 | 双语/主题 | 沿用双文件 + `T` 字典（`dashboard.v2.html` / `dashboard.v2.en.html`）；语言切换链接带 `?tab=`；不引入主题切换。 |
| D7 | 功能不回退 | Instances 7 列（Info 弹框 / Port ↗📋 / Status 四态 / CPU / Memory / Last Access / Action 四按钮）；Webs 5 列（Name 弹框 / CMD / Port ↗📋 / Open / Action ✏️🗑️）；改名、回车保存、新增/删除、存为 Web、60s 轮询、搜索、Kill / Kill All、语言切换全部保留。 |

## 3. 页面骨架（DOM 序，中英同构）

```
div.tabs-row.no-tabs          ← 页签改为 header 外链，本行折叠（display:none）
div.table-header              ← h1「HS Dashboard」+ 行数 pill + Web|Instance 外链
                                + 🔄 刷新 + 倒计时 + (🛑 全部关闭 | ➕ 新增) + flex-1
                                + 搜索框 + 📥 导出 + ⛶ 全屏
div.table-desc                ← 1 行「自动刷新: 60s；手工刷新：hs dashboard --url」（截断/点击展开）
div.table-wrap > table.data-table (+ div.empty-state)
div.wc-footer                 ← 恰好 3 行（见 D5）
```

## 4. API / 路由变更

- `GET /v2`、`GET /v2/` → v2 zh；`GET /v2/en`、`GET /v2/en/` → v2 en（`_get_html(lang, variant)` / `_render_html(lang, variant)`，`variant ∈ {v1, v2}`；`_DASHBOARD_FILES` 映射）。
- `GET /api/info` **只加键** `release_date`（v2 版本行用；v1 无感）。
- 其余端点零改。

## 5. CLI 面

零改（`hs dashboard --url --json` 仍返回根 URL）。

## 6. 取舍记录（对齐规范 §8 体例）

| 版本 | 日期 | 取舍 |
||---|---|---|
| v1.0 | 2026-12-22 | ① **无 `div.wc-nav`**：本仓无全局菜单（hermes-manager `web_console_lib` 才有），跳过并在本表记账；② **页签不以 `.table-tabs`**：按用户要求改 header 内 `Web\|Instance` 外链，`tabs-row` 保留但 `.no-tabs` 折叠；③ 模板特性按 D4 取舍（分栏/列可见性/拖拽/选择/分页/Cmd+F/lightbox/github corner/排序 不做）；④ 数据为 live 轮询（非 html-gen 生成期静态），故壳/数据分离以「壳不含时间戳，`数据生成` 与 `（N分钟前）` 由 JS 现算」实现；⑤ 标题行 h1 文案沿用 `HS Dashboard`（规范示例是 `{菜单项} · HM 控制台`，本仓非 HM 控制台）；⑥ 过渡期默认入口仍 `/`（v1.0）。 |

## 7. 判据

1. 区块序：`.tabs-row` → `.table-header` → `.table-desc` → `.table-wrap` → `.wc-footer` 的 `getBoundingClientRect().top` 单调递增。
2. `.wc-footer` 直接子元素恰 3、`wc-footer-brand` 计数 0；行1 文本匹配 `（\d+分钟前）`（en：`min ago`）。
3. `.table-desc` 有 `title` 全文、点击切换 `.expanded`。
4. header 内 `Web | Instance` 两个 `<a>`：href 带 `?tab=`、当前项 `active`；`/v2?tab=webs` 直开停在 Webs 且只渲染 Webs 那张表。
5. `v1.0 | v2.0` 切换：v2 → v1 保留 tab（`/` 或 `/en` + hash）；v1 → v2 保留 tab（`/v2?tab=`）；语言切换保留 tab。
6. 功能不回退（D7 全项）；CSV 导出 toast `已导出 N/M`；搜索过滤更新 `已筛选` pill；全屏按钮存在且可调用。
7. 全量测试 `842 passed`（新增 9 例 `TestCl024DashboardV2`）；`AGENTS.md` 期望数同批。

## 8. 实施记录（1.8.0，2026-12-22）

- D2 的「验收后由用户点头再切默认入口」已执行（用户「放行 1.8.0」）：`/` 与 `/en` 改为 v2.0（`/v2`、`/v2/en` 留作别名），v1.0 退到 `/v1`、`/v1/en`（v1 自身语言切换与新入口链接同步改指向 `/v1`）。
- 顺带修：zh 侧外链与语言链接带 `lang=zh`（否则 `Accept-Language: en` 的浏览器点中文链接仍落英文页，`_detect_lang()` 只认 `?lang=`）。
- `spec.yaml` 增 `dash-06`（默认入口 v2.0 + 旧版保留 `/v1`）；`features.md` 5i 改写为默认入口口径，并修掉用例数漂移（`811` → 实测 `842`）。
- 用例总数不变（842：改写既有 CL024 两条断言覆盖新路由，不新增函数）；`cl005-verify` 21/21（含 A12 四同步 ver=1.8.0）· `port-flag-verify` 31/31 · `port-residual-verify` 13/13。

## 9. 为什么没直接用 html-gen table 模板（live 数据 vs 生成期静态模板）

> 依据：只读核对 `~/CodeSpace/html-gen.cli`（模板 `templates/layout-table.html` 2212 行 / 116KB；生成器 `src/html_gen/html-gen.py`）。
> 结论：**模板是「生成期数据烘进页面」的模型，dashboard 是「60s 轮询 + 交互调 `/api/*`」的模型，两者不兼容**；本仓自研薄壳对齐规范（D3）是当时唯一不破零依赖的正确形态。

### 9.1 五条硬原因（带证据）

1. **数据是编译期常量**：生成器只有一次字符串替换 `src/html_gen/html-gen.py:47`（`template.replace(f'<!--{key.upper()}-->', s)`），页面里落地为 `templates/layout-table.html:425-428` 的 `const COLUMNS/DATA/TABS/OPTIONS = <!--…-->`。闭包内 `const` 无第二个写入入口；模板全文无 `setData`/`reload`/`refresh`/`setInterval`（0 命中），唯一 `fetch` 在 `:1326` 是分栏预览读静态 `SKILL.md`，与表格数据无关。
2. **没有刷新控制器**：首帧只跑一次 `render()`（`:636`），`aria-busy` 只在「骨架→真实行」切换一次（`:652`）。无轮询间隔、手动刷新、失败退避、`document.hidden` 暂停、`AbortController` 取消、ETag，也没有「数据生成时间（N 分钟前）」。
3. **交互状态全部从快照派生，无刷新对账（reconcile）**：过滤/排序/分页/统计/CSV/分栏/选中都对闭包里的 `DATA`/`filtered` 现算（`applyFilters :562`、`updateStats :995`、`renderPager :1084`、`syncUrlState :1361`）。换数据只有整份重建，没有行主键、增量合并、以及「刷新后保留排序/筛选/页码/选中/分栏，删行优雅退出 split」的规则。
4. **数据契约缺位**：列定义与行键在生成期一起烘进页面；而 dashboard 的行是**运行期/服务端聚合**出来的——`/api/servers` 行形状、Status 四态（逐端口 ping 聚合）、CPU/内存每轮在变、`Last Access`、`/api/web/list`。反向写回也是离线脚本（`scripts/backfill-table-json.py`，`features.md:26`），不是运行时双向。
5. **部署形态 + 模板耦合**：模板产物是静态页（静态托管 / file://），没有「壳 + 运行时取数」概念；dashboard 是零依赖 Python 手写 HTTP server。模板还有一批 SPEC 页专用逻辑写死在内（`window.skillModal/skillSplit :1216-1302`、视频 pill `:825-860`、反馈按钮 `:1037-1075`、`window.showDemoAction :812`），接 dashboard 就会踩到。且 `tests/test_page_weight.py:23` 给模板的预算 43_000B（现 116KB），再内嵌轮询/对账引擎会直接撞测试。

### 9.2 模板若要支持 live 数据，需要补的架构能力

| 级别 | 能力 | 最小契约 |
|:--|:--|:--|
| P0 | ① 运行时数据槽 | `OPTIONS.dataSource = {url, method?, headers?, map?(json)→rows, intervalMs?, etag?}`；`DATA` 由 `const` 改 `var` + `loadData()` 异步填充，`<!--DATA-->` 退居「首帧种子/离线快照」；无 dataSource 时行为与现在完全一致（老页面零回归）；含数据源形状适配（数组 / `{items:[]}` / map） |
| P0 | ② 刷新控制器 | 手动刷新 + `intervalMs` 定时 + `document.hidden` 暂停/回前台补拉 + 失败指数退避 + `AbortController` 取消 + 可选 `If-None-Match`；页脚/头部给「数据生成: YYYY-MM-DD HH:MM:SS（N 分钟前）」（规范 §3.6 口径，本轮由 S1 补齐） |
| P0 | ③ 状态保持与对账 | `OPTIONS.rowKey`（缺省退化首列/行号）；按 key diff：保留排序/筛选/搜索/页码/选中/高亮/分栏/滚动；删行退出 split/modal、改行原地更新、新增行可高亮；`updateStats`/CSV/pager 基于新快照重算 |
| P1 | ④ 四态与降级 | 加载（复用 `skel-row`）/ 空（`#emptyState`）/ 错误（banner + 重试 + 「上次成功时间/可能过期」）/ 部分失败（行级 badge 不整表报错） |
| P1 | ⑤ 声明式写动作 | actions 现为生成期 JS 字符串（`renderActions :788`）→ 动作描述符 `{label, method, url, body, confirm, onSuccess:'reload'}` + 按钮 pending/disabled + 失败 toast（+可选乐观更新与回滚） |
| P1 | ⑥ 列渲染器可插拔 | 抽内建 renderer（pill / 四态 badge / 链接+复制 / JSON 弹层），列定义 `{key, type, render?}`；SPEC 页专属分支改 `OPTIONS.features.*` 开关 |
| P2 | ⑦ 数据契约校验 | 行键唯一性断言、列缺失降级、live 字段统一走 `escapeHtml`/`linkSafe` 白名单 |
| P2 | ⑧ 生成模式扩展 | `html-gen table --data-url <url> [--interval 60]` 产出「壳（不含 DATA）+ dataSource」；模板体积预算对「带 dataSource 壳」单独给数 |
| P2 | ⑨ 部署/安全 | 静态托管同源/CORS；file:// 打开时降级到种子快照并提示 |
| P2 | ⑩ 测试基建 | 复用 `tests/test_url_state.py` 的 Selenium 场景，加假 API 换数据：「对账/错误态/暂停恢复/在飞取消」 |

### 9.3 迁移路径与现状

- 现状：dashboard v2（本件）走「自研薄壳 + 对齐规范类名/区块序 + JS 自渲染 `/api/*`」；规范 v1.0 已按本仓首例落地的反馈补了 S1–S3（live 时间戳口径 / B 型外链页签 / `wc-nav` 可选）。
- 若 html-gen 补完 P0 三项，理论可把 v2 的壳换成 html-gen 产物（数据槽指 `/api/servers` + `intervalMs: 60000`）；按现状（2,212 行模板 + SPEC 专用分支 + 无 dataSource）直接接入不成立。
- 评估件已出转交：`cache/forwarded/202612241740-from-http-server.cli-to-html-gen.cli-table-live-data-architecture.md`（手工转交，未派会话）。
