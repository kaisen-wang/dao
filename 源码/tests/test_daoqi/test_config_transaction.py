"""道启框架「配置 / 事务 / 仓库薄层」真实解释器集成测试。

测试直接在当前解释器里加载框架 .道 模块（不先打包安装）：
模块搜索路径指向 框架/，因此 道启.配置 / 道启.注解 / 道启.数据.* 可被解析；
临时「配置.道」写在 tmp_path 并通过 cwd 让 载入模块("配置") 找到它。
"""

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dao.errors import 运行时错误
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser

FRAMEWORK_PARENT = "/home/carson/code/test/道/框架"


def _新建解释器():
    itp = Interpreter()
    itp.module_search_paths = [FRAMEWORK_PARENT]
    return itp


def _执行(itp, src, cwd=None):
    """用给定解释器执行道源码，返回最后一条语句的值。"""
    if cwd:
        old = os.getcwd()
        os.chdir(cwd)
        try:
            return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src)
        finally:
            os.chdir(old)
    return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src)


def run(src, cwd=None):
    """新建解释器执行道源码，返回 (最后语句值, 解释器)。"""
    itp = _新建解释器()
    return _执行(itp, src, cwd), itp


def _写配置(tmp_path, 文本):
    路径 = tmp_path / "配置.道"
    路径.write_text(文本, encoding="utf-8")
    return 路径


_配置数据 = '''
定义 配置 = {
    "服务": {"端口": 18090, "名称": "示例服务"},
    "数据库": {"路径": "data/示例.db"},
    "应用": {"名称": "道启示例", "模板": "端口=${服务.端口}"}
}
导出 配置
'''


class Test配置模块:
    def test_加载配置从导出字典写入容器(self, tmp_path):
        _写配置(tmp_path, _配置数据)
        结果, _ = run(
            '''
从 道启.配置 导入 加载配置
定义 容器 = {}
定义 源 = 加载配置(容器)
[源["服务"]["端口"], 容器["配置"]["应用"]["名称"]]
''',
            cwd=tmp_path,
        )
        assert 结果 == [18090, "道启示例"]

    def test_未导出配置字典时报中文错误(self, tmp_path):
        _写配置(tmp_path, '定义 其它 = 1\n导出 其它\n')
        with pytest.raises(运行时错误, match="未导出 '配置' 字典"):
            run(
                '''
从 道启.配置 导入 加载配置
加载配置({}, "配置")
''',
                cwd=tmp_path,
            )

    def test_取配置点分路径与默认值(self, tmp_path):
        _写配置(tmp_path, _配置数据)
        结果, _ = run(
            '''
从 道启.配置 导入 加载配置, 取配置
定义 容器 = {}
加载配置(容器)
[
    取配置(容器, "服务.端口"),
    取配置(容器, "服务.名称"),
    取配置(容器, "不存在", "兜底")
]
''',
            cwd=tmp_path,
        )
        assert 结果 == [18090, "示例服务", "兜底"]

    def test_取配置键非文本报中文错误(self, tmp_path):
        _写配置(tmp_path, _配置数据)
        with pytest.raises(运行时错误, match="配置键必须是文本"):
            run(
                '''
从 道启.配置 导入 加载配置, 取配置
定义 容器 = {}
加载配置(容器)
取配置(容器, 123)
''',
                cwd=tmp_path,
            )

    def test_容器无配置取键报中文错误(self, monkeypatch):
        monkeypatch.delenv("道启_缺失_键", raising=False)
        with pytest.raises(运行时错误, match="容器中没有配置"):
            run('''
从 道启.配置 导入 取配置
取配置({}, "缺失.键")
''')

    def test_展开配置占位符与默认值(self, tmp_path):
        _写配置(tmp_path, _配置数据)
        结果, _ = run(
            '''
从 道启.配置 导入 加载配置, 展开配置, 取配置
定义 容器 = {}
加载配置(容器)
[
    展开配置(容器, "端口是 ${服务.端口}"),
    展开配置(容器, "名称 ${应用.名称} 缺省 ${不存在:兜底}"),
    取配置(容器, "应用.模板")
]
''',
            cwd=tmp_path,
        )
        assert 结果 == ["端口是 18090", "名称 道启示例 缺省 兜底", "端口=18090"]

    def test_环境变量覆盖且值为文本(self, tmp_path, monkeypatch):
        monkeypatch.setenv("道启_服务_端口", "9999")
        _写配置(tmp_path, _配置数据)
        结果, _ = run(
            '''
从 道启.配置 导入 加载配置, 取配置, 展开配置
定义 容器 = {}
加载配置(容器)
[取配置(容器, "服务.端口"), 展开配置(容器, "${服务.端口}")]
''',
            cwd=tmp_path,
        )
        assert 结果 == ["9999", "9999"]
        assert all(isinstance(值, str) for 值 in 结果)

    def test_循环引用深度上限报中文错误(self, tmp_path):
        _写配置(
            tmp_path,
            '''
定义 配置 = {"甲": "${乙}", "乙": "${甲}"}
导出 配置
''',
        )
        with pytest.raises(运行时错误, match="循环引用"):
            run(
                '''
从 道启.配置 导入 加载配置, 展开配置
定义 容器 = {}
加载配置(容器)
展开配置(容器, "${甲}")
''',
                cwd=tmp_path,
            )

    def test_重载配置生效(self, tmp_path):
        路径 = _写配置(
            tmp_path,
            '''
定义 配置 = {"服务": {"端口": 18090}}
导出 配置
''',
        )
        itp = _新建解释器()
        _执行(
            itp,
            '''
从 道启.配置 导入 加载配置
定义 容器 = {}
加载配置(容器)
容器
''',
            cwd=tmp_path,
        )
        路径.write_text(
            '定义 配置 = {"服务": {"端口": 19000}}\n导出 配置\n', encoding="utf-8"
        )
        结果 = _执行(
            itp,
            '''
从 道启.配置 导入 重载配置, 取配置
重载配置(容器)
取配置(容器, "服务.端口")
''',
            cwd=tmp_path,
        )
        assert 结果 == 19000


def _数据源代码(db_path):
    """建容器 → 创建数据源 → 建表的道源码前缀（路径直接写作文本字面量）。"""
    return f'''
从 道启.注解 导入 事务
从 道启.数据.数据源 导入 创建数据源, 取连接
从 道启.数据.仓库 导入 查询全部, 查询一个, 执行SQL

定义 容器 = {{}}
容器["配置"] = {{"数据库": {{"路径": "{db_path}"}}}}
创建数据源(容器, 名称="默认", 配置键="数据库.路径")
定义 连接 = 取连接(容器, "默认")
执行SQL(连接, "CREATE TABLE IF NOT EXISTS 用户 (编号 INTEGER PRIMARY KEY AUTOINCREMENT, 名字 TEXT)")
'''


class Test事务与数据源:
    def test_创建数据源注册主名与别名(self, tmp_path):
        db = tmp_path / "别名.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
定义 Bean表 = 容器["Bean"]
[
    Bean表["默认"] == Bean表["连接:默认"],
    Bean表["默认"] == Bean表["数据源"],
    Bean表["默认"] == 连接,
    取连接(容器, "连接:默认") == 连接,
    取连接(容器) == 连接
]
'''
        )
        assert 结果 == [True] * 5

    def test_事务成功提交(self, tmp_path):
        db = tmp_path / "提交.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
@事务
函数 插入用户(容器, 名字)
    定义 当前连接 = 取连接(容器, "默认")
    执行SQL(当前连接, "INSERT INTO 用户(名字) VALUES(?)", [名字])

插入用户(容器, "甲")
查询全部(连接, "SELECT 名字 FROM 用户")[0]["名字"]
'''
        )
        assert 结果 == "甲"
        with sqlite3.connect(str(db)) as 检查连接:
            assert 检查连接.execute("SELECT 名字 FROM 用户").fetchall() == [("甲",)]

    def test_事务异常回滚(self, tmp_path):
        db = tmp_path / "回滚.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
@事务
函数 插入并失败(容器, 名字)
    定义 当前连接 = 取连接(容器, "默认")
    执行SQL(当前连接, "INSERT INTO 用户(名字) VALUES(?)", [名字])
    抛出 "故意失败"

定义 错误文本 = ""
尝试
    插入并失败(容器, "乙")
捕获 错误
    错误文本 = 文本(错误)

[错误文本, 长度(查询全部(连接, "SELECT 名字 FROM 用户"))]
'''
        )
        assert "故意失败" in 结果[0]
        assert 结果[1] == 0
        with sqlite3.connect(str(db)) as 检查连接:
            assert 检查连接.execute("SELECT 名字 FROM 用户").fetchall() == []

    def test_嵌套事务报中文错误并复位(self, tmp_path):
        db = tmp_path / "嵌套.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
@事务
函数 内层(容器)
    定义 当前连接 = 取连接(容器, "默认")
    执行SQL(当前连接, "INSERT INTO 用户(名字) VALUES(?)", ["内"])

@事务
函数 外层(容器)
    内层(容器)

定义 错误文本 = ""
尝试
    外层(容器)
捕获 错误
    错误文本 = 文本(错误)

[
    错误文本,
    载入模块("道启.注解")["全局状态"]["事务深度"],
    长度(查询全部(连接, "SELECT 名字 FROM 用户"))
]
'''
        )
        assert "不支持嵌套事务" in 结果[0]
        assert 结果[1] == 0
        assert 结果[2] == 0


class Test仓库薄层:
    def test_参数绑定与查询(self, tmp_path):
        db = tmp_path / "仓库.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
执行SQL(连接, "INSERT INTO 用户(名字) VALUES(?)", ["甲"])
执行SQL(连接, "INSERT INTO 用户(名字) VALUES(?)", ["乙"])
定义 列表 = 查询全部(连接, "SELECT 编号, 名字 FROM 用户 WHERE 名字 = ?", ["甲"])
定义 单个 = 查询一个(连接, "SELECT 名字 FROM 用户 WHERE 名字 = ?", ["乙"])
定义 命中 = 查询全部(连接, "SELECT 名字 FROM 用户 WHERE 名字 = ?", ["' OR '1'='1"])
[长度(列表), 列表[0]["名字"], 单个["名字"], 长度(命中)]
'''
        )
        assert 结果 == [1, "甲", "乙", 0]

    def test_参数校验中文错误(self, tmp_path):
        db = tmp_path / "校验.db"
        结果, _ = run(
            _数据源代码(db)
            + '''
定义 消息列表 = []
尝试
    查询全部(连接, 123)
捕获 错误
    追加(消息列表, 文本(错误))
尝试
    查询一个(连接, "SELECT 1", "不是列表")
捕获 错误
    追加(消息列表, 文本(错误))
尝试
    执行SQL(空, "SELECT 1")
捕获 错误
    追加(消息列表, 文本(错误))
消息列表
'''
        )
        assert any("SQL 语句必须是文本" in 消息 for 消息 in 结果)
        assert any("SQL 参数必须是列表" in 消息 for 消息 in 结果)
        assert any("仓库操作需要有效的数据库连接" in 消息 for 消息 in 结果)
