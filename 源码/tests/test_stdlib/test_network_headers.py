"""HTTP 响应自定义头与道启 405 Allow 头的真实 HTTP 集成测试。

覆盖：
1. handler 返回「请求头」字典时，真实 HTTP 响应中出现对应头；
2. 「响应头」作为备选键生效，且空键/None/Content-Length/Content-Type 被跳过，
   Content-Type 仍由「内容类型」统一写；
3. 非字典响应与异常响应保持既有行为；
4. 道启分发器的 405 响应经真实服务器写出 Allow: GET, POST。

端口均动态分配，结束后关闭服务器/终止子进程，不残留端口。
"""

import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dao.stdlib.network import DaoHttpServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPO_ROOT = os.path.abspath(os.path.join(ROOT, ".."))
MAIN_PY = os.path.join(ROOT, "main.py")
FRAMEWORK_PARENT = os.path.join(REPO_ROOT, "框架")
# 子进程复用当前 pytest 解释器，避免硬编码 .venv 在干净 runner 上不存在。
PYTHON = sys.executable


def _空闲端口():
    """用 socket 动态分配一个空闲端口，避免固定端口冲突。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as 套接字:
        套接字.bind(("127.0.0.1", 0))
        return 套接字.getsockname()[1]


def _启动服务器(server):
    """在后台线程以端口 0 启动服务器，等待绑定完成后返回线程。"""
    thread = threading.Thread(target=server.启动, kwargs={"端口": 0}, daemon=True)
    thread.start()
    截止时间 = time.monotonic() + 5
    while server.端口 is None and time.monotonic() < 截止时间:
        time.sleep(0.01)
    assert server.端口 is not None, "服务器未能在预期时间内启动"
    return thread


def _关闭服务器(server, thread):
    """关闭服务器并等待线程退出，避免端口泄漏。"""
    server.关闭()
    thread.join(timeout=5)
    assert not thread.is_alive(), "服务器线程未能退出"


def _请求(端口, 路径, 方法="GET"):
    """发起真实 HTTP 请求，返回 (状态码, 响应体文本, 小写键响应头字典)。"""
    # urllib 的请求行要求 ASCII，中文路径先百分号编码；服务器会 unquote 后匹配路由。
    编码路径 = urllib.parse.quote(路径, safe="/")
    请求 = urllib.request.Request(f"http://127.0.0.1:{端口}{编码路径}", method=方法)
    try:
        with urllib.request.urlopen(请求, timeout=5) as 响应:
            头 = dict(响应.headers)
            return 响应.status, 响应.read().decode("utf-8"), {
                k.lower(): v for k, v in 头.items()
            }
    except urllib.error.HTTPError as 错误:
        头 = dict(错误.headers)
        return 错误.code, 错误.read().decode("utf-8"), {
            k.lower(): v for k, v in 头.items()
        }


class Test响应字典自定义请求头:
    def test_请求头逐项写出到真实响应(self):
        """handler 返回「请求头」时，真实 HTTP 响应包含对应头。"""
        server = DaoHttpServer()

        def 处理函数(req):
            return {
                "状态码": 200,
                "内容": "ok",
                "内容类型": "text/plain; charset=utf-8",
                "请求头": {
                    "X-Token": "abc123",
                    "Location": "/target",
                    "Access-Control-Allow-Origin": "*",
                    "X-Number": 42,
                },
            }

        server.路由("GET", "/带请求头", 处理函数)
        thread = _启动服务器(server)
        try:
            状态码, 响应体, 响应头 = _请求(server.端口, "/带请求头")
            assert 状态码 == 200
            assert 响应体 == "ok"
            assert 响应头["x-token"] == "abc123"
            assert 响应头["location"] == "/target"
            assert 响应头["access-control-allow-origin"] == "*"
            # 非文本值转文本后写出
            assert 响应头["x-number"] == "42"
        finally:
            _关闭服务器(server, thread)

    def test_响应头备选键与跳过规则(self):
        """「响应头」作为备选键；空键/None/Content-Length/Content-Type 被跳过。"""
        server = DaoHttpServer()

        def 处理函数(req):
            return {
                "状态码": 201,
                "内容": "ok",
                "响应头": {
                    "X-Fallback": "yes",
                    "Content-Length": "999",
                    "Content-Type": "text/xml",
                    "": "空键",
                    None: "None键",
                    "X-None": None,
                },
            }

        server.路由("GET", "/备选", 处理函数)
        thread = _启动服务器(server)
        try:
            状态码, 响应体, 响应头 = _请求(server.端口, "/备选")
            assert 状态码 == 201
            assert 响应体 == "ok"
            assert 响应头["x-fallback"] == "yes"
            assert "content-length" not in 响应头
            # Content-Type 仍由「内容类型」统一写，不被「响应头」里的同名项覆盖
            assert 响应头["content-type"] == "application/json; charset=utf-8"
            assert "x-none" not in 响应头
        finally:
            _关闭服务器(server, thread)

    def test_非ASCII头值百分号编码且可还原(self):
        """中文头值经百分号编码安全写出，不再 500，unquote 可还原；ASCII 值原样。"""
        server = DaoHttpServer()

        def 处理函数(req):
            return {
                "状态码": 200,
                "内容": "ok",
                "内容类型": "text/plain; charset=utf-8",
                "请求头": {
                    "X-Doc": "中文说明",
                    "X-Plain": "plain-value",
                },
            }

        server.路由("GET", "/中文头值", 处理函数)
        thread = _启动服务器(server)
        try:
            状态码, 响应体, 响应头 = _请求(server.端口, "/中文头值")
            assert 状态码 == 200, 响应体
            assert 响应体 == "ok"
            # 中文值被转成 UTF-8 字节的百分号编码（纯 ASCII 字符串），不抛异常。
            期望编码 = urllib.parse.quote("中文说明", safe="")
            assert 期望编码 == "%E4%B8%AD%E6%96%87%E8%AF%B4%E6%98%8E"
            assert 响应头["x-doc"] == 期望编码
            # 客户端可用 unquote 还原为中文。
            assert urllib.parse.unquote(响应头["x-doc"]) == "中文说明"
            # 纯 ASCII 头值保持原样，不受影响。
            assert 响应头["x-plain"] == "plain-value"
        finally:
            _关闭服务器(server, thread)

    def test_非ASCII头名被跳过不抛异常(self):
        """头名非 ASCII 时跳过（写中文提示到 stderr），请求仍成功、不残留该头。"""
        server = DaoHttpServer()

        def 处理函数(req):
            return {
                "状态码": 200,
                "内容": "ok",
                "内容类型": "text/plain; charset=utf-8",
                "请求头": {
                    "X-说明": "中文说明",
                    "X-Ok": "ok",
                },
            }

        server.路由("GET", "/中文头名", 处理函数)
        thread = _启动服务器(server)
        try:
            状态码, 响应体, 响应头 = _请求(server.端口, "/中文头名")
            assert 状态码 == 200, 响应体
            assert 响应体 == "ok"
            assert 响应头["x-ok"] == "ok"
            # 非 ASCII 头名被跳过，不会以 latin-1 写出导致 500。
            assert "x-说明" not in 响应头
        finally:
            _关闭服务器(server, thread)

    def test_非字典与异常响应保持既有行为(self):
        """非字典响应、异常响应不读取自定义请求头，沿用原有 text/plain 行为。"""
        server = DaoHttpServer()

        def 出错(req):
            raise ValueError("故意出错")

        server.路由("GET", "/纯文本", lambda req: "纯文本")
        server.路由("GET", "/出错", 出错)
        thread = _启动服务器(server)
        try:
            状态码, 响应体, 响应头 = _请求(server.端口, "/纯文本")
            assert 状态码 == 200 and 响应体 == "纯文本"
            assert 响应头["content-type"] == "text/plain; charset=utf-8"

            状态码, 响应体, 响应头 = _请求(server.端口, "/出错")
            assert 状态码 == 500 and "故意出错" in 响应体
            assert 响应头["content-type"] == "text/plain; charset=utf-8"
        finally:
            _关闭服务器(server, thread)


def _临时应用脚本(tmp_path):
    """写一个最小道启应用：GET/POST /api/健康，其余方法触发 405。"""
    脚本 = tmp_path / "响应头应用.道"
    脚本.write_text(
        """从 网络 导入 创建服务器
从 系统 导入 取环境变量
从 道启.Web.分发器 导入 创建分发器
从 道启.Web.路由器 导入 创建路由器, 注册路由

函数 健康处理器(上下文)
    返回 {"状态码": 200, "内容": "健康正常", "内容类型": "text/plain; charset=utf-8"}

定义 路由 = 创建路由器()
注册路由(路由, "GET", "/api/健康", 健康处理器)
注册路由(路由, "POST", "/api/健康", 健康处理器)
定义 分发 = 创建分发器({}, 路由)
定义 服务器 = 创建服务器()
遍历 方法 在 ["GET", "POST", "PUT", "DELETE"]
    服务器.路由(方法, "/*", 分发)
定义 端口 = 整数(取环境变量("道启_测试_端口"))
服务器.启动(端口)
""",
        encoding="utf-8",
    )
    return 脚本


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


def test_405响应真实写出Allow头(tmp_path):
    """道启分发器的 405 响应经真实 HTTP 服务器写出 Allow: GET, POST。"""
    端口 = _空闲端口()
    脚本 = _临时应用脚本(tmp_path)
    环境 = os.environ.copy()
    环境["道启_测试_端口"] = str(端口)
    进程 = subprocess.Popen(
        [PYTHON, MAIN_PY, str(脚本)],
        cwd=FRAMEWORK_PARENT,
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
                pytest.fail(f"临时应用提前退出：{输出}")
            try:
                with socket.create_connection(("127.0.0.1", 端口), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("临时应用启动超时（20 秒）")

        状态码, 响应体, 响应头 = _请求(端口, "/api/健康", 方法="DELETE")
        assert 状态码 == 405, 响应体
        assert "方法不匹配" in 响应体, 响应体
        assert 响应头.get("allow") == "GET, POST", 响应头
    finally:
        _终止进程(进程)
        if 进程.stdout is not None:
            进程.stdout.close()
