"""道启 · 文件注册中心 / HTTP 注册中心 适配器单元测试。

文件中心以临时目录中的 JSON 文件为持久化载体；HTTP 中心以本机
http.server 假服务验证「注册 → 发现 → 调用 → 注销 → 列表」全链路。
加载框架 .道 模块的方式与 test_cloud.py 一致：Interpreter +
module_search_paths=[框架父目录]。
"""

import json
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dao.errors import 运行时错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser

FRAMEWORK_PARENT = "/home/carson/code/test/道/框架"


def run(src):
    itp = Interpreter()
    itp.module_search_paths = [FRAMEWORK_PARENT]
    return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src), itp


def _含中文(text):
    return any("\u4e00" <= 字 <= "\u9fff" for 字 in text)


class Test文件注册中心:
    def test_两实例共享文件且JSON内容标准(self, tmp_path):
        路径 = tmp_path / "registry.json"
        结果, _ = run(f"""
从 道启.云.文件注册中心 导入 创建文件注册中心, 注册服务, 发现服务
定义 中心甲 = 创建文件注册中心("{路径}")
注册服务(中心甲, "用户服务", "http://127.0.0.1:8001")
定义 中心乙 = 创建文件注册中心("{路径}")
[发现服务(中心乙, "用户服务"), 发现服务(中心乙, "不存在", "兜底")]
""")
        assert 结果 == ["http://127.0.0.1:8001", "兜底"]
        磁盘数据 = json.loads(路径.read_text(encoding="utf-8"))
        assert 磁盘数据 == {"用户服务": "http://127.0.0.1:8001"}

    def test_注销后写盘生效(self, tmp_path):
        路径 = tmp_path / "registry.json"
        结果, _ = run(f"""
从 道启.云.文件注册中心 导入 创建文件注册中心, 注册服务, 注销服务, 发现服务, 列出服务
定义 中心 = 创建文件注册中心("{路径}")
注册服务(中心, "甲", "http://a/")
注册服务(中心, "乙", "http://b/")
定义 首次 = 注销服务(中心, "甲")
定义 再次 = 注销服务(中心, "甲")
定义 新中心 = 创建文件注册中心("{路径}")
[首次, 再次, 列出服务(中心), 发现服务(新中心, "甲", "默认"), 发现服务(新中心, "乙")]
""")
        assert 结果 == [True, False, ["乙"], "默认", "http://b/"]
        assert json.loads(路径.read_text(encoding="utf-8")) == {"乙": "http://b/"}

    def test_保存注册中心显式写盘(self, tmp_path):
        路径 = tmp_path / "registry.json"
        run(f"""
从 道启.云.文件注册中心 导入 创建文件注册中心, 保存注册中心
定义 中心 = 创建文件注册中心("{路径}")
中心["服务"]["甲"] = "http://a"
保存注册中心(中心)
""")
        assert json.loads(路径.read_text(encoding="utf-8")) == {"甲": "http://a"}

    def test_重复注册抛中文错误(self, tmp_path):
        路径 = tmp_path / "registry.json"
        with pytest.raises(运行时错误) as 异常:
            run(f"""
从 道启.云.文件注册中心 导入 创建文件注册中心, 注册服务
定义 中心 = 创建文件注册中心("{路径}")
注册服务(中心, "同名", "http://a")
注册服务(中心, "同名", "http://b")
""")
        消息 = str(异常.value)
        assert "已注册" in 消息 and _含中文(消息)

    def test_空名称抛中文错误(self, tmp_path):
        路径 = tmp_path / "registry.json"
        with pytest.raises(运行时错误) as 异常:
            run(f"""
从 道启.云.文件注册中心 导入 创建文件注册中心, 注册服务
注册服务(创建文件注册中心("{路径}"), "", "http://a")
""")
        消息 = str(异常.value)
        assert "不能为空" in 消息 and _含中文(消息)


class _注册中心处理器(BaseHTTPRequestHandler):
    """假注册中心：GET /列表、GET /发现/<名称>，POST /注册、POST /注销。"""

    def _表(self):
        return self.server.服务表

    def _写响应(self, 状态码, 数据):
        体 = json.dumps(数据, ensure_ascii=False).encode("utf-8")
        self.send_response(状态码)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(体)))
        self.end_headers()
        self.wfile.write(体)

    def _读请求体(self):
        长度 = int(self.headers.get("Content-Length", "0"))
        if 长度 == 0:
            return {}
        return json.loads(self.rfile.read(长度).decode("utf-8"))

    def do_GET(self):
        路径 = urllib.parse.unquote(self.path)
        表 = self._表()
        if 路径 == "/列表":
            self._写响应(200, list(表.keys()))
            return
        if 路径.startswith("/发现/"):
            名称 = 路径[len("/发现/"):]
            self._写响应(200, {"找到": 名称 in 表, "地址": 表.get(名称)})
            return
        self._写响应(404, {"错误": "未找到路由"})

    def do_POST(self):
        路径 = urllib.parse.unquote(self.path)
        数据 = self._读请求体()
        表 = self._表()
        if 路径 == "/注册":
            表[数据["名称"]] = 数据["地址"]
            self._写响应(200, {"成功": True})
            return
        if 路径 == "/注销":
            成功 = 数据["名称"] in 表
            表.pop(数据["名称"], None)
            self._写响应(200, {"成功": 成功})
            return
        self._写响应(404, {"错误": "未找到路由"})

    def log_message(self, *args):
        pass


class _业务服务处理器(BaseHTTPRequestHandler):
    """假业务服务：只处理 /invoke 的 POST，回显请求并返回结果。"""

    def _写响应(self, 状态码, 数据):
        体 = json.dumps(数据, ensure_ascii=False).encode("utf-8")
        self.send_response(状态码)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(体)))
        self.end_headers()
        self.wfile.write(体)

    def do_POST(self):
        if self.path != "/invoke":
            self._写响应(404, {"错误": "未找到路由"})
            return
        长度 = int(self.headers.get("Content-Length", "0"))
        载荷 = json.loads(self.rfile.read(长度).decode("utf-8")) if 长度 else {}
        参数 = 载荷.get("参数", [])
        结果 = sum(参数) if all(isinstance(x, (int, float)) for x in 参数) else 参数
        self._写响应(200, {
            "服务": "业务",
            "方法": 载荷.get("方法"),
            "参数": 参数,
            "结果": 结果,
        })

    def log_message(self, *args):
        pass


@pytest.fixture
def 假服务():
    注册服务器 = ThreadingHTTPServer(("127.0.0.1", 0), _注册中心处理器)
    注册服务器.服务表 = {}
    业务服务器 = ThreadingHTTPServer(("127.0.0.1", 0), _业务服务处理器)
    线程们 = []
    for 服务器 in (注册服务器, 业务服务器):
        线程 = threading.Thread(target=服务器.serve_forever, daemon=True)
        线程.start()
        线程们.append(线程)
    注册地址 = f"http://127.0.0.1:{注册服务器.server_address[1]}"
    业务地址 = f"http://127.0.0.1:{业务服务器.server_address[1]}"
    try:
        yield 注册地址, 业务地址
    finally:
        for 服务器 in (注册服务器, 业务服务器):
            服务器.shutdown()
            服务器.server_close()
        for 线程 in 线程们:
            线程.join()


class TestHTTP注册中心:
    def test_注册发现调用注销列表全链路(self, 假服务):
        注册地址, 业务地址 = 假服务
        结果, _ = run(f"""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心, 注册服务, 发现服务, 调用服务, 注销服务, 列出服务
定义 中心 = 创建HTTP注册中心("{注册地址}/")
定义 端点 = "{业务地址}/invoke/"
注册服务(中心, "计算服务", 端点)
定义 发现结果 = 发现服务(中心, "计算服务")
定义 调用结果 = 调用服务(中心, "计算服务", "加法", [2, 3])
定义 列表结果 = 列出服务(中心)
定义 注销首次 = 注销服务(中心, "计算服务")
定义 注销再次 = 注销服务(中心, "计算服务")
[发现结果, 调用结果, 列表结果, 注销首次, 注销再次, 发现服务(中心, "计算服务", "默认")]
""")
        assert 结果 == [
            业务地址 + "/invoke/",
            {"服务": "业务", "方法": "加法", "参数": [2, 3], "结果": 5},
            ["计算服务"],
            True,
            False,
            "默认",
        ]

    def test_地址末尾斜杠规范化(self, 假服务):
        注册地址, _ = 假服务
        结果, _ = run(f"""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心
定义 中心 = 创建HTTP注册中心("{注册地址}///")
中心["地址"]
""")
        assert 结果 == 注册地址

    def test_发现不存在返回默认值(self, 假服务):
        注册地址, _ = 假服务
        结果, _ = run(f"""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心, 发现服务
定义 中心 = 创建HTTP注册中心("{注册地址}")
[发现服务(中心, "不存在"), 发现服务(中心, "不存在", "兜底")]
""")
        assert 结果 == [None, "兜底"]

    def test_未找到服务抛中文错误(self, 假服务):
        注册地址, _ = 假服务
        with pytest.raises(运行时错误) as 异常:
            run(f"""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心, 调用服务
定义 中心 = 创建HTTP注册中心("{注册地址}")
调用服务(中心, "不存在", "加法", [1, 2])
""")
        消息 = str(异常.value)
        assert "未找到服务" in 消息 and _含中文(消息)

    def test_参数不是列表抛中文错误(self, 假服务):
        注册地址, 业务地址 = 假服务
        with pytest.raises(运行时错误) as 异常:
            run(f"""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心, 注册服务, 调用服务
定义 中心 = 创建HTTP注册中心("{注册地址}")
注册服务(中心, "计算", "{业务地址}/invoke")
调用服务(中心, "计算", "加法", {{"甲": 1}})
""")
        消息 = str(异常.value)
        assert "列表" in 消息 and _含中文(消息)

    def test_地址类型错误为中文(self):
        with pytest.raises(运行时错误) as 异常:
            run("""
从 道启.云.HTTP注册中心 导入 创建HTTP注册中心
创建HTTP注册中心(123)
""")
        消息 = str(异常.value)
        assert "地址" in 消息 and _含中文(消息)
