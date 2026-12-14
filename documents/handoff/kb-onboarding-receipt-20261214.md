---
title: 回执 · http-server.cli 知识库接入（治理契约 v1.5 模式 A）
topic: kb-onboarding-receipt
type: receipt
version: v1.0
date: 2026-12-14
status: done
author: dev
target_repo: http-server.cli
source: hermes-manager 转交件 governance-kb-onboarding-forward-v1.0-20261214.md（v1.2）
---

# 回执 · http-server.cli 知识库接入（模式 A · 2026-12-14）

## 一 笔 sha

- 主笔（声明 + 站点产物）：`45cfe5e15215368bb2d2aee1da50d3d7e9784912`
  `docs@knowledge: 接入知识库站点（模式 A · taxonomy 6 条 / 2 组，端口 8097） [HTTP-SERVER]`
  改动面 11 文件：`.hermes-project.yaml`(+4)、`.gitignore`(+3)、`web/knowledge/{taxonomy.json,manifest.json,index.html}`、
  `web/knowledge/pages/*.html`×6。**未 push**（`origin/main..HEAD` = 1，本回执提交后为 2）。
- 本回执笔：紧随其后的 `docs@knowledge: 接入回执（模式 A / 8097 / 校验 rc=0） [HTTP-SERVER]`（path-scoped 仅本文件）。

## 二 两条校验输出摘要（真跑，均已过）

1. `hm check knowledge /Users/jadenli/CodeSpace/http-server.cli` → **rc=0**
   `模式 A: 0 模块 / 6 条 tax / manifest 6 条` · `errors: []` · `delegated: skipped` · `uncovered: []`
   warn 一条：`M3 产物一致性未校验：未声明 governance.knowledge.generator 且本仓无 scripts/hm-docs-site-gen.py`
   （见 §四 偏差 2）。
2. `python3 /Users/jadenli/CodeSpace/hermes-manager/scripts/hm-docs-site-gen.py check --root /Users/jadenli/CodeSpace/http-server.cli` → **rc=0**
   `{"status":"ok","data":{"ok":true,"items":6,"groups":2,"issues":[]}}`，`naming: {hard:[], soft:[], new_hard:[]}`（6 条 menu 名零硬违规）。
   唯一 warn：`taxonomy 未收录 28 篇（站点缺篇）`（documents/*.md 存量设计件，按 SOP 只收 2 篇核心，不阻断）。
3. 回归：`.venv/bin/python -m pytest tests/ -q` → **778 passed**（与 AGENTS.md 基线一致）。
4. 生成：`hm-docs-site-gen.py all --root <本仓>` → `✅ 正文页: 6 篇` / `✅ web/knowledge/index.html 已生成（6 条 / 2 组）`
   （HM 单源生成器直调，**未复制脚本进本仓**）。

## 三 端口与 URL

- 服务：`.venv/bin/hs /Users/jadenli/CodeSpace/http-server.cli/web/knowledge -i index.html -p 8097 -d`
  （PID 89486，`hs list` 显示 `✅ http://127.0.0.1:8097 🖥`，日志 `~/.http-server.cli/logs/8097.log`）
- URL：**http://127.0.0.1:8097/** → `200`；抽检 `pages/readme-zh.html` → 200、`data/kb-data.json` → 200。
- 未做 `hs web add http-server.cli-knowledge …`（步骤 5 只要求起服 + 200；写全局 `hs web` 注册表属额外动作，未授权不自加。需要可一条命令补：转交件 §S5 指令原样）。

## 四 结构差异与偏差

1. **站点标题硬编码在 HM 生成器（errata，本仓只登记不代改）**：`scripts/hm-docs-site-gen.py:418-420` 把
   `--title "HM 治理知识库"` / `--subtitle "documents + skills-governance · N 篇 / M 组"` / welcome 文案写死，
   与 `--root` 无关 ⇒ 本仓目录页 `web/knowledge/index.html:7,502,519` 显示「HM 治理知识库」。
   未手改生成物（会被重生成覆盖，且非真源）；建议 HM 侧按 `--root` 的 `project:` 或新增 `--title` 透传。
2. **M3 委派 skipped（预期内）**：本仓与 HM 单源同源 ⇒ 按 SOP 不写 `generator:`；本仓也不存在 `scripts/hm-docs-site-gen.py`
   （不复制脚本）⇒ `_kb_generator_cmd` 返回空，M3 落 skipped（warn，不判红）。要让 M3 实跑需在声明里塞机器相关绝对路径，故不做；
   产物一致性由第 4 步 `check --root` rc=0 自证。
3. **`modules` 键未写**：本仓无 `config/feature-modules.yaml`（无 `config/` 目录）⇒ 按 SOP 删键；副作用是
   `config/kb-menu-naming-baseline.json` 同样缺失，`load_naming_baseline` fail-open 为空集（本仓 6 条 title 零硬违规，无需基线）。
4. **taxonomy 结构**：转交件 S2 示例只给了 `items`，但 HM 生成器 `load_taxonomy()` 要求顶层 `groups[].key` 且 item.group 必须是其中之一
   ⇒ 实际按 HM `web/knowledge/taxonomy.json` 布局写了 `groups`（overview 总览 / design 核心设计）+ 6 items
   （README.md、README.zh.md、AGENTS.md、features.md、hs-cli-design-v1.0、cl019 daemon-shell-selfheal design）。
5. **`hs ... -d` 在本仓版本（1.7.3）会前台跟随日志**：直接调用（含管道）会一直挂着直到 Ctrl+C；本次用
   `(nohup … -d > log 2>&1 </dev/null &)` 脱离进程组起服，服务稳定存活。非接入问题，仅记录操作路径。
6. **`.gitignore` 增 `web/knowledge/data/`**（对齐 HM 设计 D3：生成物不入库）；`cache/knowledge-src/`（生成期归一化 md）
   已由既有 `.gitignore:3 cache/` 覆盖，无需新增。
