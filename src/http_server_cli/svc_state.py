#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SVC_STATE 注入钩子：http 模式下为 HTML 响应注入服务状态内联块。

对接：hermes-manager `skills-governance/cli-args-reference.md` §2-17a（HTTP-SERVER-CL009 / CL010）。

不变式：
- **只在响应层注入**，绝不写盘 —— `file://` 直开同名文件不含块（判据 H3）。
- pid / 端口 / 资源指标一律运行时实值，禁写死（H2）。
- 注入块为纯 ASCII（`ensure_ascii=True`），与页面 charset 无关。
- JSON 内**所有 `<` 转义为 `\\u003c`**（§2-17a ⑥）：正文里的 `</script>` 无法截断脚本块。
- 同一响应只含一个块：判据是**块标签本体**（`<script … id="BOARD_SVC_STATE"`），
  不是子串 —— 页面自身 JS 里的 `getElementById("BOARD_SVC_STATE")` 不得抑制注入（CL010 SEC-001）。

schema（§2-17a ②，`SCHEMA_VERSION = 2`；新增键需升版）：
    { mode: "live", generated_at,
      running: { version, release_date, pid, port, started_at, uptime_s, uptime_h,
                 rss_kb, rss_mb, cpu_pct, mem_pct, fingerprint },
      source: { version, release_date, fingerprint },
      stale: bool, stale_reason: "" | "version" | "fingerprint" | "unknown",
      restart_cmd: string, fingerprint }
"""

import hashlib
import json
import os
import re
import subprocess
from datetime import datetime
from typing import Optional

from http_server_cli import __release_date__, __version__

BLOCK_ID = 'BOARD_SVC_STATE'
SCHEMA_VERSION = 2

#: 注入判据：只处理 HTML 响应
_HTML_SUFFIXES = ('.html', '.htm')

#: 幂等判据（CL010 SEC-001）：只认「块标签本体」，页面 JS 里引用同一 id 不算已有块
_BLOCK_TAG_RE = re.compile(
    rb'<script[^>]*\bid\s*=\s*["\']' + BLOCK_ID.encode('ascii') + rb'["\']', re.I)


def is_injectable(path: str) -> bool:
    """该文件是否属于注入目标（HTML 响应）。

    >>> is_injectable('/tmp/index.html'), is_injectable('/tmp/app.css')
    (True, False)
    """
    return path.lower().endswith(_HTML_SUFFIXES)


def has_injected_block(body: bytes) -> bool:
    """响应体是否已含 BOARD_SVC_STATE 块标签（幂等判据）。

    >>> has_injected_block(b'<script>getElementById("BOARD_SVC_STATE")</script>')
    False
    >>> has_injected_block(b'<script id="BOARD_SVC_STATE" type="application/json">{}</script>')
    True

    已知误判面（有意保留，见设计件 §八「已知误判面」）：不覆盖无引号属性
    ``<script id=BOARD_SVC_STATE>``；注释内的伪标签与 ``data-id=`` 会被判为已有块
    （方向为「该注入却跳过」，可用性降级可见，不会产出重复块）。
    """
    return _BLOCK_TAG_RE.search(body) is not None


def read_process_metrics(pid: Optional[int]) -> dict:
    """读取进程资源指标（零外部依赖：走 ``ps``）。

    返回 ``{'rss_kb', 'rss_mb', 'cpu_pct', 'mem_pct'}``；进程不存在或 ps 不可用时各键均为
    None（schema 键位不缺失，消费方按 null 降级）。
    """
    metrics: dict = {'rss_kb': None, 'rss_mb': None, 'cpu_pct': None, 'mem_pct': None}
    if not pid:
        return metrics
    try:
        out = subprocess.run(
            ['ps', '-p', str(pid), '-o', 'pcpu=,rss=,pmem='],
            capture_output=True, text=True, timeout=2,
            encoding='utf-8', errors='ignore',
        )
        if out.returncode != 0:
            return metrics
        parts = out.stdout.split()
        if len(parts) >= 3:
            rss_kb = int(parts[1])
            metrics['cpu_pct'] = round(float(parts[0]), 1)
            metrics['rss_kb'] = rss_kb
            metrics['rss_mb'] = round(rss_kb / 1024.0, 1)
            metrics['mem_pct'] = round(float(parts[2]), 1)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {'rss_kb': None, 'rss_mb': None, 'cpu_pct': None, 'mem_pct': None}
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
    """指纹：version|port|pid 的 sha256 **截 8 位**（§2-17a ②「一律截 8 位」）。

    >>> len(compute_fingerprint('1.6.0', 8083, 123))
    8
    """
    raw = f'{version}|{port}|{pid}'.encode('utf-8')
    return hashlib.sha256(raw).hexdigest()[:8]


def build_svc_state(pid: int, port: int, started_at: Optional[str],
                    version: Optional[str] = None,
                    release_date: Optional[str] = None,
                    now: Optional[datetime] = None) -> dict:
    """构造 §2-17a ② schema 的运行时状态字典（超集，覆盖转交件 §2.3 最小集）。"""
    version = version or __version__
    release_date = release_date or __release_date__
    metrics = read_process_metrics(pid)
    fingerprint = compute_fingerprint(version, port, pid)
    uptime_s = compute_uptime_s(started_at, now=now)
    return {
        'mode': 'live',
        'generated_at': (now or datetime.now()).isoformat(timespec='seconds'),
        'running': {
            'version': version,
            'release_date': release_date,
            'pid': pid,
            'port': port,
            'started_at': started_at,
            'uptime_s': uptime_s,
            'uptime_h': round(uptime_s / 3600.0, 2) if uptime_s is not None else None,
            'rss_kb': metrics['rss_kb'],
            'rss_mb': metrics['rss_mb'],
            'cpu_pct': metrics['cpu_pct'],
            'mem_pct': metrics['mem_pct'],
            'fingerprint': fingerprint,
        },
        # 无外部 state 文件：source 身份 = 当前源码身份，故 live 下恒与 running 一致
        'source': {
            'version': version,
            'release_date': release_date,
            'fingerprint': fingerprint,
        },
        'stale': False,
        'stale_reason': '',
        'restart_cmd': '',
        'fingerprint': fingerprint,
    }


def render_block(state: dict) -> str:
    """渲染内联块：``<script id="BOARD_SVC_STATE" type="application/json">…</script>``。

    - ``ensure_ascii=True``：块内容纯 ASCII，任何 charset 的页面都可安全拼接。
    - ``<`` → ``\\u003c``（§2-17a ⑥）：消除提前闭合 script 标签的一切可能
      （`</script>` 经此转义后为 `\\u003c/script>`，`JSON.parse` 侧原样还原）。
    """
    payload = json.dumps(state, ensure_ascii=True, separators=(',', ':'))
    payload = payload.replace('<', '\\u003c')
    return f'<script id="{BLOCK_ID}" type="application/json">{payload}</script>'


def inject_into_html(body: bytes, block: str) -> bytes:
    """把块插到最后一个 ``</body>`` 前；无 ``</body>`` 则追加到尾部。

    幂等：body 已含块标签本体时原样返回（保证「含且仅含一个」，H1）；
    页面自身 JS 引用同一 id **不**算已有块（CL010 SEC-001）。
    """
    if has_injected_block(body):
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
