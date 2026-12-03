"""AI客服示例应用的真实 HTTP 集成测试。

在「示例/AI客服」目录用 sys.executable 启动 主程序.道，通过 urllib 访问真实端口，
覆盖健康检查、首页、知识库、会话、对话、转人工、人工队列、统计与错误响应。
测试环境关闭大模型并使用临时 SQLite 文件，保证离线、快速、可重复。
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REPO_ROOT = os.path.abspath(os.path.join(ROOT, ".."))
MAIN_PY = os.path.join(ROOT, "main.py")
EXAMPLE_DIR = os.path.join(REPO_ROOT, "示例", "AI客服")
MAIN_SCRIPT = os.path.join(EXAMPLE_DIR, "主程序.道")
端口 = 18091
基址 = f"http://127.0.0.1:{端口}"

# 同一模块内的测试按定义顺序执行，用可变字典跨测试保存编号，避免依赖参数顺序。
缓存 = {}


def _端口可用():
    """检查测试端口是否空闲；被占用时让夹具跳过而不是误连别人的服务。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as 套接字:
        套接字.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            套接字.bind(("127.0.0.1", 端口))
            return True
        except OSError:
            return False


def _请求(方法, 路径, 数据=None):
    """发 HTTP 请求，返回 (状态码, JSON字典或文本)。中文路径先百分号编码。"""
    头 = {}
    体 = None
    if 数据 is not None:
        体 = json.dumps(数据, ensure_ascii=False).encode("utf-8")
        头["Content-Type"] = "application/json; charset=utf-8"
    编码路径 = urllib.parse.quote(路径, safe="/")
    请求 = urllib.request.Request(基址 + 编码路径, data=体, method=方法, headers=头)
    try:
        with urllib.request.urlopen(请求, timeout=5) as 响应:
            状态码 = 响应.status
            文本 = 响应.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as 错误:
        状态码 = 错误.code
        文本 = 错误.read().decode("utf-8", errors="replace")
    try:
        return 状态码, json.loads(文本)
    except (ValueError, TypeError):
        return 状态码, 文本


def _文本(数据):
    """把 JSON 字典或原始响应统一转成便于断言关键词的文本。"""
    if isinstance(数据, str):
        return 数据
    return json.dumps(数据, ensure_ascii=False)


def _终止进程(进程):
    """终止子进程及其进程组，确保不残留服务占用端口。"""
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
    """启动 AI客服应用一次；模块测试结束后回收进程并删除临时数据库目录。"""
    if not os.path.exists(MAIN_SCRIPT):
        pytest.skip("示例应用尚未生成：缺少 示例/AI客服/主程序.道")
    if not _端口可用():
        pytest.skip(f"端口 {端口} 已被占用，无法启动 AI客服应用")

    临时目录 = tempfile.mkdtemp(prefix="ai客服测试_")
    环境 = os.environ.copy()
    # 取配置 的环境覆盖值始终是文本；服务层把「假」转换为布尔假，避免联网。
    环境["道启_大模型_启用"] = "假"
    环境["道启_数据库_路径"] = os.path.join(临时目录, "客服.db")
    环境["道启_服务_端口"] = str(端口)
    进程 = subprocess.Popen(
        [sys.executable, MAIN_PY, "主程序.道"],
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
                pytest.fail(f"AI客服应用提前退出：{输出}")
            try:
                with socket.create_connection(("127.0.0.1", 端口), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("AI客服应用启动超时（20 秒）")
        yield 端口
    finally:
        _终止进程(进程)
        if 进程.stdout is not None:
            进程.stdout.close()
        shutil.rmtree(临时目录, ignore_errors=True)


class TestAI客服接口:
    """按方法定义顺序执行：先建会话，再对话、转人工、人工回复。"""

    def test_健康检查(self, 应用):
        """GET /api/健康 返回 200 与中文健康语义。"""
        状态码, 数据 = _请求("GET", "/api/健康")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("状态") == "正常", 数据

    def test_首页返回中文HTML(self, 应用):
        """GET / 返回含中文的 HTML 页面。"""
        状态码, 文本 = _请求("GET", "/")
        assert 状态码 == 200, 文本
        assert isinstance(文本, str), 文本
        assert "<html" in 文本.lower(), 文本[:200]
        assert any("\u4e00" <= 字 <= "\u9fff" for 字 in 文本), "首页应含中文"

    def test_知识库初始条目(self, 应用):
        """GET /api/知识库 至少 10 条，覆盖退款/发货/发票。"""
        状态码, 数据 = _请求("GET", "/api/知识库")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        条目 = 数据.get("条目")
        assert isinstance(条目, list) and len(条目) >= 10, 数据
        assert all(
            isinstance(项, dict) and 项.get("问题") and 项.get("答案") for 项 in 条目
        ), 数据
        文本 = json.dumps(条目, ensure_ascii=False)
        for 词 in ("退款", "发货", "发票"):
            assert 词 in 文本, f"知识库缺少关键词：{词}"
        缓存["初始知识数"] = len(条目)

    def test_创建会话(self, 应用):
        """POST /api/会话 返回 201 与编号，编号供后续测试复用。"""
        状态码, 数据 = _请求("POST", "/api/会话", {"客户名": "自动化测试客户"})
        assert 状态码 == 201, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        会话 = 数据.get("会话")
        assert isinstance(会话, dict), 数据
        assert 会话.get("编号") not in (None, ""), 数据
        缓存["会话编号"] = 会话["编号"]

    def test_列出会话(self, 应用):
        """GET /api/会话 从服务端列出刚创建的会话，供页面刷新后恢复。"""
        状态码, 数据 = _请求("GET", "/api/会话")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        会话列表 = 数据.get("会话")
        assert isinstance(会话列表, list), 数据
        assert 数据.get("数量") == len(会话列表), 数据
        assert 缓存["会话编号"] in json.dumps(会话列表, ensure_ascii=False), 数据

    def test_对话命中知识库(self, 应用):
        """「我要退款」应命中知识库，回复含退款关键词。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求(
            "POST", f"/api/会话/{编号}/消息", {"内容": "我要退款"}
        )
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        assert 数据.get("来源") == "知识库", 数据
        assert "退款" in str(数据.get("回复", "")), 数据
        assert 数据.get("意图"), 数据

    def test_闲聊降级回复(self, 应用):
        """未命中知识库时走降级或大模型，均应有非空回复。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求(
            "POST", f"/api/会话/{编号}/消息", {"内容": "随便聊聊"}
        )
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        assert 数据.get("来源") in ("降级", "大模型"), 数据
        assert str(数据.get("回复", "")).strip(), 数据

    def test_会话详情包含消息(self, 应用):
        """GET /api/会话/{编号} 返回会话与至少两条消息记录。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求("GET", f"/api/会话/{编号}")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        会话 = 数据.get("会话")
        assert isinstance(会话, dict), 数据
        assert str(会话.get("编号")) == str(编号), 数据
        消息 = 数据.get("消息")
        assert isinstance(消息, list) and len(消息) >= 2, 数据
        assert "我要退款" in json.dumps(消息, ensure_ascii=False), 数据

    def test_转人工(self, 应用):
        """POST /api/会话/{编号}/转人工 生成工单并切到等待人工。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求(
            "POST", f"/api/会话/{编号}/转人工", {"原因": "退款金额有争议"}
        )
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        assert 数据.get("工单编号") not in (None, ""), 数据
        assert 数据.get("状态") == "等待人工", 数据
        缓存["工单编号"] = 数据["工单编号"]

    def test_人工队列包含会话(self, 应用):
        """GET /api/人工队列 能看到刚转人工的会话。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求("GET", "/api/人工队列")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        队列 = 数据.get("队列")
        assert isinstance(队列, list), 数据
        assert isinstance(数据.get("数量"), int), 数据
        assert str(编号) in json.dumps(队列, ensure_ascii=False), 数据

    def test_人工回复后状态恢复(self, 应用):
        """人工坐席按会话编号回复后，会话不再处于等待人工状态。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求(
            "POST",
            f"/api/人工队列/{编号}/回复",
            {"内容": "已登记，专员会尽快联系您"},
        )
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        状态码, 详情 = _请求("GET", f"/api/会话/{编号}")
        assert 状态码 == 200, 详情
        assert isinstance(详情, dict), 详情
        assert 详情.get("会话", {}).get("状态") != "等待人工", 详情

    def test_未知会话返回404(self, 应用):
        """不存在的会话编号返回 404 中文错误。"""
        状态码, 数据 = _请求("GET", "/api/会话/不存在的会话编号")
        assert 状态码 == 404, 数据
        assert any(词 in _文本(数据) for 词 in ("未找到", "不存在", "找不到")), 数据

    def test_空消息返回400(self, 应用):
        """内容为空的消息返回 400 中文错误。"""
        编号 = 缓存["会话编号"]
        状态码, 数据 = _请求("POST", f"/api/会话/{编号}/消息", {"内容": ""})
        assert 状态码 == 400, 数据
        assert any(词 in _文本(数据) for 词 in ("内容", "不能为空", "消息")), 数据

    def test_新增知识后数量增加(self, 应用):
        """POST /api/知识库 新增条目后，知识数比初始多 1。"""
        状态码, 数据 = _请求(
            "POST",
            "/api/知识库",
            {
                "问题": "自动化测试专用的问题？",
                "答案": "这是自动化测试新增的答案。",
                "标签": "测试",
            },
        )
        assert 状态码 == 201, 数据
        assert isinstance(数据, dict), 数据
        assert 数据.get("成功") is True, 数据
        状态码, 数据 = _请求("GET", "/api/知识库")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        assert len(数据.get("条目", [])) == 缓存["初始知识数"] + 1, 数据

    def test_统计字段(self, 应用):
        """GET /api/统计 返回会话数、消息数、等待人工、知识数与大模型状态。"""
        状态码, 数据 = _请求("GET", "/api/统计")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        for 键 in ("会话数", "消息数", "等待人工", "知识数", "大模型启用"):
            assert 键 in 数据, 数据
        assert 数据["会话数"] >= 1, 数据
        assert 数据["消息数"] >= 3, 数据
        assert 数据["知识数"] >= 缓存["初始知识数"] + 1, 数据
        assert 数据["大模型启用"] in (False, "假", "false", 0), 数据

    def test_大模型状态配置(self, 应用):
        """GET /api/大模型状态 反映配置，不触发联网请求。"""
        状态码, 数据 = _请求("GET", "/api/大模型状态")
        assert 状态码 == 200, 数据
        assert isinstance(数据, dict), 数据
        for 键 in ("启用", "提供者", "模型", "主机"):
            assert 键 in 数据, 数据
        assert 数据["启用"] in (False, "假", "false", 0), 数据
        for 键 in ("提供者", "模型", "主机"):
            assert isinstance(数据[键], str) and 数据[键], 数据

    def test_未知路径返回404中文(self, 应用):
        """未知路径返回 404 且响应含中文错误提示。"""
        状态码, 数据 = _请求("GET", "/完全不存在的路径")
        assert 状态码 == 404, 数据
        assert any(词 in _文本(数据) for 词 in ("未找到", "不存在", "找不到")), 数据

    def test_方法不符返回405中文(self, 应用):
        """已存在路径使用不匹配的方法返回 405 中文错误。"""
        状态码, 数据 = _请求("DELETE", "/api/健康")
        assert 状态码 == 405, 数据
        assert any(
            词 in _文本(数据) for 词 in ("方法不匹配", "方法不允许", "不允许", "不支持")
        ), 数据
