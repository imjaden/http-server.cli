---
title: 回执 · hs start 外壳不自愈 / tail 孤儿（HTTP-SERVER-CL019 已落地）
topic: http-server.cli → script-miner（hs start 外壳自愈转交件回执）
type: receipt
version: v1.0
date: 2026-12-12
status: closed
author: dev
target_repo: script-miner
source: script-miner cache/forwarded/202612121702-from-script-miner-to-http-server-cli-hs-start-orphans.md（源条目 SCRIPT-MINER-CL496）
---

# 回执 · `hs start` 外壳自愈（端口冲突 / 父会话与目录消失 / 日志轮转）

## 一 结论

来件 §2 三条推测根因与 §3 四条验收口径**全部落地**，版本 **1.7.1 → 1.7.2**，笔 `HTTP-SERVER-CL019`
（`4587aa0` feat + `beebce2` test + `f4c15d4` docs）。**未改动任何他仓文件**；本仓未推送（以
`git rev-list --count origin/main..HEAD` 现值为准）。

## 二 逐条落地（对应来件 §2 根因）

| 根因 | 落地 | 判据（可复跑） |
|---|---|---|
| R1 端口预检与 runner `bind` 之间 TOCTOU ⇒ 报错不退出、假成功 | 新增启动就绪门：`Popen` 后等 runner 打印 `Starting HTTP server on`（≤2s）；窗口内 runner 退出（典型 `Errno 48`）⇒ **rc=1、stderr 带日志末行、不登记、不进跟随、不留外壳**（`server.py` `_await_runner_ready`） | `python3 scripts/cl019-verify.py` A1：用「已 bind 未 listen」的持有者让预检失明，真走 runner `Errno 48` 路径 ⇒ rc=1 / 无 ✅ / 无登记 / stderr 含「启动失败」且无 traceback |
| R2 父会话结束或目标目录消失后外壳不自愈 | 看门狗 `ShellWatch`：服务存活 / 目标目录存在 / `os.getppid()` 未变，任一异常**连续满 `--tail-grace` 秒**（新增 flag，0–3600，默认 30，0=立即）即退出；daemon 外壳退出后提示 `hs kill <port>`，服务仍在后台 | A6 删目标目录 ⇒ 外壳 rc=0 退出；A7 父会话结束 ⇒ 外壳退出、服务仍在（`pgrep -P <外壳pid>` 为空） |
| R3 `tail -f` 只跟 inode，日志轮转/删除后不退出 | `subprocess.run(['tail','-f',…])` 整段替换为进程内跟随 `logtail.py`：增量读 + inode 变化切新文件（≈ `tail -F`）+ `copytruncate` 截断回卷；**零子进程** ⇒ 结构上不可能残留 tail 孤儿 | A2：外壳运行期无任何子进程、`tail` 子进程 `[]`；A4：删日志 ⇒ 外壳在 grace 内 rc=0 退出、无 traceback |
| R4 前台 `proc.wait()` 同样无判据 | 前台等待改用同一看门狗：父会话/目录消失、**SIGTERM/SIGHUP**（`kill <pid>`、终端挂断）⇒ SIGTERM→SIGKILL 进程组 + 清登记（旧：外壳被默认处理杀掉后 runner 成无人管孤儿） | 单测 `test_foreground_sigterm_stops_service`；真机：`hs <dir> -f` 后 `kill -TERM <pid>` ⇒ rc=0、端口不再响应、registry 条目清空 |

## 三 来件 §3 验收口径对照

1. ✅ 端口冲突：明确报错（`启动失败：runner 退出（rc=1）…日志末行`）并以非 0 退出，**不保留任何子进程**。
2. ✅ 父会话 / 目标目录消失：外壳在 `--tail-grace`（默认 30s，可配）内退出并回收跟随资源；服务仍在后台时会提示关闭方式。
3. ✅ 日志轮转 / 删除：自有跟随感知 inode 变化并切新文件；删后 `grace` 内未重建则干净退出；`copytruncate` 截断后自动回卷重跟。
4. ✅ 复现动作仍可用：占端口 → `hs start -p <同一端口>`；起会话后 `kill -9` 子服务 ⇒ 外壳在 grace 内退出、无 tail 孤儿。

## 四 本仓实测（2026-12-12）

```bash
.venv/bin/python -m pytest tests/ -q          # 774 passed（--collect-only 同数）
.venv/bin/python scripts/cl019-verify.py      # 8/8 PASS，EXIT 0
.venv/bin/python scripts/port-flag-verify.py  # 31/31 PASS，EXIT 0
.venv/bin/python scripts/port-residual-verify.py  # 13/13 PASS，EXIT 0
```

收尾现场核对：registry 无临时目录条目、无 runner 孤儿、无 `tail -f` 残留进程。

## 五 给贵侧复跑建议

原复现动作可直接复跑，判据从「外壳是否滞留」换成：

```bash
ps -Ao pid,command | grep "hs start" | grep -v grep   # 期望：无
pgrep -P <外壳pid>                                    # 期望：空（跟随在进程内实现）
lsof -nP -iTCP:<port> -sTCP:LISTEN                    # 期望：仅 runner.py（服务本体）
```

若复跑仍见外壳滞留，请一并回报 `hs --version`（需 ≥1.7.2）与 `ps -o pid,ppid,lstart,command` 三列，
本侧按 `--tail-grace` 与退出原因文案定位。

## 六 边界

- 本件只是回执；未代改贵仓、未提 issue、未推送。
- 本仓现行清理口径仍为按 PID 精确 `kill`，不使用 `pkill -f`。
