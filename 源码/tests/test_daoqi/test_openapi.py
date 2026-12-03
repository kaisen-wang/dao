"""道启框架 OpenAPI 3.0 文档生成测试。

用 Python 侧直接加载框架源码执行，不依赖打包安装，也不启动真实 HTTP 服务器。
输出字段名遵循 OpenAPI 3.0 标准（summary / operationId / responses /
parameters / name / in / required / schema），描述性内容保留中文。
"""

import json
import os
import sys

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


前置 = '''从 道启.注解 导入 路由, 清空注册表
从 道启.工具.OpenAPI 导入 生成OpenAPI
清空注册表()
'''


def 断言标准结构(文档):
    """检查可被 OpenAPI 工具消费的必要条件（不依赖第三方校验库）。"""
    assert {"openapi", "info", "paths"} <= set(文档.keys())
    assert "title" in 文档["info"] and "version" in 文档["info"]
    for 方法表 in 文档["paths"].values():
        for 操作 in 方法表.values():
            assert "summary" in 操作 and "operationId" in 操作
            assert "responses" in 操作 and "200" in 操作["responses"]
            assert "description" in 操作["responses"]["200"]
            for 参数 in 操作.get("parameters", []):
                assert {"name", "in", "required", "schema"} <= set(参数.keys())
                assert 参数["in"] == "path" and 参数["required"] is True
                assert "type" in 参数["schema"]


class Test生成OpenAPI:
    def test_无路由时paths为空且头部固定(self):
        结果, _ = run(前置 + "生成OpenAPI()")
        assert 结果["openapi"] == "3.0.3"
        assert 结果["info"] == {"title": "道启应用", "version": "1.0.0"}
        assert 结果["paths"] == {}
        断言标准结构(结果)

    def test_可自定义标题与版本(self):
        结果, _ = run(前置 + '生成OpenAPI("订单服务", "2.1.0")')
        assert 结果["info"] == {"title": "订单服务", "version": "2.1.0"}
        断言标准结构(结果)

    def test_标准OpenAPI必要条件(self):
        源码 = 前置 + '''@路由("GET", "/api/用户/{编号}")
函数 处理用户(上下文)
    返回 "用户"
生成OpenAPI()
'''
        结果, _ = run(源码)
        assert 结果["openapi"] == "3.0.3"
        assert "title" in 结果["info"] and "version" in 结果["info"]
        assert isinstance(结果["paths"], dict)
        参数 = 结果["paths"]["/api/用户/{编号}"]["get"]["parameters"][0]
        assert {"name", "in", "required", "schema"} <= set(参数.keys())
        断言标准结构(结果)

    def test_精确路由生成操作(self):
        源码 = 前置 + '''@路由("GET", "/api/用户")
函数 处理用户(上下文)
    返回 "用户"
生成OpenAPI()
'''
        结果, _ = run(源码)
        路径表 = 结果["paths"]
        assert list(路径表.keys()) == ["/api/用户"]
        操作 = 路径表["/api/用户"]["get"]
        assert 操作["summary"] == "GET /api/用户"
        assert 操作["operationId"] == "GET__api_用户"
        assert 操作["responses"] == {"200": {"description": "成功"}}
        assert "parameters" not in 操作
        断言标准结构(结果)

    def test_带编号参数生成路径参数对象(self):
        源码 = 前置 + '''@路由("GET", "/api/用户/{编号}")
函数 处理用户(上下文)
    返回 "用户"
生成OpenAPI()
'''
        结果, _ = run(源码)
        操作 = 结果["paths"]["/api/用户/{编号}"]["get"]
        assert 操作["parameters"] == [
            {
                "name": "编号",
                "in": "path",
                "required": True,
                "description": "路径参数：编号",
                "schema": {"type": "string"},
            }
        ], "路径参数对象字段应为 OpenAPI 标准名"
        断言标准结构(结果)

    def test_多个参数与多方法各自带参数(self):
        源码 = 前置 + '''@路由("GET", "/api/用户/{编号}/书/{书名}")
函数 取书(上下文)
    返回 "书"
@路由("PUT", "/api/用户/{编号}/书/{书名}")
函数 改书(上下文)
    返回 "书"
生成OpenAPI()
'''
        结果, _ = run(源码)
        路径项 = 结果["paths"]["/api/用户/{编号}/书/{书名}"]
        assert set(路径项.keys()) == {"get", "put"}
        for 操作 in 路径项.values():
            assert [参数["name"] for 参数 in 操作["parameters"]] == ["编号", "书名"]
        assert 路径项["get"]["operationId"] == "GET__api_用户_编号_书_书名"
        assert 路径项["put"]["operationId"] == "PUT__api_用户_编号_书_书名"
        断言标准结构(结果)

    def test_相对路径拼前缀且只保留单个斜杠(self):
        源码 = 前置 + '''@路由("GET", "列表", "/api/v1/")
函数 取列表(上下文)
    返回 "列表"
@路由("POST", "新建", "")
函数 新建(上下文)
    返回 "新建"
@路由("DELETE", "/api/v1/条目", "/错误前缀")
函数 删条目(上下文)
    返回 "条目"
生成OpenAPI()
'''
        结果, _ = run(源码)
        路径表 = 结果["paths"]
        assert "/api/v1/列表" in 路径表, "前缀结尾斜杠不应产生双斜杠"
        assert "/新建" in 路径表, "空前缀相对路径应只加一个开头斜杠"
        assert "/api/v1/条目" in 路径表, "绝对路径应原样采用，不重复拼前缀"
        assert len(路径表) == 3
        断言标准结构(结果)

    def test_重复路径与方法去重后注册覆盖前注册(self):
        源码 = 前置 + '''@路由("GET", "/api/用户")
函数 处理甲(上下文)
    返回 "甲"
@路由("GET", "/api/用户")
函数 处理乙(上下文)
    返回 "乙"
@路由("POST", "/api/用户")
函数 创建用户(上下文)
    返回 "新"
生成OpenAPI()
'''
        结果, _ = run(源码)
        路径项 = 结果["paths"]["/api/用户"]
        assert set(路径项.keys()) == {"get", "post"}, "相同路径+方法应去重"
        assert 路径项["get"]["summary"] == "GET /api/用户"
        assert len(结果["paths"]) == 1
        断言标准结构(结果)

    def test_不同路径清洗后撞名时操作编号唯一(self):
        源码 = 前置 + '''@路由("GET", "/a/b")
函数 处理甲(上下文)
    返回 "甲"
@路由("GET", "/a-b")
函数 处理乙(上下文)
    返回 "乙"
生成OpenAPI()
'''
        结果, _ = run(源码)
        编号集 = [
            操作["operationId"]
            for 方法表 in 结果["paths"].values()
            for 操作 in 方法表.values()
        ]
        assert len(编号集) == len(set(编号集)), "operationId 不得重复"
        断言标准结构(结果)


class Test写入OpenAPI:
    def test_写入文件可被json解析(self, tmp_path):
        输出文件 = tmp_path / "openapi.json"
        源码 = '''从 道启.注解 导入 路由, 清空注册表
从 道启.工具.OpenAPI 导入 写入OpenAPI
清空注册表()
@路由("GET", "/api/用户/{编号}")
函数 处理用户(上下文)
    返回 "用户"
写入OpenAPI("''' + str(输出文件) + '", "测试应用", "2.0.0")\n'
        返回值, _ = run(源码)
        assert 返回值 == str(输出文件), "写入OpenAPI 应返回文件路径"
        assert 输出文件.exists()
        文本 = 输出文件.read_text(encoding="utf-8")
        assert "\n  \"openapi\"" in 文本, "应使用缩进 2 美化输出"
        文档 = json.loads(文本)
        assert 文档["openapi"] == "3.0.3"
        assert 文档["info"] == {"title": "测试应用", "version": "2.0.0"}
        assert 文档["paths"]["/api/用户/{编号}"]["get"]["parameters"][0]["name"] == "编号"
        断言标准结构(文档)
