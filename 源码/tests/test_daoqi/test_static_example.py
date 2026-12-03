"""道启示例应用「静态目录默认挂载」的真实 HTTP 集成测试。

用 subprocess 在「示例/道启示例」目录启动 主程序.道，通过 urllib 访问真实端口，
验证配置 静态.目录 挂载后 /static/示例.css 可访问，且正常业务路由不受影响。
"""

import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPO_ROOT = os.path.abspath(os.path.join(ROOT, ".."))
MAIN_PY = os.path.join(ROOT, "main.py")
EXAMPLE_DIR = os.path.join(REPO_ROOT, "示例", "道启示例")
MAIN_SCRIPT = os.path.join(EXAMPLE_DIR, "主程序.道")

# 固定独立端口并用环境变量覆盖，避免与 test_web_example.py 的 18090 冲突。
端口 = 18091
基址 = f"http://127.0.0.1:{端口}"
PYTHON = sys.executable
CSS路径 = "/static/示例.css"
CSS片段 = "example-banner"


def _端口可用():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as 套接字:
        套接字.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            套接字.bind(("127.0.0.1", 端口))
            return True
        except OSError:
            return False


def _请求(路径):
    """向示例应用发 GET 请求，返回 (状态码, 响应体文本, 响应头)。"""
    # urllib 请求行要求 ASCII，中文路径先百分号编码；服务器会 unquote 后匹配。
    编码路径 = urllib.parse.quote(路径, safe="/")
    请求 = urllib.request.Request(基址 + 编码路径, method="GET")
    try:
        with urllib.request.urlopen(请求, timeout=5) as 响应:
            return 响应.status, 响应.read().decode("utf-8", errors="replace"), 响应.headers
    except urllib.error.HTTPError as 错误:
        return 错误.code, 错误.read().decode("utf-8", errors="replace"), 错误.headers


def _终止进程(进程):
    """终止子进程及其进程组，确保不残留服务占端口。"""
    if 进程.poll() is not None:
        return
    try:
        进程.terminate()
    except ProcessLookupError:
        return
    try:
        进程.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(进程.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            进程.kill()
        进程.wait(timeout=5)


@pytest.fixture(scope="module")
def 应用():
    """启动示例应用一次，等待端口就绪；模块测试结束后回收进程。"""
    if not os.path.exists(MAIN_SCRIPT):
        pytest.skip("示例应用尚未生成：缺少 示例/道启示例/主程序.道")
    if not _端口可用():
        pytest.skip(f"端口 {端口} 已被占用，无法启动示例应用")

    环境 = os.environ.copy()
    # 取配置对环境变量只返回文本；启动应用会统一转成数值后再启动服务器。
    环境["道启_服务_端口"] = str(端口)
    进程 = subprocess.Popen(
        [PYTHON, MAIN_PY, "主程序.道"],
        cwd=EXAMPLE_DIR,
        env=环境,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        截止时间 = time.monotonic() + 20
        while time.monotonic() < 截止时间:
            if 进程.poll() is not None:
                输出 = 进程.stdout.read().decode("utf-8", errors="replace")
                pytest.fail(f"示例应用提前退出：{输出}")
            try:
                with socket.create_connection(("127.0.0.1", 端口), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("示例应用启动超时（20 秒）")
        yield 端口
    finally:
        _终止进程(进程)
        if 进程.stdout is not None:
            进程.stdout.close()


class Test示例静态资源:
    def test_静态CSS可访问(self, 应用):
        """GET /static/示例.css 返回 200、CSS 正文与 text/css 内容类型。"""
        状态码, 响应体, 响应头 = _请求(CSS路径)
        assert 状态码 == 200, 响应体
        assert CSS片段 in 响应体, 响应体
        assert "text/css" in 响应头.get("Content-Type", ""), dict(响应头)

    def test_静态挂载后健康路由仍为200(self, 应用):
        """挂载静态目录后，GET /api/健康 仍正常返回 200。"""
        状态码, 响应体, _ = _请求("/api/健康")
        assert 状态码 == 200, 响应体
