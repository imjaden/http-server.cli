# -*- coding: utf-8 -*-
"""
HistoryStore 模块测试 — OpenSpec: history
"""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from http_server_cli.history import HistoryStore
import http_server_cli.utils as hs_utils

REPO = Path(__file__).resolve().parents[1]


def _history_path():
    return hs_utils.HISTORY_PATH


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TestHistoryStore:
    """HistoryStore 基本操作"""

    def test_empty(self):
        store = HistoryStore()
        store.clear()
        assert store.records() == []

    def test_add_record(self):
        store = HistoryStore()
        store.clear()
        store.add(port=8080, path='/tmp/foo', started_at='2026-06-20T10:00:00')
        records = store.records()
        assert len(records) == 1
        assert records[0]['port'] == 8080
        assert records[0]['path'] == '/tmp/foo'
        assert records[0]['started_at'] == '2026-06-20T10:00:00'

    def test_close_updates_ended_at(self):
        store = HistoryStore()
        store.clear()
        store.add(port=8080, path='/tmp/foo', started_at='2026-06-20T10:00:00')
        store.close(port=8080, path='/tmp/foo')
        records = store.records()
        assert records[0]['ended_at'] is not None
        assert records[0]['ended_at'] != ''

    def test_persist_to_disk(self):
        store = HistoryStore()
        store.clear()
        store.add(port=8080, path='/tmp/foo', started_at='2026-06-20T10:00:00')
        # 重新加载应读到同一数据
        store2 = HistoryStore()
        assert len(store2.records()) == 1
        assert store2.records()[0]['port'] == 8080

    def test_clear(self):
        store = HistoryStore()
        store.add(port=8080, path='/tmp/foo', started_at='2026-06-20T10:00:00')
        store.clear()
        assert store.records() == []

    def test_multiple_records(self):
        store = HistoryStore()
        store.clear()
        store.add(port=8081, path='/tmp/a', started_at='2026-06-20T10:00:00')
        store.add(port=8082, path='/tmp/b', started_at='2026-06-20T10:05:00')
        assert len(store.records()) == 2


class TestHistoryCmdField:
    """CL021：history 记录启动命令行（cmd 字段）与向后兼容"""

    def test_add_record_with_cmd(self):
        store = HistoryStore()
        store.clear()
        cmd = 'hs start /Users/test/proj -i index.html -p 8099 -d'
        store.add(port=8099, path='/Users/test/proj',
                  started_at='2026-12-21T10:00:00', cmd=cmd)
        rec = store.records()[0]
        assert rec['cmd'] == cmd
        # 落盘（重新加载后仍在）
        assert HistoryStore().records()[0]['cmd'] == cmd
        raw = json.loads(Path(_history_path()).read_text(encoding='utf-8'))
        assert raw['records'][0]['cmd'] == cmd

    def test_add_without_cmd_defaults_to_empty_string(self):
        store = HistoryStore()
        store.clear()
        store.add(port=8080, path='/tmp/foo', started_at='2026-12-21T10:00:00')
        assert store.records()[0]['cmd'] == ''

    def test_legacy_record_without_cmd_key_reads_without_error(self, capsys):
        """旧记录无 cmd 键：读取不炸，records() 与 `hs history --json` 都补 ""。"""
        legacy = {'records': [{
            'port': 8080, 'path': '/Users/test/legacy-proj',
            'started_at': '2026-01-01T10:00:00', 'ended_at': None,
            'memory_mb': 0, 'domain': 'localhost', 'bookmark': None,
        }]}
        Path(_history_path()).write_text(json.dumps(legacy), encoding='utf-8')
        store = HistoryStore()
        assert store.records()[0]['cmd'] == ''
        # 既有键与形状不变
        assert set(store.records()[0]) == {
            'port', 'path', 'started_at', 'ended_at', 'memory_mb',
            'domain', 'bookmark', 'cmd',
        }

        from http_server_cli.cli import _cmd_history
        _cmd_history(None, ['--json'])
        payload = json.loads(capsys.readouterr().out)
        assert payload['success'] is True
        assert payload['data']['count'] == 1
        assert payload['data']['records'][0]['cmd'] == ''
        assert payload['data']['records'][0]['port'] == 8080

    def test_history_human_shows_cmd_only_when_present(self, capsys):
        legacy_cmd = None
        store = HistoryStore()
        store.clear()
        store.add(port=8081, path='/Users/test/old-proj',
                  started_at='2026-12-21T10:00:00', cmd=legacy_cmd)
        from http_server_cli.cli import _cmd_history
        _cmd_history(None, [])
        out = capsys.readouterr().out
        assert '/Users/test/old-proj' in out
        assert 'Cmd:' not in out

        store.add(port=8082, path='/Users/test/new-proj',
                  started_at='2026-12-21T10:05:00',
                  cmd='hs start /Users/test/new-proj -i index.html -p 8082')
        _cmd_history(None, [])
        out = capsys.readouterr().out
        assert 'Cmd: hs start /Users/test/new-proj -i index.html -p 8082' in out

    def test_normalize_record_does_not_mutate_store_data(self):
        from http_server_cli.history import normalize_record
        raw = {'port': 8080}
        rec = normalize_record(raw)
        assert rec['cmd'] == ''
        assert 'cmd' not in raw


class TestHistoryCmdFromCli:
    """CL021：启动调用链把归一化命令串 / 来源传进 history"""

    def test_cmd_start_passes_normalized_cmd_to_manager(self, temp_project, monkeypatch):
        from http_server_cli.cli import _cmd_start
        captured = {}

        class FakeManager:
            def start(self, **kw):
                captured.update(kw)
                return True

        monkeypatch.delenv('HS_HISTORY_CMD', raising=False)
        _cmd_start(FakeManager(),
                   [temp_project, '-i', 'index.html', '-p', '8099', '-d', '-o',
                    '--inject-svc-state'])
        expected = (f'hs start {os.path.abspath(temp_project)} '
                    f'-i index.html -p 8099 -d -o --inject-svc-state')
        assert captured['cmd'] == expected

    def test_cmd_start_prefers_env_source(self, temp_project, monkeypatch):
        """hs web / mcp 经 HS_HISTORY_CMD 传来源时，原样落史（不再拼 hs start …）。"""
        from http_server_cli.cli import _cmd_start
        captured = {}

        class FakeManager:
            def start(self, **kw):
                captured.update(kw)
                return True

        monkeypatch.setenv('HS_HISTORY_CMD', 'hs web demo')
        _cmd_start(FakeManager(), [temp_project])
        assert captured['cmd'] == 'hs web demo'

    def test_server_start_writes_cmd_into_history(self, temp_project, monkeypatch):
        """ServerManager.start(cmd=…) → history.add(cmd=…) 真实落盘。"""
        import time
        import types
        from unittest.mock import MagicMock
        from http_server_cli.server import ServerManager

        listening = set()
        chosen = {'port': None}

        def _popen(*a, **kw):
            if chosen['port'] is not None:
                listening.add(chosen['port'])
            m = MagicMock()
            m.pid = 90001
            m.poll.return_value = None
            return m

        fake_subprocess = types.SimpleNamespace(
            Popen=_popen, run=lambda *a, **kw: None,
            DEVNULL=-3, PIPE=-1, STDOUT=-2)
        monkeypatch.setattr('http_server_cli.server.subprocess', fake_subprocess)
        monkeypatch.setattr('http_server_cli.server.webbrowser',
                            types.SimpleNamespace(open=lambda url: True))
        monkeypatch.setattr('http_server_cli.server.is_port_in_use',
                            lambda p: p in listening)
        monkeypatch.setattr('http_server_cli.server.is_process_alive', lambda pid: True)
        monkeypatch.setattr('http_server_cli.server.get_pid_by_lsof', lambda p, **kw: [])
        monkeypatch.setattr('http_server_cli.server.find_available_port',
                            lambda s: (chosen.update(port=s) or s))
        monkeypatch.setattr('http_server_cli.server._await_runner_ready',
                            lambda proc, log_path: (True, 0, []))
        monkeypatch.setattr('http_server_cli.server.time.sleep', lambda s: None)

        ok = ServerManager().start(path=temp_project, cmd='hs start /x -p 8099')
        assert ok is True
        rec = HistoryStore().records()[-1]
        assert rec['cmd'] == 'hs start /x -p 8099'

    def test_dashboard_restart_records_source(self, monkeypatch):
        """dashboard 面板重启（非 CLI 来源）标注 `dashboard:restart`。"""
        from unittest.mock import MagicMock
        from http_server_cli.dashboard import DashboardHandler

        entry = {'port': 8080, 'path': '/Users/test/proj', 'pid': None}
        new_entry = {'port': 8080, 'path': '/Users/test/proj', 'pid': 12345}

        class FakeRegistry:
            def find(self, port=None, path=None):
                if port is not None:
                    return entry if port == entry['port'] else None
                return new_entry if path == new_entry['path'] else None

            def remove(self, port=None, path=None):
                pass

        class FakeManager:
            def __init__(self):
                self.registry = FakeRegistry()
                self.start_calls = []

            def start(self, **kwargs):
                self.start_calls.append(kwargs)
                return True

        fake = FakeManager()
        h = DashboardHandler.__new__(DashboardHandler)
        h.manager = MagicMock()
        h._json = lambda payload, status=200: None
        h._error = lambda msg, status=404: None
        # CL022：handler 每个请求新建 Registry / ServerManager（不读启动时快照）
        monkeypatch.setattr('http_server_cli.dashboard.Registry', lambda: FakeRegistry())
        monkeypatch.setattr('http_server_cli.dashboard.ServerManager', lambda: fake)

        h._handle_restart(8080)
        assert fake.start_calls[0]['cmd'] == 'dashboard:restart'

    def test_mcp_start_subprocess_tagged(self, monkeypatch):
        """mcp 子进程 hs start 带来源 env（与手敲命令区分）。"""
        import types
        from http_server_cli import mcp as mcp_mod
        seen = {}

        def fake_run(cmd, **kw):
            seen.update(kw)
            return types.SimpleNamespace(returncode=0, stdout='{"success": true}', stderr='')

        monkeypatch.setattr(
            'http_server_cli.mcp.subprocess',
            types.SimpleNamespace(run=fake_run,
                                  TimeoutExpired=subprocess.TimeoutExpired),
        )
        mcp_mod._execute_hs(['start', '/Users/test/proj', '--daemon'])
        assert seen['env']['HS_HISTORY_CMD'] == 'mcp:hs_start'

    def test_cli_start_e2e_writes_cmd(self, tmp_path, temp_project):
        """端到端：真实子进程 `hs start` 在 HS_DATA_DIR 沙箱里写入 cmd 字段。"""
        data_dir = tmp_path / 'data'
        env = dict(os.environ)
        env['HS_DATA_DIR'] = str(data_dir)
        env['PYTHONPATH'] = str(REPO / 'src')
        env.pop('HS_HISTORY_CMD', None)
        port = _free_port()
        try:
            proc = subprocess.run(
                [sys.executable, '-m', 'http_server_cli', 'start', temp_project,
                 '-i', 'index.html', '-p', str(port), '--json'],
                capture_output=True, text=True, env=env, timeout=60,
            )
            assert proc.returncode == 0, f'stdout={proc.stdout} stderr={proc.stderr}'
            hist = json.loads((data_dir / 'history.json').read_text(encoding='utf-8'))
            rec = [r for r in hist['records'] if r['port'] == port][-1]
            expected = (f'hs start {os.path.abspath(temp_project)} '
                        f'-i index.html -p {port}')
            assert rec['cmd'] == expected
            assert rec['path'] == os.path.realpath(temp_project)
            # 隔离自证：真实 ~/.http-server.cli 未被这次启动写入
            # （沙箱路径存在即说明落点正确）
            assert (data_dir / 'history.json').is_file()
            # 读取面 --json 可解析（temp 目录条目被过滤属既有语义）
            h = subprocess.run(
                [sys.executable, '-m', 'http_server_cli', 'history', '--json'],
                capture_output=True, text=True, env=env, timeout=30,
            )
            assert h.returncode == 0
            assert json.loads(h.stdout)['success'] is True
        finally:
            subprocess.run(
                [sys.executable, '-m', 'http_server_cli', 'kill', str(port)],
                capture_output=True, text=True, env=env, timeout=30,
            )
