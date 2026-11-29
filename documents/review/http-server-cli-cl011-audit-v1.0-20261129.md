# HTTP-SERVER-CL011 harness 加固四项 — review 报告 v1.0

| 项 | 内容 |
|:--|:--|
| 审计对象 | `1ad0a2f` `test@verify: A12 单源交叉断言 + harness 沙箱化 + _is_hs_cmd 边界用例 + A11 缺 xdist 兜底 (HTTP-SERVER-CL011)` |
| 变更面 | 6 files, **+107 / −25**（`AGENTS.md` / `CHANGELOG.md` / `features.md` / `scripts/cl005-verify.py` / `scripts/port-flag-verify.py` / `tests/test_cl008_web_domain_guard.py`） |
| 基线 | `origin/main = bfd4331`；工作树 clean；ahead 1（未 push） |
| 范围 | **限定复审**：只判 CL008 遗留 OBS-005~008 四项（①A12 单源断言 ②A11 沙箱 ③包装形态用例 ④A11 缺 xdist 兜底）+ 本批引入面，不通审整仓 |
| 结论 | ⚠️ **CONDITIONAL_PASS（修后推）** |
| 分数 | **88 / 100（A− / B+）** |
| 报告日期 | 2026-11-29 |
| 环境 | macOS 27.2.1；`.venv` = py3.11（无 xdist）；`/opt/homebrew/.../envs/py3.12`（xdist 3.8.0）；`hs` 由 py3.12 editable 指向本仓 `src/` |

---

## 一、结论

四项判据 **4/4 闭**，全部为实测证据（3 次正向变异 + 1 次反向变异 + 1 次中断/异常注入 + 2 个分支探针），无一项靠读码推断。
唯一必修：**① 的计数轴是「文档↔文档」**——`features.md` 用例数只对 `AGENTS.md` 期望数，`pytest 实测数` 未参与任何断言（A11 仍是 `n_pass >= 600`），同改两处文档即可在真实 720 用例时双双 PASS（反向变异已复现）。修法 1 行。
另 3×P2（沙箱无 `try/finally`、`.venv` 下 A11 恒 exit 1 与 AGENTS「EXIT 0 验收」冲突、A1–A10 仍写真实数据目录）。

---

## 二、数据验证（真实输出，可复跑）

```bash
cd /Users/jadenli/CodeSpace/http-server.cli
git diff --stat bfd4331..1ad0a2f
```

```
 AGENTS.md                            |  2 +-
 CHANGELOG.md                         |  2 +-
 features.md                          |  2 +-
 scripts/cl005-verify.py              | 78 +++++++++++++++++++++++++++++-------
 scripts/port-flag-verify.py          | 20 +++++----
 tests/test_cl008_web_domain_guard.py | 28 +++++++++++++++++
 6 files changed, 107 insertions(+), 25 deletions(-)
```

| 命令 | 实测输出 | 期望 | 判 |
|:--|:--|:--|:--|
| `.venv/bin/python -m pytest tests/ -q` | `720 passed in 12.80s` | 720 | ✅ |
| `.venv/bin/python -m pytest tests/ --collect-only -q` | `720 tests collected in 0.12s` | 720 | ✅ |
| `git ls-files 'tests/test_*.py' \| wc -l` | `22` | 22 | ✅ |
| `.venv/bin/python scripts/cl005-verify.py --only A12` | `[PASS] A12 四同步（单源 ver=1.6.0）：version=True CHANGELOG=True features=True(模块 22/22, 用例 720/720) spec=True README=True` | `[PASS]` | ✅ |
| `.venv/bin/python scripts/port-flag-verify.py` | `=== 结论：31/31 PASS ===` / `EXIT=0` / `残留检查：registry 中 cl003 条目 0 条` | 31/31 | ✅ |
| `.venv/bin/python scripts/cl005-verify.py --only A11` | `[FAIL] A11 缺 pytest-xdist ⇒ 已降级串行重跑：=========== 720 passed in 13.28s ===========（err=）` `EXIT=1` | 可读 FAIL、无 IndexError | ✅ |
| `.../py3.12/.../python3.12 scripts/cl005-verify.py --only A11` | `[PASS] A11 全量 pytest：=========== 720 passed in 5.41s ===========` `EXIT=0` | `[PASS]` `-n 4` | ✅ |

真实数据零污染（只读取证）：

```
BEFORE svc=8fd099eb2fec625e...   (sha256 前 16 位，port-flag 全量跑之前)
AFTER  svc=8fd099eb2fec625e...
cl003-demo in services: 0
TMPDIR/hs_pf_a11_* 残留目录: 0
```

---

## 三、四项逐条

### ① A12 四同步 → 单源等值交叉断言 —— **闭（含 1 项残留，见 P1）**

实现要点（`scripts/cl005-verify.py`）：`_pkg_version()` 从 `src/http_server_cli/__init__.py` 取 `__version__`（`cli.py` 同级真源 `v1.6.0`），随后 `ver_ok` = `'v'+ver in hs version`、`chg_ok` = `'## %s (' % ver in CHANGELOG`、`spec_ok` = `^version:\s*(\S+)$ == ver`；`feat_ok` = 模块数 `== len(set(git ls-files tests/test_*.py))` **且** 用例数 `== _agents_expected_passed()`；断言从 `n_mod >= 17` 收紧为 `n_pass == 5`。

三次正向变异（每次单文件改、跑一次、`git checkout --` 还原，`git diff --numstat` 均回到空）：

```
# 变异 1  features.md: 22 个测试模块，720 → 721
[FAIL] A12 四同步（单源 ver=1.6.0）：version=True CHANGELOG=True features=False(模块 22/22, 用例 721/720) spec=True README=True

# 变异 2  CHANGELOG.md: ## 1.6.0 ( → ## 1.6.1 (   （CHANGELOG.md:3）
[FAIL] A12 四同步（单源 ver=1.6.0）：version=True CHANGELOG=False features=True(模块 22/22, 用例 720/720) spec=True README=True

# 变异 3  http-server.cli.spec.yaml: version: 1.6.0 → 1.6.1   （:2）
[FAIL] A12 四同步（单源 ver=1.6.0）：version=True CHANGELOG=True features=True(模块 22/22, 用例 720/720) spec=False README=True
```

三次均**精确命中对应项为 False、其余四项 True**（判据非恒假亦非恒真）。旧实现「只验能匹配正则」的确被消除：版本三面各自与 `__version__` 等值、模块数与 `git ls-files` 等值。

**残留（P1）**：用例数轴的两端都是文档（`features.md` ↔ `AGENTS.md`），`pytest` 实测数不参与。反向变异：

```
# features.md 720→721 + AGENTS.md 期望 720→721（真实仍 720）
[PASS] A12 四同步（单源 ver=1.6.0）：... features=True(模块 22/22, 用例 721/721) ...
[PASS] A11 全量 pytest：=========== 720 passed in 5.65s ===========
```

即「同改两处文档、不动测试」双双绿。对照 OBS-006 原文要求的是「features 计数 == git ls-files 计数 **+ pytest 实测数**」——本批把后者换成了 AGENTS 期望数，且新增的 `_agents_expected_passed()` 只被 A12 使用，A11 仍 `n_pass >= 600`，两者未接线。

### ② `port-flag-verify` A11 沙箱化 —— **闭（含 1×P2 收尾缺口）**

`a11()` 改为 `tempfile.mkdtemp(prefix='hs_pf_a11_')` + `env=dict(os.environ, HS_DATA_DIR=sandbox)`，`web remove/add/<name> --no-probe --json/show/remove/list` 五次调用**全部**带 `env`；`HS_DATA_DIR` 在 `src/http_server_cli/utils.py:23-24` 读取，子进程继承。happy path 末尾 `shutil.rmtree(sandbox, ignore_errors=True)`。

证据链四条：

1. 全量跑前/后真实 `~/.http-server.cli/services.json` sha256 一致（`8fd099eb…dc85`），`cl003-demo` 命中 0，TMPDIR 无 `hs_pf_a11_*` 残留。
2. `timeout 5` 全脚本中途中断：`EXIT=124`，services.json sha 仍 `8fd099eb…`、`cl003-demo` 命中 0（注意：5s 只跑到 A10，未进入 A11——因此这一条对 ② 的说明力有限，见第 3 条）。
3. 异常注入（把第 3 次 `hs` 调用替换为 `KeyboardInterrupt`，模拟 add 之后中断）：

```
interrupted: simulated mid-a11 interrupt | hs calls made = 3
sandbox dirs left behind = ['.../T/hs_pf_a11_zypetq3l']
  sandbox services.json exists = True | cl003-demo in sandbox = True
AFTER  svc=8fd099eb2fec625e... | cl003 in REAL services=0
```

   ⇒ 写入确实被路由到沙箱，真实文件 sha 不变；但异常路径**不执行** `rmtree`，沙箱目录残留（P2）。
4. 直接路由证据：`HS_DATA_DIR=$(mktemp -d) hs web add cl003-demo --cmd true --port 9001` → 沙箱 `services.json` 含 `cl003-demo`（命中 1），真实文件 sha 不变、命中 0。

**顺带实测（P2，非本批引入）**：`timeout 5` 中断后真实 `registry.json` sha 变化（A1–A10 仍走真实数据目录，脚本 `finally` 未执行），按脚本自身口径 `hs dashboard stop` + `hs kill 8099/8097/8096/8095/8085` 清理后 sha 精确回到 `a24508f633d5143e`、残留 0。AGENTS「harness 一律 `HS_DATA_DIR` 沙箱」目前只对 A11 成立（`grep -n HS_DATA_DIR scripts/port-flag-verify.py` 仅 `:224`）。

### ③ `_is_hs_cmd` 包装形态边界用例 —— **闭**

实现层实测（非读码）：

```
'command hs /tmp/s'      -> False
'env FOO=1 hs /tmp/s'    -> False
'sudo hs /tmp/s'         -> False
'nohup hs /tmp/s'        -> False
"bash -lc 'hs /tmp/s'"   -> False
'hs /tmp/s'              -> True
'./hs /tmp/s'            -> True
```

用例固化：本批 `tests/` 新增 **5** 个 `def test_`（`command` / `env 赋值` / `sudo+nohup` / `bash -lc` / docstring 钉子），715→720 与 AGENTS 期望数吻合；`pytest -k IsHsCmd` → `17 passed, 19 deselected`。

钉子有效性（变异）：从 `cli.py:1527` docstring 删去 `command hs …` 后

```
FAILED tests/test_cl008_web_domain_guard.py::TestIsHsCmd::test_docstring_declares_the_three_wrapper_forms
E   AssertionError: docstring 缺包装形态声明: command hs
1 failed, 719 deselected in 0.12s
```

还原后 `git diff --numstat` 为空。docstring 现状逐字含 `env hs …` / `command hs …` / `sh -c 'hs …'` 三形态，与代码行为一致。

### ④ `cl005-verify` A11 缺 xdist 兜底 —— **闭**

`_run_pytest()` 抽出后，空 stdout 分支取 `(summary or lines or ['(pytest 无输出)'])[-1]`。直接调函数（`.venv`，无 xdist）：

```
CASE .venv -n4 -> rc=4 txt='(pytest 无输出)' err='ERROR: usage: ... unrecognized arguments: -n 4 ...'
CLASSIFY xdist-missing: True
```

无 IndexError；降级串行复跑给出结论（`720 passed`），`check('A11', False, '缺 pytest-xdist ⇒ 已降级串行重跑：…')` 可读。

误判面探针（有 xdist 且真失败，py3.12 `-n 4` 跑一个必定失败的临时用例）：

```
rc=1  FAILED ...::test_boom  ========== 1 failed in 0.31s ==========
--- stderr 内容 ---（空）
misclassify_as_missing_xdist = False
```

真失败时 stderr 为空，判据（`unrecognized arguments` / `xdist` / `no module named`）不命中 → 不会被误判为缺 xdist。有 xdist 时 `[PASS] 720 passed`。

---

## 四、新问题（仅本批判定面）

| # | 级别 | 问题 | 证据 | 建议 |
|:--|:--|:--|:--|:--|
| HM-CL011-FIX-1 | 🟡 **P1** | **① 用例数轴为文档↔文档**：`features.md` 用例数只等值 `AGENTS.md` 期望数，`pytest` 实测数不参与（A11 仍 `n_pass >= 600`）；两处文档同改即可在真实 720 时 A12+A11 双绿——与本批「单源交叉断言」声明不符，也偏离 OBS-006 原文的「+ pytest 实测数」 | 反向变异实测：features/AGENTS 同改 721 → `[PASS] features=True(用例 721/721)` + `[PASS] A11 720 passed` | 一行接线：`n_expected = _agents_expected_passed()`，`check('A11', n_fail == 0 and n_pass == n_expected, …)`（`scripts/cl005-verify.py:513` 附近）；顺手把 AGENTS「数字变动同批改本行」补成「`AGENTS.md` 期望数 = `features.md` 用例数 = 实测数，三处同批」 |
| HM-CL011-OBS-1 | 🟢 P2 | `port-flag-verify.py::a11` 无 `try/finally`：中断/异常路径遗留 `hs_pf_a11_*` 沙箱目录（含已写入的 `services.json`），与 ② 期望的「`rmtree` 收尾」只在 happy path 一致 | 异常注入实测：`sandbox dirs left behind = ['.../hs_pf_a11_zypetq3l']` | `try: … finally: shutil.rmtree(sandbox, ignore_errors=True)` 包住 A11 主体 |
| HM-CL011-OBS-2 | 🟢 P2 | `.venv`（AGENTS 指定的跑测解释器）下 `cl005-verify.py --only A11` **恒 exit 1**（FAIL-by-design），与 AGENTS「harness 以 EXIT 0 为验收」冲突；退化路径无提示指向带 xdist 的解释器 | `.venv` → `[FAIL]…EXIT=1`；py3.12 → `[PASS] 720 passed` | 二选一：`.venv` 装 `pytest-xdist`（dev-only，不破零运行期依赖），或在 A11 FAIL 文案与 AGENTS 里显式写「A11 须用带 xdist 的解释器」，避免下批把退出码当回归信号 |
| HM-CL011-OBS-3 | 🟢 P2（既有） | A1–A10 / A12–A17 仍读写真实 `~/.http-server.cli`；`timeout` 中断后真实 `registry.json` 被改写（本次已按脚本口径清理并核对 sha 复原），AGENTS「harness 一律沙箱」仅对 A11 成立 | `timeout 5` 后 `reg` sha `a24508f6…` → `bec64281…`；清理 5 个残留条目/进程后回到 `a24508f6…` | 后续批次把 `run()` 默认 `HS_DATA_DIR=<WORK>/data`，与 cl006/cl007 同形；本批不阻断 |
| HM-CL011-OBS-4 | 🟢 P3 | A12 模块数正则 `(\d{2}) 个测试模块` 假定两位：模块数到 100 时匹配到 `00` → `feat_mod=0`，呈**假 FAIL**（fail-closed 但误导）；`AGENTS.md` 措辞被正则耦合，改文案即红 | 代码 `scripts/cl005-verify.py:_pkg_version` 下方 `fm` 正则 | `(\d{2,3})` 或 `int(fm.group(1))` 放宽，并在 AGENTS 注明短语是 harness 契约 |

**安全面**：本批只动 harness 与用例，无 `src/` 变更、无新依赖、无凭据/网络面变化。新增 harness 调用全部经 `HS_DATA_DIR` 路由且不引入外部输入解析 ⇒ **无 SEC 级发现**（🟢）。

---

## 五、维度评估与评分

| 维度 | 分 | 依据 |
|:--|:--|:--|
| 严格性 | 92 | 4/4 判据均有反向证据；3 次正向变异精确命中；docstring 钉子变异转红；缺 xdist/真失败两分支分别探针 |
| 完整性 | 88 | 四项实现齐全且互不耦合；扣在 ① 的用例数轴仍为文档↔文档（FIX-1）、② 异常路径无收尾（OBS-1） |
| 安全性 | 96 | 无 `src/` 改动、无新依赖、无凭据面；沙箱化方向正确且已实测真隔离；扣在 A1–A10 历史非沙箱面仍在（OBS-3） |
| 可维护性 | 82 | `_run_pytest` / `_pkg_version` / `_agents_expected_passed` 抽取清晰；扣在 `.venv` 恒 exit 1 无提示（OBS-2）、`(\d{2})` 定长假设（OBS-4） |
| 回归面 | 84 | A12 变严后单项错即红，无误伤既有项（三次变异其余项均 True）；扣在 AGENTS 未写明「期望数 = features 用例数 = 实测数」三处同批耦合 |

**总分 88 / 100（A− / B+）**

---

## 六、复跑清单（期望输出）

```bash
cd /Users/jadenli/CodeSpace/http-server.cli
.venv/bin/python -m pytest tests/ -q                        # 720 passed
.venv/bin/python scripts/cl005-verify.py --only A12          # [PASS] 模块 22/22, 用例 720/720
.venv/bin/python scripts/port-flag-verify.py                 # 31/31 PASS, EXIT=0
.venv/bin/python scripts/cl005-verify.py --only A11          # [FAIL] 缺 pytest-xdist ⇒ 已降级串行重跑: 720 passed（无 IndexError）
/opt/homebrew/Caskroom/miniconda/base/envs/py3.12/bin/python3.12 scripts/cl005-verify.py --only A11   # [PASS] -n 4
shasum -a256 ~/.http-server.cli/services.json                # 跑 port-flag 前后一致
```

变异复现（任一条改完必须 `git checkout -- <file>`）：

```bash
sed -i '' 's/22 个测试模块，720 个测试用例/22 个测试模块，721 个测试用例/' features.md
sed -i '' 's/^## 1.6.0 (/## 1.6.1 (/' CHANGELOG.md
sed -i '' 's/^version: 1.6.0/version: 1.6.1/' http-server.cli.spec.yaml
sed -i '' 's/期望 `720 passed`/期望 `721 passed`/' AGENTS.md   # 与 features 同改 ⇒ 反向变异：A12/A11 双 PASS（FIX-1）
```

---

## 七、Tracking

| Issue | Title | Severity | Priority | Status |
|:--|:--|:--|:--|:--|
| HM-CL008-OBS-005 | 包装形态 `env`/`command`/`sh -c` 不识别（文档化边界） | 🟢 | P3 | **Closed**（5 形态判 False + 5 用例固化 + docstring 钉子变异转红） |
| HM-CL008-OBS-006 | A12 四同步无单一源等值校验 | 🟢 | P2 | **Closed**（版本三面 == `__version__`；3 变异各自 FAIL）；计数轴残留 → HM-CL011-FIX-1 |
| HM-CL008-OBS-007 | 历史 harness 触碰真实 `services.json` | 🟢 | P2 | **Closed for A11**（sha 前后一致 + 中断/异常注入零污染）；A1–A10 面残留 → OBS-3 |
| HM-CL008-OBS-008 | A11 缺 xdist 抛 IndexError | 🟢 | P3 | **Closed**（rc=4 → `(pytest 无输出)` + 降级串行；有 xdist FAIL 不误判） |
| HM-CL011-FIX-1 | 用例数轴为文档↔文档，实测数未参与断言 | 🟡 | **P1** | **Open（必修：1 行 + AGENTS 一行）** |
| HM-CL011-OBS-1 | A11 沙箱无 `try/finally` | 🟢 | P2 | 记录 |
| HM-CL011-OBS-2 | `.venv` 下 A11 恒 exit 1 与「EXIT 0 验收」冲突 | 🟢 | P2 | 记录 |
| HM-CL011-OBS-3 | A1–A10 仍写真实数据目录（既有） | 🟢 | P2 | 记录 |
| HM-CL011-OBS-4 | A12 模块数 `(\d{2})` 定长假设 | 🟢 | P3 | 记录 |

---

## 八、是否可推送

**修后推。** 四项判据本身已闭合，但 FIX-1（1 行 A11 断言接线 + 1 行 AGENTS 说明）属本批声明面的必修项，`1ad0a2f` 暂不推。

- 修复笔建议：`test@verify@` 单笔改 `scripts/cl005-verify.py` + `AGENTS.md`（path-scoped 两次 `git add … --only`，或同笔两路径），改后复跑 `--only A11`（py3.12）+ `--only A12` + 全量 `pytest`（720）即可，无需新一轮全审（限定复审该 1 行）。
- 推送时用 `git push origin <修后 sha>:main`，勿用 `origin main`（勿搭车未审笔）；本报告笔只提交不推送。
- OBS-1/2/3/4 可并入下一批 harness 加固，不阻断本次推送。

---

## 附：审计自身洁净度

- 变异/钉子验证共 5 次改文件、5 次 `git checkout --` 还原，每次以 `git diff --numstat` 复核为空。
- 探针仅落 `cache/scratch/probe/`（`p1.py` / `run_a11.py` / `a11_crash.py` / `failtests/`），`cache/` 不进库。
- 真实 `~/.http-server.cli` 仅只读比对 sha256；`timeout 5` 中断产生的 A1–A10 遗留（5 个 registry 条目 + 端口 8099/8097/8096/8095/8085 + dashboard 8280）已按脚本自身口径清理，`registry.json` sha 精确复原为 `a24508f633d5143e`、`services.json` 全程 `8fd099eb2fec625e` 未变。
- 工作树证据：`git status --porcelain` 输出为空（见提交后复核）。
