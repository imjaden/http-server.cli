# skills/

本目录是 **`hs prompt` 的提示词素材源**（不是 Hermes profile 的 skills 目录），随 PyPI 包一起分发；
`hs prompt` 直接读这里，列表/详情输出与包内内容一一对应。

| 目录 | 主题 | 覆盖 |
|---|---|---|
| `hs-cli/` | CLI 总览与参数面 | start/kill/list/web/bm/prune 等命令与 `--json` |
| `hs-web/` | web 服务注册 | `hs web add/update/list/kill`、判重、`--force`/`--merge-into` |
| `hs-bookmark/` | 书签系统 | 多页书签、组合键 |
| `hs-mcp/` | MCP 集成 | 工具面与资源 |
| `hs-dashboard/` | Dashboard | 看板数据面 |
| `ai-interchange/` | AI 互通 | 三通道对接方法论 |

## 口径声明（与 skills-governance 模板的关系）

- 本目录**不采用** profile skills 的「务实三层」模型（分层治理对象是 Hermes profile 的 skills 目录，
  本目录只是随包分发的静态文本，无加载/索引/路由语义）。
- 本目录**没有** `skills-extension` 约定（该约定用于 profile skills 的扩展挂载；`hs prompt`
  只读各 `SKILL.md`，不存在扩展层）。
- 若后续要引入插件式扩展，须先在本仓 `http-server.cli.spec.yaml` 立契约，再在本文件补扩展注记。

## 约定

- 每个目录一个 `SKILL.md`；改内容只动 `SKILL.md`，不另开散件。
- `hs prompt` 的列表顺序、名称、描述均来自各 `SKILL.md` 的 frontmatter，改后跑 `pytest tests/ -q`。
- 对外主张零外部依赖；此处只放文本。
