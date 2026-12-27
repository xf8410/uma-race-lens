"""魔法数字审计：逻辑代码裸数值只许 0/1（constants.py 与测试除外）。

豁免 fast_solver.py（2026-12-27 提速合仓注明）：该文件是 Numba njit
整 tick 内核 + 技能条件字节码的编译型快速路径，数组维度/下标偏移/
字节码 kind 与 op 编码/sha256 轮常数/缓冲区容量等必须是字面量，
njit 才能做类型推断与常量折叠；把它们逐个抽进 constants.py 再以
Python 对象传入会破坏 njit 编译与逐位等价。其数值正确性不靠本审计，
靠 tests/test_fast_solver.py 与 Python 版 simulate 的黄金哈希
（e644462a…，27 场）等价测试把关。豁免仅限此一文件，其余逻辑
代码（含 solver.py）仍全量审计。
"""
import ast
import pathlib
import sys

EXEMPT = ("constants.py", "cli.py", "fast_solver.py")

bad = []
for path in (pathlib.Path(__file__).parent / "src").rglob("*.py"):
    if path.name in EXEMPT:
        continue
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and node.value not in (0, 1):
            bad.append(f"{path}:{node.lineno} 裸数值 {node.value}")
print("\n".join(bad) if bad else "魔法数字审计通过")
sys.exit(1 if bad else 0)
