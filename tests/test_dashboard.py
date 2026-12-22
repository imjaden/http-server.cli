# -*- coding: utf-8 -*-
"""Tests for hs dashboard module."""

import json
import os
import re
import socket
import sys
import tempfile

import pytest
from http_server_cli.utils import DATA_DIR, write_json, timestamp


# ── 辅助 ───────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _setup_clean_env():
    """每个测试使用独立的存储目录"""
    tmpdir = tempfile.mkdtemp()
    import http_server_cli.utils as utils_mod
    import http_server_cli.registry as reg_mod
    # Save originals
    orig_data_dir = utils_mod.DATA_DIR
    orig_reg_path = utils_mod.REGISTRY_PATH
    orig_cfg_path = utils_mod.CONFIG_PATH
    orig_log_dir = utils_mod.LOG_DIR
    # Override
    utils_mod.DATA_DIR = tmpdir
    utils_mod.REGISTRY_PATH = os.path.join(tmpdir, 'registry.json')
    utils_mod.CONFIG_PATH = os.path.join(tmpdir, 'config.json')
    utils_mod.LOG_DIR = os.path.join(tmpdir, 'logs')
    # Ensure directories exist
    os.makedirs(utils_mod.LOG_DIR, exist_ok=True)
    write_json(utils_mod.REGISTRY_PATH, {'servers': []})
    write_json(utils_mod.CONFIG_PATH, {'port': 8080, 'domain': 'localhost'})
    # Reset registry cache
    reg_mod.Registry._data = {}
    yield
    utils_mod.DATA_DIR = orig_data_dir
    utils_mod.REGISTRY_PATH = orig_reg_path
    utils_mod.CONFIG_PATH = orig_cfg_path
    utils_mod.LOG_DIR = orig_log_dir


# ── 测试 ───────────────────────────────────────────────

class TestServe:
    def test_json_output_mode(self):
        """--json 模式返回服务列表 JSON"""
        from http_server_cli.server import ServerManager
        from http_server_cli.dashboard import serve
        mgr = ServerManager()
        mgr.registry.add(
            port=29991, path='/tmp/test', pid=99999,
            started_at=timestamp(),
        )
        captured = __import__('io').StringIO()
        old = sys.stdout
        sys.stdout = captured
        try:
            serve(port=29990, json_output_mode=True)
        finally:
            sys.stdout = old
        data = json.loads(captured.getvalue())
        assert data['command'] == 'dashboard'
        assert data['success'] is True
        assert 'managed' in data['data']

    def test_foreground_starts_server(self):
        """前台模式启动 HTTPServer"""
        from http_server_cli.dashboard import serve
        import socket
        import threading
        import time
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        t = threading.Thread(target=serve, args=(port,), daemon=True)
        t.start()
        time.sleep(0.5)
        from http_server_cli.utils import is_port_in_use
        assert is_port_in_use(port), 'Dashboard should be listening'
        # 关闭监听 socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1)
        try:
            s.connect(('127.0.0.1', port))
        finally:
            s.close()


class TestJsonMode:
    def test_json_with_servers(self):
        """注册了服务时 --json 返回包含服务器列表"""
        from http_server_cli.server import ServerManager
        from http_server_cli.dashboard import serve
        mgr = ServerManager()
        mgr.registry.add(port=8881, path='/tmp/a', pid=10001,
                         started_at=timestamp())
        mgr.registry.add(port=8882, path='/tmp/b', pid=10002,
                         started_at=timestamp())
        captured = __import__('io').StringIO()
        old = sys.stdout
        sys.stdout = captured
        try:
            serve(port=9999, json_output_mode=True)
        finally:
            sys.stdout = old
        data = json.loads(captured.getvalue())
        assert data['success'] is True
        assert data['data']['count'] == 2
        assert 'managed' in data['data']
        ports = {s['port'] for s in data['data']['servers']}
        assert ports == {8881, 8882}

    def test_json_empty(self):
        """无服务时 --json 返回空列表"""
        from http_server_cli.dashboard import serve
        captured = __import__('io').StringIO()
        old = sys.stdout
        sys.stdout = captured
        try:
            serve(port=9998, json_output_mode=True)
        finally:
            sys.stdout = old
        data = json.loads(captured.getvalue())
        assert data['success'] is True
        assert data['data']['count'] == 0
        assert data['data']['servers'] == []


class TestHTMLPage:
    def test_html_page_contains_dashboard_title(self):
        """中文版 HTML 包含中文 UI 元素（CL022：{{TITLE}} 由服务端替换为 HS Dashboard · v… · YYYYMMDD）"""
        from http_server_cli.dashboard import _get_html, _render_html
        html = _get_html()
        assert '{{TITLE}}' in html and 'HS Dashboard' not in html.split('<style>')[0]
        html = _render_html()
        assert 'HS Dashboard' in html
        assert '全部关闭' in html
        assert '<th>Info</th>' in html and '<th>Port</th>' in html
        assert 'fetch' in html or '/api/servers' in html

    def test_html_has_refresh_script(self):
        """HTML 包含自动刷新逻辑"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert 'setInterval' in html
        assert 'loadServers' in html

    def test_html_en_version(self):
        """英文版 HTML 可加载且包含英文 UI 文字"""
        from http_server_cli.dashboard import _render_html
        html = _render_html('en')
        assert 'HS Dashboard' in html
        assert 'Loading...' in html
        assert 'Refresh' in html
        assert 'Kill All' in html
        assert 'Status' in html
        assert 'Last Access' in html
        assert '/en' in html  # language toggle

    def test_html_cn_version_lang_switch(self):
        """中文版 HTML 包含 '/en' 语言切换链接"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        assert '🇨🇳' in html or '/en' in html

    def test_html_en_lang_switch(self):
        """英文版 HTML 包含 '/' 语言切换链接"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('en')
        assert '🇺🇸' in html or '/' in html

    def test_html_error_handler(self):
        """两个版本 HTML 都包含 window.onerror"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'window.onerror' in html

    def test_html_info_and_port_columns(self):
        """中文版 Instances 表列头为 Info / Port（CL020 设计件口径）"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert '<th>Info</th>' in html
        assert '<th>Port</th>' in html

    def test_html_status_column_exists(self):
        """中文版表格包含 Status 列"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert '<th>Status</th>' in html
        for word in ('运行中', '异常响应', '无响应', '已停止'):
            assert word in html          # CL020 D2 四态文案

    def test_html_cpu_column(self):
        """两个版本表格都包含 CPU 列"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'CPU' in html

    def test_html_memory_column(self):
        """中文版表格包含 Memory 列"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert '<th>Memory</th>' in html

    def test_html_last_access_column(self):
        """中文版表格包含 Last Access 列"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert '<th>Last Access</th>' in html

    def test_html_action_column(self):
        """中文版表格包含 Action 列"""
        from http_server_cli.dashboard import _get_html
        html = _get_html()
        assert '<th>Action</th>' in html

    def test_html_version_footer(self):
        """两个版本 HTML 都包含版本号 footer 元素"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'footer-version' in html
            assert 'commands-body' in html

    def test_html_en_columns(self):
        """英文版表格列标题使用英文"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('en')
        assert 'Status' in html
        assert 'Memory' in html
        assert 'Last Access' in html
        assert 'Action' in html


class TestHandlerBehavior:
    def test_dashboard_handler_manager(self):
        """Handler 正确设置 manager"""
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        mgr = ServerManager()
        DashboardHandler.manager = mgr
        assert DashboardHandler.manager is mgr

class TestRestartTailGuard:
    """CL012 OBS-013：dashboard 侧启动必须 tail=False，否则单线程 HTTPServer 被 tail -f 永久阻塞。"""

    def test_daemon_start_with_tail_false_returns_promptly(self, monkeypatch, tmp_path):
        """tail=False ⇒ start() 立刻返回（不 tail -f），且服务最终在监听、可被回收。"""
        import time

        from http_server_cli.server import ServerManager
        from http_server_cli.utils import is_port_in_use

        monkeypatch.setenv('HS_DATA_DIR', str(tmp_path / 'data'))
        site = tmp_path / 'site'
        site.mkdir()
        (site / 'index.html').write_text('<html><body>x</body></html>', encoding='utf-8')

        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()

        manager = ServerManager()
        import faulthandler
        watchdog = faulthandler.dump_traceback_later(30, exit=True)  # 变异/回归时挂起 ⇒ 30s 带栈退出
        try:
            t0 = time.time()
            ok = manager.start(path=str(site), daemon=True, tail=False, port=port)
            elapsed = time.time() - t0
        finally:
            faulthandler.cancel_dump_traceback_later()
        try:
            assert ok is True
            # 关键断言：tail=False 时 start() 不得阻塞（tail -f 会让它永不返回）
            assert elapsed < 5.0, f'tail=False 仍阻塞 {elapsed:.1f}s（tail -f 未关闭）'
            for _ in range(50):                       # 后台服务异步 bind，最多等 5s
                if is_port_in_use(port):
                    break
                time.sleep(0.1)
            assert is_port_in_use(port), '服务应已在监听'
        finally:
            manager.kill(arg=str(port))
            for _ in range(30):
                if not is_port_in_use(port):
                    break
                time.sleep(0.1)


class TestDaemonMode:
    def test_daemon_mode_subprocess(self, monkeypatch):
        """daemon 模式通过子进程启动（不 hang）；子进程数据目录隔离 + **测试自身回收**（O11：不留孤儿/不留真实数据目录残留）"""
        import re
        import signal
        import time

        import subprocess

        from http_server_cli.dashboard import serve
        from http_server_cli.utils import is_process_alive, is_port_in_use
        # 子进程继承 HS_DATA_DIR ⇒ 其 managed 登记落在临时目录，不回写 ~/.http-server.cli
        child_dir = tempfile.mkdtemp(prefix='hs_test_daemon_')
        monkeypatch.setenv('HS_DATA_DIR', child_dir)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()

        def _stat(pid):
            """ps 状态：'' = 已不存在，'Z…' = 僵尸（已退出，待父进程 reaped）"""
            if not pid:
                return ''
            try:
                r = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='],
                                   capture_output=True, text=True, timeout=5)
                return r.stdout.strip()
            except Exception:                      # noqa: BLE001
                return ''

        def _reap(pid):
            """回收 daemon（setsid 后自成一进程组）：SIGTERM → 轮询 → SIGKILL"""
            if not pid:
                return
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                return
            for _ in range(20):
                time.sleep(0.05)
                if not is_process_alive(pid):
                    return
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

        captured = __import__('io').StringIO()
        old = sys.stdout
        sys.stdout = captured
        try:
            serve(port=port, daemon=True)
        finally:
            sys.stdout = old
        output = captured.getvalue()
        m = re.search(r'PID: (\d+)', output)
        pid = int(m.group(1)) if m else None
        try:
            assert 'daemon' in output
            assert 'PID:' in output
            assert pid and is_process_alive(pid)          # 子进程确实起来了
            for _ in range(40):                            # 就绪等待 ≤2s
                if is_port_in_use(port):
                    break
                time.sleep(0.05)
            assert is_port_in_use(port)                    # 且真的在监听（非空转）
            # 子进程自身把 dashboard 登记写进 HS_DATA_DIR（证明隔离生效、未污染真实数据目录）
            child_reg = os.path.join(child_dir, 'registry-managed.json')
            for _ in range(40):
                if os.path.exists(child_reg):
                    break
                time.sleep(0.05)
            entries = json.load(open(child_reg)).get('services', []) if os.path.exists(child_reg) else []
            assert any(e.get('name') == 'dashboard' and e.get('pid') == pid for e in entries), entries
        finally:
            _reap(pid)
        for _ in range(60):
            if not is_port_in_use(port):
                break
            time.sleep(0.05)
        assert not is_port_in_use(port)                    # 断言：端口已释放（无孤儿 listener）
        # 允许短暂僵尸态（已退出、尚未被父进程 wait 回收）；不得是运行态（'S','R' 等）
        st = _stat(pid)
        assert st == '' or st.startswith('Z'), '守护进程仍存活：pid=%s stat=%s' % (pid, st)


class TestDashboardUrlWithIndex:
    def test_dashboard_html_appends_index_page_in_js(self):
        """Dashboard HTML 的 JS 应包含 index_page 拼接逻辑"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert "s.index_page && s.index_page !== 'index.html'" in html
            assert "u += '/' + s.index_page" in html


class TestApiEndpoints:
    def test_api_ping_missing_port(self):
        """/api/ping 不存在的端口返回 alive=False"""
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        import json
        mgr = ServerManager()
        DashboardHandler.manager = mgr
        handler = DashboardHandler.__new__(DashboardHandler)
        handler.manager = mgr
        handler._json = lambda d, s=200: setattr(handler, '_resp', (d, s))
        handler._handle_ping(99999)
        resp, _ = handler._resp
        assert resp['success']
        assert resp['alive'] is False

    def test_api_log_empty(self):
        """/api/log 不存在日志文件时返回空字符串"""
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        mgr = ServerManager()
        DashboardHandler.manager = mgr
        handler = DashboardHandler.__new__(DashboardHandler)
        handler.manager = mgr
        handler._json = lambda d, s=200: setattr(handler, '_resp', (d, s))
        handler._handle_log(99999)
        resp, _ = handler._resp
        assert resp['success']
        assert resp['log'] == ''

    def test_dashboard_html_has_status_states(self):
        """中文版 HTML 含 Status 四态文案"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        assert '运行中' in html and '无响应' in html

    def test_html_en_has_status_column(self):
        """英文版 HTML 包含 Status 列（健康并入 Status 四态，CL020）"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('en')
        assert '<th>Status</th>' in html
        assert 'Running' in html

    def test_html_has_search_input(self):
        """两个版本 HTML 都包含搜索输入框"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'search-input' in html
            assert 'doFilter' in html

    def test_html_has_copy_btn(self):
        """两个版本 HTML 都包含复制按钮"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'copyURL' in html
            assert 'clipboard' in html

    def test_html_has_ping(self):
        """两个版本 HTML 都包含 pingServer 和 _healthCache"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'pingServer' in html
            assert '_healthCache' in html

    def test_html_has_log_viewer(self):
        """两个版本 HTML 的 showServerInfo 调用 /api/log"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert '/api/log/' in html

    def test_api_info_has_version_and_commands(self):
        """/api/info 返回版本号和命令列表"""
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        mgr = ServerManager()
        DashboardHandler.manager = mgr
        handler = DashboardHandler.__new__(DashboardHandler)
        handler.manager = mgr
        handler._json = lambda d, s=200: setattr(handler, '_resp', (d, s))
        handler._handle_get_info()
        resp, _ = handler._resp
        assert resp['success']
        assert 'version' in resp
        assert len(resp['commands']) > 5


# ── CL020：双页签（Instances / Webs）+ 指令型菜单项 ─────────────────

class TestDashboardDualTabsUI:
    def test_two_tabs_with_counts(self):
        """两个页签带计数占位（Instances(N) / Webs(N)）"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'Instances(<span id="instances-count">' in html
            assert 'Webs(<span id="webs-count">' in html

    def test_info_cell_shows_index_and_folder(self):
        """Info 两行：Index: {index-page} / Folder: {folder-path}"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        assert 'Index: ' in html
        assert 'Folder: ' in html
        assert 'showServerInfo(' in html          # 点击弹框

    def test_port_cell_opens_new_tab_and_copies(self):
        """Port 展示 '{Port} ↗📋'：新页签打开 + 复制"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        assert 'target="_blank"' in html
        assert '↗</a>' in html
        assert 'copyURL(event' in html

    def test_status_and_action_single_line_ellipsis(self):
        """Status / Action 单行 + 省略号截断"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert '.status-cell, .action-cell { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }' in html

    def test_action_has_four_buttons(self):
        """Action 四个动作：关闭 / 重启 / 复制指令 / 存为 Web"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        for hook in ('confirmClose(', 'restartServer(', 'copyInstanceCmd(', 'openWebFormFromInstance('):
            assert hook in html

    def test_webs_tab_crud_hooks(self):
        """Webs 页签接 4 个 /api/web/* 端点"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            for ep in ('/api/web/list', '/api/web/add', '/api/web/update', '/api/web/remove'):
                assert ep in html

    def test_instance_json_modal_shows_command_and_json(self):
        """Info 弹框展示指令 + JSON.stringify 结果"""
        from http_server_cli.dashboard import _get_html
        html = _get_html('zh')
        assert 'instanceCmd(s, true)' in html
        assert 'JSON.stringify(info, null, 2)' in html


class TestLastAccessFormat:
    def test_iso_to_mmdd_hhmmss(self):
        from http_server_cli.dashboard import _fmt_last_access
        assert _fmt_last_access('2026-12-20T18:17:14') == '12/20 18:17:14'
        assert _fmt_last_access('2026-12-20 18:17:14.123456') == '12/20 18:17:14'

    def test_empty_and_none(self):
        from http_server_cli.dashboard import _fmt_last_access
        assert _fmt_last_access('') == ''
        assert _fmt_last_access(None) == ''


class TestWebRegistryApi:
    """`/api/web/*` 与 `hs web` 同库同口径。"""

    @staticmethod
    def _handler(body=None):
        import io
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        h = DashboardHandler.__new__(DashboardHandler)
        h.manager = ServerManager()
        h._resp = None
        h._json = lambda d, s=200: setattr(h, '_resp', (d, s))
        h._error = lambda msg, s=404: setattr(h, '_resp', ({'error': msg, 'success': False}, s))
        if body is not None:
            raw = json.dumps(body).encode('utf-8')
            h.headers = {'Content-Length': str(len(raw))}
            h.rfile = io.BytesIO(raw)
        return h

    def test_web_list_matches_cli_store(self):
        from http_server_cli.services import ServiceStore
        ServiceStore().add('demo', 'hs /tmp/demo -p 8099 -d',
                           url='http://127.0.0.1:8099', port=8099, use_port=True)
        h = self._handler()
        h._handle_web_list()
        resp, status = h._resp
        assert status == 200 and resp['success']
        assert resp['data']['count'] == 1
        svc = resp['data']['services'][0]
        assert svc['name'] == 'demo' and svc['port'] == 8099
        assert 'domain_risk' in svc and 'duplicates' in resp['data']

    def test_web_add_ok_then_duplicate_cmd_409(self):
        h = self._handler({'name': 'a', 'cmd': 'dk server start --daemon --open', 'url': '', 'open': 'url'})
        h._handle_web_add()
        resp, status = h._resp
        assert status == 200 and resp['success'] and resp['data']['name'] == 'a'
        h2 = self._handler({'name': 'b', 'cmd': 'dk server start --daemon --open'})
        h2._handle_web_add()
        resp2, status2 = h2._resp
        assert status2 == 409 and resp2['success'] is False and 'a' in resp2['error']

    def test_web_add_rejects_bad_name_and_hs_domain(self):
        h = self._handler({'name': 'bad name!', 'cmd': 'x'})
        h._handle_web_add()
        assert h._resp[1] == 400
        h2 = self._handler({'name': 'hsx', 'cmd': 'hs /tmp/x -p 8098 -d', 'use_domain': True})
        h2._handle_web_add()
        assert h2._resp[1] == 400

    def test_web_add_force_overwrites(self):
        from http_server_cli.services import ServiceStore
        ServiceStore().add('a', 'dk server start', port=8001, use_port=True)
        h = self._handler({'name': 'a', 'cmd': 'dk server start', 'port': 8002, 'use_port': True, 'force': True})
        h._handle_web_add()
        resp, status = h._resp
        assert status == 200 and resp['data']['port'] == 8002

    def test_web_update_and_remove(self):
        from http_server_cli.services import ServiceStore
        ServiceStore().add('demo', 'hs /tmp/demo -p 8099 -d', port=8099, use_port=True)
        h = self._handler({'name': 'demo', 'url': 'http://127.0.0.1:8099', 'open': 'both'})
        h._handle_web_update()
        resp, status = h._resp
        assert status == 200
        assert resp['data']['url'] == 'http://127.0.0.1:8099'
        assert resp['data']['open'] == 'both'
        h2 = self._handler({'name': 'demo'})
        h2._handle_web_remove()
        assert h2._resp[1] == 200 and h2._resp[0]['success']
        h3 = self._handler({'name': 'demo'})
        h3._handle_web_remove()
        assert h3._resp[1] == 404

    def test_web_update_unknown_is_404(self):
        h = self._handler({'name': 'nope', 'cmd': 'x'})
        h._handle_web_update()
        assert h._resp[1] == 404

    def test_web_update_rename_and_conflict_409(self):
        """CL022：/api/web/update 支持 new_name；新名冲突 409 / 非法名 400。"""
        from http_server_cli.services import ServiceStore
        ServiceStore().add('a', 'echo a')
        ServiceStore().add('b', 'echo b')
        h = self._handler({'name': 'a', 'new_name': 'c'})
        h._handle_web_update()
        resp, status = h._resp
        assert status == 200 and resp['data']['name'] == 'c'
        h2 = self._handler({'name': 'c', 'new_name': 'b'})
        h2._handle_web_update()
        assert h2._resp[1] == 409 and h2._resp[0]['success'] is False
        h3 = self._handler({'name': 'c', 'new_name': 'bad name!'})
        h3._handle_web_update()
        assert h3._resp[1] == 400

    def test_status_payload_is_superset_of_cli_start_json(self):
        """D1：/api/status 的 data 覆盖 `hs <path> -i <index> -p <port> -d --json` 的 data 键 + 展示字段。"""
        from http_server_cli.server import ServerManager
        mgr = ServerManager()
        mgr.registry.add(port=18099, path='/tmp/proj', pid=os.getpid(),
                         domain='127.0.0.1', index_page='index.html', daemon=True)
        h = self._handler()
        h.manager = mgr
        h._handle_get_status(18099)
        resp, status = h._resp
        assert status == 200 and resp['data']['found']
        for key in ('url', 'port', 'path', 'pid', 'started_at', 'index_page', 'stats', 'duration',
                    'last_access_display'):
            assert key in resp['data']
        assert resp['data']['url'] == 'http://127.0.0.1:18099/index.html'

    def test_servers_list_has_last_access_display(self):
        from http_server_cli.server import ServerManager
        mgr = ServerManager()
        mgr.registry.add(port=18098, path='/tmp/proj2', pid=os.getpid(),
                         domain='127.0.0.1', index_page='index.html')
        h = self._handler()
        h.manager = mgr
        servers = h._get_server_list()['servers']
        row = [x for x in servers if x['port'] == 18098][0]
        assert 'last_access_display' in row


class TestEnsureDashboard:
    """`hs dashboard --url --json` 契约（tool-nav 指令型菜单项：≤15s 返回 data.url）。"""

    def _free_port(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        return port

    def test_ensure_dashboard_started_then_running(self, monkeypatch, tmp_path):
        import importlib
        import signal
        import time
        from http_server_cli import dashboard as dash_mod
        from http_server_cli.utils import is_port_in_use
        # 父子进程都落同一沙箱（不碰真实 ~/.http-server.cli）
        data_dir = tmp_path / 'data'
        data_dir.mkdir()
        monkeypatch.setattr('http_server_cli.utils.DATA_DIR', str(data_dir))
        monkeypatch.setattr('http_server_cli.utils.LOG_DIR', str(data_dir / 'logs'))
        monkeypatch.setattr(dash_mod, 'LOG_DIR', str(data_dir / 'logs'))
        monkeypatch.setenv('HS_DATA_DIR', str(data_dir))
        port = self._free_port()
        info = dash_mod.ensure_dashboard(port=port, wait_s=10.0)
        pid = info['pid']
        try:
            assert info['state'] == 'started'
            assert info['url'] == f'http://127.0.0.1:{port}/'
            assert is_port_in_use(port)
            info2 = dash_mod.ensure_dashboard(port=port, wait_s=10.0)
            assert info2['state'] == 'running' and info2['port'] == port
        finally:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
            for _ in range(60):
                if not is_port_in_use(port):
                    break
                time.sleep(0.05)
        assert not is_port_in_use(port)


class TestDashboardUrlCli:
    """`hs dashboard --url [--json]`：指令型菜单项契约（tool-nav 白名单 hs + 要 data.url）。"""

    def _run(self, monkeypatch, capsys, argv, fake=None, ret=None, err=None):
        import sys as _sys
        from http_server_cli.cli import main
        monkeypatch.setattr('http_server_cli.cli.ensure_storage', lambda: None)
        if err is not None:
            def boom(port=8180, wait_s=10.0):
                raise RuntimeError(err)
            monkeypatch.setattr('http_server_cli.dashboard.ensure_dashboard', boom)
        else:
            monkeypatch.setattr('http_server_cli.dashboard.ensure_dashboard',
                                lambda port=8180, wait_s=10.0: fake)
        monkeypatch.setattr(_sys, 'argv', argv)
        code = None
        try:
            main()
        except SystemExit as e:
            code = e.code
        return capsys.readouterr().out, code

    def test_url_json_envelope(self, monkeypatch, capsys):
        info = {'url': 'http://127.0.0.1:8180/', 'port': 8180, 'pid': 4242,
                'state': 'started', 'elapsed_ms': 12}
        out, code = self._run(monkeypatch, capsys, ['hs', 'dashboard', '--url', '--json'], fake=info)
        assert code is None
        payload = json.loads(out[out.index('{'):])
        assert payload['success'] is True
        assert payload['data']['url'] == 'http://127.0.0.1:8180/'
        assert payload['data']['state'] == 'started'

    def test_url_plain_prints_url_only(self, monkeypatch, capsys):
        info = {'url': 'http://127.0.0.1:8180/', 'port': 8180, 'pid': 4242,
                'state': 'running', 'elapsed_ms': 3}
        out, code = self._run(monkeypatch, capsys, ['hs', 'dashboard', '--url'], fake=info)
        assert code is None and out.strip() == 'http://127.0.0.1:8180/'

    def test_url_json_failure_envelope_rc1(self, monkeypatch, capsys):
        out, code = self._run(monkeypatch, capsys, ['hs', 'dashboard', '--url', '--json'],
                              err='dashboard not ready within 10.0s')
        assert code == 1
        payload = json.loads(out[out.index('{'):])
        assert payload['success'] is False and 'not ready' in payload['error']

    def test_help_mentions_url(self):
        from http_server_cli.cli import _HELP
        text = '\n'.join(_HELP) if isinstance(_HELP, (list, tuple)) else str(_HELP)
        assert '--url' in text and '指令型菜单项' in text


# ── CL022：标题三段 / 工具栏随页签 / hash 记忆 / Web 表 5 列 / stale registry 修复 ──

class TestCl022FreshRegistry:
    """dashboard 启动后新注册的实例必须能被 /api/status /api/kill /api/kill-all 看到。

    旧实现：DashboardHandler 持有 serve() 时的 ServerManager（registry 快照停在启动那一刻），
    `/api/servers` 却每次新建 ⇒ 列表有、ping/status/kill 查不到 ⇒ 前端永远 🔴 无响应且 Close 404。
    """

    @staticmethod
    def _handler():
        from http_server_cli.dashboard import DashboardHandler
        from http_server_cli.server import ServerManager
        h = DashboardHandler.__new__(DashboardHandler)
        h.manager = ServerManager()          # 快照：此刻 registry 为空
        h._resp = None
        h._json = lambda d, s=200: setattr(h, '_resp', (d, s))
        h._error = lambda msg, s=404: setattr(h, '_resp', ({'error': msg, 'success': False}, s))
        return h

    def test_status_sees_entry_added_after_handler_built(self):
        from http_server_cli.registry import Registry
        h = self._handler()
        Registry().add(port=18765, path='/tmp/late', pid=999999, domain='127.0.0.1')
        h._handle_get_status(18765)
        resp, status = h._resp
        assert status == 200 and resp['data']['found'] is True
        assert resp['data']['port'] == 18765

    def test_kill_sees_entry_added_after_handler_built(self):
        from http_server_cli.registry import Registry
        h = self._handler()
        Registry().add(port=18766, path='/tmp/late2', pid=999999, domain='127.0.0.1')
        h._handle_kill(18766)
        resp, status = h._resp
        assert status == 200 and resp['success'] is True and resp['data']['killed'] is False
        assert Registry().find(port=18766) is None          # 登记已删、未 404

    def test_kill_all_sees_entry_added_after_handler_built(self):
        from http_server_cli.registry import Registry
        h = self._handler()
        Registry().add(port=18767, path='/tmp/late3', pid=999999, domain='127.0.0.1')
        h._handle_kill_all()
        resp, status = h._resp
        assert status == 200 and resp['data']['total'] == 1


class TestCl022TitleAndToolbar:
    def test_title_three_segments(self):
        """title = HS Dashboard · v{major.minor} · {YYYYMMDD}（日期同 __release_date__）"""
        from http_server_cli import __version__, __release_date__
        from http_server_cli.dashboard import _dashboard_title
        short = '.'.join(__version__.split('.')[:2])
        want = f"HS Dashboard · v{short} · {__release_date__.replace('-', '')}"
        assert _dashboard_title() == want

    def test_title_degrades_without_date(self, monkeypatch):
        import http_server_cli
        from http_server_cli.dashboard import _dashboard_title
        monkeypatch.setattr(http_server_cli, '__release_date__', '')
        assert _dashboard_title().startswith('HS Dashboard · v')
        assert _dashboard_title().count('·') == 1

    def test_render_html_substitutes_placeholder(self):
        """CL023：<title> 三段不变，h1 只显示简名 HS Dashboard（无版本/日期）"""
        from http_server_cli.dashboard import _render_html
        for lang in ('zh', 'en'):
            html = _render_html(lang)
            assert '{{TITLE}}' not in html
            assert '<title>HS Dashboard · v' in html
            h1 = html.split('<h1>')[1].split('</h1>')[0]
            assert 'HS Dashboard' in h1
            assert '·' not in h1 and 'v1.' not in h1

    def test_modal_enter_submits_primary(self):
        """CL023：弹框内 INPUT 上回车 = 点主按钮（保存）；输入法组词态与 SELECT 不触发"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert "document.addEventListener('keydown'" in html
            assert "e.key !== 'Enter'" in html
            assert 'e.isComposing || e.keyCode === 229' in html
            assert "t.tagName !== 'INPUT'" in html
            assert "button.btn-primary" in html
            assert 'modal-overlay' in html.split("document.addEventListener('keydown'")[1][:200]

    def test_toolbar_buttons_switch_with_tab(self):
        """工具栏：Instances → Refresh + Kill All；Webs → Refresh + Add（Add 从 panel-webs 挪到工具栏）"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert re.search(r'<div class="header-toolbar">.*?btn-refresh.*?btn-kill-all.*?btn-web-add',
                             html, re.S), lang
            assert 'onclick="refreshAll()"' in html
            assert "document.getElementById('btn-web-add').style.display = name === 'webs' ? '' : 'none'" in html

    def test_panel_webs_contains_only_table_wrap(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert re.search(r'<div id="panel-webs" style="display:none">\s*<div class="table-wrap">', html)
            panel = html.split('<div id="panel-webs" style="display:none">')[1].split('</table></div>')[0]
            assert 'btn-web-add' not in panel and '<button' not in panel

    def test_tab_hash_memory(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'location.hash' in html
            assert 'history.replaceState' in html
            assert 'switchTab(initialTab())' in html
            assert "h === 'webs'" in html
            assert 'syncLangLinks' in html

    def test_web_table_five_columns_in_order(self):
        """Web 表列：Name / CMD / Port / Open / Action（URL 列已去掉）"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            m = re.search(r'<th>Name</th>(.*?)</tr>', html, re.S)
            cols = ['Name'] + re.findall(r'<th>(.*?)</th>', m.group(1))
            assert cols == ['Name', 'CMD', 'Port', 'Open', 'Action'], lang

    def test_web_port_cell_links_and_copies(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert "s.url || (port ? ('http://127.0.0.1:' + port) : '')" in html
            assert "port + ' ↗</a>'" in html
            assert 'copyURL(event' in html
            assert "hs web show ' + s.name + ' --json'" in html

    def test_web_name_click_opens_modal(self):
        from http_server_cli.dashboard import _get_html
        zh = _get_html('zh')
        assert 'showWebInfo(' in zh
        assert 'Web JSON（hs web show 输出）' in zh
        en = _get_html('en')
        assert 'Web JSON (hs web show output)' in en

    def test_web_edit_allows_rename(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert "payload.new_name = name" in html
            assert 'hintRename' in html
            # 编辑态 name 不再只读
            assert 'readonly' not in html.split('id="wf-name"')[1].split('>')[0]


# ── CL024：dashboard v2.0（单表格页面结构规范 + 外链切页签 + footer v1.0|v2.0 切换） ──

class TestCl024DashboardV2:
    def test_v2_render_title_and_tabs(self):
        from http_server_cli.dashboard import _render_html
        for lang in ('zh', 'en'):
            html = _render_html(lang, 'v2')
            assert '{{TITLE}}' not in html
            assert '<title>HS Dashboard · v' in html
            assert 'data-table' in html and 'wc-footer' in html

    def test_v2_route_dispatch(self):
        """do_GET：1.8.0 起 / 与 /en 默认 v2；/v1、/v1/en 保留旧版；/v2 别名与 ?lang= 仍可用"""
        from http_server_cli.dashboard import DashboardHandler

        def get_html(path, accept='zh-CN'):
            h = DashboardHandler.__new__(DashboardHandler)
            h.path = path
            h.headers = {'Accept-Language': accept}
            got = {}
            h._html = lambda c: got.setdefault('html', c)
            h.do_GET()
            return got['html']

        zh_v2 = get_html('/')
        assert 'id="wcFooter"' in zh_v2 and '数据源' in zh_v2
        en_v2 = get_html('/en')
        assert 'Auto refresh: 60s' in en_v2
        assert 'id="wcFooter"' in en_v2
        assert get_html('/v2') == zh_v2 and get_html('/v2/en') == en_v2
        assert 'Auto refresh: 60s' in get_html('/', accept='en-US')
        assert '数据源' in get_html('/en', accept='en-US') or '数据源' in get_html('/?lang=zh&tab=webs')
        v1 = get_html('/v1')
        assert 'header-toolbar' in v1 and 'id="wcFooter"' not in v1
        assert 'header-toolbar' in get_html('/v1/en') and 'id="wcFooter"' not in get_html('/v1/en')

    def test_v2_spec_block_order(self):
        """六区块 DOM 序：tabs-row → table-header → table-desc → table-wrap → wc-footer"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang, 'v2')
            markers = ['class="tabs-row no-tabs"', 'class="table-header"', 'class="table-desc"',
                       'class="table-wrap"', 'id="wcFooter"']
            idx = [html.index(m) for m in markers]
            assert idx == sorted(idx), (lang, idx)

    def test_v2_footer_three_lines_no_brand(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang, 'v2')
            footer = html.split('id="wcFooter"')[1].split('<div id="toast">')[0]
            assert footer.count('class="wc-footer-line') == 3
            assert 'wc-footer-brand' not in html
            assert 'id="wc-generated"' in footer and 'id="wcNote"' in footer and 'id="wc-version"' in footer

    def test_v2_external_tab_links_and_footer_switch(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang, 'v2')
            assert 'id="tablink-webs"' in html and 'id="tablink-instances"' in html
            assert '?tab=webs' in html and '?tab=instances' in html
            assert "classList.toggle('active', _tab === 'webs')" in html
            assert 'URLSearchParams(location.search)' in html
            # footer 版本行内的 v1.0|v2.0 切换
            assert 'id="sw-v1"' in html and 'id="sw-v2"' in html
            assert 'dashboard v1.0' in html and 'dashboard v2.0' in html
            assert "getElementById('sw-v1').setAttribute('href', v1Href())" in html
            # 1.8.0 默认入口 = v2：v1 退到 /v1（en /v1/en），zh 链接带 lang=zh 防 Accept-Language 抢走
            assert "var _V2_ZH = '/';" in html and "var _V2_EN = '/en';" in html
            assert "var _V1_ZH = '/v1';" in html and "var _V1_EN = '/v1/en';" in html
            assert 'id="sw-v1" href="/v1"' in html and 'id="sw-v2" href="/"' in html
            assert "_V2_ZH + '?lang=zh'" in html and "_V1_ZH + '?lang=zh'" in html

    def test_v2_keeps_all_features(self):
        """功能不回退：弹框 / 改名 / 回车 / 轮询 / 搜索 / 全屏 / CSV / 空态 / 行数 pill"""
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang, 'v2')
            for token in ('function showServerInfo(', 'function showWebInfo(', 'function openWebFormEdit(',
                          'payload.new_name = name', 'e.isComposing',
                          "document.addEventListener('keydown'", 'setInterval(',
                          'function doSearch(', 'function exportCSV(', 'function toggleFullscreen(',
                          'function renderInstances(', 'function renderWebs(', 'function killAll(',
                          'id="statTotal"', 'id="statFilteredPill"', 'id="emptyState"',
                          'id="exportBtn"', 'id="fsBtn"', 'id="search-input"',
                          'data-gen=""', 'function renderGeneratedAgo('):
                assert token in html, (lang, token)

    def test_v1_footer_has_v2_switch(self):
        from http_server_cli.dashboard import _get_html
        for lang in ('zh', 'en'):
            html = _get_html(lang)
            assert 'id="sw-v2"' in html and 'dashboard v2.0' in html
            assert 'dashboard v1.0' in html
            expect = '/en?tab=' if lang == 'en' else '/?lang=zh&tab='
            assert expect + "' + _activeTab" in html
            # 1.8.0：v1 自己的地址退到 /v1（en /v1/en），语言切换不再指向 /
            if lang == 'en':
                assert 'href="/v1/en" class="active">🇺🇸' in html and 'href="/v1?lang=zh">🇨🇳' in html
                assert '<a href="/v1/en" style' in html
            else:
                assert 'href="/v1?lang=zh" class="active">🇨🇳' in html and 'href="/v1/en">🇺🇸' in html
                assert '<a href="/v1" style' in html

    def test_info_api_has_release_date(self):
        from http_server_cli.dashboard import DashboardHandler
        h = DashboardHandler.__new__(DashboardHandler)
        h._resp = None
        h._json = lambda d, s=200: setattr(h, '_resp', (d, s))
        h._handle_get_info()
        resp, status = h._resp
        assert status == 200 and resp['release_date'] and resp['version']

    def test_v2_shares_v1_t_dictionary_shape(self):
        """中英两份 v2 只差 T 块（除 T 块外字节相同）"""
        from http_server_cli.dashboard import _get_html
        zh = _get_html('zh', 'v2').split('// <T>')[0]
        en = _get_html('en', 'v2').split('// <T>')[0]
        zh = zh.replace('lang="zh-CN"', 'lang="en"')
        assert zh.split('<style>')[1].split('</style>')[0] == en.split('<style>')[1].split('</style>')[0]
