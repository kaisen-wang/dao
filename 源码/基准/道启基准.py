#!/usr/bin/env python3
"""道启 AST / VM / JIT 三模式轻量基准。

用法：
    python 源码/基准/道启基准.py [--重复 N]

模式说明（以 main.py 实际能力为准，不编造独立 JIT 模式）：
    main.py 的 ``--mode`` 仅接受 ``interpreter`` 与 ``vm``；
    JIT 不是独立 mode，而是 VM 模式的 ``--jit`` 开关。因此：
      AST  -> --mode interpreter        树遍历 AST 解释器
      VM   -> --mode vm                 字节码虚拟机
      JIT  -> --mode vm --jit           VM + JIT 编译开关

耗时为子进程端到端墙钟时间（含 Python 启动开销），只适合相对参考，
不构成性能验收阈值。某模式不可用/失败时仅在该行标记失败，不影响其他行。
"""

import argparse
import os
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata

# main.py 位于本脚本上级目录（源码/基准/道启基准.py -> 源码/main.py）
MAIN_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")

# 轻量负载：小规模递归 fib + 循环累加；三种模式均输出 376。
# fib(12) 的递归调用次数已超过 CLI 默认 JIT 热点阈值（100）。
PAYLOAD = """// 道启基准负载：小规模递归 fib + 循环累加
函数 fib(n)
    如果 n <= 1
        返回 n
    返回 fib(n - 1) + fib(n - 2)

定义 累加 = 0
遍历 i 从 0 到 12
    设 累加 = 累加 + fib(i)
打印(累加)
"""
EXPECTED_RESULT = "376"

# (显示名, 传给 main.py 的附加参数)
MODES = (
    ("AST", ("--mode", "interpreter")),
    ("VM", ("--mode", "vm")),
    ("JIT", ("--mode", "vm", "--jit")),
)

TIMEOUT_SEC = 30


def _显示宽度(text: str) -> int:
    """按终端显示宽度计算长度（中日韩字符按 2 列计）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _补齐(text: str, width: int) -> str:
    return text + " " * max(0, width - _显示宽度(text))


def _运行结果(argv: list[str], cwd: str) -> tuple[float, int, str, str | None]:
    """运行一次子进程，返回 (耗时ms, 退出码, 结果摘要, 错误说明)。"""
    start = time.perf_counter()
    proc = subprocess.run(
        argv,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TIMEOUT_SEC,
        check=False,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    lines = stdout.splitlines()
    summary = lines[-1].strip() if lines else "<无输出>"
    if len(summary) > 40:
        summary = summary[:37] + "..."

    if proc.returncode != 0:
        detail = stderr.splitlines()[-1].strip() if stderr else "无错误输出"
        return elapsed_ms, proc.returncode, summary, f"退出码 {proc.returncode}: {detail}"
    if summary != EXPECTED_RESULT:
        return elapsed_ms, proc.returncode, summary, f"输出异常: 期望 {EXPECTED_RESULT}"
    return elapsed_ms, proc.returncode, summary, None


def _测模式(name: str, flags: tuple[str, ...], main_py: str,
            payload_path: str, cwd: str, repeat: int) -> list[str]:
    """对单个模式跑 repeat 次，返回表格单元格。"""
    argv = [sys.executable, main_py, payload_path, *flags]
    timings: list[float] = []
    failures: list[str] = []
    last_summary = "<无输出>"
    last_code = "-"

    for _ in range(repeat):
        try:
            elapsed, code, summary, err = _运行结果(argv, cwd)
        except subprocess.TimeoutExpired:
            failures.append(f"超时 >{TIMEOUT_SEC}s")
            continue
        except OSError as exc:
            failures.append(f"无法启动: {exc}")
            continue
        timings.append(elapsed)
        last_summary, last_code = summary, str(code)
        if err:
            failures.append(err)

    # 耗时列取成功样本的中位数；全部失败时该列为 "-"。
    time_cell = f"{statistics.median(timings):.2f}" if timings else "-"
    if not failures:
        status = "正常"
    else:
        unique = list(dict.fromkeys(failures))
        status = "失败: " + "; ".join(unique)[:50]
        if timings:
            status = "部分失败: " + "; ".join(unique)[:50]

    return [name, " ".join(flags), time_cell, last_code, last_summary, status]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="道启 AST / VM / JIT 三模式轻量基准")
    parser.add_argument("--重复", type=int, default=3, metavar="N",
                        help="每个模式运行次数，取耗时中位数（默认 3）")
    args = parser.parse_args(argv)
    if args.重复 < 1:
        parser.error("--重复 必须是正整数")

    if not os.path.isfile(MAIN_PY):
        parser.error(f"找不到 main.py: {MAIN_PY}")

    with tempfile.TemporaryDirectory(prefix="daoqi-bench-") as tmp:
        payload_path = os.path.join(tmp, "负载.道")
        with open(payload_path, "w", encoding="utf-8") as f:
            f.write(PAYLOAD)

        rows = [
            _测模式(name, flags, MAIN_PY, "负载.道", tmp, args.重复)
            for name, flags in MODES
        ]

    headers = ["模式", "执行参数", "耗时中位数(ms)", "退出码", "结果摘要", "状态"]
    widths = [
        max(_显示宽度(headers[i]), *(_显示宽度(row[i]) for row in rows))
        for i in range(len(headers))
    ]

    print(f"道启三模式基准（重复 {args.重复} 次，取中位数；耗时含进程启动开销）")
    print("注：JIT 非独立 mode，以 VM 模式的 --jit 开关执行。")
    print(" | ".join(_补齐(headers[i], widths[i]) for i in range(len(headers))))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(" | ".join(_补齐(row[i], widths[i]) for i in range(len(headers))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
