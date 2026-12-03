"""道启 Web 静态资源中间件与创建分发器可选静态目录的集成测试。

用直接加载框架模块的方式构造路由器/分发器，tmp_path 放静态文件，
覆盖：静态文件命中、健康路由不受影响、不存在文件回退 404、目录穿越被拒。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from dao.interpreter import Interpreter
from dao.lexer import Lexer
from dao.parser import Parser

FRAMEWORK_PARENT = "/home/carson/code/test/道/框架"


def run(src, cwd=None):
    itp = Interpreter()
    itp.module_search_paths = [FRAMEWORK_PARENT]
    if cwd:
        old = os.getcwd()
        os.chdir(cwd)
        try:
            return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src), itp
        finally:
            os.chdir(old)
    return itp.execute(Parser(Lexer(src).tokenize()).parse(), source=src), itp


def 构建分发器(静态目录, 旧式三参=False):
    """构造含 GET /api/健康 路由的分发器 (分发函数, 解释器)。

    旧式三参=True 时用旧签名 创建分发器({}, 路由, []) 验证向后兼容。
    """
    源码 = """
从 道启.Web.分发器 导入 创建分发器
从 道启.Web.路由器 导入 创建路由器, 注册路由

函数 健康处理器(上下文)
    返回 {"状态码": 200, "内容": "健康正常", "内容类型": "text/plain; charset=utf-8", "请求头": {}}

定义 路由 = 创建路由器()
注册路由(路由, "GET", "/api/健康", 健康处理器)
__BUILD__
""".replace("__BUILD__", "创建分发器({}, 路由, [])" if 旧式三参
            else f"创建分发器({{}}, 路由, [], {静态目录!r})")
    return run(源码)


def 请求(分发, itp, 方法, 路径):
    请求对象 = {"方法": 方法, "路径": 路径, "请求头": {}, "请求体": ""}
    return itp.call_function(分发, [请求对象])


class Test静态资源:
    def test_静态文件返回内容与正确内容类型(self, tmp_path):
        """GET /static/app.css 命中，返回文件正文与 text/css 内容类型。"""
        静态目录 = tmp_path / "static"
        静态目录.mkdir()
        (静态目录 / "app.css").write_text("body{color:red;}", encoding="utf-8")

        分发, itp = 构建分发器(str(静态目录))
        响应 = 请求(分发, itp, "GET", "/static/app.css")

        assert 响应["状态码"] == 200, 响应
        assert 响应["内容"] == "body{color:red;}", 响应
        assert "text/css" in 响应["内容类型"], 响应

    def test_健康路由不受影响(self, tmp_path):
        """带静态目录时，普通业务路由仍正常响应。"""
        静态目录 = tmp_path / "static"
        静态目录.mkdir()

        分发, itp = 构建分发器(str(静态目录))
        响应 = 请求(分发, itp, "GET", "/api/健康")

        assert 响应["状态码"] == 200, 响应
        assert "健康" in 响应["内容"], 响应

    def test_不存在文件回退到404(self, tmp_path):
        """静态目录里不存在的文件回退路由，最终由路由器给出 404。"""
        静态目录 = tmp_path / "static"
        静态目录.mkdir()

        分发, itp = 构建分发器(str(静态目录))
        响应 = 请求(分发, itp, "GET", "/static/missing.css")

        assert 响应["状态码"] == 404, 响应
        assert any(词 in 响应["内容"] for 词 in ("未找到", "不存在", "找不到")), 响应

    def test_目录穿越被拒绝且不泄漏文件(self, tmp_path):
        """../ 越界读取根目录外的文件被拒绝，响应体不含敏感内容。"""
        静态目录 = tmp_path / "static"
        静态目录.mkdir()
        秘密文件 = tmp_path / "secret.txt"
        秘密文件.write_text("SECRET-DO-NOT-LEAK", encoding="utf-8")

        分发, itp = 构建分发器(str(静态目录))
        响应 = 请求(分发, itp, "GET", "/static/../secret.txt")

        assert 响应["状态码"] == 403, 响应
        assert "SECRET-DO-NOT-LEAK" not in 响应["内容"], 响应
        assert any(词 in 响应["内容"] for 词 in ("禁止", "越界", "非法")), 响应

    def test_非GET请求回退路由(self, tmp_path):
        """非 GET 请求即使路径命中静态前缀也交给下一个处理器（→404）。"""
        静态目录 = tmp_path / "static"
        静态目录.mkdir()
        (静态目录 / "app.css").write_text("body{color:red;}", encoding="utf-8")

        分发, itp = 构建分发器(str(静态目录))
        响应 = 请求(分发, itp, "POST", "/static/app.css")

        assert 响应["状态码"] == 404, 响应

    def test_旧三参调用保持兼容(self, tmp_path):
        """旧签名 创建分发器(容器, 路由, []) 行为不变：健康路由正常，未知路径 404。"""
        分发, itp = 构建分发器(None, 旧式三参=True)

        健康 = 请求(分发, itp, "GET", "/api/健康")
        assert 健康["状态码"] == 200, 健康
        assert "健康" in 健康["内容"], 健康

        未找到 = 请求(分发, itp, "GET", "/不存在")
        assert 未找到["状态码"] == 404, 未找到


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
