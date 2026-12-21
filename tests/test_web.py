# -*- coding: utf-8 -*-
"""
Web 服务注册（hs web）测试 — ServiceStore 存储 + _cmd_web CLI。

覆盖:
- ServiceStore CRUD / 校验 / 损坏检测 / 持久化
- _cmd_web add/list/show/remove/update + --json 信封
- _web_run 执行三分支: url 可达跳过 / 不可达执行 / --no-probe 强制
- 找不到 name → exit 1 + 可用列表
"""

import json
import os
import pytest
from unittest.mock import patch

from http_server_cli.services import (
    ServiceStore, DataCorruptionError,
)
from http_server_cli.cli import _COMMANDS
from http_server_cli import services as svc_mod


# ── ServiceStore ────────────────────────────────────────

class TestServiceCRUD:
    """基本 CRUD 操作"""

    def test_add_and_get(self):
        store = ServiceStore()
        store.add('daily.checker', cmd='dk server start --daemon --open',
                  url='http://127.0.0.1:5001')
        svc = store.get('daily.checker')
        assert svc['name'] == 'daily.checker'
        assert svc['cmd'] == 'dk server start --daemon --open'
        assert svc['url'] == 'http://127.0.0.1:5001'
        assert svc['open'] == 'url'
        assert svc['created_at']

    def test_add_default_open_mode_url(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        assert store.get('a')['open'] == 'url'
        assert store.get('a')['url'] is None

    def test_add_duplicate_name(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        with pytest.raises(ValueError):
            store.add('a', cmd='echo b')

    def test_add_force_overrides_name(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.add('a', cmd='echo b', force=True)
        assert store.get('a')['cmd'] == 'echo b'

    def test_add_empty_url_normalized(self):
        store = ServiceStore()
        store.add('a', cmd='echo a', url='')
        assert store.get('a')['url'] is None

    def test_add_open_mode_none(self):
        store = ServiceStore()
        store.add('a', cmd='echo a', open_mode='none')
        assert store.get('a')['open'] == 'none'

    def test_add_invalid_cmd_empty(self):
        store = ServiceStore()
        with pytest.raises(ValueError):
            store.add('a', cmd='')

    def test_add_invalid_open_mode(self):
        store = ServiceStore()
        with pytest.raises(ValueError):
            store.add('a', cmd='echo a', open_mode='bogus')

    def test_add_invalid_url(self):
        store = ServiceStore()
        with pytest.raises(ValueError):
            store.add('a', cmd='echo a', url='notaurl')

    def test_remove_existing(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        assert store.remove('a') is True
        assert store.get('a') is None

    def test_remove_nonexistent(self):
        store = ServiceStore()
        assert store.remove('a') is False

    def test_list_all_sorted_by_created_at(self):
        store = ServiceStore()
        store.add('b', cmd='echo b')
        store.add('a', cmd='echo a')
        assert [s['name'] for s in store.list_all()] == ['b', 'a']

    def test_names(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.add('b', cmd='echo b')
        assert store.names() == {'a', 'b'}


class TestServiceUpdate:
    """update 操作"""

    def test_update_cmd(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        assert store.update('a', cmd='echo b') is True
        assert store.get('a')['cmd'] == 'echo b'

    def test_update_url(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.update('a', url='http://127.0.0.1:8080')
        assert store.get('a')['url'] == 'http://127.0.0.1:8080'

    def test_update_clear_url(self):
        store = ServiceStore()
        store.add('a', cmd='echo a', url='http://127.0.0.1:8080')
        store.update('a', url='')
        assert store.get('a')['url'] is None

    def test_update_open_mode(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.update('a', open_mode='none')
        assert store.get('a')['open'] == 'none'

    def test_update_nonexistent(self):
        store = ServiceStore()
        assert store.update('a', cmd='echo b') is False

    def test_update_invalid_url(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        with pytest.raises(ValueError):
            store.update('a', url='bad')

    def test_update_invalid_open_mode(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        with pytest.raises(ValueError):
            store.update('a', open_mode='bad')


class TestServiceValidation:
    """校验函数"""

    def test_validate_name_valid(self):
        assert ServiceStore.validate_name('daily.checker') is None
        assert ServiceStore.validate_name('jaden.tech') is None
        assert ServiceStore.validate_name('a-b') is None

    def test_validate_name_empty(self):
        assert ServiceStore.validate_name('') == 'service name cannot be empty'

    def test_validate_name_special_chars(self):
        assert 'must match' in ServiceStore.validate_name('a b')
        assert 'must match' in ServiceStore.validate_name('中')

    def test_validate_cmd_empty(self):
        assert ServiceStore.validate_cmd('') == 'service cmd cannot be empty'
        assert ServiceStore.validate_cmd('  ') == 'service cmd cannot be empty'
        assert ServiceStore.validate_cmd('echo hi') is None

    def test_validate_open_mode(self):
        assert ServiceStore.validate_open_mode('cmd') is None
        assert ServiceStore.validate_open_mode('url') is None
        assert ServiceStore.validate_open_mode('both') is None
        assert ServiceStore.validate_open_mode('none') is None
        assert 'open mode' in ServiceStore.validate_open_mode('bogus')

    def test_validate_url(self):
        assert ServiceStore.validate_url('http://x') is None
        assert ServiceStore.validate_url('https://x') is None
        assert ServiceStore.validate_url(None) is None
        assert ServiceStore.validate_url('') is None
        assert 'http' in ServiceStore.validate_url('ftp://x')
        assert 'http' in ServiceStore.validate_url('127.0.0.1:5001')


class TestServiceCorruption:
    """损坏检测"""

    def test_corrupted_json_raises(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('{broken')
        store = ServiceStore()
        with pytest.raises(DataCorruptionError):
            store.list_all()

    def test_corruption_prevents_add(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('{broken')
        store = ServiceStore()
        with pytest.raises(DataCorruptionError):
            store.add('a', cmd='echo a')

    def test_empty_file_ok(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('')
        store = ServiceStore()
        assert store.list_all() == []


class TestServicePersistence:
    """磁盘持久化"""

    def test_add_persists_to_disk(self):
        store = ServiceStore()
        store.add('daily.checker', cmd='dk server start --daemon --open')
        raw = json.load(open(svc_mod.SERVICES_PATH, encoding='utf-8'))
        assert raw['services'][0]['name'] == 'daily.checker'

    def test_remove_persists_to_disk(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.remove('a')
        raw = json.load(open(svc_mod.SERVICES_PATH, encoding='utf-8'))
        assert raw['services'] == []


# ── _cmd_web CLI ────────────────────────────────────────

class TestWebCliAdd:
    """hs web add"""

    def test_add_text(self, capsys):
        _COMMANDS['web'](None, ['add', 'daily.checker', '--cmd',
                                'dk server start --daemon --open',
                                '--url', 'http://127.0.0.1:5001'])
        out = capsys.readouterr().out
        assert "Service 'daily.checker' registered" in out
        assert ServiceStore().get('daily.checker') is not None

    def test_add_json(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['success'] is True
        assert result['command'] == 'web-add'
        assert result['data']['name'] == 'a'

    def test_add_missing_cmd(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'a'])
        assert exc.value.code == 2   # CL005 D2：缺必填 = 用法错误
        assert '--cmd is required' in capsys.readouterr().err

    def test_add_conflicts_with_builtin(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'list', '--cmd', 'echo a'])
        assert exc.value.code == 2   # CL005 D2：与内置命令冲突
        assert 'conflicts' in capsys.readouterr().err

    def test_add_invalid_url(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a', '--url', 'nope'])
        assert exc.value.code == 2   # CL005 D2：url 非法
        assert 'url must start' in capsys.readouterr().err

    def test_add_invalid_open_mode(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a', '--open', 'bogus'])
        assert exc.value.code == 2   # CL005 D2：open_mode 非法
        assert 'open mode' in capsys.readouterr().err

    def test_add_duplicate(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        capsys.readouterr()
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo b'])
        assert exc.value.code == 2   # CL005 D2/F-3：ValueError（名已存在）= 用法错误
        assert 'already exists' in capsys.readouterr().err

    def test_add_force_overrides(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        capsys.readouterr()
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo b', '--force'])
        assert ServiceStore().get('a')['cmd'] == 'echo b'


class TestWebCliListShowRemoveUpdate:
    """hs web list/show/remove/update"""

    def test_list_empty(self, capsys):
        _COMMANDS['web'](None, ['list'])
        assert 'No services registered' in capsys.readouterr().out

    def test_list_text(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['list'])
        out = capsys.readouterr().out
        assert '1 service' in out
        assert 'a' in out

    def test_list_json(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['list', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['command'] == 'web-list'
        assert result['data']['count'] == 1

    def test_list_text_format(self, capsys):
        ServiceStore().add('a', cmd='echo a', url='http://x',
                           open_mode='cmd', use_domain=True)
        _COMMANDS['web'](None, ['list'])
        out = capsys.readouterr().out
        assert '1/1 🌐 a' in out
        assert '🚀 echo a' in out
        assert '🌍 http://x' in out
        assert '👁  Open: cmd 🏷  Domain: on' in out

    def test_list_plain(self, capsys):
        ServiceStore().add('a', cmd='echo a', url='http://x')
        _COMMANDS['web'](None, ['list', '--plain'])
        out = capsys.readouterr().out
        assert '1/1 a: echo a' in out
        assert 'http://x' not in out

    def test_list_json_and_plain_exclusive(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        with pytest.raises(SystemExit):
            _COMMANDS['web'](None, ['list', '--json', '--plain'])

    def test_list_default_sort_by_name(self, capsys):
        store = ServiceStore()
        store.add('b', cmd='echo b')
        store.add('A', cmd='echo a')  # 大小写不敏感 a-z
        _COMMANDS['web'](None, ['list', '--plain'])
        out = capsys.readouterr().out
        assert out.index('A:') < out.index('b:')

    def test_list_sort_by_cmd_url(self, capsys):
        store = ServiceStore()
        store.add('zeta', cmd='zzz')
        store.add('alpha', cmd='mmm')
        _COMMANDS['web'](None, ['list', '--plain', '--sort-by', 'cmd+url'])
        out = capsys.readouterr().out
        assert out.index('alpha') < out.index('zeta')

    def test_list_json_sorted(self, capsys):
        store = ServiceStore()
        store.add('b', cmd='echo b')
        store.add('a', cmd='echo a')
        _COMMANDS['web'](None, ['list', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert [s['name'] for s in result['data']['services']] == ['a', 'b']

    def test_list_sort_by_invalid_choice(self, capsys):
        # D9e / P4：参数错误不再静默成功 → exit 2（argparse 错误只走 stderr，stdout 保持干净）
        with pytest.raises(SystemExit) as exc_info:
            _COMMANDS['web'](None, ['list', '--sort-by', 'bogus'])
        assert exc_info.value.code == 2
        assert capsys.readouterr().out == ''

    def test_show(self, capsys):
        ServiceStore().add('a', cmd='echo a', url='http://x')
        _COMMANDS['web'](None, ['show', 'a'])
        out = capsys.readouterr().out
        assert 'a' in out
        assert 'http://x' in out

    def test_show_not_found(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['show', 'a'])
        assert exc.value.code == 1   # CL005 D2：名不存在 = 运行期失败
        assert 'not found' in capsys.readouterr().err

    def test_show_json(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['show', 'a', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['command'] == 'web-show'
        assert result['data']['name'] == 'a'

    def test_remove_text(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['remove', 'a'])
        assert "Service 'a' removed" in capsys.readouterr().out
        assert ServiceStore().get('a') is None

    def test_remove_not_found(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['remove', 'a'])
        assert exc.value.code == 1   # CL005 D2：名不存在
        assert 'not found' in capsys.readouterr().err

    def test_remove_json(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['remove', 'a', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['success'] is True

    def test_update_cmd(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['update', 'a', '--cmd', 'echo b'])
        assert ServiceStore().get('a')['cmd'] == 'echo b'
        assert 'updated' in capsys.readouterr().out

    def test_update_clear_url(self, capsys):
        ServiceStore().add('a', cmd='echo a', url='http://x')
        _COMMANDS['web'](None, ['update', 'a', '--url', ''])
        assert ServiceStore().get('a')['url'] is None

    def test_update_nothing(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['update', 'a'])
        assert exc.value.code == 2   # CL005 D2：无更新参数 = 用法错误
        assert 'Nothing to update' in capsys.readouterr().err

    def test_update_not_found(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['update', 'a', '--cmd', 'echo b'])
        assert exc.value.code == 1   # CL005 D2：名不存在
        assert 'not found' in capsys.readouterr().err


class TestWebCliRun:
    """hs web <name> 执行"""

    def test_not_found_exits_1(self, capsys):
        with pytest.raises(SystemExit) as e:
            _COMMANDS['web'](None, ['nonexist'])
        assert e.value.code == 1
        assert 'not found' in capsys.readouterr().err

    def test_no_name_shows_help(self, capsys):
        _COMMANDS['web'](None, [])
        assert 'hs web' in capsys.readouterr().out

    def test_running_skips_cmd(self, capsys):
        """url 可达 → 直接访问，不执行 cmd"""
        ServiceStore().add('a', cmd='echo SHOULD_NOT_RUN',
                           url='http://127.0.0.1:1')
        with patch('http_server_cli.utils.url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open') as mock_open, \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            _COMMANDS['web'](None, ['a'])
        out = capsys.readouterr().out
        assert 'already running' in out
        mock_run.assert_not_called()
        mock_open.assert_called_once_with('http://127.0.0.1:1')

    def test_unreachable_executes_cmd(self, capsys):
        """url 不可达 → 执行 cmd + 启动后 open"""
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1')
        with patch('http_server_cli.utils.url_reachable', return_value=False), \
             patch('http_server_cli.utils.wait_url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open') as mock_open, \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['a'])
        out = capsys.readouterr().out
        assert 'started' in out
        mock_run.assert_called_once()
        mock_open.assert_called_once_with('http://127.0.0.1:1')

    def test_no_url_skips_probe(self, capsys):
        """无 url（动态端口）→ 不探测直接执行"""
        ServiceStore().add('a', cmd='true')
        with patch('http_server_cli.utils.url_reachable') as mock_probe, \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['a'])
        mock_probe.assert_not_called()
        mock_run.assert_called_once()
        assert 'started' in capsys.readouterr().out

    def test_no_probe_always_executes(self, capsys):
        """--no-probe → 跳过探测，总是执行 cmd（强制重启）"""
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1')
        with patch('http_server_cli.utils.url_reachable') as mock_probe, \
             patch('http_server_cli.utils.wait_url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open'), \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['a', '--no-probe'])
        mock_probe.assert_not_called()
        mock_run.assert_called_once()

    def test_run_json_started(self, capsys):
        ServiceStore().add('a', cmd='true')
        with patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['a', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['command'] == 'web-run'
        assert result['data']['status'] == 'started'
        assert result['data']['name'] == 'a'

    def test_run_json_running(self, capsys):
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1')
        with patch('http_server_cli.utils.url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open'), \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            _COMMANDS['web'](None, ['a', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['data']['status'] == 'running'
        mock_run.assert_not_called()

    def test_open_mode_none_no_open(self, capsys):
        """open=none → 探测命中也不开浏览器"""
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1',
                           open_mode='none')
        with patch('http_server_cli.utils.url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open') as mock_open, \
             patch('http_server_cli.cli.subprocess.run'):
            _COMMANDS['web'](None, ['a'])
        mock_open.assert_not_called()

    def test_open_mode_cmd_no_web_open(self, capsys):
        """open=cmd → 依赖命令自带 -o，web 不开"""
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1',
                           open_mode='cmd')
        with patch('http_server_cli.utils.url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open') as mock_open:
            _COMMANDS['web'](None, ['a'])
        mock_open.assert_not_called()
        assert 'already running' in capsys.readouterr().out

    def test_open_mode_both_running_opens(self, capsys):
        """open=both → 探测命中也 open url"""
        ServiceStore().add('a', cmd='true', url='http://127.0.0.1:1',
                           open_mode='both')
        with patch('http_server_cli.utils.url_reachable', return_value=True), \
             patch('http_server_cli.cli.webbrowser.open') as mock_open, \
             patch('http_server_cli.cli.subprocess.run'):
            _COMMANDS['web'](None, ['a'])
        mock_open.assert_called_once_with('http://127.0.0.1:1')

    def test_cmd_nonzero_exit_warns(self, capsys):
        ServiceStore().add('a', cmd='false')
        with patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 1
            with pytest.raises(SystemExit) as exc:
                _COMMANDS['web'](None, ['a'])
        assert exc.value.code == 1   # CL005 D2/F-3：cmd 退出码非 0 = 运行期失败
        assert 'failed (exit 1)' in capsys.readouterr().err  # CL008 A1：改横幅格式


# ── use_domain（--domain 入参, HTTP-SERVER-CL002）────────

class TestServiceUseDomain:
    """ServiceStore use_domain 字段"""

    def test_add_default_false(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        assert store.get('a')['use_domain'] is False

    def test_add_use_domain_true(self):
        store = ServiceStore()
        store.add('a', cmd='echo a', use_domain=True)
        assert store.get('a')['use_domain'] is True

    def test_update_use_domain(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.update('a', use_domain=True)
        assert store.get('a')['use_domain'] is True
        store.update('a', use_domain=False)
        assert store.get('a')['use_domain'] is False

    def test_update_use_domain_persists(self):
        store = ServiceStore()
        store.add('a', cmd='echo a', use_domain=True)
        store.update('a', cmd='echo b')
        assert store.get('a')['use_domain'] is True


class TestServiceShapeCorruption:
    """SEC-022-2: 合法 JSON 但错误形状 → DataCorruptionError"""

    def test_json_not_dict_raises(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('[1, 2, 3]')
        store = ServiceStore()
        with pytest.raises(DataCorruptionError):
            store.list_all()

    def test_json_string_raises(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('"str"')
        store = ServiceStore()
        with pytest.raises(DataCorruptionError):
            store.list_all()

    def test_services_not_list_raises(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('{"services": {}}')
        store = ServiceStore()
        with pytest.raises(DataCorruptionError):
            store.list_all()

    def test_legit_dict_ok(self):
        with open(svc_mod.SERVICES_PATH, 'w', encoding='utf-8') as f:
            f.write('{"services": []}')
        store = ServiceStore()
        assert store.list_all() == []


class TestWebCliDomain:
    """--domain / --no-domain CLI（HTTP-SERVER-CL002）"""

    def test_add_domain_flag(self, capsys):
        _COMMANDS['web'](None, ['add', 'dk', '--cmd',
                                'dk server start --daemon --open', '--domain'])
        svc = ServiceStore().get('dk')
        assert svc is not None
        assert svc['use_domain'] is True
        assert 'Domain: on' in capsys.readouterr().out

    def test_add_subcommand_name_conflict(self, capsys):
        """SEC-022-1: web 子命令名不得作服务名"""
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'show', '--cmd', 'echo a'])
        assert exc.value.code == 2   # CL005 D2：子命令名冲突
        assert 'conflicts' in capsys.readouterr().err
        assert ServiceStore().get('show') is None

    def test_add_help_subcommand_name_conflict(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'help', '--cmd', 'echo a'])
        assert exc.value.code == 2   # CL005 D2：子命令名冲突
        assert 'conflicts' in capsys.readouterr().err

    def test_update_domain_on(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['update', 'a', '--domain'])
        assert ServiceStore().get('a')['use_domain'] is True

    def test_update_no_domain_clears(self, capsys):
        ServiceStore().add('a', cmd='echo a', use_domain=True)
        _COMMANDS['web'](None, ['update', 'a', '--no-domain'])
        assert ServiceStore().get('a')['use_domain'] is False

    def test_update_domain_flag_counts_as_change(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['update', 'a', '--domain'])
        assert 'Nothing to update' not in capsys.readouterr().out


class TestWebCliRunDomain:
    """执行时注入 config.domain（HTTP-SERVER-CL002）"""

    def test_domain_injected(self, capsys):
        ServiceStore().add('dk', cmd='dk server start --daemon --open',
                           use_domain=True)
        with patch('http_server_cli.utils.url_reachable') as mock_probe, \
             patch('http_server_cli.config.Config') as mock_cfg, \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_cfg.return_value.domain = 'jaden.local'
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['dk'])
        mock_probe.assert_not_called()
        cmd_line = mock_run.call_args.args[0]
        assert cmd_line == 'dk server start --daemon --open --domain "jaden.local"'

    def test_domain_injected_json_effective(self, capsys):
        ServiceStore().add('dk', cmd='dk server start', use_domain=True)
        with patch('http_server_cli.config.Config') as mock_cfg, \
             patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_cfg.return_value.domain = 'jaden.local'
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['dk', '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['data']['cmd_effective'] == 'dk server start --domain "jaden.local"'

    def test_no_domain_no_injection(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        with patch('http_server_cli.cli.subprocess.run') as mock_run:
            mock_run.return_value.returncode = 0
            _COMMANDS['web'](None, ['a'])
        cmd_line = mock_run.call_args.args[0]
        assert cmd_line == 'echo a'


# ── CL014: 同 cmd 判重 / 近名 warning / URL 推断 / duplicates 聚合 ──

from http_server_cli.services import (      # noqa: E402  (CL014 辅助函数)
    normalize_cmd, normalize_name_key, find_cmd_duplicate,
    find_near_names, duplicates_report, infer_url_from_cmd,
)


class TestDedupeHelpers:
    """判重口径的纯函数（归一化语义是契约，单独钉住）"""

    def test_normalize_cmd_collapses_whitespace(self):
        assert normalize_cmd('  dk   server  start ') == 'dk server start'

    def test_normalize_cmd_drops_open_flags(self):
        # `-o` / `-d` 只影响开浏览器方式，不改变「是不是同一条命令」
        assert normalize_cmd('hs /x -i index.html -o') \
            == normalize_cmd('hs /x -i index.html -d') \
            == 'hs /x -i index.html'

    def test_normalize_cmd_keeps_token_order(self):
        # 保序：参数字序不同不算同一条命令
        assert normalize_cmd('hs /x -i a.html') != normalize_cmd('hs /x a.html -i')

    def test_normalize_name_key(self):
        assert normalize_name_key('Daily.Checker') == normalize_name_key('daily-checker') \
            == normalize_name_key('daily_checker') == 'dailychecker'

    def test_find_cmd_duplicate_excludes_self(self):
        svcs = [{'name': 'a', 'cmd': 'echo a'}, {'name': 'b', 'cmd': 'echo b'}]
        assert find_cmd_duplicate(svcs, 'echo   a') == 'a'
        assert find_cmd_duplicate(svcs, 'echo a', exclude_name='a') is None
        assert find_cmd_duplicate(svcs, 'echo z') is None

    def test_find_near_names(self):
        svcs = [{'name': 'daily-checker', 'cmd': 'x'}, {'name': 'other', 'cmd': 'y'}]
        assert find_near_names(svcs, 'daily.checker') == ['daily-checker']
        assert find_near_names(svcs, 'daily-checker') == []      # 排除自身

    def test_duplicates_report_empty(self):
        svcs = [{'name': 'a', 'cmd': 'echo a'}, {'name': 'b', 'cmd': 'echo b'}]
        assert duplicates_report(svcs) == []

    def test_duplicates_report_both_kinds(self):
        svcs = [{'name': 'dk', 'cmd': 'dk start'},
                {'name': 'daily.checker', 'cmd': 'dk start'},
                {'name': 'daily_checker', 'cmd': 'other'}]
        rep = duplicates_report(svcs)
        keys = {d['key']: d['names'] for d in rep}
        assert keys == {'dk start': ['daily.checker', 'dk'],
                        'name:dailychecker': ['daily.checker', 'daily_checker']}

    def test_infer_url_from_cmd(self):
        assert infer_url_from_cmd('x -p 8080', 'jaden.local') == 'http://jaden.local:8080/'
        assert infer_url_from_cmd('x --port=8081') == 'http://localhost:8081/'
        assert infer_url_from_cmd('x --port 8082 -d') == 'http://localhost:8082/'
        assert infer_url_from_cmd('x -i index.html') is None
        assert infer_url_from_cmd('x -p 80') is None               # 越界不推断


class TestWebAddDedupe:
    """CL014 R1/R2/R3：add 的判重拒绝 / 近名 warning / URL 推断提示"""

    def test_add_same_cmd_refused(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'dk server start --daemon --open'])
        capsys.readouterr()
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'b', '--cmd', 'dk server start --daemon --open'])
        assert exc.value.code == 2
        err = capsys.readouterr().err
        assert "'a'" in err and '--force' in err and '--merge-into' in err
        assert ServiceStore().get('b') is None                     # 无副作用

    def test_add_same_cmd_normalized_refused(self, capsys):
        # 空白差异 + `-o` 差异仍算同一条命令
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'hs /x -i index.html'])
        capsys.readouterr()
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'b', '--cmd', 'hs   /x  -i index.html  -o'])
        assert exc.value.code == 2
        assert "'a'" in capsys.readouterr().err

    def test_add_same_cmd_force_allows(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        capsys.readouterr()
        _COMMANDS['web'](None, ['add', 'b', '--cmd', 'echo a', '--force'])
        out = capsys.readouterr().out
        assert "Service 'b' registered" in out
        assert ServiceStore().get('b') is not None
        assert ServiceStore().get('a') is not None                 # 不删既有条目（AC2）

    def test_add_merge_into_existing(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        capsys.readouterr()
        _COMMANDS['web'](None, ['add', 'b', '--cmd', 'echo b',
                                '--merge-into', 'a', '--url', 'http://127.0.0.1:5001',
                                '--json'])
        result = json.loads(capsys.readouterr().out)
        assert result['success'] is True
        assert result['data']['name'] == 'a'
        assert result['data']['url'] == 'http://127.0.0.1:5001'
        assert result['data']['cmd'] == 'echo b'
        assert len(ServiceStore().list_all()) == 1                  # 未新建

    def test_add_merge_into_missing(self, capsys):
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['add', 'b', '--cmd', 'echo b', '--merge-into', 'nope'])
        assert exc.value.code == 2
        assert "not found" in capsys.readouterr().err
        assert ServiceStore().list_all() == []

    def test_add_near_name_warns_but_succeeds(self, capsys):
        _COMMANDS['web'](None, ['add', 'daily-checker', '--cmd', 'echo x'])
        capsys.readouterr()
        _COMMANDS['web'](None, ['add', 'daily.checker', '--cmd', 'echo y'])
        out, err = capsys.readouterr()
        assert "Service 'daily.checker' registered" in out          # 非阻断
        assert '近名' in err and 'daily-checker' in err
        assert ServiceStore().get('daily.checker') is not None

    def test_add_url_hint_not_written(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'dk serve -p 8099'])
        err = capsys.readouterr().err
        assert 'http://localhost:8099/' in err
        assert ServiceStore().get('a')['url'] is None                # 只提示，不写入

    def test_add_url_hint_silent_when_url_given(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'dk serve -p 8099',
                                '--url', 'http://127.0.0.1:8099/'])
        assert '推断' not in capsys.readouterr().err


class TestWebUpdateDedupe:
    """CL014 R1：update 改 cmd 时同样判重，--force 可越过"""

    def test_update_to_duplicate_cmd_refused(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        _COMMANDS['web'](None, ['add', 'b', '--cmd', 'echo b'])
        capsys.readouterr()
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['update', 'b', '--cmd', 'echo a'])
        assert exc.value.code == 2
        assert "'a'" in capsys.readouterr().err
        assert ServiceStore().get('b')['cmd'] == 'echo b'            # 未被改

    def test_update_to_duplicate_cmd_force(self, capsys):
        _COMMANDS['web'](None, ['add', 'a', '--cmd', 'echo a'])
        _COMMANDS['web'](None, ['add', 'b', '--cmd', 'echo b'])
        capsys.readouterr()
        _COMMANDS['web'](None, ['update', 'b', '--cmd', 'echo a', '--force'])
        assert "Service 'b' updated" in capsys.readouterr().out
        assert ServiceStore().get('b')['cmd'] == 'echo a'


class TestWebListDuplicates:
    """CL014 R4：list --json 的 duplicates 契约（无重复=[]，既有键不变）"""

    def test_list_json_no_duplicates_empty_array(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        ServiceStore().add('b', cmd='echo b')
        _COMMANDS['web'](None, ['list', '--json'])
        data = json.loads(capsys.readouterr().out)['data']
        assert data['duplicates'] == []
        assert data['count'] == 2 and len(data['services']) == 2      # 既有键不变

    def test_list_json_reports_same_cmd_group(self, capsys):
        ServiceStore().add('daily.checker', cmd='dk server start --daemon --open',
                           url='http://127.0.0.1:8001')
        ServiceStore().add('dk', cmd='dk server start --daemon --open')
        _COMMANDS['web'](None, ['list', '--json'])
        data = json.loads(capsys.readouterr().out)['data']
        assert data['duplicates'] == [
            {'key': 'dk server start --daemon --open',
             'names': ['daily.checker', 'dk']}]

    def test_list_human_warns_on_duplicates(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        ServiceStore().add('b', cmd='echo a')
        _COMMANDS['web'](None, ['list'])
        out = capsys.readouterr().out
        assert '⚠️' in out and 'echo a' in out

    def test_list_plain_no_warning_line_when_clean(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        _COMMANDS['web'](None, ['list', '--plain'])
        assert '⚠️' not in capsys.readouterr().out


class TestWebRename:
    """CL022：`hs web update <old> --rename <new>` —— 改名与其它字段同一次落盘。"""

    def test_store_update_rename_keeps_created_at(self):
        store = ServiceStore()
        store.add('old', cmd='echo hi', url='http://127.0.0.1:8080')
        created = store.get('old')['created_at']
        assert store.update('old', new_name='new') is True
        assert store.get('old') is None
        svc = store.get('new')
        assert svc['created_at'] == created and svc['cmd'] == 'echo hi'
        assert svc['url'] == 'http://127.0.0.1:8080'

    def test_store_update_rename_conflict_or_invalid(self):
        store = ServiceStore()
        store.add('a', cmd='echo a')
        store.add('b', cmd='echo b')
        with pytest.raises(ValueError):
            store.update('a', new_name='b')
        with pytest.raises(ValueError):
            store.update('a', new_name='bad name!')
        assert store.get('a') is not None and store.get('b') is not None

    def test_cli_rename_json(self, capsys):
        ServiceStore().add('old', cmd='echo hi')
        _COMMANDS['web'](None, ['update', 'old', '--rename', 'new', '--json'])
        data = json.loads(capsys.readouterr().out)
        assert data['success'] is True and data['data']['name'] == 'new'
        assert ServiceStore().get('old') is None and ServiceStore().get('new') is not None

    def test_cli_rename_with_other_fields_single_write(self, capsys):
        ServiceStore().add('old', cmd='echo hi')
        _COMMANDS['web'](None, ['update', 'old', '--cmd', 'echo bye', '--rename', 'new'])
        assert "Service 'new' updated" in capsys.readouterr().out
        svc = ServiceStore().get('new')
        assert svc['cmd'] == 'echo bye'

    def test_cli_rename_conflict_exit2(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        ServiceStore().add('b', cmd='echo b')
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['update', 'a', '--rename', 'b'])
        assert exc.value.code == 2
        assert 'already exists' in capsys.readouterr().err
        assert ServiceStore().get('a') is not None

    def test_cli_nothing_to_update_mentions_rename(self, capsys):
        ServiceStore().add('a', cmd='echo a')
        with pytest.raises(SystemExit) as exc:
            _COMMANDS['web'](None, ['update', 'a'])
        assert exc.value.code == 2
        assert '--rename' in capsys.readouterr().err
