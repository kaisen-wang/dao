"""VM / VM+JIT 与 AST 解释器的错误位置差分测试。

与既有差分测试不同，这里断言的是**完整异常文本**（含 `[行 X, 列 Y]`、
源码行和光标片段），确保 VM 原生指令不再丢失列号与源码上下文。
"""

import os
import sys
from contextlib import redirect_stdout
from io import StringIO

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from dao.bytecode.compiler import BytecodeCompiler
from dao.errors import 道错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser
from dao.vm.core import VirtualMachine


def _error_text(source: str, mode: str):
    """执行源码并返回 ``(异常类型名, 完整异常文本)``。"""
    program = Parser(Lexer(source).tokenize()).parse()
    try:
        if mode == 'ast':
            Interpreter().execute(program, source=source, filename='<输入>')
        else:
            code = BytecodeCompiler().compile(program, source=source,
                                              filename='<输入>')
            vm = VirtualMachine()
            if mode == 'jit':
                vm.enable_jit()
            vm.run(code)
    except 道错误 as exc:
        return type(exc).__name__, str(exc)
    raise AssertionError(f'源码未抛出异常: {source!r}')


def _stdout(source: str, mode: str) -> str:
    program = Parser(Lexer(source).tokenize()).parse()
    out = StringIO()
    with redirect_stdout(out):
        if mode == 'ast':
            Interpreter().execute(program, source=source, filename='<输入>')
        else:
            code = BytecodeCompiler().compile(program, source=source,
                                              filename='<输入>')
            vm = VirtualMachine()
            if mode == 'jit':
                vm.enable_jit()
            vm.run(code)
    return out.getvalue()


ERROR_CASES = [
    # 单行源码：errors.py 会把源码当作「文件」显示在消息头部
    '1 // 0',
    '打印(1 // 0)',
    '甲',
    '抛出 "坏"',
    '打印("abc".不存在)',
    'x = {"a": 1}\n打印(x.不存在的键)',
    # 多行源码：只在对应源码行下画光标
    '甲 = 1\n乙',
    '甲 = 1\n1 // 0',
    '甲 = 1\n抛出 "坏"',
    '甲 = 1\n乙 = {"a": 1}\n打印(乙["b"])',
    # AST 的列表/字符串索引越界不附源码，VM 需保持同样的省略行为
    '甲 = 1\na = [1]\n打印(a[9])',
    # AST 的常量重赋值错误不带位置信息
    '常量 a = 1\na = 2',
    # 函数内未捕获异常：AST 会重包并追加调用栈（含调用点行号）
    '函数 f(x)\n    返回 x // 0\n打印(f(1))',
    '函数 f(x)\n    返回 未定义\n打印(f(1))',
    '函数 f(x)\n    抛出 "函数内"\n打印(f(1))',
    '函数 f(x)\n    返回 x // 0\n函数 g(x)\n    返回 f(x)\n打印(g(1))',
    # 声明期重名（含内置名遮蔽）在 AST 侧由 Environment.define 拒绝
    '函数 睡眠(x)\n    返回 x\n打印(睡眠(1))',
    '定义 打印 = 1\n打印(打印)',
    '定义 x = 1\n定义 x = 2\n打印(x)',
    '函数 f()\n    返回 1\n函数 f()\n    返回 2\n打印(f())',
]


@pytest.mark.parametrize('source', ERROR_CASES)
@pytest.mark.parametrize('mode', ['vm', 'jit'])
def test_full_error_text_matches_ast(source, mode):
    assert _error_text(source, mode) == _error_text(source, 'ast')


@pytest.mark.parametrize('mode', ['vm', 'jit'])
def test_assignment_after_declaration_still_allowed(mode):
    source = '定义 x = 1\nx = 2\n打印(x)\n'
    assert _stdout(source, mode) == _stdout(source, 'ast') == '2\n'


@pytest.mark.parametrize('mode', ['vm', 'jit'])
def test_local_shadowing_of_builtin_still_allowed(mode):
    # AST 只拒绝在声明所在作用域重名，函数内部遮蔽内置名是合法的
    source = '函数 g()\n    函数 打印()\n        返回 7\n    返回 打印()\n打印(g())\n'
    assert _stdout(source, mode) == _stdout(source, 'ast') == '7\n'


@pytest.mark.parametrize('mode', ['vm', 'jit'])
def test_caught_error_position_matches_ast(mode):
    source = '尝试\n    1 // 0\n捕获 错误\n    打印("捕获", 错误.行, 错误.列)\n'
    assert _stdout(source, mode) == _stdout(source, 'ast')


def test_instruction_carries_column_and_source():
    source = '打印(1 // 0)'
    program = Parser(Lexer(source).tokenize()).parse()
    code = BytecodeCompiler().compile(program, source=source, filename='demo.道')

    assert code.source == source
    assert code.filename == 'demo.道'
    floor_div = [inst for inst in code.instructions
                 if inst.line == 1 and inst.column == 4]
    assert floor_div, '二元运算指令未回填 AST 节点列号'
    assert all(inst.column == 0 for inst in code.instructions if inst.line == 0)
