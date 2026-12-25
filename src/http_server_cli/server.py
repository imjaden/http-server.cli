# -*- coding: utf-8 -*-
"""
服务管理核心：启动/停止/列表/状态。
"""

import os
import re
import signal
import subprocess
import sys
import time
import webbrowser
from urllib.parse import quote

from http_server_cli import logtail
from http_server_cli.config import Config
from http_server_cli.history import HistoryStore
from http_server_cli.registry import Registry, select_display_entries
from http_server_cli.utils import (
    eprint,
    print_msg,
    format_path,
    is_port_in_use,
    find_available_port,
    is_process_alive,
    get_process_info,
    get_pid_by_lsof,
    resolve_path,
    LOG_DIR,
    MAX_PORT,
    SCRIPT_DIR,
    get_process_stats,
    format_duration,
    json_output,
    timestamp,
    acquire_start_lock,
    release_start_lock,
    lock_path,
    LOCK_POLL,
    LOCK_WAIT,
)

from typing import Optional

# ── CLI 用法错误（退出码 2） ──────────────────────────


class UsageError(Exception):
    """参数取值非法（如端口越界）——由 CLI 层转换为 exit 2（D4 / D9e）。"""


# 内置服务保留端口（D2 / D16：占用与空闲两种措辞）
RESERVED_PORTS = {8180: 'dashboard', 8181: 'mcp'}


def describe_port_occupant(registry: Registry, port: int) -> str:
    """端口占用者描述：'PID 1234 / ~/path'、'PID 1234' 或 '未知服务'（D1 / A3 文案口径）。"""
    entry = registry.find(port=port)
    if entry:
        pid, path = entry.get('pid'), entry.get('path')
        if pid and path:
            return f'PID {pid} / {format_path(path)}'
        if pid:
            return f'PID {pid}'
        if path:
            return format_path(path)
    pids = get_pid_by_lsof(port)
    if pids:
        return 'PID ' + '/'.join(str(p) for p in pids[:2])
    return '未知服务'


# ── stale 判定：启动宽限与归属校验（HTTP-SERVER-CL004 D4/D5/R-4/R-6/R-7） ──

START_GRACE_INTERVAL = 0.2   # 宽限轮询间隔（秒）
START_GRACE_ATTEMPTS = 5     # 宽限轮询次数（总上限 ≤ 1.0s）

# ── 启动就绪确认（HTTP-SERVER-CL019 D1） ──
# 预检（顺序链第 3 步）与 runner 真正 bind 之间存在 TOCTOU 窗口；runner 绑不上端口
# 会立即崩，但旧实现照样打印 ✅ + 登记 + 进 tail ⇒ 「外壳僵死 + 假成功」。
# 就绪判据：runner 在 HTTPServer(...) 构造成功后才打印 READY_MARKER；
# 窗口内进程退出 ⇒ 判定启动失败（不进 tail、不登记、退出码 1）。
START_READY_GRACE = 2.0
READY_MARKER = 'Starting HTTP server on'
READY_POLL = 0.05


def _proc_exit_code(proc):
    """真实退出码（int）；未退出（None）或 mock 对象 ⇒ None。"""
    try:
        rc = proc.poll()
    except Exception:
        return None
    return rc if isinstance(rc, int) else None


def _read_log_tail(log_path, limit: int = 5) -> list:
    """日志末尾若干非空行（失败返回空列表）。"""
    try:
        with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
            lines = [ln.rstrip() for ln in f.read().splitlines() if ln.strip()]
    except OSError:
        return []
    return lines[-limit:]


def _await_runner_ready(proc, log_path, grace: Optional[float] = None):
    """等 runner 就绪：返回 (ready, exit_code, detail_lines)。

    · 日志出现 READY_MARKER ⇒ ready=True（绑成功）
    · 窗口内进程退出     ⇒ ready=False + 退出码 + 日志末行（端口冲突等根因）
    · 窗口到期进程仍在   ⇒ ready=True（慢机/受 mock，不误判失败）
    · grace <= 0         ⇒ 不做确认（测试快径）
    """
    grace = START_READY_GRACE if grace is None else grace
    if grace <= 0:
        return True, None, []
    deadline = time.monotonic() + grace
    while True:
        try:
            with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                if READY_MARKER in f.read():
                    return True, None, []
        except OSError:
            pass
        rc = _proc_exit_code(proc)
        if rc is not None:
            return False, rc, _read_log_tail(log_path)
        if time.monotonic() >= deadline:
            return True, None, []
        time.sleep(READY_POLL)


def _is_our_runner(pid, abs_path) -> bool:
    """归属校验：进程命令行是否属于该目录的本工具 runner（防 pid 复用误杀）。

    与设计 §8 归属规则**同口径的 token 精确匹配**（F-4）：
    命令行按空白切分后，(1) 存在 token 其 basename == 'runner.py'；
    (2) 存在 token 与 abs_path **完全相等**（列表成员判定，非子串 `in`）。
    """
    info = get_process_info(pid)
    if not info:
        return False
    parts = (info.get('command') or '').split()
    return (any(os.path.basename(t) == 'runner.py' for t in parts)
            and abs_path in parts)


def _terminate_runner(pid) -> bool:
    """终止本工具服务的进程组（R-4：对齐 kill() 语义 SIGTERM → 0.5s → SIGKILL）。"""
    try:
        pgid = os.getpgid(pid)
        os.killpg(pgid, signal.SIGTERM)
        time.sleep(0.5)
        if is_process_alive(pid):
            os.killpg(pgid, signal.SIGKILL)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False

# ── index_page 校验 ──────────────────────────────────

# raw string 中 \u4e00 原样传给 re 引擎，re 支持 \uXXXX Unicode 转义
# 允许 / 用于子目录路径（如 skills-ref/hermes-skills.html）
_INDEX_RE = re.compile(r'^[a-zA-Z0-9\u4e00-\u9fff][a-zA-Z0-9\u4e00-\u9fff._/-]*$')


def _validate_index_page(name: str) -> Optional[str]:
    """校验 index_page 路径。返回错误消息或 None。

    允许: ASCII 字母数字 + 中文 + . _ - /（子目录）
    拒绝: 空字符串、绝对路径（以 / 开头）、含 .. 或 \\
    """
    if not name:
        return 'index_page cannot be empty'
    if name.startswith('/'):
        return f'index_page cannot be an absolute path: {name}'
    if '..' in name or '\\' in name:
        return f'index_page contains invalid path characters: {name}'
    if not _INDEX_RE.match(name):
        return f'index_page contains invalid characters: {name}'
    return None


def _build_url(domain: str, port: int, index_page: Optional[str] = None) -> str:
    """构建完整 URL。默认 index.html 不追加后缀，其他 index_page 经 URL 编码后追加。"""
    url = f'http://{domain}:{port}'
    if index_page and index_page != 'index.html':
        url += f'/{quote(index_page, safe="/")}'
    return url


class ServerManager:
    """HTTP 服务全生命周期管理。"""

    def __init__(self) -> None:
        self.config = Config()
        self.registry = Registry()

    # ── start ──────────────────────────────────────────

    def start(self, path: Optional[str] = None, open_browser: bool = False,
              daemon: bool = False, foreground: bool = False, json: bool = False,
              url_only: bool = False, index_page: Optional[str] = None,
              port: Optional[int] = None, inject_svc_state: bool = False,
              tail: bool = True, tail_grace: Optional[float] = None,
              cmd: str = '') -> Optional[bool]:
        """
        启动 HTTP 服务。

        `tail=False` 时 `daemon` 模式**不**进入日志跟随（供 dashboard 等无终端调用方使用，
        CL012 OBS-013：否则单线程 HTTPServer 的请求处理线程被永久阻塞）。

        `tail_grace`：外壳自愈容忍秒数（CL019；0 = 异常条件一出现即退出，
        默认 `logtail.DEFAULT_GRACE`）。

        `cmd`（CL021）：启动来源命令行（写入 history 记录的 `cmd` 字段，缺省空串）。
        CLI 侧传归一化的 `hs start …`；非 CLI 调用方（dashboard 重启等）传来源串。

        返回值契约（D14）：True = 成功（含幂等命中 / JSON / URL / daemon 各模式）；
                            False = 运行期失败（CLI 层据此 exit 1）；端口越界抛 UsageError（CLI 层 exit 2）。

        执行顺序链（CL003 §4.1：顺序即语义，不可重排）：
        1. 路径存在性检查 → 不存在即失败
        2. registry 中该路径是否已注册且存活 → 是则幂等返回既有端口（忽略 port 参数）
        3. port 参数校验：区间(1024-65535) → 保留端口(8180/8181) → 占用（fail-closed，不漂移）
           未给 port 时保持 config.port 递增查找
        4. 启动 python3 -m http.server 后台进程
        5. 写入 registry / history
        6. 可选打开浏览器
        7. daemon 模式：前台 tail -f 日志，Ctrl+C 仅停止日志查看
        8. foreground 模式：前台运行服务，Ctrl+C 终止服务进程
        """
        abs_path, index_page, ok = self._prepare_start_target(
            path, index_page, json, url_only)
        if not ok:
            return False

        # ── 启动锁（CL005 D3）：目录级互斥，防同目录并发启动残留孤儿 runner ──
        #    放置：路径/index 校验之后、registry.find（幂等判定）之前 —— 用法错误优先于锁
        state, holder, lockfile = acquire_start_lock(abs_path)
        if state != 'hit':
            outcome = self._await_start_lock(abs_path)
            if outcome != 'timeout':
                # 刷新自身快照（同上）：重试获取成功后的幂等判定、以及 'ready' 快径都要看到他人刚写入的条目
                self.registry = Registry()
                state, holder, lockfile = acquire_start_lock(abs_path)
            if state == 'hit':
                pass
            elif outcome == 'ready':
                # 另一实例已就绪且仍持锁（--daemon tail / foreground）⇒ 只读幂等快径，rc=0
                return self._start_locked(abs_path, index_page, open_browser, daemon,
                                          foreground, json, url_only, port,
                                          idempotent_only=True,
                                          inject_svc_state=inject_svc_state,
                                          tail=tail, tail_grace=tail_grace,
                                          cmd=cmd)
            else:
                # 超时/重试仍被占：先做 `-p` 纯语法校验（用法错误优先于「正在启动」，F-1③）
                if port is not None and (port < 1024 or port > 65535):
                    msg = 'Port must be between 1024-65535'
                    if json:
                        json_output(False, 'start', error=msg)
                    else:
                        eprint(msg, '❌')
                    raise UsageError(msg)
                holder_pid = (holder or {}).get('pid')
                where = f'（pid {holder_pid}）' if holder_pid else ''
                eprint(f'另一实例正在启动{where}，请稍后重试或先 hs kill {format_path(abs_path)}', '⚠️')
                return False

        try:
            return self._start_locked(abs_path, index_page, open_browser, daemon,
                                      foreground, json, url_only, port,
                                      inject_svc_state=inject_svc_state,
                                      tail=tail, tail_grace=tail_grace,
                                      cmd=cmd)
        finally:
            release_start_lock(lockfile)

    def _await_start_lock(self, abs_path: str) -> str:
        """有效锁期间的等待路径（CL005 D3.4）。

        返回 'ready'（另一实例已就绪）/ 'released'（锁已释放 ⇒ 上层重试整链）/ 'timeout'。
        就绪判据与顺序链第 2 步①同口径：登记 pid 存活 **且** 端口已监听。
        """
        deadline = time.time() + LOCK_WAIT
        while time.time() < deadline:
            # 必须新建实例：Registry 的 `_data` 是构造期快照（P2 mtime 缓存），
            # 比他人登记更早创建的实例永远看不到新条目 ⇒ 等待路径会误判「未就绪」。
            entry = Registry().find(path=abs_path)
            if entry and is_process_alive(entry.get('pid')) and is_port_in_use(entry.get('port')):
                return 'ready'
            if not os.path.exists(lock_path(abs_path)):
                return 'released'
            time.sleep(LOCK_POLL)
        return 'timeout'

    def _prepare_start_target(self, path, index_page, json, url_only):
        """路径归一 + index_page 校验 + 目录存在性校验（CL005 D3.2：锁之前的用法校验面）。

        返回 (abs_path, index_page, ok)；ok=False 时已按 url/json/默认三态输出错误。
        注意：html 文件路径在此已归一到其父目录（⇒ 与目录入口共用同一把锁，F-1①）。
        """
        path = path or '.'
        abs_path = resolve_path(path)

        # 若传入的是 html 文件路径，提取目录 + 设 index_page
        if os.path.isfile(abs_path) and abs_path.lower().endswith(('.html', '.htm')):
            index_page = os.path.basename(abs_path)
            abs_path = os.path.dirname(abs_path)
            path = abs_path

        # 通配符解析：--index 含 * 时取最近修改的文件
        if index_page and '*' in index_page:
            import glob
            pattern = os.path.join(abs_path, index_page)
            matches = glob.glob(pattern)
            if matches:
                latest = max(matches, key=os.path.getmtime)
                index_page = os.path.relpath(latest, abs_path)

        # ── 校验 index_page（L0） ──
        if index_page:
            err = _validate_index_page(index_page)
            if err:
                if url_only:
                    print(f'❌ {err}', file=sys.stderr)
                    return abs_path, index_page, False
                elif json:
                    json_output(False, 'start', error=err)
                else:
                    eprint(err, '❌')
                return abs_path, index_page, False

        if not os.path.isdir(abs_path):
            if url_only:
                print(f'❌ Path does not exist or is not a directory: {format_path(abs_path)}', file=sys.stderr)
                return abs_path, index_page, False
            elif json:
                json_output(False, 'start', error=f'Path does not exist or is not a directory: {format_path(abs_path)}')
            else:
                eprint(f'Path does not exist or is not a directory: {format_path(abs_path)}', '❌')
            return abs_path, index_page, False

        return abs_path, index_page, True

    def _start_locked(self, abs_path: str, index_page, open_browser: bool, daemon: bool,
                      foreground: bool, json: bool, url_only: bool, port,
                      idempotent_only: bool = False, inject_svc_state: bool = False,
                      tail: bool = True, tail_grace: Optional[float] = None,
                      cmd: str = ''):
        """临界区主体（CL005 D3.5）：持锁执行 —— 幂等判定 / -p 校验 / 启动 / 登记 / 信息块 /
        daemon tail / foreground 长阻塞；`finally` 由 `start()` 负责释放锁。

        idempotent_only=True 时仅走只读幂等快径（等待路径命中「另一实例已就绪」时使用）。
        """

        domain = self.config.domain
        # CLI -p/--port 优先（一次性生效，不回写 config.json；D3）
        requested_port = port
        default_port = port if port is not None else self.config.port
        # ── 检查是否已注册且存活 ──
        entry = self.registry.find(path=abs_path)
        if entry is None and idempotent_only:
            return False   # CL005 D3.4① 幂等快径：本调用未持锁，不在此启动
        if entry:
            port = entry['port']
            entry_pid = entry.get('pid')
            ready = False
            others_own_port = False

            # ① 幂等判定（零等待，顺序链第 2 步；CL003 F-1 语义不回退）
            if is_process_alive(entry_pid) and is_port_in_use(port):
                ready = True
            # ② 「启动中」宽限（D4/D5）：pid 活但端口尚未监听 → 轮询 ≤1.0s
            elif is_process_alive(entry_pid):
                for _ in range(START_GRACE_ATTEMPTS):
                    if not is_process_alive(entry_pid):
                        break
                    if is_port_in_use(port):
                        listeners = get_pid_by_lsof(port, listen_only=True)
                        if (not listeners) or entry_pid in listeners:
                            ready = True
                        else:
                            others_own_port = True   # R-7：端口被他人占用
                        break
                    time.sleep(START_GRACE_INTERVAL)
                # R-5：宽限结束、kill 之前再判一次（防慢绑定刚就绪的 runner 被误杀）
                if (not ready and not others_own_port
                        and is_process_alive(entry_pid) and is_port_in_use(port)):
                    listeners = get_pid_by_lsof(port, listen_only=True)
                    if (not listeners) or entry_pid in listeners:
                        ready = True
                    else:
                        others_own_port = True

            if ready:
                # 幂等优先（D5）：命中即返回既有端口，-p 被忽略（顺序链第 2 步先于第 3 步校验）
                if requested_port is not None and requested_port != port:
                    print(f'ℹ️ 已运行在 {port}（-p {requested_port} 未生效；如需换端口请先 hs kill {port}）',
                          file=sys.stderr)
                # CL009：注入开关随 runner 启动参数固化，幂等命中时不改运行态 ⇒ 显式告警防假成功
                if inject_svc_state and not entry.get('inject_svc_state', False):
                    print(f'ℹ️ --inject-svc-state 未生效：{port} 上的服务以未注入模式运行，'
                          f'如需启用请先 hs kill {port} 再重启', file=sys.stderr)
                started_at = entry.get('started_at', '-')
                duration = format_duration(started_at)
                stats = get_process_stats(entry.get('pid'))
                log_path = os.path.join(LOG_DIR, f'{port}.log')
                
                if url_only:
                    url = _build_url(domain, port, index_page or entry.get('index_page'))
                    print(url)
                    if open_browser:
                        webbrowser.open(url)
                    return True
                elif json:
                    url = f'http://{domain}:{port}'
                    if index_page:
                        url += f'/{index_page}'
                    json_output(True, 'start', data={
                        'url': url,
                        'port': port,
                        'path': abs_path,
                        'pid': entry.get('pid'),
                        'started_at': started_at,
                        'index_page': entry.get('index_page', 'index.html'),
                        'stats': stats,
                        'duration': duration,
                    })
                else:
                    entry_index = entry.get('index_page', '')
                    url = f'http://{domain}:{port}'
                    if index_page:
                        url += f'/{index_page}'
                    elif entry_index and entry_index != 'index.html':
                        url += f'/{entry_index}'
                    print(f'✅  {url}')
                    print(f'    📁  {format_path(abs_path)}')
                    print(f'    🔧  PID: {entry.get("pid")}  |  Started: {started_at}')
                    print(f'    📊  CPU: {stats["cpu"]}  |  Memory: {stats["memory"]} ({stats["memory_percent"]}) | Duration: {duration}')
                    print(f'    📋  Log: {format_path(log_path)}')
                
                if open_browser:
                    url = f'http://{domain}:{port}'
                    if index_page:
                        url += f'/{index_page}'
                    elif entry.get('index_page') and entry.get('index_page') != 'index.html':
                        url += f'/{entry["index_page"]}'
                    webbrowser.open(url)
                return True

            elif idempotent_only:
                return False   # CL005 D3.4① 幂等快径：未就绪且未持锁 ⇒ 不清理、不启动
            else:
                # ③ stale 清理（D4/AUD-3）：进程已死 → 仅删登记；进程仍活（宽限后仍未监听）→
                #    归属校验通过则**先终止进程组**再删登记，杜绝「登记已删但进程在跑」的孤儿。
                #    文案三态（url/json/默认）一律 stderr（D6），不污染 stdout / JSON 信封。
                stale_msg = 'Found stale registry entry, cleaning up before restart'
                if others_own_port:
                    stale_msg += '（端口已被其他进程占用）'
                elif is_process_alive(entry_pid):
                    if _is_our_runner(entry_pid, abs_path):
                        _terminate_runner(entry_pid)
                        stale_msg = (f'Found stale registry entry (pid {entry_pid}, 已终止), '
                                     'cleaning up before restart')
                    else:
                        stale_msg = ('Found stale registry entry, cleaning up before restart'
                                     '（登记 pid 非本工具服务，仅清理登记）')
                print(f'🔄 {stale_msg}', file=sys.stderr)
                self.registry.remove(path=abs_path)

        # ── -p/--port 校验（顺序链第 3 步：仅在第 2 步幂等未命中时执行）──
        if requested_port is not None:
            # 3a 区间（D4 / D15：直绑上限 65535；自动漂移扫描另有 MAX_PORT=10000 上限，口径不同）
            if requested_port < 1024 or requested_port > 65535:
                msg = 'Port must be between 1024-65535'
                if json:
                    json_output(False, 'start', error=msg)
                else:
                    print(f'❌ {msg}', file=sys.stderr)
                raise UsageError(msg)
            # 3b 保留端口（D2 / D16：占用态与空闲态两种措辞）
            if requested_port in RESERVED_PORTS:
                role = RESERVED_PORTS[requested_port]
                if is_port_in_use(requested_port):
                    msg = (f'{requested_port} 为内置服务保留端口（{role} 正在使用，'
                           f'{describe_port_occupant(self.registry, requested_port)}），请换端口')
                else:
                    msg = (f'{requested_port} 为内置服务保留端口（dashboard=8180 / mcp=8181），'
                           f'如需启动请用 hs dashboard -p {requested_port}')
                if json:
                    json_output(False, 'start', error=msg)
                else:
                    print(f'⚠️ {msg}', file=sys.stderr)
                return False
            # 3c 占用（D1：fail-closed，不漂移）
            if is_port_in_use(requested_port):
                msg = (f'端口 {requested_port} 已被占用'
                       f'（{describe_port_occupant(self.registry, requested_port)}）')
                if json:
                    json_output(False, 'start', error=msg)
                else:
                    print(f'⚠️ {msg}', file=sys.stderr)
                    print(f'    💡 换端口: hs . -p <port>；或关闭: hs kill {requested_port}', file=sys.stderr)
                return False

        # ── 查找可用端口 ──
        port = requested_port if requested_port is not None else find_available_port(default_port)
        if port is None:
            if url_only:
                print(f'❌ Ports {default_port}-{MAX_PORT} all in use, cannot start', file=sys.stderr)
                return False
            elif json:
                json_output(False, 'start', error=f'Ports {default_port}-{MAX_PORT} all in use, cannot start')
            else:
                eprint(f'Ports {default_port}-{MAX_PORT} all in use, cannot start', '❌')
            return False
        if not json and not url_only and requested_port is None and port != default_port:
            eprint(f'Port {default_port} in use, auto-assigned port {port}', '🔀')

        # ── 启动后台进程 ──
        log_path = os.path.join(LOG_DIR, f'{port}.log')
        runner_path = os.path.join(SCRIPT_DIR, 'runner.py')
        try:
            index = index_page or 'index.html'
            runner_args = [sys.executable, runner_path, str(port), abs_path,
                           '--bind', domain, '--index', index]
            if inject_svc_state:
                runner_args.append('--inject-svc-state')
            with open(log_path, 'w') as log_f:
                proc = subprocess.Popen(
                    runner_args,
                    cwd=abs_path,
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    preexec_fn=os.setsid if hasattr(os, 'setsid') else None,
                )
        except PermissionError as e:
            if url_only:
                print(f'❌ Permission denied writing log or starting process: {e}', file=sys.stderr)
                return False
            elif json:
                json_output(False, 'start', error=f'Permission denied writing log or starting process: {e}')
            else:
                eprint(f'Permission denied writing log or starting process: {e}', '❌')
            return False
        except FileNotFoundError as e:
            if url_only:
                print(f'❌ Python interpreter not found: {e}', file=sys.stderr)
                return False
            elif json:
                json_output(False, 'start', error=f'Python interpreter not found: {e}')
            else:
                eprint(f'Python interpreter not found: {e}', '❌')
            return False
        except OSError as e:
            if url_only:
                print(f'❌ System error (port/resource unavailable): {e}', file=sys.stderr)
                return False
            elif json:
                json_output(False, 'start', error=f'System error (port/resource unavailable): {e}')
            else:
                eprint(f'System error (port/resource unavailable): {e}', '❌')
            return False
        except Exception as e:
            if url_only:
                print(f'❌ Start failed: {e}', file=sys.stderr)
                return False
            elif json:
                json_output(False, 'start', error=f'Start failed: {e}')
            else:
                eprint(f'Start failed: {e}', '❌')
            return False

        # ── 启动就绪确认（CL019 D1）：预检与 bind 之间的 TOCTOU 在此收口 ──
        #    runner 未绑上端口就崩（典型 Errno 48）⇒ 立刻失败返回：不登记、不进日志
        #    跟随、不留外壳；旧实现会打印 ✅ 后靠 tail 子进程僵死（CL496 证据）。
        ready, exit_code, detail = _await_runner_ready(proc, log_path)
        if not ready:
            _terminate_runner(proc.pid)
            msg = f'启动失败：runner 退出（rc={exit_code}），服务未起来'
            if detail:
                msg += '；日志末行: ' + ' | '.join(detail[-3:])
            if url_only:
                print(f'❌ {msg}', file=sys.stderr)
            elif json:
                json_output(False, 'start', error=msg)
            else:
                eprint(msg, '❌')
            return False

        # ── 注册 + 历史（CL005 D3.5：写盘失败 ⇒ 先终止本次 runner 再报错，杜绝
        #    「运行中 + 未登记 + 占端口」的孤儿；锁由 start() 的 finally 释放）──
        started_at = timestamp()
        try:
            self.registry.add(
                port=port, path=abs_path, pid=proc.pid,
                domain=domain, daemon=daemon, foreground=foreground,
                started_at=started_at, index_page=index,
                inject_svc_state=inject_svc_state,
            )

            # ── 写入历史记录 ──
            history = HistoryStore()
            history.add(port=port, path=abs_path, started_at=started_at,
                        domain=domain, daemon=daemon, foreground=foreground,
                        cmd=cmd)
        except Exception as e:
            _terminate_runner(proc.pid)
            if url_only:
                print(f'❌ Registry write failed (runner terminated): {e}', file=sys.stderr)
            elif json:
                json_output(False, 'start', error=f'Registry write failed: {e}')
            else:
                eprint(f'Registry write failed (runner terminated): {e}', '❌')
            return False

        stats = get_process_stats(proc.pid)
        duration = format_duration(started_at)
        log_path_display = format_path(log_path)

        if url_only:
            url = _build_url(domain, port, index if index != 'index.html' else None)
            print(url)
            if open_browser:
                time.sleep(0.5)
                webbrowser.open(url)
            return True
        elif json:
            url = f'http://{domain}:{port}'
            if index:
                url += f'/{index}'
            json_output(True, 'start', data={
                'url': url,
                'port': port,
                'path': abs_path,
                'pid': proc.pid,
                'started_at': started_at,
                'index_page': index,
                'stats': stats,
                'duration': duration,
            })
        else:
            url = f'http://{domain}:{port}'
            if index:
                url += f'/{index}'
            print(f'✅  {url}')
            print(f'    📁  {format_path(abs_path)}')
            print(f'    🔧  PID: {proc.pid}  |  Started: {started_at}')
            print(f'    📊  CPU: {stats["cpu"]}  |  Memory: {stats["memory"]} ({stats["memory_percent"]}) | Duration: {duration}')
            print(f'    📋  Log: {log_path_display}')

        if open_browser:
            time.sleep(0.5)  # wait for service to start
            url = f'http://{domain}:{port}'
            if index_page:
                url += f'/{index_page}'
            webbrowser.open(url)
            if not json:
                eprint('Browser opened', '🌐')

        if json:
            return True  # JSON mode skips interactive behavior

        if url_only:
            return True  # URL mode skips interactive behavior

        grace = logtail.DEFAULT_GRACE if tail_grace is None else max(0.0, float(tail_grace))
        shell_ok = True

        if daemon and tail:
            shell_ok = self._tail_log_shell(
                log_path=log_path, service_pid=proc.pid, abs_path=abs_path,
                port=port, domain=domain, grace=grace, proc=proc)

        if foreground:
            return self._foreground_wait(proc=proc, abs_path=abs_path,
                                         port=port, grace=grace)

        return shell_ok

    # ── 外壳自愈（HTTP-SERVER-CL019） ─────────────────────

    def _tail_log_shell(self, *, log_path, service_pid, abs_path, port, domain,
                        grace, proc=None) -> bool:
        """`-d` 前台日志跟随：自有跟随实现 + 看门狗，**不拉 tail 子进程**。

        返回 True = 外壳正常结束（服务仍在后台，rc=0）；
             False = 服务已退出（rc=1，登记随之清理）。
        """
        eprint('Press Ctrl+C to stop log tail, service still running in background', '🔄')
        reason = logtail.follow_log(log_path, service_pid=service_pid,
                                    target_dir=abs_path, grace=grace, proc=proc)
        hint = f'（服务仍在后台运行：hs kill {port}）'
        if reason == logtail.REASON_SERVICE:
            reg = Registry()           # 新快照：避免用构造期 _data 覆盖他方写入
            entry = reg.find(port=port)
            removed = bool(entry and entry.get('pid') == service_pid)
            if removed:
                reg.remove(port=port)
            eprint(f'服务已退出（pid {service_pid}）⇒ 停止日志跟随'
                   + ('，登记已清理' if removed else '（登记已不在）'), '🛑')
            return False
        if reason == logtail.REASON_PARENT:
            eprint(f'父会话已结束 ⇒ 停止日志跟随{hint}', 'ℹ️')
        elif reason == logtail.REASON_TARGET:
            eprint(f'目标目录已不存在：{format_path(abs_path)} ⇒ 停止日志跟随{hint}', '⚠️')
        elif reason == logtail.REASON_LOG:
            eprint(f'日志文件被删除且 {grace:g}s 内未重建 ⇒ 停止日志跟随{hint}', '⚠️')
        elif reason == logtail.REASON_SIGNAL:
            eprint(f'收到终止信号 ⇒ 停止日志跟随{hint}', 'ℹ️')
        elif reason == logtail.REASON_INTERRUPT:
            print()
            eprint(f'Log tail stopped, service http://{domain}:{port} still running in background', 'ℹ️')
        elif reason == logtail.REASON_OUTPUT:
            eprint(f'输出端已关闭 ⇒ 停止日志跟随{hint}', 'ℹ️')
        return True

    def _foreground_wait(self, *, proc, abs_path, port, grace) -> bool:
        """前台等待（与 daemon 同一看门狗口径）：父会话/目标目录消失即优雅停服。

        旧实现 `proc.wait()` 无任何判据：会话消失后 runner 已 setsid 脱离，
        外壳却永远等下去 ⇒ 「外壳僵死 + 服务无人管」。

        SIGTERM / SIGHUP（`kill <pid>`、终端挂断）与 Ctrl+C 同样走优雅停服：
        runner 是独立会话，外壳被默认处理杀掉后服务会变成无人管的孤儿（CL019 D3）。
        """
        eprint('Foreground mode: press Ctrl+C to stop the service', '🔄')
        watch = logtail.ShellWatch(service_pid=proc.pid, target_dir=abs_path,
                                   grace=grace, proc=proc)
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
            while True:
                if _proc_exit_code(proc) is not None:
                    return True
                reason = logtail.REASON_SIGNAL if stop['sig'] is not None else watch.tick()
                if reason in (logtail.REASON_PARENT, logtail.REASON_TARGET,
                              logtail.REASON_SIGNAL):
                    where = {logtail.REASON_PARENT: '父会话已结束',
                             logtail.REASON_TARGET: '目标目录已不存在',
                             logtail.REASON_SIGNAL: '收到终止信号'}[reason]
                    eprint(f'{where} ⇒ 停止前台服务（pid {proc.pid}）', '⚠️')
                    self._stop_foreground(proc, port)
                    return True
                time.sleep(logtail.TAIL_POLL)
        except KeyboardInterrupt:
            print()
            eprint('Interrupt received, stopping service...', '🛑')
            self._stop_foreground(proc, port)
            eprint('Service closed', '✅')
            return True
        finally:
            for sig, handler in prev.items():
                try:
                    signal.signal(sig, handler)
                except (ValueError, OSError, RuntimeError):
                    pass

    def _stop_foreground(self, proc, port) -> None:
        """优雅停服：SIGTERM → 0.5s → SIGKILL 进程组，然后清登记。"""
        _terminate_runner(proc.pid)
        self.registry.remove(port=port)


    # ── list ───────────────────────────────────────────

    def list(self, json: bool = False) -> None:
        """列出所有已注册服务及其存活状态"""
        all_servers = self.registry.active_servers()
        stale_count = sum(1 for s in all_servers if not s.get('_alive'))

        # 按端口排序
        all_servers = sorted(all_servers, key=lambda x: x['port'])

        # 只显示存活的正在运行的服务；同端口多条按「存活优先 + 最近 started_at」保留一条（A4）
        servers = select_display_entries([s for s in all_servers if s.get('_alive', False)])

        # 获取当前目录
        current_dir = os.getcwd()

        if not servers:
            if json:
                json_output(True, 'list', data={'servers': [], 'count': 0})
            else:
                print_msg('No running HTTP services', 'ℹ️')
                print_msg('Use hs start [path] -o to start one', '💡')
                if stale_count:
                    print_msg(f'{stale_count} stale registry record(s) — run `hs prune` to clean', '🧹')
            return

        if json:
            data = {
                'count': len(servers),
                'servers': [
                    {
                        'url': f"http://{entry.get('domain', self.config.domain)}:{entry['port']}",
                        'port': entry['port'],
                        'path': entry['path'],
                        'pid': entry.get('pid'),
                        'domain': entry.get('domain', self.config.domain),
                        'mode': 'daemon' if entry.get('daemon') else ('foreground' if entry.get('foreground') else 'normal'),
                        'alive': entry['_alive'],
                        'started_at': entry.get('started_at'),
                        'current': entry['path'] == current_dir,
                        'index_page': entry.get('index_page', 'index.html'),
                    }
                    for entry in servers
                ]
            }
            json_output(True, 'list', data=data)
            return

        print_msg(f'Total {len(servers)} HTTP services:', '📊')
        print()

        for entry in servers:
            alive = entry['_alive']
            port = entry['port']
            domain = entry.get('domain', self.config.domain)
            path = format_path(entry['path'])
            pid = entry.get('pid', '-')
            started = entry.get('started_at', '-')
            daemon_mode = entry.get('daemon', False)
            foreground_mode = entry.get('foreground', False)
            is_current = entry['path'] == current_dir

            # 当前目录服务使用 📍 标记
            if is_current:
                print(f'📍  http://{domain}:{port} （current）')
            else:
                status_icon = '✅' if alive else '❌'
                status_text = '' if alive else ' (stopped)'
                mode_tag = ' 🖥' if daemon_mode else (' ⌨' if foreground_mode else '')
                print(f'{status_icon}  http://{domain}:{port}{status_text}{mode_tag}')
            
            print(f'    📁  {path}')
            
            # 计算时长
            duration = format_duration(started)
            
            # 进程资源使用情况
            stats = get_process_stats(entry.get('pid'))
            print(f'    🔧  PID: {pid}  |  Started: {started}')
            print(f'    📊  CPU: {stats["cpu"]}  |  Memory: {stats["memory"]} ({stats["memory_percent"]}) | Duration: {duration}')
            print()

        if stale_count:
            print_msg(f'{stale_count} stale registry record(s) hidden — run `hs prune` to clean', '🧹')

    # ── status ─────────────────────────────────────────

    def status(self, arg: Optional[str] = None, json: bool = False,
               queried_name: Optional[str] = None,
               web_service: Optional[dict] = None) -> None:
        """查询单个服务状态

        queried_name: 按 web 注册名查询时用户输入的名字（决定主名，CL025）
        web_service:  命中的 web 注册条目（服务未起时打印注册信息，CL025）
        """
        if not arg:
            self.list(json=json)
            return

        domain = self.config.domain

        if arg.isdigit():
            port = int(arg)
            entry = self.registry.find(port=port)
            if not entry:
                from http_server_cli.utils import get_pid_by_lsof
                pids = get_pid_by_lsof(port)
                if web_service is not None:
                    # 按 web 名命中注册表但运行态无记录（服务未起）⇒ 注册信息 + ❌ not running
                    self._status_registered_only(web_service, port, pids, json=json)
                    return
                if json:
                    info = get_process_info(max(pids)) if pids else None
                    data = {
                        'found': False, 'port': port,
                        'occupied': bool(pids), 'pids': pids,
                    }
                    if info:
                        data['process'] = info
                    json_output(True, 'status', data=data)
                else:
                    if pids:
                        pid = max(pids)
                        eprint(f'Port {port} is in use (PID: {pid}) but not managed by this tool', '⚠️')
                        info = get_process_info(pid)
                        if info:
                            print()
                            print(f'👤 USER: {info["user"]}')
                            print(f'⚙️ CMD: {info["command"]}')
                            print(f'🛑 kill: kill -KILL {pid}')
                            print()
                    else:
                        print_msg(f'Port {port} not registered', 'ℹ️')
                return
        else:
            abs_path = resolve_path(arg)
            entry = self.registry.find(path=abs_path)

        if not entry:
            if json:
                json_output(True, 'status', data={'found': False})
            else:
                print_msg('No matching service found', 'ℹ️')
            return

        port = entry['port']
        pid = entry.get('pid')
        alive = is_process_alive(pid)
        port_active = is_port_in_use(port)
        live = alive and port_active
        record_status = 'live' if live else 'stale-record'
        ep = entry.get('domain', domain)

        # CL025：按端口反查 web 注册名；按名查询时用户输入的名是主名
        names = self._web_names_for_port(port)
        if queried_name:
            names = [queried_name] + [n for n in names if n != queried_name]
        primary_name = names[0] if names else None

        # A3：本记录 pid 已死但端口仍被占 ⇒ 找出真实占用者具名，消除「❌ stopped + Port: in use」误导
        occupants = []
        if port_active and not alive:
            from http_server_cli.utils import get_pid_by_lsof
            occupants = [p for p in get_pid_by_lsof(port) if p != pid]

        if json:
            duration = format_duration(entry.get('started_at', ''))
            stats = get_process_stats(pid)
            data = {
                'found': True,
                'name': primary_name,
                'names': names,
                'url': f"http://{ep}:{port}",
                'port': port,
                'path': entry['path'],
                'pid': pid,
                'domain': ep,
                'alive': live,
                'port_active': port_active,
                'record_status': record_status,
                'mode': 'daemon' if entry.get('daemon') else ('foreground' if entry.get('foreground') else 'normal'),
                'started_at': entry.get('started_at'),
                'index_page': entry.get('index_page', 'index.html'),
                'stats': stats,
                'duration': duration,
            }
            if occupants:
                data['occupants'] = occupants
            json_output(True, 'status', data=data)
            return

        if live:
            print_msg(f'http://{ep}:{port}  ✅ running', '🔍')
        else:
            print_msg(f'http://{ep}:{port}  ❌ stopped', '🔍')

        if names:
            print(f'  Name:  {", ".join(names)}')
        print(f'  Path:  {format_path(entry["path"])}')
        print(f'  PID:   {pid}')
        print(f'  Process: {"alive" if alive else "exited"}')
        if live:
            print('  Port:  in use (this record)')
        elif port_active:
            who = ('PID ' + '/'.join(str(p) for p in occupants[:2])) if occupants else 'another process'
            print(f'  Port:  occupied by {who}（非本记录）')
        else:
            print('  Port:  free')
        print(f'  Status:  {record_status}')
        mode = '🖥 daemon' if entry.get('daemon', False) else ('⌨ foreground' if entry.get('foreground', False) else 'normal')
        print(f'  Mode:  {mode}')
        print(f'  Started:  {entry.get("started_at", "-")}')

    # ── status 辅助（CL025） ─────────────────────────────

    @staticmethod
    def _web_names_for_port(port: int) -> list:
        """按端口反查 web 注册名（port 字段或 url 端口 == port）；注册文件损坏时返回空表。"""
        from http_server_cli.services import (
            ServiceStore, DataCorruptionError, names_for_port,
        )
        try:
            return names_for_port(ServiceStore().list_all(), port)
        except DataCorruptionError:
            return []

    def _status_registered_only(self, service: dict, port: int, pids: list,
                                json: bool = False) -> None:
        """web 注册命中但 runtime registry 无记录：打印注册信息 + ❌ not running（CL025）。"""
        name = service.get('name')
        url = service.get('url') or f'http://{self.config.domain}:{port}'
        if json:
            json_output(True, 'status', data={
                'found': False, 'registered': True, 'not_running': True,
                'name': name, 'names': [name],
                'port': port,
                'url': service.get('url'),
                'cmd': service.get('cmd'),
                'occupied': bool(pids), 'pids': pids,
            })
            return
        print_msg(f'{url}  ❌ not running', '🔍')
        print(f'  Name:  {name}')
        print(f'  Port:  {port}')
        if service.get('url'):
            print(f'  Url:   {service["url"]}')
        if service.get('cmd'):
            print(f'  Cmd:   {service["cmd"]}')
        if pids:
            eprint(f'Port {port} is in use (PID: {max(pids)}) but not managed by this tool', '⚠️')
        print('  Status:  registered (not started)')

    # ── prune（A4：显式清理沉积记录） ───────────────────

    def prune_stale(self, json: bool = False, dry_run: bool = False) -> bool:
        """清理 registry 中 pid 已不存活的沉积记录（A4）。

        仅动 registry.json；history.json 为独立文件、语义不受影响。
        dry_run=True 仅预览（列出将删条）而不写盘。
        """
        if dry_run:
            stale = self.registry.stale_entries()
        else:
            stale = self.registry.prune_stale()

        kept = self.registry.count()   # 现存登记数（dry-run 时未变；A3 汇总口径）

        if json:
            json_output(True, 'prune', data={
                'dry_run': dry_run,
                'removed': len(stale),
                'kept': kept,
                'entries': [
                    {'port': e.get('port'), 'path': e.get('path'), 'pid': e.get('pid')}
                    for e in stale
                ],
            })
            return True

        if not stale:
            print_msg('No stale registry records', 'ℹ️')
            return True

        verb = 'Would remove' if dry_run else 'Removed'
        print_msg(f'{verb} {len(stale)} stale registry record(s):', '🧹')
        for e in stale:
            print(f'    • port {e.get("port")}  pid {e.get("pid")}  '
                  f'{format_path(e.get("path") or "")}')
        print_msg(f'Kept {kept} registry record(s)', '📦')   # A3：已删/保留汇总
        if dry_run:
            print_msg('Re-run without --dry-run to apply', '💡')
        return True

    # ── kill ───────────────────────────────────────────

    def kill(self, arg: str, json: bool = False) -> bool:
        """Stop specified service (by port or path)

        返回值（D14）：True = 已处理（含进程已消失仅清登记）；False = 运行期失败（CLI 层据此 exit 1）。
        """
        if not arg:
            if json:
                json_output(False, 'kill', error='Please specify a port or path: kill <port|path>')
            else:
                eprint('Please specify a port or path: kill <port|path>', '⚠️')
            return False

        domain = self.config.domain

        if arg.isdigit():
            port = int(arg)
            entry = self.registry.find(port=port)
            if not entry:
                if json:
                    json_output(False, 'kill', error=f'Port {port} not registered')
                else:
                    eprint(f'Port {port} not registered', 'ℹ️')
                return False
        else:
            abs_path = resolve_path(arg)
            # html 文件路径 → 取其所在目录（registry 存的是目录路径）
            if os.path.isfile(abs_path) and abs_path.lower().endswith(('.html', '.htm')):
                abs_path = os.path.dirname(abs_path)
            entry = self.registry.find(path=abs_path)
            if not entry:
                if json:
                    json_output(False, 'kill', error=f'Path {arg} not registered')
                else:
                    eprint(f'Path {arg} not registered', 'ℹ️')
                return False
            port = entry['port']

        pid = entry.get('pid')
        path = format_path(entry['path'])
        started_at = entry.get('started_at', '-')
        duration = format_duration(started_at)
        log_path = os.path.join(LOG_DIR, f'{port}.log')
        killed = False

        if pid and is_process_alive(pid):
            try:
                # daemon 模式启动时 preexec_fn=os.setsid 创建了新进程组，
                # 使用 killpg 确保整个进程组（包括可能产生的子进程）被终止
                pgid = os.getpgid(pid)
                os.killpg(pgid, signal.SIGTERM)
                time.sleep(0.5)
                if is_process_alive(pid):
                    if not json:
                        eprint(f'Process group {pgid} didn\'t respond to SIGTERM, sending SIGKILL', '⚠️')
                    os.killpg(pgid, signal.SIGKILL)
                killed = True
                if json:
                    pass  # will output below
                else:
                    print(f'🛑 Terminated PID: {pid}')
                    print(f'🛑 http://{domain}:{port}')
                    print(f'    📁  {path}')
                    print(f'    🔧  Started: {started_at}  |  Duration: {duration}')
                    print(f'    📋  Log: {format_path(log_path)}')
            except ProcessLookupError:
                pass
            except PermissionError:
                if json:
                    json_output(False, 'kill', error=f'No permission to kill process group PID: {pid}, manually run kill {pid}')
                else:
                    eprint(f'No permission to kill process group PID: {pid}, manually run kill {pid}', '⚠️')
                return False
        else:
            if not json:
                eprint(f'Process {pid} no longer exists', 'ℹ️')

        self.registry.remove(port=port)
        
        # ── 关闭历史记录 ──
        from http_server_cli.history import HistoryStore
        history = HistoryStore()
        history.close(port=port, path=entry['path'])
        
        # 删除日志文件
        log_removed = False
        if os.path.isfile(log_path):
            try:
                os.remove(log_path)
                log_removed = True
                if not json:
                    eprint(f'Log deleted: {format_path(log_path)}', '🗑️')
            except OSError as e:
                if not json:
                    eprint(f'Failed to delete log: {e}', '⚠️')

        if json:
            json_output(True, 'kill', data={
                'port': port,
                'path': entry['path'],
                'pid': pid,
                'killed': killed,
                'log_removed': log_removed,
            })
        return True

    # ── kill_all ───────────────────────────────────────

    def kill_all(self, json: bool = False) -> None:
        """关闭所有已注册服务"""
        servers = self.registry.all()
        if not servers:
            if json:
                json_output(True, 'kill-all', data={'total': 0, 'killed': 0, 'entries': []})
            else:
                print_msg('No running services', 'ℹ️')
            return

        count = 0
        for entry in list(servers):
            pid = entry.get('pid')
            port = entry['port']
            if pid and is_process_alive(pid):
                try:
                    pgid = os.getpgid(pid)
                    os.killpg(pgid, signal.SIGTERM)
                    time.sleep(0.3)
                    if is_process_alive(pid):
                        os.killpg(pgid, signal.SIGKILL)
                    count += 1
                except (ProcessLookupError, PermissionError):
                    pass
            self.registry.remove(port=port)

        if json:
            json_output(True, 'kill-all', data={
                'total': len(servers),
                'killed': count,
                'entries': [
                    {'port': s['port'], 'path': s['path']}
                    for s in servers
                ],
            })
        else:
            print_msg(f'{count} service(s) closed', '✅')
