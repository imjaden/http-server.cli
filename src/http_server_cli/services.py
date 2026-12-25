# -*- coding: utf-8 -*-
"""
Web 服务注册持久化存储：ServiceStore。

与 BookmarkStore 的区别：bookmark 绑定静态目录路径（hs start 专用），
ServiceStore 绑定任意 CLI 启动命令（跨项目 web 服务，如 dk server start）。

用法:
    store = ServiceStore()
    store.add('daily.checker', cmd='dk server start --daemon --open',
              url='http://127.0.0.1:5001', open_mode='url')
    svc = store.get('daily.checker')
"""

import os
import re
from typing import Optional

from http_server_cli.utils import (
    SERVICES_PATH, read_json, write_json, timestamp,
)

MAX_SERVICE_NAME_LEN = 128
_SERVICE_NAME_RE = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._-]*$')
VALID_OPEN_MODES = ('cmd', 'url', 'both', 'none')

# ── 判重 / 近名（CL014）────────────────────────────────
# 归一化口径：
#   cmd  —— 压缩空白 + 去掉与启动无关的开浏览器旗标（`-o` / `-d`），其余 token 保序
#           （保序很关键：`hs a -i b` 与 `hs b -i a` 不是同一条命令）；
#   name —— 忽略大小写、`-` / `.` / `_`（`daily-checker` == `daily.checker` == `daily_checker`）。
_CMD_IGNORED_TOKENS = frozenset({'-o', '-d'})
_PORT_IN_CMD_RE = re.compile(r'(?:^|\s)(?:-p|--port)(?:\s+|=)(\d{1,5})(?=\s|$)')


def normalize_cmd(cmd: str) -> str:
    """判重口径的 cmd 归一化（空白压缩 + 去 `-o`/`-d`，其余保序）。"""
    toks = [t for t in (cmd or '').split() if t not in _CMD_IGNORED_TOKENS]
    return ' '.join(toks)


def normalize_name_key(name: str) -> str:
    """近名口径的 name 归一化（小写 + 去 `-`/`.`/`_`）。"""
    return re.sub(r'[-._]', '', (name or '').lower())


def find_cmd_duplicate(services: list, cmd: str, exclude_name: Optional[str] = None) -> Optional[str]:
    """返回与 `cmd` 归一化后相同的既有注册名（排除 `exclude_name`），无则 None。"""
    key = normalize_cmd(cmd)
    if not key:
        return None
    for s in services:
        if exclude_name and s.get('name') == exclude_name:
            continue
        if normalize_cmd(s.get('cmd')) == key:
            return s.get('name')
    return None


def find_near_names(services: list, name: str, exclude_name: Optional[str] = None) -> list:
    """返回与 `name` 近名（归一化后相同）的既有注册名列表（排除自身）。"""
    key = normalize_name_key(name)
    skip = exclude_name if exclude_name is not None else name
    if not key:
        return []
    return [s.get('name') for s in services
            if s.get('name') != skip and normalize_name_key(s.get('name')) == key]


def duplicates_report(services: list) -> list:
    """聚合重复面：同 cmd（key=归一化 cmd）与近名（key=`name:<归一化名>`）两组。

    返回 `[{'key': str, 'names': [...]}]`，无重复时为空列表（CL014 R4 契约）。
    """
    by_cmd: dict = {}
    for s in services:
        by_cmd.setdefault(normalize_cmd(s.get('cmd')), []).append(s.get('name'))
    by_name: dict = {}
    for s in services:
        by_name.setdefault(normalize_name_key(s.get('name')), []).append(s.get('name'))
    out = []
    for bucket, prefix in ((by_cmd, ''), (by_name, 'name:')):
        for k, names in bucket.items():
            uniq = sorted(set(names))
            if k and len(uniq) > 1:
                out.append({'key': f'{prefix}{k}', 'names': uniq})
    return sorted(out, key=lambda x: x['key'])


def extract_port(service: dict) -> Optional[int]:
    """注册条目的固定端口：`port` 字段优先，其次 url 里的端口；都没有 → None（动态端口）。

    CL025：`hs status <web名>` 按此解析端口；动态端口条目（use_port=false 且 url 无端口）返回 None，
    调用方不得猜测端口。
    """
    p = service.get('port')
    if isinstance(p, int) and not isinstance(p, bool):
        return p
    url = service.get('url') or ''
    m = re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://[^/?#:]+:(\d{1,5})', url)
    if m:
        return int(m.group(1))
    return None


def names_for_port(services: list, port: int) -> list:
    """按端口反查 web 注册名（port 字段或 url 端口 == port），保持传入顺序（CL025）。"""
    return [s.get('name') for s in services if extract_port(s) == port]


def infer_url_from_cmd(cmd: str, domain: str = 'localhost') -> Optional[str]:
    """从 cmd 的 `-p/--port <N>` 推断 URL（仅作提示，不写入；CL014 R3）。"""
    m = _PORT_IN_CMD_RE.search(cmd or '')
    if not m:
        return None
    port = int(m.group(1))
    if port < 1024 or port > 65535:
        return None
    return f'http://{domain}:{port}/'


class DataCorruptionError(RuntimeError):
    """服务注册文件损坏异常。"""
    pass


class ServiceStore:
    """Web 服务注册持久化存储。

    存储文件: ~/.http-server.cli/services.json
    名称唯一约束: 不同 name 不可重复。
    损坏检测: 非空文件 JSON 解析失败抛出 DataCorruptionError。
    """

    def __init__(self) -> None:
        self._path = SERVICES_PATH
        self._ensure_file()

    # ── 内部 I/O ──

    def _ensure_file(self) -> None:
        if not os.path.exists(self._path):
            write_json(self._path, {'services': []})

    def _read_all(self) -> list:
        """读取所有注册。损坏文件抛出 DataCorruptionError。

        损坏覆盖三类: ①非空文件 JSON 语法错; ②合法 JSON 但非 dict; ③services 字段非 list。
        """
        raw = read_json(self._path)
        if not raw and os.path.getsize(self._path) > 0:
            raise DataCorruptionError(
                f'{self._path} is corrupted. '
                f'Please check the file or restore from backup.'
            )
        if not raw:
            return []
        if not isinstance(raw, dict) or not isinstance(raw.get('services'), list):
            raise DataCorruptionError(
                f'{self._path} has invalid shape '
                f'(expected {{"services": [...]}}). '
                f'Please check the file or restore from backup.'
            )
        return raw.get('services', [])

    def _write_all(self, services: list) -> None:
        write_json(self._path, {'services': services})

    # ── 校验 ──

    @staticmethod
    def validate_name(name: str) -> Optional[str]:
        """校验服务名。返回错误消息或 None。

        >>> ServiceStore.validate_name('daily.checker')
        >>> ServiceStore.validate_name('')
        'service name cannot be empty'
        """
        if not name:
            return 'service name cannot be empty'
        if len(name) > MAX_SERVICE_NAME_LEN:
            return f'service name exceeds {MAX_SERVICE_NAME_LEN} characters'
        if not _SERVICE_NAME_RE.match(name):
            return 'service name must match [a-zA-Z0-9][a-zA-Z0-9._-]*'
        return None

    @staticmethod
    def validate_cmd(cmd: str) -> Optional[str]:
        """校验启动命令非空。返回错误消息或 None。"""
        if not cmd or not cmd.strip():
            return 'service cmd cannot be empty'
        return None

    @staticmethod
    def validate_open_mode(mode: str) -> Optional[str]:
        """校验 open 策略。返回错误消息或 None。"""
        if mode not in VALID_OPEN_MODES:
            return f"open mode must be one of: {', '.join(VALID_OPEN_MODES)}"
        return None

    @staticmethod
    def validate_url(url: Optional[str]) -> Optional[str]:
        """校验 url 格式（http/https 完整 URL）。返回错误消息或 None。"""
        if not url:
            return None
        if not re.match(r'^https?://', url):
            return 'url must start with http:// or https://'
        return None

    @staticmethod
    def validate_port(port: Optional[int]) -> Optional[str]:
        """校验端口区间（1024-65535，与 hs set port / hs start -p 同口径）。返回错误消息或 None。"""
        if port is None:
            return None
        if isinstance(port, bool) or not isinstance(port, int):
            return 'port must be an integer'
        if port < 1024 or port > 65535:
            return 'Port must be between 1024-65535'
        return None

    # ── CRUD ──

    def add(self, name: str, cmd: str, url: Optional[str] = None,
            open_mode: str = 'url', use_domain: bool = False,
            use_port: bool = False, port: Optional[int] = None,
            force: bool = False) -> None:
        """添加注册。

        force=True 时覆盖同名旧条目。
        url 归一化: '' 与 None 等价（动态端口服务不填）。
        use_domain=True 时执行注入 config.domain 到 cmd 末尾（--domain "<domain>"）。
        use_port=True 时执行注入 --port <port> 到 cmd 末尾（D9b；use_port=False 时端口值不保留）。

        Raises:
            ValueError: name 已存在；或 cmd/open_mode/port 非法。
        """
        err = self.validate_name(name)
        if err:
            raise ValueError(err)
        err = self.validate_cmd(cmd)
        if err:
            raise ValueError(err)
        err = self.validate_open_mode(open_mode)
        if err:
            raise ValueError(err)
        err = self.validate_url(url)
        if err:
            raise ValueError(err)
        err = self.validate_port(port)
        if err:
            raise ValueError(err)

        services = self._read_all()
        if any(s['name'] == name for s in services):
            if not force:
                raise ValueError(f"service '{name}' already exists")
            services = [s for s in services if s['name'] != name]
        services.append({
            'name': name,
            'cmd': cmd,
            'url': url or None,
            'open': open_mode,
            'use_domain': bool(use_domain),
            'use_port': bool(use_port),
            'port': port if use_port else None,
            'created_at': timestamp(),
        })
        self._write_all(services)

    def remove(self, name: str) -> bool:
        """删除注册。返回 True 表示删除成功，False 表示未找到。"""
        services = self._read_all()
        new_list = [s for s in services if s['name'] != name]
        if len(new_list) == len(services):
            return False
        self._write_all(new_list)
        return True

    def update(self, name: str, cmd: Optional[str] = None,
               url: Optional[str] = None, open_mode: Optional[str] = None,
               use_domain: Optional[bool] = None,
               use_port: Optional[bool] = None,
               port: Optional[int] = None,
               new_name: Optional[str] = None) -> bool:
        """更新注册的 cmd / url / open / use_domain / use_port / port；可同时改名。返回 True 表示成功，False 表示未找到。

        - cmd=None: 保持原值
        - url=None: 保持原值。传空字符串 '' 清除 url。
        - open_mode=None: 保持原值。
        - use_domain=None: 保持原值。显式 True/False 设置。
        - use_port=None: 保持原值。False（--no-port）同时清空 port 值（D9b）。
        - port=None: 保持原值。传整数则设置 port 并自动 use_port=True。
        - new_name=None: 保持原名。传新名则改名（校验格式；与既有注册同名且非自己 → ValueError），
          其余字段与改名同一次落盘（CL022）。
        """
        services = self._read_all()
        if new_name is not None:
            new_name = new_name.strip()
            err = self.validate_name(new_name)
            if err:
                raise ValueError(err)
            if new_name != name and any(s['name'] == new_name for s in services):
                raise ValueError(f"service '{new_name}' already exists")
        for s in services:
            if s['name'] == name:
                if new_name is not None and new_name != name:
                    s['name'] = new_name
                if cmd is not None:
                    err = self.validate_cmd(cmd)
                    if err:
                        raise ValueError(err)
                    s['cmd'] = cmd
                if url is not None:
                    err = self.validate_url(url)
                    if err:
                        raise ValueError(err)
                    s['url'] = url or None
                if open_mode is not None:
                    err = self.validate_open_mode(open_mode)
                    if err:
                        raise ValueError(err)
                    s['open'] = open_mode
                if use_domain is not None:
                    s['use_domain'] = bool(use_domain)
                if use_port is not None:
                    s['use_port'] = bool(use_port)
                    if not use_port:
                        s['port'] = None  # --no-port 同清两字段（D9b / F-9）
                if port is not None:
                    err = self.validate_port(port)
                    if err:
                        raise ValueError(err)
                    s['port'] = port
                    s['use_port'] = True
                self._write_all(services)
                return True
        return False

    def get(self, name: str) -> Optional[dict]:
        """根据名称获取注册，未找到返回 None。"""
        for s in self._read_all():
            if s['name'] == name:
                return s
        return None

    def list_all(self) -> list[dict]:
        """列出所有注册，按 created_at 排序（缺字段排末尾）。"""
        return sorted(self._read_all(),
                      key=lambda x: x.get('created_at', '9999-12-31T23:59:59'))

    def names(self) -> set[str]:
        """返回所有注册名的集合。"""
        return {s['name'] for s in self._read_all()}
