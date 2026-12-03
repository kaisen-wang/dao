"""道启框架「定时任务」与「插件加载」集成测试。

测试内直接以 Python API 加载 /home/carson/code/test/道/框架/道启 下的 .道 模块，
不依赖先打包安装。临时 .道 模块写到 pytest 的 tmp_path，通过切换 cwd 让
载入模块("插件.清单") / 载入模块("计数任务") 找到应用侧模块。

覆盖：
1. 周期任务：启动 -> 取任务数 -> 后台回调执行 -> 停止后计数不再增长；
2. 一次性任务：只触发一次，不重复；
3. 插件：清单声明插件，注册() 写 Bean，并发布「插件加载完成」事件；
4. 错误路径：清单缺模块 / 插件缺 注册 / 注册 非函数 均抛中文「运行时错误」；
5. 清单不存在时回退框架默认空清单，不报错。
"""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dao.errors import 运行时错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser
from dao.stdlib.schedule import 取消全部

# 框架目录的父目录：模块搜索路径里放父目录，才能解析 道启.注解、道启.插件.清单 等。
FRAMEWORK_PARENT = "/home/carson/code/test/道/框架"


def make_itp():
    itp = Interpreter()
    itp.module_search_paths = [FRAMEWORK_PARENT]
    return itp


def run(src, cwd=None):
    """新建解释器执行源码，返回 (最后表达式值, 解释器)。"""
    itp = make_itp()
    if cwd:
        old = os.getcwd()
        os.chdir(cwd)
        try:
            return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src), itp
        finally:
            os.chdir(old)
    return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src), itp


def execute(itp, src, cwd=None):
    """在同一个解释器上继续执行源码，用于定时任务的分阶段验证。"""
    ast = Parser(Lexer(src).tokenize()).parse()
    if cwd:
        old = os.getcwd()
        os.chdir(cwd)
        try:
            return itp.execute(ast, source=src)
        finally:
            os.chdir(old)
    return itp.execute(ast, source=src)


@pytest.fixture(autouse=True)
def _清理定时器():
    """每个用例前后清空全局调度器，避免后台线程残留污染其他测试。"""
    取消全部()
    yield
    取消全部()


def _写模块(tmp_path, 相对路径, 源码):
    """在 tmp_path 下写一个临时 .道 模块。"""
    路径 = tmp_path / 相对路径
    路径.parent.mkdir(parents=True, exist_ok=True)
    路径.write_text(源码, encoding="utf-8")
    return 路径


class Test定时任务:
    def test_周期任务启动执行与停止(self, tmp_path):
        """周期任务：启动后取任务数为 1，回调反复执行；停止后计数冻结。"""
        _写模块(
            tmp_path,
            "计数任务.道",
            """\
从 道启.注解 导入 定时任务

定义 计数 = {"值": 0}

@定时任务(毫秒=30, 周期=真, 名称="计数")
函数 周期回调()
    计数["值"] = 计数["值"] + 1

导出 计数
""",
        )
        src = """\
从 道启.任务.调度器 导入 启动任务, 停止任务, 取任务数
从 道启.容器 导入 创建容器

定义 任务模块 = 载入模块("计数任务")
定义 容器 = 创建容器()
容器["计数"] = 任务模块["计数"]
定义 启动数 = 启动任务(容器)
断言 取任务数(容器) == 1
"""
        itp = make_itp()
        execute(itp, src, cwd=str(tmp_path))
        容器 = itp.global_env.values["容器"]

        assert itp.global_env.values["启动数"] == 1
        assert len(容器["任务ID"]) == 1

        time.sleep(0.15)
        执行次数 = 容器["计数"]["值"]
        assert 执行次数 >= 1, "周期回调应在后台至少执行一次"

        execute(itp, """\
定义 停止数 = 停止任务(容器)
定义 停止后任务数 = 取任务数(容器)
""", cwd=str(tmp_path))
        assert itp.global_env.values["停止数"] == 1
        assert itp.global_env.values["停止后任务数"] == 0
        assert len(容器["任务ID"]) == 0

        time.sleep(0.15)
        assert 容器["计数"]["值"] == 执行次数, "停止任务后回调不应再执行"

    def test_一次性任务只触发一次(self, tmp_path):
        """周期=假 的定时任务只执行一次，随后不再增长。"""
        _写模块(
            tmp_path,
            "一次性任务.道",
            """\
从 道启.注解 导入 定时任务

定义 计数 = {"值": 0}

@定时任务(毫秒=30, 周期=假, 名称="一次性")
函数 一次性回调()
    计数["值"] = 计数["值"] + 1

导出 计数
""",
        )
        src = """\
从 道启.任务.调度器 导入 启动任务, 停止任务, 取任务数
从 道启.容器 导入 创建容器

定义 任务模块 = 载入模块("一次性任务")
定义 容器 = 创建容器()
容器["计数"] = 任务模块["计数"]
定义 启动数 = 启动任务(容器)
断言 启动数 == 1
断言 取任务数(容器) == 1
"""
        itp = make_itp()
        execute(itp, src, cwd=str(tmp_path))
        容器 = itp.global_env.values["容器"]
        assert 容器["计数"]["值"] == 0

        time.sleep(0.2)
        assert 容器["计数"]["值"] == 1, "一次性任务应恰好触发一次"

        time.sleep(0.15)
        assert 容器["计数"]["值"] == 1, "一次性任务不应重复触发"

        execute(itp, "定义 停止数 = 停止任务(容器)\n", cwd=str(tmp_path))
        assert len(容器["任务ID"]) == 0

    def test_重复启动会取消旧调度不产生双份回调(self, tmp_path):
        """回归：同一容器连续两次 启动任务，旧调度必须先取消，不能双份触发。"""
        _写模块(
            tmp_path,
            "重复启动任务.道",
            """\
从 道启.注解 导入 定时任务

定义 计数 = {"值": 0}

@定时任务(毫秒=30, 周期=真, 名称="重复启动")
函数 重复回调()
    计数["值"] = 计数["值"] + 1

导出 计数
""",
        )
        src = """\
从 道启.任务.调度器 导入 启动任务, 停止任务, 取任务数
从 道启.容器 导入 创建容器

定义 任务模块 = 载入模块("重复启动任务")
定义 容器 = 创建容器()
容器["计数"] = 任务模块["计数"]
定义 第一次启动数 = 启动任务(容器)
"""
        itp = make_itp()
        execute(itp, src, cwd=str(tmp_path))
        容器 = itp.global_env.values["容器"]
        assert itp.global_env.values["第一次启动数"] == 1

        time.sleep(0.12)
        第一次计数 = 容器["计数"]["值"]
        assert 第一次计数 >= 1, "第一次启动的周期回调应已执行"
        assert len(容器["任务ID"]) == 1
        旧ID = 容器["任务ID"][0]
        # 交给道语言侧核验旧调度是否已被取消（模块字典是引用共享，可直接改）。
        容器["旧ID"] = 旧ID

        # 第二次启动：框架应先停止旧调度再重新排程。
        execute(itp, "定义 第二次启动数 = 启动任务(容器)\n", cwd=str(tmp_path))
        assert itp.global_env.values["第二次启动数"] == 1
        assert (
            itp.global_env.values["第一次启动数"]
            == itp.global_env.values["第二次启动数"]
        ), "两次启动返回的 ID 列表长度应一致"
        assert len(容器["任务ID"]) == 1
        assert 容器["任务ID"][0] != 旧ID, "第二次启动应生成新的调度 ID"

        # 确定性断言：旧 ID 已被取消。若未取消，取消调度() 会返回 真。
        execute(itp, """\
从 调度 导入 取消调度
定义 旧任务已取消 = 取消调度(容器["旧ID"])
""", cwd=str(tmp_path))
        assert itp.global_env.values["旧任务已取消"] is False, (
            "旧调度应已被 启动任务() 取消，否则会与新调度双份触发回调"
        )

        # 新调度仍在运行：短窗口内计数继续增长。
        time.sleep(0.12)
        assert 容器["计数"]["值"] > 第一次计数

        execute(itp, "定义 清理数 = 停止任务(容器)\n", cwd=str(tmp_path))
        assert len(容器["任务ID"]) == 0


class Test插件加载:
    def test_清单插件注册Bean并发布完成事件(self, tmp_path):
        """加载插件后注册() 写入的 Bean 生效，并触发「插件加载完成」事件。"""
        _写模块(
            tmp_path,
            "插件/示例.道",
            """\
从 道启.容器 导入 注册Bean

函数 注册(容器)
    注册Bean(容器, "插件标记", "已生效")

导出 注册
""",
        )
        _写模块(
            tmp_path,
            "插件/清单.道",
            """\
定义 插件 = ["插件.示例"]
导出 插件
""",
        )
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
从 道启.生命周期 导入 订阅事件

定义 容器 = 创建容器()
定义 记录 = []

函数 监听(数据)
    追加(记录, "插件加载完成")

订阅事件(容器, "插件加载完成", 监听)
定义 数量 = 加载插件(容器, "插件.清单")
断言 数量 == 1
断言 容器["Bean"]["插件标记"] == "已生效"
容器
"""
        result, itp = run(src, cwd=str(tmp_path))

        assert itp.global_env.values["数量"] == 1
        assert result["Bean"]["插件标记"] == "已生效"
        assert itp.global_env.values["记录"] == ["插件加载完成"]

    def test_插件可写事件而非Bean(self, tmp_path):
        """插件 注册() 也可通过发布事件生效（注册(容器) 形态灵活）。"""
        _写模块(
            tmp_path,
            "插件/事件插件.道",
            """\
从 道启.生命周期 导入 发布事件

函数 注册(容器)
    发布事件(容器, "自定义插件事件", {"来源": "插件"})

导出 注册
""",
        )
        _写模块(
            tmp_path,
            "插件/清单.道",
            """\
定义 插件 = ["插件.事件插件"]
导出 插件
""",
        )
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
从 道启.生命周期 导入 订阅事件

定义 容器 = 创建容器()
定义 自定义记录 = []

函数 监听自定义(数据)
    追加(自定义记录, 数据["来源"])

函数 监听完成(数据)
    追加(自定义记录, "完成")

订阅事件(容器, "自定义插件事件", 监听自定义)
订阅事件(容器, "插件加载完成", 监听完成)
定义 数量 = 加载插件(容器, "插件.清单")
容器
"""
        result, itp = run(src, cwd=str(tmp_path))

        assert itp.global_env.values["数量"] == 1
        assert itp.global_env.values["自定义记录"] == ["插件", "完成"]
        assert result["Bean"] == {}


class Test插件错误路径:
    def test_清单指向不存在的模块抛运行时错误(self, tmp_path):
        _写模块(
            tmp_path,
            "插件/清单.道",
            """\
定义 插件 = ["插件.不存在"]
导出 插件
""",
        )
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
定义 容器 = 创建容器()
加载插件(容器, "插件.清单")
"""
        with pytest.raises(运行时错误, match="无法加载插件"):
            run(src, cwd=str(tmp_path))

    def test_插件模块缺少注册函数抛运行时错误(self, tmp_path):
        _写模块(
            tmp_path,
            "插件/坏.道",
            """\
定义 其他 = 1
导出 其他
""",
        )
        _写模块(
            tmp_path,
            "插件/清单.道",
            """\
定义 插件 = ["插件.坏"]
导出 插件
""",
        )
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
定义 容器 = 创建容器()
加载插件(容器, "插件.清单")
"""
        with pytest.raises(运行时错误, match="未导出 '注册'"):
            run(src, cwd=str(tmp_path))

    def test_插件注册不是函数抛运行时错误(self, tmp_path):
        _写模块(
            tmp_path,
            "插件/坏.道",
            """\
定义 注册 = "不是函数"
导出 注册
""",
        )
        _写模块(
            tmp_path,
            "插件/清单.道",
            """\
定义 插件 = ["插件.坏"]
导出 插件
""",
        )
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
定义 容器 = 创建容器()
加载插件(容器, "插件.清单")
"""
        with pytest.raises(运行时错误, match="必须是函数"):
            run(src, cwd=str(tmp_path))

    def test_清单不存在时回退框架默认空清单(self, tmp_path):
        """无应用清单时回退 道启.插件.清单（空列表），返回 0 且不报错。"""
        src = """\
从 道启.插件.清单 导入 加载插件
从 道启.容器 导入 创建容器
定义 容器 = 创建容器()
定义 数量 = 加载插件(容器, "插件.清单")
断言 数量 == 0
容器
"""
        result, itp = run(src, cwd=str(tmp_path))

        assert itp.global_env.values["数量"] == 0
        assert result["Bean"] == {}
        assert result["事件"] == {}
