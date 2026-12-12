# -*- coding: utf-8 -*-
"""daemon 外壳日志跟随 + 自愈看门狗（HTTP-SERVER-CL019）。

旧实现（≤ 1.7.1）用 `subprocess.run(['tail', '-f', log])` 前台跟随日志，存在三类
不自愈缺陷（script-miner CL496 转交实测：3 个 `hs start` 外壳 + 8 条 `tail -f`
空转约 29 小时）：

  1. 端口冲突（预检存在 TOCTOU，runner 绑不上端口即崩）时外壳已打印 ✅ 并登记，
     随后仍进入 tail；服务早已不在，外壳靠 tail 子进程存活。
  2. 父会话 / 目标目录消失后，外壳已无人消费输出，却不退出。
  3. `tail -f` 只跟 inode：日志被轮转或删除后永远等不回来，也不感知服务已死。

本模块的替代口径（零外部依赖、**零子进程**）：

  · 自有跟随 `_LogFollower`：按字节增量读取；inode 变化（轮转）或同名文件重建时
    自动切到新文件（≈ `tail -F`）。没有 tail 子进程 ⇒ 结构上不可能残留 tail 孤儿。
  · 看门狗 `ShellWatch`：每 `health_poll` 秒评估 服务进程存活 / 目标目录存在 /
    父会话未变（`os.getppid()` 变化即视为父会话已退出）；异常条件持续超过
    `grace` 秒即返回原因，由调用方退出外壳并给文案。

调用方：`server.ServerManager._start_locked`（`-d` 前台 tail）与 foreground 等待。
"""

import codecs
import os
import signal
import sys
import time

from http_server_cli.utils import is_process_alive

# ── 退出原因（调用方据此出文案与退出码） ──────────────
REASON_SERVICE = 'service-exited'
REASON_TARGET = 'target-gone'
REASON_LOG = 'log-gone'
REASON_PARENT = 'parent-exited'
REASON_SIGNAL = 'signal'
REASON_INTERRUPT = 'interrupt'
REASON_OUTPUT = 'output-closed'

DEFAULT_GRACE = 30.0    # 异常条件容忍秒数（`--tail-grace` 覆盖；0 = 立即退出）
TAIL_POLL = 0.2         # 日志增量轮询间隔（秒）
HEALTH_POLL = 1.0       # 看门狗评估间隔（秒）


class ShellWatch:
    """外壳自愈判据：服务存活 / 目标目录 / 父会话。

    `tick()` 每轮返回「需退出的原因」或 None；同一异常条件持续满 `grace` 秒才退出，
    条件消失则重新计时（防日志轮转窗口内的瞬时抖动误杀外壳）。
    """

    def __init__(self, *, service_pid, target_dir=None, grace=DEFAULT_GRACE,
                 alive=is_process_alive, ppid=os.getppid, clock=time.monotonic,
                 proc=None):
        self.service_pid = service_pid
        self.target_dir = target_dir
        self.grace = max(0.0, float(grace))
        self._alive = alive
        self._ppid = ppid
        self._clock = clock
        self._proc = proc          # 本进程的子进程（Popen）：用它回收僵尸并取真实退出码
        self.parent_pid = ppid()
        self._cond = None
        self._since = None

    def _service_alive(self) -> bool:
        """服务存活判定。

        有 `proc` 时以 `proc.poll()` 为准：SIGKILL 后子进程会变成**僵尸**，
        此时 `os.kill(pid, 0)` 仍返回成功 ⇒ 单看 alive(pid) 会永远以为服务还在；
        `poll()` 顺带 reap，返回退出码即真死。
        """
        if self._proc is not None:
            try:
                if isinstance(self._proc.poll(), int):
                    return False
            except Exception:
                pass
            return True
        return bool(self._alive(self.service_pid))

    def condition(self):
        """当前异常条件（优先级：父会话 > 服务 > 目标目录），无异常返回 None。"""
        try:
            current = self._ppid()
        except OSError:
            return REASON_PARENT
        # ppid 变化或被 launchd/init 收养（ppid==1）⇒ 原父会话已结束（无读者）
        if current == 1 or current != self.parent_pid:
            return REASON_PARENT
        if not self._service_alive():
            return REASON_SERVICE
        if self.target_dir and not os.path.isdir(self.target_dir):
            return REASON_TARGET
        return None

    def tick(self):
        cond = self.condition()
        now = self._clock()
        if cond is None:
            self._cond, self._since = None, None
            return None
        if cond != self._cond:
            self._cond, self._since = cond, now
        if now - self._since >= self.grace:
            return cond
        return None


class _LogFollower:
    """增量跟随单个日志文件（≈ `tail -F`，但进程内实现、无子进程）。"""

    def __init__(self, log_path, stream):
        self.log_path = log_path
        self.stream = stream
        self._fh = None
        self._decoder = codecs.getincrementaldecoder('utf-8')('replace')

    def _reset_decoder(self):
        """换文件后丢弃上一条流里可能残留的半截多字节字符。"""
        self._decoder = codecs.getincrementaldecoder('utf-8')('replace')

    def _open(self, at_end: bool) -> bool:
        """打开同名文件；不存在不抛错（由调用方按「日志缺失」口径计时）。

        旧实现在此裸 `open()`：日志在启动窗口内被删/轮转 ⇒ FileNotFoundError
        直接打穿 `hs start`（traceback + rc=1 + 登记遗留），正是 CL496 那类不自愈。
        """
        self.close()
        try:
            fh = open(self.log_path, 'rb')
        except OSError:
            return False
        self._fh = fh
        self._reset_decoder()
        if at_end:
            try:
                fh.seek(0, os.SEEK_END)
            except OSError:
                pass
        return True

    def open_at_end(self):
        """从文件末尾开始跟随（`tail` 语义）；文件暂缺失 ⇒ False，等重建。"""
        return self._open(at_end=True)

    def reopen(self):
        """切到当前同名文件（轮转/重建后从文件头读）。"""
        return self._open(at_end=False)

    def close(self):
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None

    def drained(self) -> bool:
        """读出新增内容并写到 stream；返回是否写了内容。

        截断（logrotate `copytruncate`：inode 不变、长度归零）时文件位置会停在
        EOF 之后，永远读不到新内容；检测到 `size < 位置` 即回到文件头重跟。
        """
        if self._fh is None:
            return False
        try:
            if self._fh.tell() > os.fstat(self._fh.fileno()).st_size:
                self._fh.seek(0)
                self._reset_decoder()
        except OSError:
            pass
        try:
            chunk = self._fh.read()
        except OSError:
            return False
        if not chunk:
            return False
        text = self._decoder.decode(chunk)
        if text:
            self.stream.write(text)
            self.stream.flush()
        return bool(text)

    def inode(self):
        if self._fh is None:
            return None
        try:
            return os.fstat(self._fh.fileno()).st_ino
        except OSError:
            return None

    def rotated(self) -> bool:
        """路径上的文件是否已不是我们持有的那个 inode。"""
        try:
            return self.inode() != os.stat(self.log_path).st_ino
        except OSError:
            return False


def follow_log(log_path, *, service_pid, target_dir=None, grace=DEFAULT_GRACE,
               alive=is_process_alive, ppid=os.getppid, clock=time.monotonic,
               tail_poll=TAIL_POLL, health_poll=HEALTH_POLL, stream=None,
               proc=None) -> str:
    """前台跟随日志直到「应退出」，返回 REASON_* 之一。

    退出条件：
      · 服务进程消失 / 目标目录消失 / 父会话变化（各自超过 grace 秒）
      · 日志文件被删除且超过 grace 秒未重建
      · 收到 SIGTERM / SIGHUP（外壳被 kill 或终端挂断）
      · Ctrl+C（SIGINT → KeyboardInterrupt）
      · 输出端已关闭（BrokenPipe）
    """
    stream = stream if stream is not None else sys.stdout
    watch = ShellWatch(service_pid=service_pid, target_dir=target_dir,
                       grace=grace, alive=alive, ppid=ppid, clock=clock,
                       proc=proc)
    follower = _LogFollower(log_path, stream)
    missing_since = None
    stop = {'sig': None}

    def _on_signal(signum, _frame):
        stop['sig'] = signum

    prev = {}
    for sig in (signal.SIGTERM, signal.SIGHUP):
        try:
            prev[sig] = signal.getsignal(sig)
            signal.signal(sig, _on_signal)
        except (ValueError, OSError, RuntimeError, AttributeError):
            prev.pop(sig, None)
    try:
        follower.open_at_end()
        next_health = clock()
        while True:
            if stop['sig'] is not None:
                return REASON_SIGNAL
            try:
                follower.drained()
            except (BrokenPipeError, OSError):
                return REASON_OUTPUT
            now = clock()
            # 轮转/重建：inode 变化 ⇒ 跟到新文件（≈ tail -F）
            if follower.rotated():
                try:
                    follower.reopen()
                except OSError:
                    follower.close()
            # 日志缺失：等重建（轮转窗口），连续缺失超过 grace 才退出
            if os.path.exists(log_path):
                missing_since = None
            elif missing_since is None:
                missing_since = now
            elif now - missing_since >= watch.grace:
                return REASON_LOG
            if now >= next_health:
                next_health = now + health_poll
                reason = watch.tick()
                if reason:
                    return reason
            time.sleep(tail_poll)
    except KeyboardInterrupt:
        return REASON_INTERRUPT
    finally:
        follower.close()
        for sig, handler in prev.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError, RuntimeError):
                pass
