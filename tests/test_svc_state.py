# -*- coding: utf-8 -*-
"""SVC_STATE 注入钩子测试 — HTTP-SERVER-CL009（转交件判据 H1~H4）

覆盖：
- H1 响应含且仅含一个 BOARD_SVC_STATE 块
- H2 块 JSON 可解析、mode=live、running.pid 与服务进程一致
- H3 磁盘文件不含块（注入只在响应层，file:// 直开无块）
- H4 未启用注入时页面仍 200 且无块；非 HTML 资源永不注入
- 附加：fingerprint 口径、`</` 转义、Range 与注入的交互（注入响应忽略 Range）
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import HTTPServer

import pytest

from http_server_cli import __release_date__, __version__
from http_server_cli import registry as registry_mod
from http_server_cli import svc_state
from http_server_cli.handler import create_handler

pytestmark = pytest.mark.spec("svc-state-injection")

BLOCK_RE = re.compile(
    r'<script id="BOARD_SVC_STATE" type="application/json">(.*?)</script>', re.S)

INDEX_HTML = (
    '<!DOCTYPE html><html><head><title>t</title></head>'
    '<body><h1>board</h1></body></html>'
)


# ── 工具 ─────────────────────────────────────────────

@contextmanager
def serve(directory, inject=False, started_at=None):
    """起一个真实 HTTPServer（端口 0），yield (base_url, port)。"""
    handler_cls = create_handler(directory, inject_svc_state=inject,
                                 svc_started_at=started_at)
    handler_cls.log_message = lambda *a, **k: None   # 静音访问日志
    httpd = HTTPServer(('127.0.0.1', 0), handler_cls)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{port}', port
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def fetch(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, resp.read().decode('utf-8')


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'index.html').write_text(INDEX_HTML, encoding='utf-8')
    (tmp_path / 'other.html').write_text(INDEX_HTML, encoding='utf-8')
    (tmp_path / 'style.css').write_text('body{color:#000}', encoding='utf-8')
    return tmp_path


# ── 纯函数层 ─────────────────────────────────────────

class TestSchema:
    def test_build_svc_state_schema(self):
        state = svc_state.build_svc_state(pid=os.getpid(), port=8083,
                                          started_at='2026-11-28T10:00:00')
        # §2-17a ② 键集（CL010 SEC-003 补齐）
        assert set(state) == {'mode', 'generated_at', 'running', 'source',
                              'stale', 'stale_reason', 'restart_cmd', 'fingerprint'}
        assert state['mode'] == 'live'
        assert set(state['running']) == {
            'version', 'release_date', 'pid', 'port', 'started_at', 'uptime_s',
            'uptime_h', 'rss_kb', 'rss_mb', 'cpu_pct', 'mem_pct', 'fingerprint'}
        assert set(state['source']) == {'version', 'release_date', 'fingerprint'}
        assert state['running']['version'] == __version__
        assert state['running']['release_date'] == __release_date__
        assert state['running']['pid'] == os.getpid()
        assert state['running']['port'] == 8083
        assert isinstance(state['running']['uptime_s'], int)
        assert state['running']['uptime_s'] >= 0
        assert state['stale'] is False and state['stale_reason'] == ''
        assert state['restart_cmd'] == ''
        # 无外部 state 文件 ⇒ source 与 running 同源
        assert state['source']['fingerprint'] == state['running']['fingerprint'] == state['fingerprint']

    def test_fingerprint_is_stable_and_pid_scoped(self):
        a = svc_state.compute_fingerprint('1.6.0', 8083, 100)
        b = svc_state.compute_fingerprint('1.6.0', 8083, 100)
        c = svc_state.compute_fingerprint('1.6.0', 8083, 101)
        assert a == b and a != c
        assert len(a) == 8, '§2-17a ②：fingerprint 一律截 8 位'

    def test_uptime_parsing(self):
        assert svc_state.compute_uptime_s(None) is None
        assert svc_state.compute_uptime_s('not-a-date') is None
        assert svc_state.compute_uptime_s('2000-01-01T00:00:00') > 0

    def test_metrics_unknown_pid_keeps_keys(self):
        metrics = svc_state.read_process_metrics(999999)
        assert set(metrics) == {'rss_kb', 'rss_mb', 'cpu_pct', 'mem_pct'}
        assert all(v is None for v in metrics.values())


class TestRender:
    def test_block_is_ascii_and_escapes_angle_bracket(self):
        block = svc_state.render_block({'mode': 'live', 'note': '</script>危险'})
        # 块整体纯 ASCII（ensure_ascii）⇒ 任何 charset 的页面都可安全拼接
        block.encode('ascii')
        payload = block.split('>', 1)[1].rsplit('</script>', 1)[0]
        assert '<' not in payload, '§2-17a ⑥：JSON 内所有 < 必须转义 \\u003c'
        assert '\\u003c' in payload
        assert json.loads(payload) == {'mode': 'live', 'note': '</script>危险'}

    def test_inject_before_last_body(self):
        body = b'<html><body>a</body></html>'
        out = svc_state.inject_into_html(body, '<script id="BOARD_SVC_STATE"></script>')
        assert out.index(b'BOARD_SVC_STATE') < out.lower().rindex(b'</body>')
        assert out.endswith(b'</body></html>')

    def test_inject_without_body_appends(self):
        out = svc_state.inject_into_html(b'<h1>x</h1>', '<script id="BOARD_SVC_STATE"></script>')
        assert b'BOARD_SVC_STATE' in out and out.startswith(b'<h1>x</h1>')

    def test_injection_is_idempotent(self):
        body = b'<html><body>a</body></html>'
        once = svc_state.inject_into_html(body, '<script id="BOARD_SVC_STATE"></script>')
        twice = svc_state.inject_into_html(once, '<script id="BOARD_SVC_STATE"></script>')
        assert once == twice
        assert twice.count(b'id="BOARD_SVC_STATE"') == 1

    def test_page_js_referencing_id_does_not_suppress_injection(self):
        """CL010 SEC-001 回归：消费方 JS 里的 getElementById 不算「已有块」。"""
        body = (b'<html><body><script>'
                b'var s=document.getElementById("BOARD_SVC_STATE");'
                b'</script></body></html>')
        out = svc_state.inject_into_html(body, '<script id="BOARD_SVC_STATE"></script>')
        assert svc_state.has_injected_block(out)
        assert out.count(b'BOARD_SVC_STATE') == 2   # 页面 JS 1 处 + 注入块 1 处

    def test_comment_mentioning_id_does_not_suppress_injection(self):
        body = b'<html><body><!-- BOARD_SVC_STATE --></body></html>'
        out = svc_state.inject_into_html(body, '<script id="BOARD_SVC_STATE"></script>')
        assert svc_state.has_injected_block(out)

    def test_is_injectable(self):
        assert svc_state.is_injectable('/x/index.html')
        assert svc_state.is_injectable('/x/INDEX.HTM')
        assert not svc_state.is_injectable('/x/app.css')
        assert not svc_state.is_injectable('/x/data.json')


# ── HTTP 集成（判据 H1/H2/H3/H4） ─────────────────────

class TestHttpInjection:
    def test_h1_h2_single_parseable_block_with_runtime_pid(self, site):
        with serve(site, inject=True) as (base, port):
            status, body = fetch(f'{base}/index.html')
        assert status == 200
        blocks = BLOCK_RE.findall(body)
        assert len(blocks) == 1, 'H1：含且仅含一个块'
        state = json.loads(blocks[0].replace('<\\/', '</'))
        assert state['mode'] == 'live'
        assert state['running']['pid'] == os.getpid()
        assert state['running']['port'] == port
        assert state['running']['version'] == __version__
        assert len(state['fingerprint']) == 8
        assert state['running']['fingerprint'] == state['fingerprint']
        assert 'stale' in state and state['stale'] is False

    def test_h3_disk_file_never_contains_block(self, site):
        target = site / 'index.html'
        before = target.read_text(encoding='utf-8')
        with serve(site, inject=True) as (base, _):
            fetch(f'{base}/index.html')
        assert target.read_text(encoding='utf-8') == before
        assert 'BOARD_SVC_STATE' not in before

    def test_h4_disabled_serves_original_page(self, site):
        with serve(site, inject=False) as (base, _):
            status, body = fetch(f'{base}/index.html')
        assert status == 200
        assert 'BOARD_SVC_STATE' not in body
        assert '<h1>board</h1>' in body

    def test_non_html_never_injected(self, site):
        with serve(site, inject=True) as (base, _):
            status, body = fetch(f'{base}/style.css')
        assert status == 200
        assert 'BOARD_SVC_STATE' not in body

    def test_directory_request_injects_index(self, site):
        with serve(site, inject=True) as (base, _):
            status, body = fetch(f'{base}/')
        assert status == 200
        assert len(BLOCK_RE.findall(body)) == 1

    def test_injected_response_ignores_range(self, site):
        with serve(site, inject=True) as (base, _):
            status, body = fetch(f'{base}/index.html', headers={'Range': 'bytes=0-9'})
        assert status == 200, '注入响应忽略 Range（字节已变，206 语义失效）'
        assert BLOCK_RE.search(body) is not None

    def test_range_still_works_when_disabled(self, site):
        with serve(site, inject=False) as (base, _):
            req = urllib.request.Request(
                f'{base}/index.html', headers={'Range': 'bytes=0-9'})
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 206
                assert len(resp.read()) == 10

    def test_started_at_flows_into_uptime(self, site):
        started = time.strftime('%Y-%m-%dT%H:%M:%S')
        with serve(site, inject=True, started_at=started) as (base, _):
            _, body = fetch(f'{base}/other.html')
        state = json.loads(BLOCK_RE.findall(body)[0].replace('<\\/', '</'))
        assert state['running']['started_at'] == started
        assert 0 <= state['running']['uptime_s'] < 60


# ── registry / CLI 透传 ──────────────────────────────

class TestPlumbing:
    def test_registry_records_flag(self):
        reg = registry_mod.Registry()
        reg.add(port=8123, path='/tmp/x', pid=1, inject_svc_state=True)
        entry = reg.find(port=8123)
        assert entry['inject_svc_state'] is True

    def test_registry_defaults_to_false(self):
        reg = registry_mod.Registry()
        reg.add(port=8124, path='/tmp/y', pid=1)
        assert reg.find(port=8124)['inject_svc_state'] is False

    def test_cli_start_passes_flag(self):
        from http_server_cli import cli

        class FakeManager:
            def __init__(self):
                self.kwargs = None

            def start(self, **kwargs):
                self.kwargs = kwargs
                return True

        manager = FakeManager()
        cli._cmd_start(manager, ['.', '--inject-svc-state'])
        assert manager.kwargs['inject_svc_state'] is True

        manager2 = FakeManager()
        cli._cmd_start(manager2, ['.'])
        assert manager2.kwargs['inject_svc_state'] is False

    def test_dashboard_restart_restores_flag(self, monkeypatch):
        """CL010 SEC-002 回归：dashboard 重启必须从原条目复原注入开关与首页名。"""
        from http_server_cli import dashboard

        class FakeRegistry:
            def __init__(self, entry):
                self.entry = entry

            def find(self, port=None, path=None):
                if self.entry and port == self.entry['port']:
                    return self.entry
                return None

            def remove(self, port=None, path=None):
                pass

        class FakeManager:
            def __init__(self):
                self.registry = FakeRegistry(entry)
                self.kwargs = {}

            def start(self, **kwargs):
                self.kwargs = kwargs
                return True

        entry = {'port': 8123, 'path': '/tmp/site', 'pid': 0,
                 'inject_svc_state': True, 'index_page': 'sub/x.html'}
        handler = object.__new__(dashboard.DashboardHandler)
        fake = FakeManager()
        handler.manager = fake          # type: ignore[assignment]
        handler._json = lambda *a, **k: None          # 不写 socket
        handler._error = lambda *a, **k: None
        monkeypatch.setattr(dashboard, 'is_process_alive', lambda pid: False)
        # CL022：handler 每个请求新建 Registry / ServerManager（server 内 registry 是请求期快照）
        monkeypatch.setattr(dashboard, 'Registry', lambda: FakeRegistry(entry))
        monkeypatch.setattr(dashboard, 'ServerManager', lambda: fake)

        handler._handle_restart(8123)

        assert fake.kwargs['inject_svc_state'] is True
        assert fake.kwargs['index_page'] == 'sub/x.html'
        # CL012 OBS-013：必须显式关闭 tail -f，否则单线程 HTTPServer 被永久阻塞
        assert fake.kwargs['tail'] is False
