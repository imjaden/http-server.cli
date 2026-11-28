#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SVC_STATE 注入钩子：http 模式下为 HTML 响应注入服务状态内联块。

对接：hermes-manager `skills-governance/cli-args-reference.md` §2-17a（HTTP-SERVER-CL009）。

不变式：
- **只在响应层注入**，绝不写盘 —— `file://` 直开同名文件不含块（判据 H3）。
- pid / 端口 / 资源指标一律运行时实值，禁写死（H2）。
- 注入块为纯 ASCII（`ensure_ascii=True`），与页面 charset 无关。
- `</` 在 JSON 文本内转义为 `<\\/`，避免提前闭合 `<script>`（与既有内联文档块同法）。
- 同一响应只含一个块：body 已含 `BOARD_SVC_STATE` 则原样返回（H1）。

schema（新增键需升版 `SCHEMA_VERSION`）：
    { mode, generated_at, running: { version, release_date, pid, port,
      started_at, uptime_s, rss_kb, cpu_pct }, fingerprint }
"""

import hashlib
import json
import os
import subprocess
from datetime import datetime
from typing import Optional

from http_server_cli import __release_date__, __version__

BLOCK_ID = 'BOARD_SVC_STATE'
SCHEMA_VERSION = 1

#: 注入判据：只处理 HTML 响应
_HTML_SUFFIXES = ('.html', '.htm')

#: 每秒采样一次的字段（ps 调用失败时置 None，键位仍保留）
_METRIC_KEYS = ('rss_kb', 'cpu_pct')


def is_injectable(path: str) -> bool:
    """该文件是否属于注入目标（HTML 响应）。

    >>> is_injectable('/tmp/index.html'), is_injectable('/tmp/app.css')
    (True, False)
    """
    return path.lower().endswith(_HTML_SUFFIXES)


def read_process_metrics(pid: Optional[int]) -> dict:
    """读取进程资源指标（零外部依赖：走 ``ps``）。

    返回 ``{'rss_kb': int|None, 'cpu_pct': float|None}``；进程不存在或 ps 不可用时两键均为 None
    （schema 键位不缺失，消费方按 null 降级）。
    """
    metrics: dict = {'rss_kb': None, 'cpu_pct': None}
    if not pid:
        return metrics
    try:
        out = subprocess.run(
            ['ps', '-p', str(pid), '-o', 'pcpu=,rss='],
            capture_output=True, text=True, timeout=2,
            encoding='utf-8', errors='ignore',
        )
        if out.returncode != 0:
            return metrics
        parts = out.stdout.split()
        if len(parts) >= 2:
            cpu_pct = float(parts[0])
            rss_kb = int(parts[1])
            metrics['cpu_pct'] = round(cpu_pct, 1)
            metrics['rss_kb'] = rss_kb
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'rss_kb': None, 'cpu_pct': None}
    return metrics


def compute_uptime_s(started_at: Optional[str], now: Optional[datetime] = None) -> Optional[int]:
    """由启动时刻字符串推算已运行秒数（不可解析 ⇒ None）。

    >>> compute_uptime_s(None) is None
    True
    """
    if not started_at:
        return None
    try:
        start = datetime.fromisoformat(started_at)
    except (TypeError, ValueError):
        return None
    delta = (now or datetime.now()) - start
    return max(0, int(delta.total_seconds()))


def compute_fingerprint(version: str, port: int, pid: int) -> str:
    """指纹：version|port|pid 的 sha256 前 16 位（服务换代即变，消费方可判缓存失效）。

    >>> len(compute_fingerprint('1.6.0', 8083, 123))
    16
    """
    raw = f'{version}|{port}|{pid}'.encode('utf-8')
    return hashlib.sha256(raw).hexdigest()[:16]


def build_svc_state(pid: int, port: int, started_at: Optional[str],
                    version: Optional[str] = None,
                    release_date: Optional[str] = None,
                    now: Optional[datetime] = None) -> dict:
    """构造 §2-17a schema 的运行时状态字典。"""
    version = version or __version__
    release_date = release_date or __release_date__
    metrics = read_process_metrics(pid)
    return {
        'mode': 'live',
        'generated_at': (now or datetime.now()).isoformat(timespec='seconds'),
        'running': {
            'version': version,
            'release_date': release_date,
            'pid': pid,
            'port': port,
            'started_at': started_at,
            'uptime_s': compute_uptime_s(started_at, now=now),
            'rss_kb': metrics['rss_kb'],
            'cpu_pct': metrics['cpu_pct'],
        },
        'fingerprint': compute_fingerprint(version, port, pid),
    }


def render_block(state: dict) -> str:
    """渲染内联块：``<script id="BOARD_SVC_STATE" type="application/json">…</script>``。

    - ``ensure_ascii=True``：块内容纯 ASCII，任何 charset 的页面都可安全拼接。
    - ``</`` → ``<\\/``：防止 JSON 字符串提前闭合 script 标签。
    """
    payload = json.dumps(state, ensure_ascii=True, separators=(',', ':'))
    payload = payload.replace('</', '<\\/')
    return f'<script id="{BLOCK_ID}" type="application/json">{payload}</script>'


def inject_into_html(body: bytes, block: str) -> bytes:
    """把块插到最后一个 ``</body>`` 前；无 ``</body>`` 则追加到尾部。

    幂等：body 已含 ``BOARD_SVC_STATE`` 时原样返回（保证「含且仅含一个」，H1）。
    """
    if BLOCK_ID.encode('ascii') in body:
        return body
    raw = block.encode('utf-8')
    idx = body.lower().rfind(b'</body>')
    if idx == -1:
        return body + b'\n' + raw + b'\n'
    return body[:idx] + raw + b'\n' + body[idx:]


def build_injected_body(body: bytes, pid: int, port: int,
                        started_at: Optional[str]) -> bytes:
    """便捷入口：状态采样 + 渲染 + 注入一次完成（handler 调用点）。"""
    state = build_svc_state(pid=pid, port=port, started_at=started_at)
    return inject_into_html(body, render_block(state))


def runtime_pid() -> int:
    """当前服务进程 pid（与 ``lsof -ti :<port>`` 一致，供调用点统一取值）。"""
    return os.getpid()
