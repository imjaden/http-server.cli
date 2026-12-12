#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTTP-SERVER-CL019 ops 核查 harness —— `hs start` 外壳自愈（设计 §5 A1–A8）。

用法：python3 scripts/cl019-verify.py
产物：stdout 逐条 PASS/FAIL；EXIT 0 = 全部通过（任一条 FAIL ⇒ exit 1）。
安全：全程 `HS_DATA_DIR` 沙箱（临时目录），不读写真实 ~/.http-server.cli；
      只用临时目录 + 临时端口；结束时按 PID 精确清理本次起的服务与目录。

判据来源：documents/http-server-cl019-daemon-shell-selfheal-design-v1.0-20261212.md §5
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

DATA_DIR = tempfile.mkdtemp(prefix='hs-cl019-data-')
WORK_DIR = tempfile.mkdtemp(prefix='hs-cl019-work-')
REG_PATH = os.path.join(DATA_DIR, 'registry.json')
LOG_DIR = os.path.join(DATA_DIR, 'logs')
ENV = dict(os.environ)
ENV['HS_DATA_DIR'] = DATA_DIR
ENV['PYTHONPATH'] = os.path.join(ROOT, 'src') + os.pathsep + ENV.get('PYTHONPATH', '')

GRACE = 1.0          # 本次核查统一 grace（秒）
GRACE_SLACK = 4.0    # 退出等待余量
RESULTS = []
STARTED_SHELLS = []
STARTED_SERVICES = []


# ── 基础设施 ────────────────────────────────────────────

def check(aid, ok, detail):
    RESULTS.append({'id': aid, 'ok': bool(ok), 'detail': detail})
    print('[%s] %s %s' % ('PASS' if ok else 'FAIL', aid, detail), flush=True)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def demo(name):
    d = os.path.join(WORK_DIR, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'index.html'), 'w', encoding='utf-8') as f:
        f.write('<h1>%s</h1>' % name)
    return os.path.realpath(d)


def cli(args, timeout=60, cwd=None):
    return subprocess.run([PY, '-m', 'http_server_cli'] + args, env=ENV,
                          capture_output=True, text=True, timeout=timeout,
                          cwd=cwd or WORK_DIR)


def spawn_shell(site, port, grace=GRACE):
    """后台起 `hs <site> -d`（外壳进程自身），返回 (popen, stdout/stderr 文件句柄)。"""
    out = open(os.path.join(WORK_DIR, 'shell-%s.out' % port), 'w+')
    err = open(os.path.join(WORK_DIR, 'shell-%s.err' % port), 'w+')
    p = subprocess.Popen([PY, '-m', 'http_server_cli', site, '-d',
                          '-p', str(port), '--tail-grace', str(grace)],
                         env=ENV, cwd=WORK_DIR, stdout=out, stderr=err,
                         start_new_session=True)
    STARTED_SHELLS.append(p)
    return p, out, err


def wait_exit(p, timeout):
    try:
        return p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def wait_http(port, timeout=10.0):
    deadline = time.time() + timeout
    url = 'http://localhost:%d/' % port
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.15)
    return False


def http_ok(port):
    try:
        with urllib.request.urlopen('http://localhost:%d/' % port, timeout=1) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def registry():
    try:
        with open(REG_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get('servers') or data.get('entries') or []
    return data


def registry_entry(port):
    for e in registry():
        if e.get('port') == port:
            return e
    return None


def children(pid):
    """外壳的直接子进程 PID 列表。"""
    p = subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True)
    return [x for x in p.stdout.split() if x.strip()]


def child_tails(pid):
    """外壳子进程中带 `tail` 的（CL019 判据：必须为空 —— 跟随在进程内实现）。"""
    hits = []
    for c in children(pid):
        cmd = subprocess.run(['ps', '-o', 'command=', '-p', str(c)],
                             capture_output=True, text=True).stdout
        if 'tail' in cmd:
            hits.append((c, cmd.strip()))
    return hits


def stop_service(port):
    cli(['kill', str(port), '--json'], timeout=30)


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


# ── A1 端口冲突（真 TOCTOU：预检被绕过）─────────────────

def a1_port_conflict():
    """预检只认 LISTEN 集合；用「已 bind 但未 listen」的持有者让预检失明，
    而 runner 的 bind 仍会撞 Errno 48 —— 这就复刻了 CL496 里那条
    `OSError: [Errno 48] Address already in use` 的真实路径。"""
    site = demo('a1')
    port = free_port()
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.bind(('127.0.0.1', port))          # 故意不 listen ⇒ lsof LISTEN 为空
    try:
        r = cli([site, '-d', '-p', str(port), '--tail-grace', str(GRACE)])
    finally:
        holder.close()
    err = r.stderr or ''
    ok = (r.returncode == 1
          and '✅' not in r.stdout
          and registry_entry(port) is None
          and '启动失败' in err
          and 'Traceback' not in err)
    check('A1', ok, 'rc=%s 无✅=%s 无登记=%s 就绪门报错=%s stderr=%r'
          % (r.returncode, '✅' not in r.stdout, registry_entry(port) is None,
             '启动失败' in err, err.strip().splitlines()[:1]))


# ── A2 外壳无子进程 / A5 SIGTERM 外壳 ──────────────────

def wait_marker(err_fh, timeout=10.0, marker='Press Ctrl+C'):
    """等外壳进入日志跟随（该 marker 只在跟随开始后打印）⇒ 信号不会打在启动窗口上。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        err_fh.flush()
        err_fh.seek(0)
        if marker in err_fh.read():
            return True
        time.sleep(0.1)
    return False


def a2_a5_shell_has_no_child_and_term_exits():
    site = demo('a2')
    port = free_port()
    shell, out, err = spawn_shell(site, port)
    try:
        up = wait_http(port)
        following = wait_marker(err)                  # 已被看门狗接管，再测信号
        tails = child_tails(shell.pid)
        # 服务应正在跑，外壳无 tail 子进程（结构性判据：跟随在进程内实现）
        check('A2', up and following and not tails,
              'HTTP200=%s 已进入跟随=%s tail 子进程=%s（期望空）'
              % (up, following, tails or '[]'))
        # A5：SIGTERM 外壳 ⇒ 外壳优雅退出（rc=0）、服务仍在
        shell.terminate()
        rc = wait_exit(shell, GRACE_SLACK * 3)
        still = http_ok(port)
        err.flush()
        err.seek(0)
        err_text = err.read()
        check('A5', rc == 0 and still and 'Traceback' not in err_text,
              '外壳 rc=%s（期望 0）服务仍在=%s 有终止提示=%s'
              % (rc, still, '收到终止信号' in err_text))
    finally:
        stop_service(port)


# ── A3 服务被杀 ⇒ 外壳退出 + 清登记 ────────────────────

def a3_service_killed_shell_exits():
    site = demo('a3')
    port = free_port()
    shell, out, err = spawn_shell(site, port)
    ok_http = wait_http(port)
    entry = {}
    deadline = time.time() + 5.0          # 登记写入略晚于 HTTP 可达，轮询等它
    while time.time() < deadline:
        entry = registry_entry(port) or {}
        if entry.get('pid'):
            break
        time.sleep(0.1)
    runner_pid = entry.get('pid')
    if runner_pid:
        try:
            os.kill(int(runner_pid), 9)
        except OSError:
            pass
    rc = wait_exit(shell, GRACE_SLACK * 3)
    time.sleep(0.5)
    check('A3', bool(ok_http and runner_pid) and rc == 1
          and registry_entry(port) is None,
          'runner_pid=%s 外壳 rc=%s（期望 1）登记已清=%s'
          % (runner_pid, rc, registry_entry(port) is None))


# ── A4 日志被删 ⇒ 外壳退出 ─────────────────────────────

def a4_log_removed_shell_exits():
    site = demo('a4')
    port = free_port()
    shell, out, err = spawn_shell(site, port)
    try:
        wait_http(port)
        wait_marker(err)
        log = os.path.join(LOG_DIR, '%s.log' % port)
        if os.path.exists(log):
            os.remove(log)
        rc = wait_exit(shell, GRACE_SLACK * 3)
        err.flush()
        err.seek(0)
        err_text = err.read()
        # 日志消失是「服务仍在、外壳无读者」⇒ 干净退出 rc=0，不得打 traceback
        check('A4', rc == 0 and 'Traceback' not in err_text and http_ok(port),
              '日志删除后外壳 rc=%s（期望 0）无 traceback=%s 服务仍在=%s'
              % (rc, 'Traceback' not in err_text, http_ok(port)))
    finally:
        stop_service(port)


# ── A6 目标目录消失 ⇒ 外壳退出 ─────────────────────────

def a6_target_gone_shell_exits():
    site = demo('a6')
    port = free_port()
    shell, out, err = spawn_shell(site, port)
    try:
        wait_http(port)
        wait_marker(err)
        shutil.rmtree(site, ignore_errors=True)
        rc = wait_exit(shell, GRACE_SLACK * 3)
        err.flush()
        err.seek(0)
        check('A6', rc == 0 and 'Traceback' not in err.read(),
              '目录删除后外壳 rc=%s（期望 0，服务仍在后台）' % rc)
    finally:
        stop_service(port)


# ── A7 父会话结束 ⇒ 外壳退出、服务仍在 ─────────────────

def a7_parent_session_gone():
    site = demo('a7')
    port = free_port()
    script = os.path.join(WORK_DIR, 'a7-launch.sh')
    with open(script, 'w', encoding='utf-8') as f:
        f.write('cd %s || exit 1\n' % WORK_DIR)
        f.write('%s -m http_server_cli %s -d -p %s --tail-grace %s '
                '> /dev/null 2>&1 &\necho $!\n' % (PY, site, port, GRACE))
    r = subprocess.run(['bash', script], env=ENV, capture_output=True,
                       text=True, timeout=30)
    shell_pid = int((r.stdout or '').strip().split()[0]) if r.stdout.strip() else 0
    exited = False
    if shell_pid:
        deadline = time.time() + GRACE_SLACK * 3
        while time.time() < deadline:
            if not alive(shell_pid):
                exited = True
                break
            time.sleep(0.2)
    still = http_ok(port)
    try:
        check('A7', bool(shell_pid) and exited and still,
              '外壳 pid=%s 已退出=%s 服务仍在=%s' % (shell_pid, exited, still))
    finally:
        stop_service(port)


# ── A8 用法面：--tail-grace 越界 ⇒ exit 2 ──────────────

def a8_tail_grace_bounds():
    r = cli(['.', '--tail-grace', '-1'])
    ok = r.returncode == 2 and '--tail-grace' in (r.stderr or '')
    check('A8', ok, 'rc=%s stderr 含 --tail-grace=%s'
          % (r.returncode, '--tail-grace' in (r.stderr or '')))


# ── 主流程 ─────────────────────────────────────────────

def main():
    print('HTTP-SERVER-CL019 外壳自愈核查 · data=%s' % DATA_DIR, flush=True)
    try:
        a1_port_conflict()
        a2_a5_shell_has_no_child_and_term_exits()
        a3_service_killed_shell_exits()
        a4_log_removed_shell_exits()
        a6_target_gone_shell_exits()
        a7_parent_session_gone()
        a8_tail_grace_bounds()
    finally:
        for p in STARTED_SHELLS:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
        # 清理沙箱里仍活着的服务（按登记 pid 精确 kill，不用 pkill -f）
        for e in registry():
            pid = e.get('pid')
            try:
                if pid and alive(pid):
                    os.kill(int(pid), 15)
            except OSError:
                pass
        shutil.rmtree(WORK_DIR, ignore_errors=True)
        shutil.rmtree(DATA_DIR, ignore_errors=True)

    failed = [x for x in RESULTS if not x['ok']]
    print('\n结果: %d/%d PASS' % (len(RESULTS) - len(failed), len(RESULTS)), flush=True)
    if failed:
        for x in failed:
            print('  ✗ %s %s' % (x['id'], x['detail']), flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
