---
title: hs start 外壳自愈（日志跟随去 tail + 启动就绪门 + 看门狗）
topic: http-server.cli · 服务生命周期 / daemon 外壳
type: design
version: v1.0
date: 2026-12-12
author: ops
profile: ops
tags: [daemon, log-tail, self-healing, orphan-process, port-conflict, cli-contract]
---

# hs start 外壳自愈（HTTP-SERVER-CL019）

## 1. 背景与现象

来源：script-miner 缺陷转交件
`~/CodeSpace/script-miner/cache/forwarded/202612121702-from-script-miner-to-http-server-cli-hs-start-orphans.md`
（源条目 SCRIPT-MINER-CL496）。

2026-12-11 18:55 script-miner 侧实测：一次验证（临时目录随后被删）之后，本机留下
**3 个 `hs start` 外壳进程 + 8 条 `tail -f` 子进程**，空转约 29 小时。证据摘要：

| PID | 命令 | 最后输出 | 关键事实 |
|:--|:--|:--|:--|
| 48217 | `hs start <html-gen.cli> -i index.html -d -p 8091` | `Serving directory: /private/tmp/hs-cl005-verify/a5-new` | 外壳不持监听端口；挂 1 条 `tail -f 8091.log` |
| 48680 | `hs start <llm-radar.lab> -i index.html -d -p 8092` | `OSError: [Errno 48] Address already in use` | 服务早已崩，外壳靠 tail 存活 |
| 49364 | `hs start <www.jaden.tech> -i index.html -d -p 8093` | `"GET / HTTP/1.1" 200` | 服务在跑，外壳永不退出 |

另有 5 条 `tail -f .../8097.log`，而 8097.log 已被删除、8097 无监听 ⇒ tail 孤儿。
复跑命令（只读）：

```bash
ps -Ao pid,lstart,command | grep "hs start" | grep -v grep
lsof -a -p <外壳pid> -i          # 空 ⇒ 外壳不监听
pgrep -P <外壳pid>               # 1 条 tail -f
```

## 2. 根因（对仓确认）

| 编号 | 根因 | 位置（改前） |
|:--|:--|:--|
| R1 | 端口预检（顺序链第 3 步）与 runner 真正 `bind` 之间有 TOCTOU：预检漏判 / 竞态 ⇒ runner 绑不上即崩，但外壳照样打印 ✅、写登记、进 tail ⇒ 「假成功 + 外壳僵死」 | `server.py:433`（预检）、`server.py:467`（Popen） |
| R2 | daemon 前台 tail 无任何退出判据：服务已死 / 目标目录被删 / 父会话结束都不会让它退出 | `server.py:589` `subprocess.run(['tail','-f', log_path])` |
| R3 | `tail -f` 只跟 inode：日志被轮转或删除后永远等不回来；`hs kill` 外壳留下 tail 子进程（父死子存） | 同上 |
| R4 | foreground `proc.wait()` 同样无判据：runner 已 setsid 脱离，外壳会话消失后仍无限等待 | `server.py:597` |

## 3. 设计

### 3.1 D1 启动就绪门（收口 R1）

- 位置：`Popen` 之后、`registry.add` 之前。
- 判据：runner 在 `HTTPServer(...)` 构造成功后才打印 `Starting HTTP server on`
  （`runner.py:44`）；就绪门最多等 `START_READY_GRACE`（默认 2.0s，每 0.05s 轮询）：
  - 日志出现 marker ⇒ 就绪，继续原流程；
  - 窗口内进程退出（`proc.poll()` 非 None）⇒ **判定启动失败**：`_terminate_runner` 收尾
    （进程已死则为空操作）、按 url/json/默认三态报错（含日志末 3 行根因）、**不登记、
    不进日志跟随**、返回 False ⇒ CLI exit 1；
  - 窗口到期进程仍活 ⇒ 放行（慢机不误判）。
- `START_READY_GRACE <= 0` 时跳过确认（单测快径）。

### 3.2 D2 自有日志跟随（收口 R2/R3 的 tail 面）

新增模块 `src/http_server_cli/logtail.py`（零外部依赖、**零子进程**）：

- `_LogFollower`：二进制增量读取 + 增量 UTF-8 解码；`inode` 变化（轮转）或同名文件重建时
  自动切到新文件，等价 `tail -F`；跟随从文件末尾开始（`tail` 语义）。
- 结构上不再有 tail 子进程 ⇒ **不可能残留 tail 孤儿**（R3 的一半由构造消灭）。

### 3.3 D3 看门狗 `ShellWatch`（收口 R2/R4）

每 `HEALTH_POLL`（1.0s，实际每 `TAIL_POLL`=0.2s 轮询就评估）检查，异常条件持续满
`grace` 秒即返回原因：

| 条件 | 判据 | daemon 外壳行为 | foreground 行为 |
|:--|:--|:--|:--|
| 父会话结束 | `os.getppid() != 启动时 ppid` | 退出跟随（服务仍在后台，提示 `hs kill <port>`） | **优雅停服**（SIGTERM→SIGKILL 进程组）+ 清登记 |
| 服务已退出 | `is_process_alive(pid)` 假 | 退出跟随、清理登记、返回 False ⇒ rc 1 | 自然返回（进程已退） |
| 目标目录消失 | `os.path.isdir(abs_path)` 假 | 退出跟随（提示端口） | 优雅停服 + 清登记 |
| 日志缺失 | 文件不存在持续 `grace` 秒 | 退出跟随（提示端口） | —（不跟随日志） |
| SIGTERM / SIGHUP | 信号处理器置位 | 退出跟随（服务仍在后台） | 优雅停服 |
| SIGINT | `KeyboardInterrupt` | 退出跟随 + 「still running in background」 | 停服 + 「Service closed」 |

grace 可配置：`hs start --tail-grace <SEC>`（0–3600，默认 30；0 = 异常条件一出现即退出）。
「同一条件必须连续满 grace」⇒ 日志轮转的瞬时缺口不会误杀外壳。

### 3.4 退出码矩阵

| 场景 | 外壳 rc | 服务 | 登记 |
|:--|:--|:--|:--|
| 就绪门失败（端口冲突 / runner 崩） | 1 | 不存在 | 不写 |
| 跟随中服务退出 | 1 | 已退出 | 清理 |
| 父会话/目录消失、收到信号、Ctrl+C | 0 | 仍在后台 | 保留 |
| foreground 父会话消失 | 0 | 已停 | 清理 |

### 3.5 不动的面

- `tail=False`（dashboard / MCP 调用方，CL012 OBS-013）语义与快路径不变。
- 幂等命中、`-p` 校验顺序链、启动锁（CL005 D3）、registry / history 结构不变；
  `Registry.remove` 只在「服务确实已死且 pid 与本条一致」时调用。
- 不新增外部依赖；不新增配置项（grace 走 CLI flag，一次性生效）。

## 4. 落点

| 文件 | 改动 |
|:--|:--|
| `src/http_server_cli/logtail.py` | 新增：`ShellWatch` / `_LogFollower` / `follow_log` / `REASON_*` |
| `src/http_server_cli/server.py` | `START_READY_GRACE` / `READY_MARKER` / `_await_runner_ready` / `_proc_exit_code` / `_read_log_tail`；`start(... tail_grace)`；`_tail_log_shell` / `_foreground_wait`（替换 `tail -f` 与裸 `proc.wait()`） |
| `src/http_server_cli/cli.py` | `hs start --tail-grace <SEC>` + 取值校验（0–3600）+ 帮助文本 |
| `tests/test_cl019_shell_selfheal.py` | 27 例：跟随/轮转/截断（copytruncate）/删除/起步即缺失/父会话/grace 计时/就绪门（含真实 TOCTOU 占端口）/退出码/前台信号/CLI flag |
| `tests/conftest.py` | 单测默认 `START_READY_GRACE=0`（专项用例自行抬高） |
| `scripts/cl019-verify.py` | ops 核查 harness（真机复跑，EXIT 0 = 通过） |

## 5. 判据（验收）

A1 端口被真实占用（预检被绕过）⇒ `hs start -d -p <busy>` rc=1，无 ✅、无登记、无残余 runner。
A2 `hs start -d` 成功 ⇒ 外壳存活且**无任何子进程**（`pgrep -P <外壳pid>` 为空）。
A3 跟随中 `kill -9` runner ⇒ 外壳在 `--tail-grace` 内退出，rc=1，登记清理。
A4 删除日志文件 ⇒ 外壳在 `--tail-grace` 内退出。
A5 `kill <shell-pid>`（SIGTERM）⇒ 外壳退出，服务仍在、无 tail 孤儿。
A6 删除目标目录 ⇒ 外壳在 `--tail-grace` 内退出。
A7 父会话结束（子 shell 立刻退出）⇒ 外壳退出，服务仍在。
A8 `--tail-grace` 越界 ⇒ exit 2；`pytest` 全绿；`port-flag-verify.py` / `port-residual-verify.py` EXIT 0。

复跑：`python3 scripts/cl019-verify.py`（HS_DATA_DIR 沙箱，EXIT 0 = 通过）。

## 6. 转交方复跑建议

script-miner 侧原复现动作（占端口 → `hs start -p 同一端口`；起会话后 `kill -9` 子服务）可直接复跑，
判据从「外壳是否滞留」变为「外壳在 grace 内退出且 `pgrep -P <外壳pid>` 为空」。
