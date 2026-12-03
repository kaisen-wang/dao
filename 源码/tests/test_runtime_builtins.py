"""动态加载、字节解码与退出回调内建函数测试。"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dao.builtins.hof import get_interpreter_builtins
from dao.errors import 类型错误, 运行时错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser


def run(source: str, interpreter=None):
    tokens = Lexer(source).tokenize()
    ast = Parser(tokens).parse()
    itp = interpreter or Interpreter()
    return itp.execute(ast, source=source), itp


class Test动态模块加载:
    def test_载入模块返回导出字典(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "插件.道").write_text(
            "导出 函数 注册(容器)\n    容器[\"已加载\"] = 真\n    返回 容器\n",
            encoding="utf-8",
        )
        结果, _ = run('''
定义 插件 = 载入模块("插件")
定义 容器 = {"已加载": 假}
插件["注册"](容器)
容器["已加载"]
''')
        assert 结果 is True

    def test_重载模块忽略缓存(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        路径 = tmp_path / "配置.道"
        路径.write_text('导出 函数 版本()\n    返回 1\n', encoding="utf-8")
        itp = Interpreter()
        run('载入模块("配置")["版本"]()', itp)
        路径.write_text('导出 函数 版本()\n    返回 2\n', encoding="utf-8")
        结果, _ = run('重载模块("配置")["版本"]()', itp)
        assert 结果 == 2

    def test_非法模块路径抛运行时错误(self):
        with pytest.raises(运行时错误):
            run('载入模块("../恶意")\n')

    def test_模块不存在抛运行时错误(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(运行时错误):
            run('载入模块("不存在")\n')


class Test字节转文本:
    def test_解码UTF8(self):
        函数 = get_interpreter_builtins()["字节转文本"]
        assert 函数.call([b"\xe4\xbd\xa0\xe5\xa5\xbd", "utf-8"], {}) == "你好"

    def test_文本原样返回(self):
        函数 = get_interpreter_builtins()["字节转文本"]
        assert 函数.call(["你好"], {}) == "你好"

    def test_非法字节序列抛运行时错误(self):
        函数 = get_interpreter_builtins()["字节转文本"]
        with pytest.raises(运行时错误):
            函数.call([b"\xff", "utf-8"], {})

    def test_非字节非文本抛类型错误(self):
        函数 = get_interpreter_builtins()["字节转文本"]
        with pytest.raises(类型错误):
            函数.call([123], {})


class Test退出回调:
    def test_触发退出回调执行并清空(self):
        结果, _ = run('''
定义 记录 = []
函数 清理()
    追加(记录, "完成")
注册退出回调(清理)
触发退出回调()
触发退出回调()
记录
''')
        assert 结果 == ["完成"]

    def test_按注册逆序执行(self):
        结果, _ = run('''
定义 记录 = []
函数 甲()
    追加(记录, "甲")
函数 乙()
    追加(记录, "乙")
注册退出回调(甲)
注册退出回调(乙)
触发退出回调()
记录
''')
        assert 结果 == ["乙", "甲"]

    def test_回调异常不中断后续(self):
        结果, _ = run('''
定义 记录 = []
函数 出错()
    抛出 运行时错误("模拟失败")
函数 正常()
    追加(记录, "正常")
注册退出回调(出错)
注册退出回调(正常)
触发退出回调()
记录
''')
        assert 结果 == ["正常"]


def test_新原语进入内置函数名表():
    函数表 = get_interpreter_builtins()
    for 名字 in ("载入模块", "重载模块", "字节转文本", "注册退出回调", "触发退出回调"):
        assert 名字 in 函数表
