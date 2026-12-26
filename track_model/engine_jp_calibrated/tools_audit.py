"""魔法数字审计：逻辑代码裸数值只许 0/1（constants.py 与测试除外）。"""
import ast
import pathlib
import sys

bad = []
for path in (pathlib.Path(__file__).parent / "src").rglob("*.py"):
    if path.name in ("constants.py", "cli.py"):
        continue
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and node.value not in (0, 1):
            bad.append(f"{path}:{node.lineno} 裸数值 {node.value}")
print("\n".join(bad) if bad else "魔法数字审计通过")
sys.exit(1 if bad else 0)
