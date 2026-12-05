"""运行时自省内建函数测试。"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dao.errors import 名称错误, 类型错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser


def run(source: str) -> object:
    tokens = Lexer(source).tokenize()
    ast = Parser(tokens).parse()
    return Interpreter().execute(ast, source=source)


class Test取注解:
    def test_读取注解参数与关键字参数(self):
        注解 = run("""
函数 标记(目标, 名称, 优先级=0)
    返 目标

@标记("路由", 优先级=3)
函数 处理()
    返 1

取注解(处理)
""")
        assert 注解 == [
            {"名称": "标记", "参数": ["路由"], "关键字参数": {"优先级": 3}}
        ]

    def test_堆叠注解按书写顺序返回(self):
        注解 = run("""
函数 甲(目标, 值)
    返 目标

函数 乙(目标, 值)
    返 目标

@甲("第一")
@乙("第二")
函数 处理()
    返 1

取注解(处理)
""")
        assert [项["名称"] for 项 in 注解] == ["甲", "乙"]

    def test_无注解返回空列表(self):
        assert run("""函数 普通()
    返 1
取注解(普通)
""") == []


class Test取函数参数:
    def test_道函数形参(self):
        assert run("""函数 加(甲, 乙=2)
    返 甲 + 乙
取函数参数(加)
""") == ["甲", "乙"]

    def test_非函数抛类型错误(self):
        with pytest.raises(类型错误):
            run("取函数参数(1)\n")


class Test反射:
    def test_取方法列表含继承与特征方法(self):
        方法 = run("""
特 可命名
    函数 名字()
        返 "特征"

类型 基础
    函数 基础方法()
        返 1

类型 服务 继承自 基础
    实 可命名
    函数 自有方法()
        返 2

定义 s = 服务()
取方法列表(s)
""")
        assert "自有方法" in 方法
        assert "基础方法" in 方法
        assert "名字" in 方法

    def test_取属性列表与取类名(self):
        结果 = run("""
类型 服务
    初始化()
        本.名字 = "张三"

定义 s = 服务()
{"属性": 取属性列表(s), "类名": 取类名(s)}
""")
        assert 结果 == {"属性": ["名字"], "类名": "服务"}

    def test_调用方法动态执行实例方法(self):
        结果 = run("\n类型 服务\n    函数 你好(名字)\n        返 \"你好，\" + 名字\n\n定义 s = 服务()\n调用方法(s, \"你好\", [\"张三\"])\n")
        assert 结果 == "你好，张三"

    def test_调用静态方法(self):
        结果 = run("""
类型 工具
    静 函数 版本()
        返 "1.0"

调用方法(工具, "版本", [])
""")
        assert 结果 == "1.0"

    def test_调用字典中的函数(self):
        结果 = run("\n函数 你好(名字)\n    返 \"你好，\" + 名字\n\n调用方法({\"处理\": 你好}, \"处理\", [\"李四\"])\n")
        assert 结果 == "你好，李四"

    def test_未知方法抛名称错误(self):
        with pytest.raises(名称错误):
            run("""
类型 服务
    函数 你好()
        返 1

调用方法(服务(), "不存在", [])
""")

    def test_不可调用成员抛类型错误(self):
        with pytest.raises(类型错误):
            run('调用方法({"字段": 1}, "字段", [])\n')
