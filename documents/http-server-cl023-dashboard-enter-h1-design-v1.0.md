---
title: HS Dashboard 回车提交与页头简名设计（v1.0）
topic: dashboard
type: design
status: active
version: 1.0
date: 2026-12-21
author: http-server.cli-ops
closed_loop: HTTP-SERVER-CL023
tags: [design, dashboard, modal, keyboard, header]
---

# HS Dashboard 回车提交与页头简名（v1.0）

## 1. 需求（用户原话）

1. Web 编辑面板，回车等同点击 `Save`。
2. `div.header-row` 的 `HS Dashboard · v1.7 · 20261213` 调整为 `HS Dashboard`；`<title>` 展示逻辑不变。

## 2. 定案（D1–D3，用户「全采推荐」）

| 编号 | 议题 | 定案 |
|:--|:--|:--|
| D1 | 回车提交范围 | 全局 `keydown` 监听：仅当 `#modal-overlay.show`、`e.key === 'Enter'`、焦点元素在 `#modal-body` 内且 `tagName === 'INPUT'` 时生效；`SELECT` / `TEXTAREA` 不触发；输入法组词态（`e.isComposing` 或 `keyCode === 229`）直接忽略，避免选词回车误提交。命中后 `preventDefault()` 并点击 `#modal-actions button.btn-primary`（即 Save）。 |
| D2 | 实现位置 | 落在 `openModal` 旁的一次性监听（通用守卫）——Web 编辑 / Web 新增 / 「💾 存为 Web」三入口都是 `webFormHtml` + primary=Save，自动生效；其它弹框（关闭/删除确认、Info JSON）无 INPUT 聚焦，不受影响；焦点在按钮上回车仍是浏览器原生点击（既有行为不变）。 |
| D3 | 页头简名 | `.header-row h1` 文本改为字面 `HS Dashboard`（中英两份 HTML）；`<title>{{TITLE}}</title>` 与 `_render_html()` / `_dashboard_title()` 原样保留（`HS Dashboard · v{major.minor} · {YYYYMMDD}`）。footer `Version:` 不动。 |

## 3. 页面契约变化

- `dashboard.html:196` / `dashboard.en.html:196`：h1 文本 = `HS Dashboard`（不含版本/日期）。
- 两份 HTML 的 JS 增加 `document.addEventListener('keydown', …)` 守卫（紧随 `openModal` 定义之后）。

## 4. 判据

1. 浏览器：Webs → ✏️ 编辑 → 在 name / cmd / url / port 任一 INPUT 按回车 → 弹框关闭、出现「已更新注册」toast、列表值已刷新；新增面板与「💾 存为 Web」同样生效。
2. 组词态回车（`isComposing: true` / `keyCode 229`）不提交（弹框保持打开）。
3. `document.title === 'HS Dashboard · v1.7 · 20261213'`；h1 文本（去 svg）=== `'HS Dashboard'`；`/` 与 `/en` 同。
4. 全量测试 `833 passed`（+1 例：`test_modal_enter_submits_primary`；`test_render_html_substitutes_placeholder` 改为「title 三段 + h1 简名」）。
