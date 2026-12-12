# -*- coding: utf-8 -*-
"""HTTP-SERVER-CL019：`hs start` 外壳自愈（日志跟随去 tail + 启动就绪门 + 看门狗）。

缺陷来源：script-miner CL496 转交件（3 个 `hs start` 外壳 + 8 条 `tail -f` 空转 29h）。
判据（本文件钉住）：
  D1 端口冲突（预检 TOCTOU）⇒ 启动失败返回 False、不登记、不进日志跟随、不留子进程
  D2 服务退出 / 父会话消失 / 目标目录消失 ⇒ 外壳在 grace 内退出
  D3 日志轮转/删除 ⇒ 跟随感知（切新文件 / 超时退出）
  D4 结构性判据：日志跟随不拉任何子进程（不再有 `tail` 孤儿）
"""

import io
import os
import shutil
import signal
import socket
import threading
import time

import pytest

from http_server_cli import logtail
from http_server_cli.config import Config
from http_server_cli.server import ServerManager, _await_runner_ready


# ── 夹具 ──────────────────────────────────────────────

# 本文件需要真实 runner 子进程与真实时间，故不复用 test_server 的全局 mock；
# 数据目录仍由 tests/conftest.py 的 autouse 夹具隔离（HS 沙箱）。


@pytest.fixture
def site_dir(tmp_path):
    d = tmp_path / 'site'
    d.mkdir()
    (d / 'index.html').write_text('<h1>CL019</h1>', encoding='utf-8')
    return str(d)


def _free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _capture_runners(monkeypatch):
    """捕获本测试内由 server 拉起的 runner Popen（按 argv 精确过滤）。

    注意：不能捕获「所有 Popen」—— `subprocess.run` 内部也走 Popen（lsof / ps），
    抓错对象会导致清理时 kill 了 lsof 而漏掉真正的 runner（曾实测漏杀 13 个）。
    """
    runners = []
    real_popen = __import__('subprocess').Popen

    def _popen(*a, **kw):
        proc = real_popen(*a, **kw)
        argv = a[0] if a else kw.get('args')
        if isinstance(argv, (list, tuple)) and any(
                str(x).endswith('runner.py') for x in argv):
            runners.append(proc)
        return proc

    monkeypatch.setattr('http_server_cli.server.subprocess.Popen', _popen)
    return runners


def _kill_runner(mgr, site_dir):
    """按登记 pid 精确回收 runner 进程组（不 pkill -f）。"""
    entry = mgr.registry.find(path=os.path.realpath(site_dir)) or {}
    pid = entry.get('pid')
    if not pid:
        return
    for sig in (15, 9):
        try:
            os.killpg(os.getpgid(pid), sig)
        except OSError:
            pass
        time.sleep(0.3)


def _run_follow(log_path, *, grace, alive=None, ppid=None, stream=None):
    """在后台线程跑 follow_log，返回 (thread, box)；调用方 join 后读 box['reason']。"""
    box = {}

    def _worker():
        box['reason'] = logtail.follow_log(
            log_path, service_pid=4242, target_dir=None, grace=grace,
            alive=alive or (lambda pid: True), ppid=ppid or (lambda: 111),
            tail_poll=0.02, health_poll=0.02,
            stream=stream if stream is not None else io.StringIO())

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t, box


# ── D4：跟随实现（无子进程、增量、轮转、删除） ────────

class TestLogFollower:

    def test_streams_appended_lines(self, tmp_path):
        log = tmp_path / 's.log'
        log.write_text('line-1\n', encoding='utf-8')
        out = io.StringIO()
        state = {'alive': True}
        t, box = _run_follow(str(log), grace=0.2,
                             alive=lambda pid: state['alive'], stream=out)
        time.sleep(0.15)
        with open(log, 'a', encoding='utf-8') as f:
            f.write('line-2\n')
        time.sleep(0.3)
        state['alive'] = False
        t.join(5)
        assert not t.is_alive()
        assert box['reason'] == logtail.REASON_SERVICE
        assert 'line-2' in out.getvalue()
        assert 'line-1' not in out.getvalue(), '跟随应从文件末尾开始（tail 语义）'

    def test_rotation_switches_to_new_file(self, tmp_path):
        log = tmp_path / 's.log'
        log.write_text('old\n', encoding='utf-8')
        out = io.StringIO()
        state = {'alive': True}
        t, box = _run_follow(str(log), grace=0.2,
                             alive=lambda pid: state['alive'], stream=out)
        time.sleep(0.15)
        # 轮转：原名 → .1，再建同名新文件（logrotate copytruncate 之外的常见姿势）
        os.rename(str(log), str(log) + '.1')
        log.write_text('after-rotate\n', encoding='utf-8')
        time.sleep(0.35)
        state['alive'] = False
        t.join(5)
        assert not t.is_alive()
        assert 'after-rotate' in out.getvalue(), '轮转后须跟到新文件'

    def test_deleted_log_exits_after_grace(self, tmp_path):
        log = tmp_path / 's.log'
        log.write_text('x\n', encoding='utf-8')
        t, box = _run_follow(str(log), grace=0.1)
        time.sleep(0.15)
        os.remove(str(log))
        t.join(5)
        assert not t.is_alive()
        assert box['reason'] == logtail.REASON_LOG

    def test_service_exit_stops_follow(self, tmp_path):
        log = tmp_path / 's.log'
        log.write_text('x\n', encoding='utf-8')
        t, box = _run_follow(str(log), grace=0.0, alive=lambda pid: False)
        t.join(5)
        assert box['reason'] == logtail.REASON_SERVICE

    def test_parent_session_change_stops_follow(self, tmp_path):
        log = tmp_path / 's.log'
        log.write_text('x\n', encoding='utf-8')
        state = {'ppid': 111}
        t, box = _run_follow(str(log), grace=0.0,
                             ppid=lambda: state['ppid'])
        time.sleep(0.15)
        state['ppid'] = 1          # 父会话退出 ⇒ 被 launchd 收养
        t.join(5)
        assert box['reason'] == logtail.REASON_PARENT

    def test_already_orphaned_exits(self, tmp_path):
        """启动即已被 launchd 收养（ppid==1）⇒ 无读者，直接退出。"""
        log = tmp_path / 's.log'
        log.write_text('x\n', encoding='utf-8')
        t, box = _run_follow(str(log), grace=0.0, ppid=lambda: 1)
        t.join(5)
        assert box['reason'] == logtail.REASON_PARENT

    def test_missing_log_at_start_exits_without_traceback(self, tmp_path):
        """日志在进入跟随前已被删/轮转 ⇒ 按「日志缺失」计时退出，不得抛异常。

        旧实现在此裸 open() ⇒ FileNotFoundError 打穿 `hs start`：
        traceback、rc=1、登记遗留 —— 正是 CL496 那类不自愈。
        """
        t, box = _run_follow(str(tmp_path / 'gone.log'), grace=0.1)
        t.join(5)
        assert not t.is_alive()
        assert box.get('reason') == logtail.REASON_LOG

    def test_log_recreated_within_grace_is_followed(self, tmp_path):
        """缺失窗口内日志重建（轮转的常见姿势）⇒ 跟到新文件，不误杀外壳。"""
        log = tmp_path / 's.log'
        out = io.StringIO()
        state = {'alive': True}
        t, box = _run_follow(str(log), grace=1.0,
                             alive=lambda pid: state['alive'], stream=out)
        time.sleep(0.2)
        log.write_text('reborn\n', encoding='utf-8')
        time.sleep(0.4)
        state['alive'] = False
        t.join(5)
        assert not t.is_alive()
        assert box['reason'] == logtail.REASON_SERVICE
        assert 'reborn' in out.getvalue(), '重建后的新文件须从头跟随'

    def test_truncated_log_resumes_from_start(self, tmp_path):
        """copytruncate（inode 不变、长度归零）⇒ 跟随回到文件头，不停摆。"""
        log = tmp_path / 's.log'
        log.write_text('old-content\n', encoding='utf-8')
        out = io.StringIO()
        state = {'alive': True}
        t, box = _run_follow(str(log), grace=0.5,
                             alive=lambda pid: state['alive'], stream=out)
        time.sleep(0.15)
        with open(str(log), 'w', encoding='utf-8') as f:   # 截断后重写（更短）
            f.write('new\n')
        time.sleep(0.4)
        state['alive'] = False
        t.join(5)
        assert not t.is_alive()
        assert 'new' in out.getvalue(), '截断后须从文件头重跟'


class TestShellWatchGrace:

    def test_condition_must_persist_full_grace(self):
        """异常条件未满 grace 不退出；连续满 grace 才退出（防轮转窗口误杀）。"""
        clock = {'t': 0.0}
        alive = {'ok': False}
        w = logtail.ShellWatch(service_pid=1, grace=10.0,
                               alive=lambda pid: alive['ok'],
                               ppid=lambda: 111, clock=lambda: clock['t'])
        assert w.tick() is None            # t=0 开始计时
        clock['t'] = 5.0
        assert w.tick() is None            # 未满 10s
        clock['t'] = 10.0
        assert w.tick() == logtail.REASON_SERVICE

    def test_condition_recovery_resets_timer(self):
        clock = {'t': 0.0}
        alive = {'ok': False}
        w = logtail.ShellWatch(service_pid=1, grace=10.0,
                               alive=lambda pid: alive['ok'],
                               ppid=lambda: 111, clock=lambda: clock['t'])
        assert w.tick() is None
        alive['ok'] = True                 # 条件恢复 ⇒ 重新计时
        clock['t'] = 9.0
        assert w.tick() is None
        alive['ok'] = False
        clock['t'] = 15.0
        assert w.tick() is None            # 新一轮才开始计时
        clock['t'] = 24.9
        assert w.tick() is None            # 9.9s < 10s
        clock['t'] = 25.0
        assert w.tick() == logtail.REASON_SERVICE

    def test_zero_grace_exits_immediately(self):
        w = logtail.ShellWatch(service_pid=1, grace=0.0,
                               alive=lambda pid: False, ppid=lambda: 111)
        assert w.tick() == logtail.REASON_SERVICE

    def test_target_dir_missing(self, tmp_path):
        gone = str(tmp_path / 'nope')
        w = logtail.ShellWatch(service_pid=1, target_dir=gone, grace=0.0,
                               alive=lambda pid: True, ppid=lambda: 111)
        assert w.tick() == logtail.REASON_TARGET

    def test_finished_proc_counts_as_dead_despite_pid_alive(self):
        """SIGKILL 后子进程是僵尸：`kill(pid,0)` 仍成功，须以 proc.poll() 判死并 reap。"""
        w = logtail.ShellWatch(service_pid=1, grace=0.0,
                               alive=lambda pid: True,      # 僵尸仍"活着"
                               ppid=lambda: 111, proc=_FakeProc(rc=-9))
        assert w.tick() == logtail.REASON_SERVICE

    def test_running_proc_is_authoritative(self):
        w = logtail.ShellWatch(service_pid=1, grace=0.0,
                               alive=lambda pid: False, ppid=lambda: 111,
                               proc=_FakeProc(rc=None))
        assert w.tick() is None


# ── D1：启动就绪门（TOCTOU 端口冲突） ──────────────────

class _FakeProc:
    def __init__(self, rc=None):
        self.rc = rc

    def poll(self):
        return self.rc


class TestReadyGate:

    def test_marker_means_ready(self, tmp_path):
        log = tmp_path / 'p.log'
        log.write_text('Starting HTTP server on http://127.0.0.1:9\n', encoding='utf-8')
        ready, rc, detail = _await_runner_ready(_FakeProc(), str(log), grace=1.0)
        assert (ready, rc, detail) == (True, None, [])

    def test_exited_runner_means_failure_with_log_tail(self, tmp_path):
        log = tmp_path / 'p.log'
        log.write_text('Traceback...\nOSError: [Errno 48] Address already in use\n',
                       encoding='utf-8')
        ready, rc, detail = _await_runner_ready(_FakeProc(rc=1), str(log), grace=1.0)
        assert ready is False
        assert rc == 1
        assert any('Errno 48' in ln for ln in detail)

    def test_slow_runner_not_misjudged(self, tmp_path):
        log = tmp_path / 'p.log'
        log.write_text('', encoding='utf-8')
        ready, rc, detail = _await_runner_ready(_FakeProc(), str(log), grace=0.2)
        assert (ready, rc, detail) == (True, None, [])

    def test_zero_grace_skips_gate(self, tmp_path):
        assert _await_runner_ready(_FakeProc(rc=9), str(tmp_path / 'x.log'),
                                   grace=0) == (True, None, [])

    def test_port_conflict_start_fails_without_shell_or_registry(
            self, monkeypatch, site_dir):
        """真实 TOCTOU：预检漏判 + runner bind 失败 ⇒ False、无 ✅、无登记、无残余进程。"""
        monkeypatch.setattr('http_server_cli.server.START_READY_GRACE', 5.0)
        monkeypatch.setattr('http_server_cli.server.is_port_in_use', lambda p: False)
        monkeypatch.setattr('http_server_cli.registry.is_port_in_use', lambda p: False)
        Config().set_domain('127.0.0.1')          # runner 绑点确定化
        port = _free_port()
        holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        holder.bind(('127.0.0.1', port))
        holder.listen(1)
        runners = _capture_runners(monkeypatch)
        mgr = ServerManager()
        try:
            ok = mgr.start(path=site_dir, port=port, daemon=True)
        finally:
            holder.close()
        assert ok is False, 'runner 未绑上端口 ⇒ 必须失败（不得假成功）'
        assert runners and all(p.poll() is not None for p in runners), \
            '失败的 runner 不得残留'
        assert mgr.registry.find(path=os.path.realpath(site_dir)) is None, '不得登记'

    def test_ready_real_runner_starts_and_tails(self, monkeypatch, site_dir):
        """反向判据：真实 runner 正常绑定时就绪门放行（不误判失败）。"""
        monkeypatch.setattr('http_server_cli.server.START_READY_GRACE', 5.0)
        Config().set_domain('127.0.0.1')
        port = _free_port()
        mgr = ServerManager()
        _capture_runners(monkeypatch)
        try:
            assert mgr.start(path=site_dir, port=port, daemon=True, tail=False) is True
            entry = mgr.registry.find(path=os.path.realpath(site_dir))
            assert entry and entry['port'] == port
        finally:
            _kill_runner(mgr, site_dir)
            mgr.registry.remove(path=os.path.realpath(site_dir))


# ── D2：外壳退出路径（daemon 跟随） ────────────────────

class TestShellExitPaths:

    def test_service_exit_cleans_registry(self, monkeypatch, site_dir):
        monkeypatch.setattr('http_server_cli.server.logtail.follow_log',
                            lambda *a, **kw: logtail.REASON_SERVICE)
        mgr = ServerManager()
        path = os.path.realpath(site_dir)
        mgr.registry.add(port=18555, path=path, pid=99999, domain='localhost',
                         daemon=True, started_at='2026-12-12T00:00:00')
        ok = mgr._tail_log_shell(log_path=os.path.join(site_dir, 'x.log'),
                                 service_pid=99999, abs_path=path, port=18555,
                                 domain='localhost', grace=0)
        assert ok is False, '服务退出 ⇒ 外壳 rc=1'
        assert mgr.registry.find(port=18555) is None, '服务退出 ⇒ 登记须一并清理'

    def test_grace_flag_passed_through(self, monkeypatch, site_dir):
        seen = {}

        def _fake(log_path, **kw):
            seen.update(kw)
            return logtail.REASON_INTERRUPT

        monkeypatch.setattr('http_server_cli.server.logtail.follow_log', _fake)
        monkeypatch.setattr('http_server_cli.server.subprocess.Popen',
                            lambda *a, **kw: _MagicProc())
        monkeypatch.setattr('http_server_cli.server.is_port_in_use', lambda p: False)
        mgr = ServerManager()
        mgr.start(path=site_dir, port=_free_port(), daemon=True, tail_grace=0)
        assert seen['grace'] == 0

    def test_foreground_stops_service_when_session_gone(self, monkeypatch, site_dir):
        """前台模式：父会话消失 ⇒ 停服 + 清登记（旧实现无限 wait）。"""
        killed = []
        monkeypatch.setattr('http_server_cli.server._terminate_runner',
                            lambda pid: (killed.append(pid), True)[1])
        mgr = ServerManager()
        path = os.path.realpath(site_dir)
        mgr.registry.add(port=18556, path=path, pid=99999, domain='localhost',
                         foreground=True, started_at='2026-12-12T00:00:00')

        class _Watch:
            def __init__(self, **kw):
                self.kw = kw

            def tick(self):
                return logtail.REASON_PARENT

        monkeypatch.setattr('http_server_cli.server.logtail.ShellWatch', _Watch)
        assert mgr._foreground_wait(proc=_MagicProc(), abs_path=path, port=18556,
                                    grace=0) is True
        assert killed == [99999]
        assert mgr.registry.find(port=18556) is None

    def test_foreground_sigterm_stops_service(self, monkeypatch, site_dir):
        """前台外壳收到 SIGTERM ⇒ 优雅停服 + 清登记。

        runner 是独立会话：外壳若按默认处理被直接杀掉，服务就成了无人管的孤儿
        （设计 §3.3 要求前台信号同样走停服路径）。此处拦下 signal.signal 取到
        注册的处理器再触发，避免测试进程真收信号。
        """
        killed = []
        monkeypatch.setattr('http_server_cli.server._terminate_runner',
                            lambda pid: (killed.append(pid), True)[1])
        handlers = {}
        monkeypatch.setattr('http_server_cli.server.signal.signal',
                            lambda sig, h: handlers.__setitem__(sig, h))
        monkeypatch.setattr('http_server_cli.server.signal.getsignal',
                            lambda sig: signal.SIG_DFL)
        mgr = ServerManager()
        path = os.path.realpath(site_dir)
        mgr.registry.add(port=18557, path=path, pid=99999, domain='localhost',
                         foreground=True, started_at='2026-12-12T00:00:00')
        timer = threading.Timer(
            0.1, lambda: handlers[signal.SIGTERM](signal.SIGTERM, None))
        timer.start()
        try:
            assert mgr._foreground_wait(proc=_MagicProc(), abs_path=path,
                                        port=18557, grace=0) is True
        finally:
            timer.cancel()
        assert signal.SIGTERM in handlers, '前台须安装 SIGTERM 处理器'
        assert killed == [99999], '前台收到 SIGTERM 须停掉 runner'
        assert mgr.registry.find(port=18557) is None, '停服后须清登记'


class _MagicProc:
    pid = 99999

    def poll(self):
        return None


# ── CLI 面：--tail-grace ──────────────────────────────

class TestTailGraceFlag:

    def test_invalid_value_exit2(self, monkeypatch, capsys):
        from http_server_cli.cli import _cmd_start

        class _Mgr:
            def start(self, **kw):
                raise AssertionError('参数非法时不得启动')

        with pytest.raises(SystemExit) as exc:
            _cmd_start(_Mgr(), ['--tail-grace', '-1'])
        assert exc.value.code == 2
        assert '--tail-grace' in capsys.readouterr().err

    def test_value_forwarded(self):
        from http_server_cli.cli import _cmd_start

        seen = {}

        class _Mgr:
            def start(self, **kw):
                seen.update(kw)
                return True

        _cmd_start(_Mgr(), ['.', '--tail-grace', '5'])
        assert seen['tail_grace'] == 5.0
