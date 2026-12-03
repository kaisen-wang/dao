"""
运行时自省内建函数
==================

为道语言层提供「取方法列表 / 取属性列表 / 调用方法 / 取注解」等轻量反射能力，
支撑基于道语言的应用框架（组件扫描、依赖注入、注解元数据读取）。

这些函数需要解释器引用：调用道函数与绑定方法必须走 ``Interpreter.call_function``。
"""

from ..errors import 名称错误, 类型错误
from .callables import BuiltinFunction, DaoCallable, InterpreterBuiltin


def _取类(obj):
    from .oop_types import DaoClass, DaoInstance

    if isinstance(obj, DaoInstance):
        return obj.klass
    if isinstance(obj, DaoClass):
        return obj
    return None


def _收集方法名(klass) -> list[str]:
    """按「静态方法 → 实例方法 → trait → 父类」顺序收集方法名，去重保序。"""
    名字列表: list[str] = []

    def 加入(字典):
        for 名字 in 字典:
            if 名字 not in 名字列表:
                名字列表.append(名字)

    当前 = klass
    while 当前 is not None:
        加入(当前.static_methods)
        加入(当前.methods)
        for 特征 in getattr(当前, "implemented_traits", []):
            加入(特征.static_methods)
            加入(特征.methods)
        当前 = getattr(当前, "parent", None)
    return 名字列表


def _反射取方法(obj) -> list[str]:
    klass = _取类(obj)
    if klass is not None:
        return _收集方法名(klass)
    if isinstance(obj, dict):
        return [名字 for 名字, 值 in obj.items() if callable(值) or isinstance(值, DaoCallable)]
    return [
        名字
        for 名字 in dir(obj)
        if not 名字.startswith("_") and callable(getattr(obj, 名字, None))
    ]


def _反射取属性(obj) -> list[str]:
    from .oop_types import DaoInstance

    if isinstance(obj, DaoInstance):
        return list(obj.fields.keys())
    if isinstance(obj, dict):
        return list(obj.keys())
    return [
        名字
        for 名字 in dir(obj)
        if not 名字.startswith("_") and not callable(getattr(obj, 名字, None))
    ]


def _取可调用值(obj, 名字):
    """按对象种类取成员，找不到时抛中文名称错误。"""
    from .oop_types import BoundMethod, DaoClass, DaoInstance

    if isinstance(obj, DaoInstance):
        方法 = obj.klass.find_method(名字)
        if 方法 is not None:
            return BoundMethod(obj, 方法)
        raise 名称错误(f"类型 '{obj.klass.name}' 没有方法 '{名字}'")

    if isinstance(obj, DaoClass):
        方法 = obj.find_static_method(名字)
        if 方法 is not None:
            return 方法
        raise 名称错误(f"类型 '{obj.name}' 没有静态方法 '{名字}'")

    if isinstance(obj, dict):
        if 名字 not in obj:
            raise 名称错误(f"字典没有键 '{名字}'")
        值 = obj[名字]
    else:
        if 名字.startswith("_") or not hasattr(obj, 名字):
            raise 名称错误(f"对象没有属性 '{名字}'")
        值 = getattr(obj, 名字)

    if isinstance(值, DaoCallable):
        return 值
    if callable(值):
        return BuiltinFunction(名字, 值)
    raise 类型错误(f"成员 '{名字}' 不可调用")


def _introspect_取方法列表(interpreter, obj):
    """返回对象可调用成员的名字列表（道类型含继承与特征方法）。"""
    return _反射取方法(obj)


def _introspect_取属性列表(interpreter, obj):
    """返回对象的数据成员名字列表（道实例字段 / 字典键 / Python 对象属性）。"""
    return _反射取属性(obj)


def _introspect_取类名(interpreter, obj):
    """返回道类型的名字；普通 Python 对象返回其类型名。"""
    klass = _取类(obj)
    if klass is not None:
        return klass.name
    return type(obj).__name__


def _introspect_取函数参数(interpreter, func):
    """返回道函数的形参名列表，供工厂式依赖注入使用。"""
    if not isinstance(func, DaoCallable):
        raise 类型错误("取函数参数需要函数类型参数")
    参数 = getattr(func, "params", None)
    if 参数 is None:
        return []
    return list(参数)


def _introspect_调用方法(interpreter, obj, 名字, 参数=None):
    """按名字动态调用对象的方法；``参数`` 为位置参数列表。"""
    if not isinstance(名字, str):
        raise 类型错误("调用方法的方法名必须是文本")
    if 参数 is None:
        参数 = []
    if not isinstance(参数, (list, tuple)):
        raise 类型错误("调用方法的参数必须是列表")
    return interpreter.call_function(_取可调用值(obj, 名字), list(参数), {})


def _introspect_取注解(interpreter, obj):
    """读取注解元数据，返回 ``[{"名称":..., "参数":[...], "关键字参数":{...}}]``。"""
    详情 = getattr(obj, "__注解详情__", None)
    if 详情 is not None:
        return [
            {
                "名称": 项.get("名称", ""),
                "参数": list(项.get("参数", []) or []),
                "关键字参数": dict(项.get("关键字参数", {}) or {}),
            }
            for 项 in 详情
        ]
    # 兼容旧对象：解释器只写入过注解名列表
    名字列表 = getattr(obj, "__注解__", None)
    if 名字列表 is None:
        return []
    return [{"名称": 名字, "参数": [], "关键字参数": {}} for 名字 in 名字列表]


def get_introspection_builtins() -> dict[str, InterpreterBuiltin]:
    """返回运行时自省内置函数表。"""
    return {
        "取方法列表": InterpreterBuiltin("取方法列表", _introspect_取方法列表, 1),
        "取属性列表": InterpreterBuiltin("取属性列表", _introspect_取属性列表, 1),
        "取类名": InterpreterBuiltin("取类名", _introspect_取类名, 1),
        "取函数参数": InterpreterBuiltin("取函数参数", _introspect_取函数参数, 1),
        "调用方法": InterpreterBuiltin("调用方法", _introspect_调用方法, -1),
        "取注解": InterpreterBuiltin("取注解", _introspect_取注解, 1),
    }
