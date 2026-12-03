"""道启示例应用启动时自动生成 OpenAPI 文件的集成测试。

用 subprocess 在「示例/道启示例」目录启动 主程序.道（复用 pytest 解释器运行
main.py），通过环境变量 道启_服务_端口=18092 避开默认端口冲突；等待服务就绪后
读取示例 cwd 下生成的 openapi.json，断言其为标准 OpenAPI 3.0 文档且包含示例路由。
测试结束后回收进程组，保留 openapi.json 作为可交付产物。
"""

import json
import os
import signal
import socket
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPO_ROOT = os.path.abspath(os.path.join(ROOT, ".."))
MAIN_PY = os.path.join(ROOT, "main.py")
EXAMPLE_DIR = os.path.join(REPO_ROOT, "示例", "道启示例")
MAIN_SCRIPT = os.path.join(EXAMPLE_DIR, "主程序.道")
OPENAPI_FILE = os.path.join(EXAMPLE_DIR, "openapi.json")
端口 = 18092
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
def 文档():
    """启动示例应用，等待端口就绪后读取生成的 openapi.json。"""
    if not os.path.exists(MAIN_SCRIPT):
        pytest.skip("示例应用尚未生成：缺少 示例/道启示例/主程序.道")
    if not _端口可用():
        pytest.skip(f"端口 {端口} 已被占用，无法启动示例应用")

    环境 = os.environ.copy()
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

        assert os.path.exists(OPENAPI_FILE), "示例启动后应在 cwd 生成 openapi.json"
        with open(OPENAPI_FILE, encoding="utf-8") as 文件:
            return json.load(文件)
    finally:
        _终止进程(进程)
        if 进程.stdout is not None:
            进程.stdout.close()


class Test示例自动生成OpenAPI:
    def test_标准头部字段(self, 文档):
        assert {"openapi", "info", "paths"} <= set(文档.keys())
        assert 文档["openapi"].startswith("3.0."), 文档["openapi"]
        assert 文档["info"]["title"] == "道启示例 API"
        assert 文档["info"]["version"] == "1.0.0"

    def test_paths含示例路由(self, 文档):
        路径表 = 文档["paths"]
        assert "/api/健康" in 路径表
        assert "/api/用户/{编号}" in 路径表

    def test_路径参数项为标准字段(self, 文档):
        操作 = 文档["paths"]["/api/用户/{编号}"]["get"]
        参数列表 = 操作["parameters"]
        assert 参数列表, "带 {编号} 的路由应生成 parameters"
        参数 = 参数列表[0]
        assert {"name", "in", "required", "schema"} <= set(参数.keys())
        assert 参数["name"] == "编号"
        assert 参数["in"] == "path"
        assert 参数["required"] is True
        assert "type" in 参数["schema"]

    def test_操作含标准字段(self, 文档):
        for 方法表 in 文档["paths"].values():
            for 操作 in 方法表.values():
                assert "summary" in 操作 and "operationId" in 操作
                assert "responses" in 操作 and "200" in 操作["responses"]
                assert "description" in 操作["responses"]["200"]
