#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自定义 HTTP 请求处理器：首页智能跳转 + Range 请求支持。

当访问根路径 `/` 时：
1. 若存在 index.html，正常返回
2. 若不存在，查找目录下所有 *.html 文件，按修改时间排序
3. 返回最近修改的 html 文件（HTTP 302 重定向）

Range 请求支持：
- 所有非目录文件返回 Accept-Ranges: bytes
- 收到 Range 头时返回 206 Partial Content
- 支持单范围请求（bytes=START-END / bytes=START-）
"""

import io
import os
import glob
import re
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse

from http_server_cli.svc_state import build_injected_body, is_injectable, runtime_pid


# Range 头解析: bytes=START-END 或 bytes=START-
_RANGE_RE = re.compile(r'^bytes=(\d+)-(\d*)$')


def _listening_port(server) -> int:
    """取服务实际监听端口（HTTPServer.server_port，缺省回落到 server_address）。"""
    port = getattr(server, 'server_port', None)
    if port is None:
        addr = getattr(server, 'server_address', None)
        port = addr[1] if isinstance(addr, tuple) and len(addr) > 1 else 0
    return int(port)

# ── P1: log 降频 flush（每 100 条） ─────────────────────
_log_count: int = 0
_FLUSH_EVERY: int = 100


def _parse_range_header(range_header: str, file_size: int) -> Optional[Tuple[int, int]]:
    """解析 Range 请求头，返回 (start, end) 或 None。

    >>> _parse_range_header('bytes=0-499', 1000)
    (0, 499)
    >>> _parse_range_header('bytes=500-', 1000)
    (500, 999)
    """
    m = _RANGE_RE.match(range_header.strip())
    if not m:
        return None
    start = int(m.group(1))
    end_str = m.group(2)
    if end_str:
        end = min(int(end_str), file_size - 1)
    else:
        end = file_size - 1
    if start > end or start >= file_size:
        return None
    return (start, end)


class SmartHTTPRequestHandler(SimpleHTTPRequestHandler):
    """智能首页跳转 + Range 请求支持的 HTTP 请求处理器"""

    def __init__(self, *args, directory=None, index_page='index.html',
                 inject_svc_state=False, svc_started_at=None, **kwargs):
        if directory is None:
            directory = os.getcwd()
        self.directory = directory
        self.index_page = index_page
        # SVC_STATE 注入（CL009）：默认关 ⇒ 未启用时页面行为与旧版完全一致（H4）
        self.inject_svc_state = inject_svc_state
        self.svc_started_at = svc_started_at
        super().__init__(*args, directory=directory, **kwargs)

    def send_head(self):
        """重写 send_head，添加 Range 请求支持。

        在父类逻辑基础上：
        - 所有非目录文件响应添加 Accept-Ranges: bytes
        - 收到 Range 头时返回 206 Partial Content + Content-Range
        """
        path = self.translate_path(self.path)

        # 目录处理（与父类一致）
        if os.path.isdir(path):
            import urllib.parse
            parts = urllib.parse.urlsplit(self.path)
            if not parts.path.endswith('/'):
                self.send_response(301)
                new_parts = (parts[0], parts[1], parts[2] + '/',
                             parts[3], parts[4])
                new_url = urllib.parse.urlunsplit(new_parts)
                self.send_header("Location", new_url)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            # 首页候选：Python ≤3.11 的 stdlib 没有 index_pages 类属性（3.12+ 才提供），
            # 故按「本实例 index_page + 标准索引名」自行拼装，避免 dir 请求 AttributeError。
            candidates = getattr(self, 'index_pages', None) or ('index.html', 'index.htm')
            if self.index_page and self.index_page not in candidates:
                candidates = (self.index_page,) + tuple(candidates)
            for index_name in candidates:
                index = os.path.join(path, index_name)
                if os.path.isfile(index):
                    path = index
                    break
            else:
                return self.list_directory(path)

        if path.endswith("/"):
            self.send_error(404, "File not found")
            return None

        try:
            f = open(path, 'rb')
        except OSError:
            self.send_error(404, "File not found")
            return None

        try:
            fs = os.fstat(f.fileno())
            file_len = fs[6]

            # ── SVC_STATE 注入（CL009）：启用且命中 HTML ⇒ 响应层改写 ──
            if self.inject_svc_state and is_injectable(path):
                return self._send_injected_html(f, path, fs)

            # Range 请求处理
            range_header = self.headers.get('Range')
            if range_header:
                parsed = _parse_range_header(range_header, file_len)
                if parsed is None:
                    # 无效 Range → 416 Range Not Satisfiable
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{file_len}')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    f.close()
                    return None
                start, end = parsed
                self.send_response(206)
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Range', f'bytes {start}-{end}/{file_len}')
                self.send_header('Content-Length', str(end - start + 1))
                f.seek(start)
            else:
                self.send_response(200)
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Length', str(file_len))

            ctype = self.guess_type(path)
            self.send_header('Content-type', ctype)
            self.send_header('Last-Modified', self.date_time_string(fs.st_mtime))
            self.end_headers()
            return f
        except:
            f.close()
            raise

    def _send_injected_html(self, f, path, fs):
        """读入 HTML → 注入 BOARD_SVC_STATE → 以内存流返回（不写盘，判据 H3）。

        注入响应忽略 Range（字节数已变，206 语义失效，CL009 A4 裁决）：
        一律 200 全量 + `Cache-Control: no-store`，避免浏览器缓存旧状态。
        """
        try:
            body = f.read()
        finally:
            f.close()
        port = _listening_port(self.server)
        payload = build_injected_body(
            body, pid=runtime_pid(),
            port=port,
            started_at=self.svc_started_at,
        )
        self.send_response(200)
        self.send_header('Content-type', self.guess_type(path))
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Last-Modified', self.date_time_string(fs.st_mtime))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        return io.BytesIO(payload)

    def do_GET(self):
        """处理 GET 请求，首页智能跳转，内存标记访问时间"""

        # P0: 内存标记访问时间（不写盘，60s 刷一次）
        try:
            from http_server_cli.registry import _touch_memory
            _touch_memory(self.server.server_port)
        except Exception:
            pass
        
        # 解析 URL，获取纯路径（忽略查询参数）
        parsed_path = urlparse(self.path).path
        
        # 仅处理根路径请求
        if parsed_path == '/' or parsed_path == '':
            # 检查是否存在指定的首页文件
            index_path = os.path.join(self.directory, self.index_page)
            if os.path.isfile(index_path):
                self.log_message(f'✅ 首页存在 {self.index_page}，正常返回')
                return super().do_GET()

            # 不存在首页文件，查找最近修改的 html 文件
            latest_html = self._find_latest_html()

            if latest_html:
                self.log_message(f'🔀 首页无 {self.index_page}，重定向到: {latest_html}')
                self.send_response(302)
                from urllib.parse import quote
                self.send_header('Location', f'/{quote(latest_html)}')
                self.end_headers()
                return
            else:
                self.log_message(f'⚠️ 首页无 {self.index_page} 且无其他 html 文件，返回目录列表')

        # 其他路径，使用默认处理（包括静态资源）
        return super().do_GET()

    def _find_latest_html(self) -> Optional[str]:
        """查找目录下最近修改的 html 文件"""
        html_files = glob.glob(os.path.join(self.directory, '*.html'))

        if not html_files:
            return None

        # 按修改时间排序，获取最近修改的文件
        latest_file = max(html_files, key=lambda f: os.path.getmtime(f))
        return os.path.basename(latest_file)

    def log_message(self, format, *args):
        """自定义日志格式，输出到 stderr。每 100 条 flush 一次。"""
        import sys
        global _log_count
        from datetime import datetime
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        message = format % args if args else format
        sys.stderr.write(f'[{timestamp}] {message}\n')
        _log_count += 1
        if _log_count % _FLUSH_EVERY == 0:
            sys.stderr.flush()


def create_handler(directory: str, index_page: str = 'index.html',
                   inject_svc_state: bool = False, svc_started_at=None):
    """创建绑定指定目录的处理器类（inject_svc_state=True 时注入 BOARD_SVC_STATE 块）"""
    class DirectoryHandler(SmartHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, index_page=index_page,
                             inject_svc_state=inject_svc_state,
                             svc_started_at=svc_started_at, **kwargs)

    return DirectoryHandler