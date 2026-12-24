# http-server.cli 文档中心

本目录是 http-server.cli 仓库的**文档主题索引**：按主题定位现行 design/review/规范文档，文档本体
保留原位（Q1=A 窄幅归档决策：不做主题手册化，一次性过程文档中仅 superseded 文档归档）。

备注：本文档为仓库内导航索引，不进 vault 镜像；归档桶随 `docs@archive` 落地即自动停止 vault 镜像
（与 llm-radar documents/README.md 同约定）。

## 主题索引（原位保留）

| 主题 | 现行文档（定位） | 状态 |
|---|---|---|
| CLI 总览 / 启动 | [hs-cli-design-v1.0-20260624](hs-cli-design-v1.0-20260624.md)、[url-flag-design-v2.0-20250715](url-flag-design-v2.0-20250715.md)、[cli-json-output-design-v1.1-20260819](cli-json-output-design-v1.1-20260819.md)、[test-design-spec-v1.2-20260702](test-design-spec-v1.2-20260702.md)、[http-server-cl007-argsurface-hardening-design-v1.0-20261013](http-server-cl007-argsurface-hardening-design-v1.0-20261013.md) | 保留 |
| 书签系统 | [bookmark-feature-design-v1.1-20250715](bookmark-feature-design-v1.1-20250715.md)、[bookmark-multi-page-design-v1.1-20260819](bookmark-multi-page-design-v1.1-20260819.md) | 保留 |
| Web 服务注册（hs web） | review 闭环报告（CL001/CL002，见 `review/`）+ features.md Web 节；[http-server-cl014-web-dedupe-design-v1.0-20261209](http-server-cl014-web-dedupe-design-v1.0-20261209.md)（CL014 判重/近名/URL 推断/duplicates）、[http-server-cl006-registry-stale-design-v1.0-20261013](http-server-cl006-registry-stale-design-v1.0-20261013.md)（stale registry 判活）、[http-server-cl008-web-domain-guard-design-v1.0-20261015](http-server-cl008-web-domain-guard-design-v1.0-20261015.md)（web 域名守卫）、[http-server-cl009-svc-state-injection-design-v1.0](http-server-cl009-svc-state-injection-design-v1.0.md)（SVC_STATE 注入钩子） | 保留 |
| HTTP 服务 / 性能 | [perf-hot-path-optimization-design-v1.1-20260722](perf-hot-path-optimization-design-v1.1-20260722.md)、[ports-detect-design-v1.1-20250716](ports-detect-design-v1.1-20250716.md)、[http-server-index-redesign-v1.0-20260825](http-server-index-redesign-v1.0-20260825.md)、[light-dark-theme-design-v1.0-20260706](light-dark-theme-design-v1.0-20260706.md)、[github-corner-link-design-v1.0-20260706](github-corner-link-design-v1.0-20260706.md)、[http-server-port-flag-design-v1.1-20260922](http-server-port-flag-design-v1.1-20260922.md)（--port 覆盖/残留）、[http-server-port-residual-design-v1.4-20260922](http-server-port-residual-design-v1.4-20260922.md)（端口残留收口） | 保留 |
| 加固（单实例 / 守护） | [http-server-cl005-hardening-design-v1.2-20260923](http-server-cl005-hardening-design-v1.2-20260923.md)（CL005 安全加固现行版）、[http-server-cl019-daemon-shell-selfheal-design-v1.0-20261212](http-server-cl019-daemon-shell-selfheal-design-v1.0-20261212.md)（CL019 `hs start -d` 外壳自愈：去 tail 跟随 / 启动就绪门 / 看门狗） | 保留 |
| 历史版本（已被现行版取代，仅追溯） | [cl005-hardening v1.0](http-server-cl005-hardening-design-v1.0-20260923.md)、[v1.1](http-server-cl005-hardening-design-v1.1-20260923.md)、[port-residual v1.0](http-server-port-residual-design-v1.0-20260922.md)、[v1.1](http-server-port-residual-design-v1.1-20260922.md)、[v1.2](http-server-port-residual-design-v1.2-20260922.md)、[v1.3](http-server-port-residual-design-v1.3-20260922.md) | 历史 |
| Dashboard | [hs-dashboard-design-v2.0-20260629](hs-dashboard-design-v2.0-20260629.md) | 保留 |
| Web Dashboard | [http-server-cl020-dashboard-tabs-design-v1.0](http-server-cl020-dashboard-tabs-design-v1.0.md)（双页签 Instances/Webs + 指令型菜单项 `--url`）、[http-server-cl022-dashboard-ux-design-v1.0](http-server-cl022-dashboard-ux-design-v1.0.md)（标题三段 / 工具栏随页签 / hash 记忆 / Web 表 5 列 / 改名 / stale registry 修复）、[http-server-cl023-dashboard-enter-h1-design-v1.0](http-server-cl023-dashboard-enter-h1-design-v1.0.md)（弹框回车提交 / 页头简名）、[http-server-cl024-dashboard-v2-single-table-design-v1.0](http-server-cl024-dashboard-v2-single-table-design-v1.0.md)（v2.0 单表格页面结构规范 / Web\|Instance 外链 / footer 3 行 + v1↔v2 切换；§9 live 数据 vs html-gen table 模板论证与模板 live 能力 P0–P2 清单） | 保留 |
| MCP 集成 | [hs-mcp-design-v1.0-20260624](hs-mcp-design-v1.0-20260624.md) | 保留 |
| AI 对接 | [hs-ai-integration-design-v1.0-20260825](hs-ai-integration-design-v1.0-20260825.md) + review 链（Q4 保留：ai-integration-audit v1.0/v1.1、ai-interchange-settle-audit，见 `review/`） | 保留 |
| CI/CD 发布（现行） | [github-ci-cd-design-v1.1-20260701](github-ci-cd-design-v1.1-20260701.md)（.github/workflows/release.yml 现行实现依据） | 保留 |
| review 审计报告桶 | `review/`（CL001/CL002、HS-SEC 闭环、html-gen-optimize-suggestions Q2 保留原位等） | 保留 |
| 素材 / 交接 | `references/`（english-sentences、knowledge）、`handoff/`（.hermes-project.yaml 引用 handoff-http-server.cli-review.md） | 保留 |
| 治理面（仓库根，不在本目录） | `review-log.md`（append-only 审计日志）、`features.md`（功能清单事实源）、`http-server.cli.spec.yaml`（功能契约）、`.review-level.yaml`、`CHANGELOG.md` | 保留 |

## 归档口径（2026-09-08 docs@archive）

已 superseded 的一次性文档 3 份 → `documents/archive/root-20260908/`
（桶内清单以 `git ls-files documents/archive/root-20260908/` 为准）：

| 主题（原 documents/ 根，均已含版本日期命名） | 桶 | 归档理由 |
|---|---|---|
| pypi-release-checklist（2026-06-23） | `archive/root-20260908/` | 发布流程已由 scripts/release-*.sh + .github/workflows/release.yml 取代，历史事实由 CHANGELOG 承载 |
| pypi-release-steps（2026-06-24） | `archive/root-20260908/` | 同上（操作步骤 superseded） |
| github-ci-issues（2026-07-04） | `archive/root-20260908/` | 问题记录（过去导向），结论已并入 github-ci-cd-design + 现行 CI |

归档即停止 vault 镜像；其余 design/review/references 文档全部保留原位（Q1=A / Q2 / Q4 决策）。
