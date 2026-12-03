"""
运行时辅助内建函数
==================

动态模块加载、字节解码与退出回调。都是需要解释器引用的 builtin。

一期目标是为纯道语言应用框架提供「插件按字符串发现」「UTF-8 字节解码」
与「优雅停机」三项原语，不改变静态导入语句的既有语义。
"""

import atexit
import sys
import weakref

from ..ast_nodes import ImportStmt
from ..errors import 类型错误, 运行时错误
from .callables import BuiltinFunction, DaoCallable, InterpreterBuiltin


def _校验模块路径(路径):
    if not isinstance(路径, str) or not 路径:
        raise 类型错误("载入模块需要非空的文本模块路径")
    for 段 in 路径.split("."):
        if not 段.isidentifier():
            raise 运行时错误(f"模块路径 '{路径}' 含有非法段 '{段}'")
    return 路径


def _加载模块环境(interpreter, 路径, 重载=False):
    from ..environment import Environment

    路径 = _校验模块路径(路径)
    if 重载:
        interpreter.module_cache.pop(路径, None)

    临时环境 = Environment()
    语句 = ImportStmt(module_path=路径, is_from_import=False)
    interpreter.exec_import(语句, 临时环境)
    别名 = 路径.split(".")[-1]
    return 临时环境.values.get(别名, {})


def _runtime_载入模块(interpreter, 路径):
    """按模块路径动态加载模块，返回其导出字典（行为等价于 `导入 模块`）。"""
    return _加载模块环境(interpreter, 路径, 重载=False)


def _runtime_重载模块(interpreter, 路径):
    """忽略模块缓存重新加载模块，供插件热更新与测试隔离使用。"""
    return _加载模块环境(interpreter, 路径, 重载=True)


def _runtime_字节转文本(interpreter, 数据, 编码="utf-8"):
    """把字节串按指定编码解码为文本；已是文本则原样返回。"""
    if isinstance(数据, str):
        return 数据
    if not isinstance(数据, (bytes, bytearray, memoryview)):
        raise 类型错误("字节转文本需要字节串或文本参数")
    if not isinstance(编码, str):
        raise 类型错误("编码名称必须是文本")
    try:
        return bytes(数据).decode(编码)
    except (LookupError, UnicodeDecodeError) as exc:
        raise 运行时错误(f"字节转文本失败: {exc}") from exc


# 退出回调按解释器实例分组；弱引用避免长期持有解释器。
_退出回调表 = weakref.WeakKeyDictionary()


def _归一回调(回调):
    if isinstance(回调, DaoCallable):
        return 回调
    if callable(回调):
        return BuiltinFunction("退出回调", 回调)
    raise 类型错误("注册退出回调需要函数参数")


def _执行回调(interpreter, 回调列表):
    while 回调列表:
        回调 = 回调列表.pop()
        try:
            interpreter.call_function(回调, [])
        except Exception as exc:  # noqa: BLE001 - 退出阶段不能因单个回调中断
            print(f"退出回调执行失败: {exc}", file=sys.stderr, flush=True)


def _runtime_注册退出回调(interpreter, 回调):
    """注册一个在 `触发退出回调()` 或进程退出时执行的无参函数。"""
    函数 = _归一回调(回调)
    _退出回调表.setdefault(interpreter, []).append(函数)


def _runtime_触发退出回调(interpreter):
    """按注册逆序执行并清空当前解释器的退出回调。"""
    回调列表 = _退出回调表.pop(interpreter, [])
    _执行回调(interpreter, 回调列表)


def _进程退出时触发():
    for interpreter, 回调列表 in list(_退出回调表.items()):
        回调列表 = _退出回调表.pop(interpreter, [])
        _执行回调(interpreter, 回调列表)


atexit.register(_进程退出时触发)


def get_runtime_builtins() -> dict[str, InterpreterBuiltin]:
    """返回运行时辅助内置函数表。"""
    return {
        "载入模块": InterpreterBuiltin("载入模块", _runtime_载入模块, 1),
        "重载模块": InterpreterBuiltin("重载模块", _runtime_重载模块, 1),
        "字节转文本": InterpreterBuiltin("字节转文本", _runtime_字节转文本, -1),
        "注册退出回调": InterpreterBuiltin("注册退出回调", _runtime_注册退出回调, 1),
        "触发退出回调": InterpreterBuiltin("触发退出回调", _runtime_触发退出回调, 0),
    }
