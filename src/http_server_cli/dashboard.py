#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hs dashboard — Web 仪表盘管理界面。

通过 REST API 提供图形化管理 HTTP 服务的功能。
零外部依赖，仅使用 Python 标准库。
"""

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
import urllib.error
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any, Optional

from http_server_cli.registry import Registry
from http_server_cli.registry_managed import ManagedRegistry
from http_server_cli.server import ServerManager
from http_server_cli.utils import (
    LOG_DIR,
    format_path,
    get_process_stats,
    is_port_in_use,
    is_process_alive,
    json_output,
    SCRIPT_DIR,
)

# ── HTML 页面（从独立文件加载）─────────────────────────────

_DASHBOARD_CACHE: dict = {}

# CL024：v1.0（双页签，hash 记忆）与 v2.0（单表格页面结构规范，外链切页签）双版本并存
_DASHBOARD_FILES = {
    'v1': {'zh': 'dashboard.html', 'en': 'dashboard.en.html'},
    'v2': {'zh': 'dashboard.v2.html', 'en': 'dashboard.v2.en.html'},
}


def _get_html(lang: str = 'zh', variant: str = 'v1') -> str:
    """加载 HTML 页面；lang='zh'|'en'，variant='v1'|'v2'"""
    files = _DASHBOARD_FILES.get(variant, _DASHBOARD_FILES['v1'])
    filename = files.get(lang, files['zh'])
    key = (variant, lang)
    if key not in _DASHBOARD_CACHE:
        html_path = os.path.join(SCRIPT_DIR, filename)
        try:
            with open(html_path, 'r', encoding='utf-8') as f:
                _DASHBOARD_CACHE[key] = f.read()
        except FileNotFoundError:
            _DASHBOARD_CACHE[key] = f'<html><body><h1>Dashboard HTML ({filename}) not found</h1></body></html>'
    return _DASHBOARD_CACHE[key]


def _version_short(version: str) -> str:
    """'1.7.3' → '1.7'（标题只显示 major.minor）。"""
    return '.'.join(str(version).split('.')[:2])


def _dashboard_title() -> str:
    """标题三段：HS Dashboard · v{major.minor} · {YYYYMMDD}（CL022）。

    版本取包内 `__version__`，日期取包内 `__release_date__`（与 CHANGELOG 版本节同源，
    由 tests/test_packaging_metadata.py 守卫）；日期缺失/畸形时退化为两段。
    """
    from http_server_cli import __version__, __release_date__
    title = f'HS Dashboard · v{_version_short(__version__)}'
    digits = re.sub(r'[^0-9]', '', __release_date__ or '')
    if len(digits) == 8:
        title += f' · {digits}'
    return title


def _render_html(lang: str = 'zh', variant: str = 'v1') -> str:
    """加载 HTML 并把标题占位符 {{TITLE}} 换成真值（服务端替换 → 首屏无闪烁）"""
    return _get_html(lang, variant).replace('{{TITLE}}', _dashboard_title())


def _build_instance_url(entry: dict, port: int) -> str:
    """与 `hs <path> -i <index> -p <port> --json` 的 data.url 同口径。"""
    domain = entry.get('domain', 'localhost')
    url = f'http://{domain}:{port}'
    index_page = entry.get('index_page') or ''
    if index_page:
        url += f'/{index_page}'
    return url


def _fmt_last_access(value: str) -> str:
    """最近访问时间显示格式：ISO → 12/20 18:17:14；空/非法 → ''。"""
    if not value:
        return ''
    text = str(value).strip().replace('T', ' ')
    m = re.match(r'^\d{4}-(\d{2})-(\d{2})[ ](\d{2}:\d{2}:\d{2})', text)
    if not m:
        return text[:19]
    return f'{m.group(1)}/{m.group(2)} {m.group(3)}'


# ── Dashboard HTTP Handler ─────────────────────────────

class DashboardHandler(BaseHTTPRequestHandler):
    """Web 仪表盘 HTTP 请求处理器。"""

    manager: ServerManager = None  # type: ignore[assignment]
    """在 HTTPServer 启动前设置"""

    # ── 通用 ──

    def _json(self, data: dict, status: int = 200) -> None:
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))

    def _html(self, content: str) -> None:
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(content.encode('utf-8'))

    def _error(self, msg: str, status: int = 404) -> None:
        self._json({'error': msg, 'success': False}, status)

    def log_message(self, format: str, *args) -> None:  # type: ignore[override]
        """静默日志 — 不污染 stdout"""
        pass

    def _detect_lang(self) -> str:
        """根据 Accept-Language 头自动检测语言，返回 'zh' 或 'en'
        优先检查 URL 查询参数 ?lang=zh / ?lang=en"""
        # 查询参数优先
        if '?lang=zh' in self.path or '&lang=zh' in self.path:
            return 'zh'
        if '?lang=en' in self.path or '&lang=en' in self.path:
            return 'en'
        # 后备：Accept-Language 头
        accept = self.headers.get('Accept-Language', '')
        for part in accept.split(','):
            lang = part.split(';')[0].strip().split('-')[0]
            if lang == 'en':
                return 'en'
            if lang == 'zh':
                return 'zh'
        return 'zh'

    # ── GET ──

    def do_GET(self) -> None:
        path = self.path.split('?')[0]
        if path in ('/', '/v2', '/v2/'):
            lang = self._detect_lang()
            self._html(_render_html(lang, 'v2'))
        elif path in ('/en', '/v2/en', '/v2/en/'):
            self._html(_render_html('en', 'v2'))
        elif path in ('/v1', '/v1/'):
            self._html(_render_html(self._detect_lang(), 'v1'))
        elif path in ('/v1/en', '/v1/en/'):
            self._html(_render_html('en', 'v1'))
        elif path == '/api/servers':
            self._handle_get_servers()
        elif path.startswith('/api/status/'):
            port_str = path.split('/')[-1]
            if port_str.isdigit():
                self._handle_get_status(int(port_str))
            else:
                self._error('invalid port', 400)
        elif path == '/api/web/list':
            self._handle_web_list()
        elif path == '/api/info':
            self._handle_get_info()
        elif path.startswith('/api/ping/'):
            port_str = path.split('/')[-1]
            if port_str.isdigit():
                self._handle_ping(int(port_str))
            else:
                self._error('invalid port', 400)
        elif path.startswith('/api/log/'):
            port_str = path.split('/')[-1]
            if port_str.isdigit():
                self._handle_log(int(port_str))
            else:
                self._error('invalid port', 400)
        elif path == '/hs-icon.svg':
            self._serve_static('hs-icon.svg', 'image/svg+xml')
        else:
            self._error('not found')

    def _serve_static(self, filename: str, mime: str) -> None:
        """提供静态文件"""
        path = os.path.join(SCRIPT_DIR, filename)
        if os.path.exists(path):
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Cache-Control', 'max-age=3600')
            self.end_headers()
            with open(path, 'rb') as f:
                self.wfile.write(f.read())
        else:
            self._error('not found')

    def _get_server_list(self) -> dict:
        """获取服务列表，附带存活状态和资源统计。返回 dict 含 servers + managed"""
        # 每次创建新的 ServerManager 以读取最新 registry.json
        from http_server_cli.server import ServerManager
        sm = ServerManager()
        entries = sm.registry.active_servers()
        servers = []
        for entry in entries:
            pid = entry.get('pid')
            stats = get_process_stats(pid)
            started = entry.get('started_at', '')
            servers.append({
                'url': f"http://{entry.get('domain', 'localhost')}:{entry['port']}",
                'port': entry['port'],
                'path': entry['path'],
                'path_display': format_path(entry['path']),
                'pid': pid,
                'alive': entry['_alive'],
                'domain': entry.get('domain', 'localhost'),
                'mode': 'daemon' if entry.get('daemon') else
                        ('foreground' if entry.get('foreground') else 'normal'),
                'started_at': started,
                'last_access_at': entry.get('last_access_at', ''),
                'last_access_display': _fmt_last_access(entry.get('last_access_at', '')),
                'duration': self._format_duration(started),
                'log_path': format_path(os.path.join(LOG_DIR, f"{entry['port']}.log")),
                'index_page': entry.get('index_page', 'index.html'),
                'stats': stats,
            })

        # Managed services
        mreg = ManagedRegistry()
        managed = []
        for entry in mreg.active_servers():
            managed.append({
                'name': entry.get('name', ''),
                'port': entry['port'],
                'pid': entry.get('pid'),
                '_alive': entry['_alive'],
                'type': entry.get('type', ''),
                'transport': entry.get('transport', ''),
                'started_at': entry.get('started_at', ''),
                'stats': get_process_stats(entry.get('pid')),
            })

        return {'servers': servers, 'managed': managed}

    def _format_duration(self, started_at: str) -> str:
        """简易时长格式化"""
        from http_server_cli.utils import format_duration
        return format_duration(started_at)

    def _handle_get_servers(self) -> None:
        result = self._get_server_list()
        self._json({'success': True, 'command': 'list', 'data': {
            'count': len(result['servers']),
            'servers': result['servers'],
            'managed': result['managed'],
        }})

    def _handle_get_status(self, port: int) -> None:
        # CL022：每次请求取新 Registry（mtime 缓存 ⇒ 便宜）；长期持有旧快照会让
        # dashboard 启动后新注册的实例 /api/status /api/ping /api/kill 全查不到（🔴 No response）
        entry = Registry().find(port=port)
        if not entry:
            self._json({'success': True, 'command': 'status', 'data': {
                'found': False, 'port': port,
            }})
            return
        pid = entry.get('pid')
        alive = is_process_alive(pid)
        stats = get_process_stats(pid)
        duration = self._format_duration(entry.get('started_at', ''))
        self._json({'success': True, 'command': 'status', 'data': {
            'found': True,
            'port': port,
            'path': entry['path'],
            'path_display': format_path(entry['path']),
            'pid': pid,
            'alive': alive and is_port_in_use(port),
            'domain': entry.get('domain', 'localhost'),
            'mode': 'daemon' if entry.get('daemon') else
                    ('foreground' if entry.get('foreground') else 'normal'),
            'started_at': entry.get('started_at'),
            'last_access_at': entry.get('last_access_at', ''),
            'last_access_display': _fmt_last_access(entry.get('last_access_at', '')),
            'url': _build_instance_url(entry, port),
            'duration': duration,
            'log_path': format_path(os.path.join(LOG_DIR, f"{port}.log")),
            'index_page': entry.get('index_page', 'index.html'),
            'stats': stats,
        }})

    def _handle_get_info(self) -> None:
        """返回版本号与命令参考"""
        from http_server_cli import __version__, __release_date__
        commands = [
            {'cmd': 'hs . [-o] [-d] [-f]', 'desc': '快捷启动（等价 hs start .）'},
            {'cmd': 'hs start [path] [-o] [-d] [-f] [-i <file>]', 'desc': '启动 HTTP 服务'},
            {'cmd': 'hs list [--port|--path|--short] [--json]', 'desc': '列出运行中服务'},
            {'cmd': 'hs status <port|path> [--json]', 'desc': '查询服务状态'},
            {'cmd': 'hs kill <port|path> [--json]', 'desc': '关闭指定服务'},
            {'cmd': 'hs kill-all [--json]', 'desc': '关闭所有服务'},
            {'cmd': 'hs history [--json]', 'desc': '历史记录'},
            {'cmd': 'hs search <keyword> [--json]', 'desc': '搜索实例'},
            {'cmd': 'hs dashboard [-p <port>] [-o] [--json]', 'desc': 'Web 管理面板'},
            {'cmd': 'hs dashboard stop|status|restart|help', 'desc': 'dashboard 管理'},
            {'cmd': 'hs mcp [--transport stdio|sse] [--port PORT]', 'desc': 'MCP Server（AI 集成）'},
            {'cmd': 'hs mcp stop|status|restart|help', 'desc': 'MCP 管理'},
            {'cmd': 'hs config [--json]', 'desc': '显示配置'},
            {'cmd': 'hs set port|domain <value>', 'desc': '修改配置'},
            {'cmd': 'hs help', 'desc': '显示帮助'},
            {'cmd': 'hs version [--json]', 'desc': '版本号'},
        ]
        self._json({'success': True, 'version': __version__,
                    'release_date': __release_date__, 'commands': commands})

    def _handle_ping(self, port: int) -> None:
        """对实例发送 HTTP HEAD 健康检查（2s 超时）"""
        entry = Registry().find(port=port)
        if not entry:
            self._json({'success': True, 'port': port, 'alive': False,
                        'status_code': None, 'response_time_ms': None})
            return
        domain = entry.get('domain', 'localhost')
        url = f'http://{domain}:{port}/'
        start = time.time()
        try:
            req = urllib.request.Request(url, method='HEAD')
            resp = urllib.request.urlopen(req, timeout=0.5)
            elapsed = int((time.time() - start) * 1000)
            self._json({'success': True, 'port': port, 'alive': True,
                        'status_code': resp.getcode(), 'response_time_ms': elapsed})
        except urllib.error.HTTPError as e:
            elapsed = int((time.time() - start) * 1000)
            self._json({'success': True, 'port': port, 'alive': True,
                        'status_code': e.code, 'response_time_ms': elapsed})
        except Exception:
            self._json({'success': True, 'port': port, 'alive': False,
                        'status_code': None, 'response_time_ms': None})

    def _handle_log(self, port: int) -> None:
        """返回端口对应日志文件的最近 50 行"""
        log_path = os.path.join(LOG_DIR, f'{port}.log')
        if not os.path.exists(log_path):
            self._json({'success': True, 'port': port, 'log': '', 'lines': 0})
            return
        try:
            with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
            tail = lines[-50:]
            self._json({'success': True, 'port': port,
                        'log': ''.join(tail), 'lines': len(tail)})
        except Exception as e:
            self._json({'success': True, 'port': port,
                        'log': f'[error reading log] {e}', 'lines': 0})

    # ── POST ──

    def do_POST(self) -> None:
        if self.path.startswith('/api/kill/'):
            port_str = self.path.split('/')[-1]
            if port_str.isdigit():
                self._handle_kill(int(port_str))
            else:
                self._error('invalid port', 400)
        elif self.path == '/api/kill-all':
            self._handle_kill_all()
        elif self.path.startswith('/api/restart/'):
            port_str = self.path.split('/')[-1]
            if port_str.isdigit():
                self._handle_restart(int(port_str))
            else:
                self._error('invalid port', 400)
        elif self.path == '/api/web/add':
            self._handle_web_add()
        elif self.path == '/api/web/update':
            self._handle_web_update()
        elif self.path == '/api/web/remove':
            self._handle_web_remove()
        else:
            self._error('not found', 404)

    def _handle_kill(self, port: int) -> None:
        reg = Registry()
        entry = reg.find(port=port)
        if not entry:
            self._error(f'端口 {port} 未注册')
            return
        pid = entry.get('pid')
        killed = False
        if pid and is_process_alive(pid):
            try:
                pgid = os.getpgid(pid)
                os.killpg(pgid, signal.SIGTERM)
                time.sleep(0.3)
                if is_process_alive(pid):
                    os.killpg(pgid, signal.SIGKILL)
                killed = True
            except (ProcessLookupError, PermissionError, OSError):
                pass
        reg.remove(port=port)
        # 删除日志
        log_path = os.path.join(LOG_DIR, f'{port}.log')
        if os.path.isfile(log_path):
            try:
                os.remove(log_path)
            except OSError:
                pass
        self._json({'success': True, 'command': 'kill', 'data': {
            'port': port, 'path': entry['path'],
            'pid': pid, 'killed': killed,
        }})

    def _handle_kill_all(self) -> None:
        reg = Registry()
        entries = reg.all()
        count = 0
        for entry in list(entries):
            pid = entry.get('pid')
            port = entry['port']
            if pid and is_process_alive(pid):
                try:
                    pgid = os.getpgid(pid)
                    os.killpg(pgid, signal.SIGTERM)
                    time.sleep(0.2)
                    if is_process_alive(pid):
                        os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            reg.remove(port=port)
            log_path = os.path.join(LOG_DIR, f'{port}.log')
            if os.path.isfile(log_path):
                try:
                    os.remove(log_path)
                except OSError:
                    pass
            count += 1
        self._json({'success': True, 'command': 'kill-all', 'data': {
            'total': len(entries), 'killed': count,
        }})

    def _handle_restart(self, port: int) -> None:
        reg = Registry()
        entry = reg.find(port=port)
        if not entry:
            self._error(f'端口 {port} 未注册')
            return
        path = entry['path']
        # kill
        pid = entry.get('pid')
        if pid and is_process_alive(pid):
            try:
                pgid = os.getpgid(pid)
                os.killpg(pgid, signal.SIGTERM)
                time.sleep(0.3)
                if is_process_alive(pid):
                    os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        reg.remove(port=port)
        log_path = os.path.join(LOG_DIR, f'{port}.log')
        if os.path.isfile(log_path):
            try:
                os.remove(log_path)
            except OSError:
                pass
        # start (daemon mode) —— CL010 SEC-002：从重启前的条目复原运行参数（开关 + 首页名）
        # 注：entry 在函数入口捕获（registry.remove 之后 find 已为空）
        # CL012 OBS-013：tail=False —— 否则 daemon 分支 tail -f 会永久阻塞单线程 HTTPServer
        # CL022：用新 ServerManager（其 registry 是请求期快照），否则旧快照 save() 会抹掉
        #        dashboard 启动后其他进程新增的登记
        sm = ServerManager()
        sm.start(path=path, daemon=True, json=False,
                 inject_svc_state=entry.get('inject_svc_state', False),
                 index_page=entry.get('index_page'), tail=False,
                 cmd='dashboard:restart')
        # 获取新端口
        new_entry = sm.registry.find(path=path)
        new_port = new_entry['port'] if new_entry else None
        self._json({'success': True, 'command': 'restart', 'data': {
            'path': path, 'old_port': port,
            'new_port': new_port,
        }})


    # ── Web 注册表（hs web list / add / update / remove 的 HTTP 入口） ──

    def _read_body_json(self) -> Optional[dict]:
        """读取并解析 POST 的 JSON 请求体；缺失按 {}、非法或过大返回 None。"""
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except (TypeError, ValueError):
            return None
        if length > 65536:
            return None
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _web_services_sorted() -> tuple:
        """读取 services.json 并归一化（排序 / domain_risk / 重复报告），与 `hs web list` 同口径。"""
        from http_server_cli.services import ServiceStore, duplicates_report
        store = ServiceStore()
        services = store.list_all()
        # 与 `hs web list` 默认排序一致：name → cmd → url（小写）
        services.sort(key=lambda x: (x['name'].lower(), x['cmd'].lower(), (x.get('url') or '').lower()))
        for svc in services:
            cmd = (svc.get('cmd') or '').strip()
            svc['domain_risk'] = bool(svc.get('use_domain') and cmd.startswith('hs '))
        return services, duplicates_report(services)

    def _handle_web_list(self) -> None:
        from http_server_cli.services import DataCorruptionError
        try:
            services, dups = self._web_services_sorted()
        except DataCorruptionError as e:
            self._error(str(e), 500)
            return
        self._json({'success': True, 'command': 'web-list', 'data': {
            'count': len(services), 'services': services, 'duplicates': dups}})

    def _handle_web_add(self) -> None:
        from http_server_cli.services import (
            ServiceStore, DataCorruptionError, find_cmd_duplicate, find_near_names,
        )
        body = self._read_body_json()
        if body is None:
            self._error('invalid JSON body', 400)
            return
        name = str(body.get('name') or '').strip()
        cmd = str(body.get('cmd') or '').strip()
        url = (str(body.get('url')).strip() or None) if body.get('url') else None
        open_mode = str(body.get('open') or 'url')
        use_domain = bool(body.get('use_domain'))
        use_port = bool(body.get('use_port'))
        port = body.get('port')
        if isinstance(port, str):
            port = int(port) if port.strip().isdigit() else None
        if port in ('', 0):
            port = None
        force = bool(body.get('force'))
        for err in (ServiceStore.validate_name(name), ServiceStore.validate_cmd(cmd),
                    ServiceStore.validate_open_mode(open_mode), ServiceStore.validate_url(url),
                    ServiceStore.validate_port(port)):
            if err:
                self._error(err, 400)
                return
        if use_domain and cmd.startswith('hs '):
            self._error('hs 型 cmd 不支持 --domain 注入（hs 自身无该 flag）', 400)
            return
        store = ServiceStore()
        try:
            existing = store.list_all()
        except DataCorruptionError as e:
            self._error(str(e), 500)
            return
        dup = find_cmd_duplicate(existing, cmd, exclude_name=name)
        if dup and not force:
            self._json({'success': False, 'error': f"已存在同名命令的注册 '{dup}'；传 force=true 覆盖",
                        'existing': dup}, 409)
            return
        try:
            store.add(name, cmd, url=url, open_mode=open_mode, use_domain=use_domain,
                      use_port=use_port, port=port, force=force)
        except ValueError as e:
            msg = str(e)
            self._json({'success': False, 'error': msg}, 409 if 'already exists' in msg else 400)
            return
        self._json({'success': True, 'command': 'web-add',
                    'data': store.get(name) or {},
                    'near': find_near_names(existing, name)})

    def _handle_web_update(self) -> None:
        from http_server_cli.services import ServiceStore, DataCorruptionError
        body = self._read_body_json()
        if body is None:
            self._error('invalid JSON body', 400)
            return
        name = str(body.get('name') or '').strip()
        if not name:
            self._error('name is required', 400)
            return
        has = lambda key: key in body  # noqa: E731
        cmd = body.get('cmd') if has('cmd') else None
        url = body.get('url') if has('url') else None
        open_mode = body.get('open') if has('open') else None
        use_domain = bool(body['use_domain']) if has('use_domain') else None
        use_port = bool(body['use_port']) if has('use_port') else None
        port = body.get('port') if has('port') else None
        if isinstance(port, str):
            port = int(port) if port.strip().isdigit() else None
        if port in ('', 0):
            port = None
        new_name = body.get('new_name') if has('new_name') else None
        if new_name is not None:
            new_name = str(new_name).strip() or None
        store = ServiceStore()
        if new_name is not None:
            err = ServiceStore.validate_name(new_name)
            if err:
                self._error(err, 400)
                return
            if new_name != name and store.get(new_name):
                self._json({'success': False,
                            'error': f"service '{new_name}' already exists"}, 409)
                return
        try:
            found = store.update(name, cmd=cmd, url=url, open_mode=open_mode,
                                 use_domain=use_domain, use_port=use_port, port=port,
                                 new_name=new_name)
        except ValueError as e:
            self._error(str(e), 400)
            return
        except DataCorruptionError as e:
            self._error(str(e), 500)
            return
        if not found:
            self._json({'success': False, 'error': f"service '{name}' not found"}, 404)
            return
        self._json({'success': True, 'command': 'web-update',
                    'data': store.get(new_name or name) or {}})

    def _handle_web_remove(self) -> None:
        from http_server_cli.services import ServiceStore, DataCorruptionError
        body = self._read_body_json()
        if body is None:
            self._error('invalid JSON body', 400)
            return
        name = str(body.get('name') or '').strip()
        if not name:
            self._error('name is required', 400)
            return
        store = ServiceStore()
        try:
            removed = store.remove(name)
        except DataCorruptionError as e:
            self._error(str(e), 500)
            return
        if not removed:
            self._json({'success': False, 'error': f"service '{name}' not found"}, 404)
            return
        self._json({'success': True, 'command': 'web-remove', 'data': {'name': name}})

def _spawn_dashboard_daemon(port: int) -> tuple:
    """后台拉起 dashboard（setsid 子进程）并登记 managed。返回 (proc, log_path)。"""
    hs_entry = os.path.join(os.path.dirname(__file__), '__main__.py')
    cmd = [sys.executable, hs_entry, 'dashboard', '-p', str(port)]
    os.makedirs(LOG_DIR, exist_ok=True)
    dashboard_log = os.path.join(LOG_DIR, 'dashboard.log')
    log_fh = open(dashboard_log, 'a', buffering=1)
    try:
        proc = subprocess.Popen(
            cmd, stdout=log_fh, stderr=subprocess.STDOUT,
            preexec_fn=os.setsid if hasattr(os, 'setsid') else None,
        )
        log_fh.write(f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] hs dashboard started (PID: {proc.pid}) → http://127.0.0.1:{port}\n')
        log_fh.flush()
    finally:
        log_fh.close()
    ManagedRegistry().add(name='dashboard', type_='http', port=port, pid=proc.pid)
    return proc, dashboard_log


def ensure_dashboard(port: int = 8180, wait_s: float = 10.0) -> dict:
    """确保 dashboard 在跑，返回指令型菜单项需要的 url 信封字段。

    state: 'running'（本来就在跑）| 'started'（本次拉起）。
    供 `hs dashboard --url [--json]` 与 tool-nav 指令型菜单项调用（≤15s 返回含 data.url 的 JSON）。
    """
    t0 = time.time()
    mreg = ManagedRegistry()
    existing = mreg.find(name='dashboard')
    if existing:
        epid = existing.get('pid')
        eport = existing.get('port')
        if epid and is_process_alive(epid) and is_port_in_use(eport):
            return {'url': f'http://127.0.0.1:{eport}/', 'port': eport, 'pid': epid,
                    'state': 'running', 'elapsed_ms': int((time.time() - t0) * 1000)}
        mreg.remove(name='dashboard')
    if port == 8181:
        raise ValueError('8181 为 mcp 保留端口；dashboard 请用 8180 或其他端口')
    if is_port_in_use(port):
        from http_server_cli.utils import find_available_port
        free = find_available_port(port + 1)
        if free is None:
            raise RuntimeError(f'ports {port}-10000 are all occupied')
        port = free
    proc, _log = _spawn_dashboard_daemon(port)
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if is_port_in_use(port):
            entry = ManagedRegistry().find(name='dashboard') or {}
            pid = entry.get('pid') or proc.pid
            return {'url': f'http://127.0.0.1:{port}/', 'port': port, 'pid': pid,
                    'state': 'started', 'elapsed_ms': int((time.time() - t0) * 1000)}
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    raise RuntimeError(f'dashboard not ready within {wait_s}s (port {port})')


# ── 入口 ───────────────────────────────────────────────

def serve(port: int = 8180, open_browser: bool = False,
          json_output_mode: bool = False, daemon: bool = False) -> None:
    """启动仪表盘服务。

    Args:
        port: 监听端口（默认 8180）
        open_browser: 是否自动打开浏览器
        json_output_mode: 仅输出 JSON 数据，不启动服务
        daemon: 后台守护模式
    """
    manager = ServerManager()
    mreg = ManagedRegistry()

    if json_output_mode:
        # 一次性查询模式 — 包含 managed 服务
        servers = []
        for entry in manager.registry.active_servers():
            servers.append({
                'port': entry['port'],
                'path': entry['path'],
                'pid': entry.get('pid'),
                'alive': entry['_alive'],
                'stats': get_process_stats(entry.get('pid')),
            })
        managed = []
        for entry in mreg.active_servers():
            managed.append({
                'name': entry.get('name', ''),
                'port': entry['port'],
                'pid': entry.get('pid'),
                'alive': entry['_alive'],
                'type': entry.get('type', ''),
                'transport': entry.get('transport', ''),
                'stats': get_process_stats(entry.get('pid')),
            })
        from http_server_cli.utils import json_output as _jout
        _jout(True, 'dashboard', data={
            'count': len(servers),
            'servers': servers,
            'managed': managed,
        })
        return

    # ── 重复执行检测 ──
    existing = mreg.find(name='dashboard')
    if existing:
        epid = existing.get('pid')
        eport = existing.get('port')
        if epid and is_process_alive(epid) and is_port_in_use(eport):
            from http_server_cli.utils import format_duration as _fd
            duration = _fd(existing.get('started_at', ''))
            stats = get_process_stats(epid)
            print(f'📊 hs dashboard already running')
            print(f'    🔧 http://127.0.0.1:{eport}  (PID: {epid})')
            cpu_s = stats.get('cpu', '-')
            mem_s = stats.get('memory', '-')
            print(f'    📊 Duration: {duration}  |  CPU: {cpu_s}  |  Memory: {mem_s}')
            if open_browser:
                webbrowser.open(f'http://127.0.0.1:{eport}')
                print('🌐 Browser opened')
            else:
                print(f'    💡 Open browser: hs dashboard -o')
            return
        else:
            # 残留记录，清理
            mreg.remove(name='dashboard')

    # 端口可用性检测
    from http_server_cli.utils import is_port_in_use as _port_check
    if _port_check(port):
        from http_server_cli.utils import find_available_port
        new_port = find_available_port(port + 1)
        if new_port is None:
            print(f'❌ Ports {port}-10000 are all occupied')
            sys.exit(1)
        print(f'🔀 Port {port} is in use, auto-assigned port {new_port}')
        port = new_port

    if daemon:
        proc, dashboard_log = _spawn_dashboard_daemon(port)
        print(f'📊 hs dashboard (daemon) -> http://127.0.0.1:{port}  (PID: {proc.pid})')
        print(f'    📋 Log: {format_path(dashboard_log)}')
        if open_browser:
            time.sleep(0.5)
            webbrowser.open(f'http://127.0.0.1:{port}')
            print('🌐 Browser opened')
        print(f'⏹ Use hs kill {port} or kill {proc.pid} to stop')
        return

    # ── 前台模式 ──
    DashboardHandler.manager = manager
    server = HTTPServer(('127.0.0.1', port), DashboardHandler)
    url = f'http://127.0.0.1:{port}'

    # 注册 managed
    mreg.add(name='dashboard', type_='http', port=port, pid=os.getpid())
    print(f'📊 hs dashboard -> {url}')

    if open_browser:
        webbrowser.open(url)
        print('🌐 Browser opened')

    print('⏹ Press Ctrl+C to stop\n')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
        mreg.remove(name='dashboard')
        print('📊 Dashboard stopped')
        server.server_close()
