"""打包元数据一致性守卫。

为什么需要：发布出去的元数据是**不可修改的**（PyPI 同版本不能重传），
一旦 `requires-python` / classifier 与代码实际要求不符，用户装上就会在 import 期崩，
而我们在仓库里看不出问题。CL019 发版时踩过：元数据写 >=3.7、代码用 PEP 585
运行时注解（`-> list[dict]`），3.8 及以下 import 直接 TypeError。

这几条断言把「元数据说的」与「代码要求的」「版本声明的」钉在一起，改一处漏一处即红。
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PYPROJECT = REPO / 'pyproject.toml'
SPEC = REPO / 'http-server.cli.spec.yaml'
CHANGELOG = REPO / 'CHANGELOG.md'


def _pyproject_text() -> str:
    return PYPROJECT.read_text(encoding='utf-8')


def test_requires_python_floor_is_39_or_higher():
    """代码用 PEP 585 运行时注解（无 `from __future__ import annotations`）⇒ 下限不得低于 3.9。"""
    m = re.search(r'requires-python\s*=\s*">=(\d+)\.(\d+)"', _pyproject_text())
    assert m, 'pyproject.toml 必须有 requires-python = ">=X.Y"'
    major, minor = int(m.group(1)), int(m.group(2))
    assert (major, minor) >= (3, 9), f'requires-python 声明过低: >={major}.{minor}（代码要求 >=3.9）'


def test_no_classifier_below_requires_python():
    """classifier 不得声明低于 requires-python 下限的版本（写了就等于承诺能装能跑）。"""
    text = _pyproject_text()
    floor = re.search(r'requires-python\s*=\s*">=(\d+)\.(\d+)"', text)
    assert floor
    fy, fm = int(floor.group(1)), int(floor.group(2))
    for c in re.findall(r'"Programming Language :: Python :: (\d+)\.(\d+)"', text):
        cy, cm = int(c[0]), int(c[1])
        assert (cy, cm) >= (fy, fm), f'classifier 声明了 {cy}.{cm}，低于 requires-python >={fy}.{fm}'


def test_spec_and_changelog_versions_match_package():
    """spec.yaml 与 CHANGELOG 最新版本节必须与包内 __version__ 一致（四处同步的机检兜底）。"""
    from http_server_cli import __version__

    spec_ver = re.search(r'^version:\s*([0-9.]+)\s*$', SPEC.read_text(encoding='utf-8'), re.M)
    assert spec_ver, 'spec.yaml 缺 version 行'
    assert spec_ver.group(1) == __version__, f'spec.yaml={spec_ver.group(1)} != __version__={__version__}'

    heads = re.findall(r'^##\s+([0-9]+\.[0-9]+\.[0-9]+)\s*\(', CHANGELOG.read_text(encoding='utf-8'), re.M)
    assert heads, 'CHANGELOG 应有 "## X.Y.Z (date)" 版本节'
    assert heads[0] == __version__, f'CHANGELOG 最新版本节={heads[0]} != __version__={__version__}'


def test_release_date_matches_changelog_section():
    """`__release_date__` 必须等于 CHANGELOG 当前版本节日期（dashboard 标题三段取它，CL022）。"""
    from http_server_cli import __version__, __release_date__

    m = re.search(rf'^##\s+{re.escape(__version__)}\s+\((\d{{4}}-\d{{2}}-\d{{2}})\)',
                  CHANGELOG.read_text(encoding='utf-8'), re.M)
    assert m, f'CHANGELOG 缺 "## {__version__} (YYYY-MM-DD)" 版本节'
    assert __release_date__ == m.group(1), \
        f'__release_date__={__release_date__} != CHANGELOG {__version__} 日期 {m.group(1)}'
