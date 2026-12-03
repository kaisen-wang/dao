"""道启示例应用的真实 HTTP 集成测试。

用 subprocess 在「示例/道启示例」目录启动 主程序.道，通过 urllib 访问真实端口，
覆盖 GET/POST/路径参数/404/405，并断言中文错误与状态码。测试结束后回收进程。
"""

import json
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

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPO_ROOT = os.path.abspath(os.path.join(ROOT, ".."))
MAIN_PY = os.path.join(ROOT, "main.py")
EXAMPLE_DIR = os.path.join(REPO_ROOT, "示例", "道启示例")
MAIN_SCRIPT = os.path.join(EXAMPLE_DIR, "主程序.道")
端口 = 18090
基址 = f"http://127.0.0.1:{端口}"
# 子进程复用当前 pytest 解释器，避免硬编码 .venv 在干净 runner 上不存在。
PYTHON = sys.executable


def _端口可用():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as 套接字:
        套接字.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            套接字.bind(("127.0.0.1", 端口))
            return True
        except OSError:
            return False


def _请求(方法, 路径, 数据=None, 请求头=None):
    """向示例应用发请求，返回 (状态码, 响应体文本)。"""
    头 = dict(请求头 or {})
    体 = None
    if 数据 is not None:
        体 = json.dumps(数据, ensure_ascii=False).encode("utf-8")
        头.setdefault("Content-Type", "application/json; charset=utf-8")
    # urllib 的请求行要求 ASCII，中文路径必须先百分号编码；服务器会 unquote 后匹配路由。
    编码路径 = urllib.parse.quote(路径, safe="/")
    请求 = urllib.request.Request(基址 + 编码路径, data=体, method=方法, headers=头)
    try:
        with urllib.request.urlopen(请求, timeout=5) as 响应:
            return 响应.status, 响应.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as 错误:
        return 错误.code, 错误.read().decode("utf-8", errors="replace")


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
    # 取配置 对环境变量只返回文本且不做数值转换；示例未用 整数() 转换，
    # 故这里清除覆盖变量，让应用使用配置中的数值端口 18090。
    环境.pop("道启_服务_端口", None)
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


class Test示例Web接口:
    def test_健康检查(self, 应用):
        """GET /api/健康 返回 200 与中文健康语义。"""
        状态码, 响应体 = _请求("GET", "/api/健康")
        assert 状态码 == 200, 响应体
        assert "健康" in 响应体 or "正常" in 响应体, 响应体

    def test_创建用户(self, 应用):
        """POST /api/用户 返回 200/201 且含提交的用户名。"""
        状态码, 响应体 = _请求("POST", "/api/用户", {"名字": "张三"})
        assert 状态码 in (200, 201), 响应体
        assert "张三" in 响应体, 响应体

    def test_按编号取用户(self, 应用):
        """GET /api/用户/{编号} 命中路径模板并返回 200。"""
        状态码, 响应体 = _请求("GET", "/api/用户/1")
        assert 状态码 == 200, 响应体
        assert 响应体.strip(), "响应体不应为空"

    def test_未知路径返回404中文错误(self, 应用):
        """路径不存在返回 404，响应体含中文「未找到」。"""
        状态码, 响应体 = _请求("GET", "/不存在")
        assert 状态码 == 404, 响应体
        assert any(词 in 响应体 for 词 in ("未找到", "不存在", "找不到")), 响应体

    def test_方法不符返回405中文错误(self, 应用):
        """路径存在但方法不符返回 405，响应体含中文错误。"""
        状态码, 响应体 = _请求("DELETE", "/api/健康")
        assert 状态码 == 405, 响应体
        assert any(
            词 in 响应体 for 词 in ("方法不匹配", "方法不允许", "不允许", "不支持")
        ), 响应体
