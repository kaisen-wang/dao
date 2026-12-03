"""道启三模式基准脚本冒烟测试。

只验证脚本可运行、输出包含三种模式与耗时/结果，不设置任何性能阈值
（避免 CI 抖动导致 flaky）。测试进程一律使用 sys.executable，不硬编码 .venv。
"""

import os
import re
import subprocess
import sys

# __file__ = 源码/tests/test_daoqi/test_jit_benchmark.py -> 源码/
_SOURCE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BENCHMARK = os.path.join(_SOURCE_ROOT, "基准", "道启基准.py")
EXPECTED_RESULT = "376"


def test_benchmark_smoke():
    proc = subprocess.run(
        [sys.executable, BENCHMARK, "--重复", "1"],
        cwd=_SOURCE_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, f"基准脚本退出码 {proc.returncode}:\n{proc.stderr}"

    out = proc.stdout
    # 三种模式名都出现在输出（表头/数据行）中
    for name in ("AST", "VM", "JIT"):
        assert name in out, f"输出缺少模式 {name}:\n{out}"

    # JIT 按项目实际能力标注：VM 模式的 --jit 开关，而非独立 mode
    assert "--jit" in out, f"未标注 JIT 的实际执行方式:\n{out}"
    assert "非独立 mode" in out, f"未说明 JIT 不是独立 mode:\n{out}"

    # 耗时数字存在（不校验性能阈值）
    assert re.search(r"\d+\.\d+", out), f"输出缺少耗时数字:\n{out}"

    # 负载结果在三行中一致
    assert out.count(EXPECTED_RESULT) >= 3, (
        f"负载结果 {EXPECTED_RESULT} 未在三行中一致出现:\n{out}"
    )
