"""生成 TWAP 池 163 个格子的「不平滑 (N=1)」与「5 日」两个平滑变体 → exploration/factor_smooth_variants.py

用户 2026-09-21 裁定: 第三章 160 个因子此前全部固定 10 日平滑 (agent 在 E5/E7/E9 三次"取同一档"的假设),
从未验过其他档; 而择时线第十二轮实测 5 日 > 10 日。补两档做对照。

实测前提 (已校验): 163 个因子块**全部**只用 `window=C3_SMOOTH` 与 `_window_mean(..., C3_SMOOTH)`
两处引用平滑常数, 无其他 window、无硬编码窗口 —— 所以替换常数即可, 不改任何计算逻辑。
"""
from __future__ import annotations

import ast
import builtins
import pathlib
import re

import pandas as pd

SRC = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py")
OUT = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_smooth_variants.py")
VARIANTS = {1: ("N1", "不平滑", "当日值 (不平滑)"), 5: ("N5", "5日", "5 日均值")}


def main() -> int:
    src = SRC.read_text()
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)
    top: dict[str, tuple[int, int]] = {}
    for node in tree.body:
        names = ([node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef))
                 else [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else [])
        for n in names:
            top[n] = (node.lineno, node.end_lineno)
    blk = lambda n: "".join(lines[top[n][0] - 1:top[n][1]])

    cls_of: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for b in node.body:
                if (isinstance(b, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "factor_code" for t in b.targets)
                        and isinstance(b.value, ast.Constant)):
                    cls_of[b.value.value] = node.name

    codes = sorted(set(pd.read_csv("logs/runs/ch2_domain.csv").code)
                   | {"L2C3_TINY_ALL_AVGAMT", "L2C3_TINY_ALL_CNT", "L2C3_TINY_ALL_AMT"})
    codes = [c for c in codes if c in cls_of]
    print(f"源因子 {len(codes)} 个")

    def deps_of(name: str) -> list[str]:
        ids: set[str] = set()
        for n in ast.walk(ast.parse(blk(name))):
            if isinstance(n, ast.Name):
                ids.add(n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                ids.add(n.value.id)
        return [i for i in ids if i in top and i != name and i not in dir(builtins)]

    seen: set[str] = set()
    stack = [cls_of[c] for c in codes]
    while stack:
        n = stack.pop(0)
        if n in seen:
            continue
        seen.add(n)
        stack += deps_of(n)
    helpers = sorted((n for n in seen if n not in {cls_of[c] for c in codes}), key=lambda n: top[n][0])
    print(f"助手: {helpers}")

    parts = [
        '"""撤单研究 · TWAP 池平滑档变体 (2026-09-21 用户裁定补 不平滑 / 5 日 两档)\n\n'
        "源: exploration/factor_grid_full.py 的 163 个第三章口径因子 (原本全部固定 10 日平滑)。\n"
        "本文件由 logs/runs/gen_smooth_variants.py 生成 —— 只替换平滑常数, 计算逻辑逐字不变。\n"
        '因子编码在原编码后加 `_N1` (不平滑) / `_N5` (5 日)。\n"""\n',
        "".join(lines[20:27]),
        "\n",
    ]
    for h in helpers:
        if h == "C3_SMOOTH":
            continue
        parts.append(blk(h).rstrip() + "\n\n")

    n_made = 0
    for code in codes:
        body = blk(cls_of[code])
        for n, (suf, name_suf, desc_suf) in VARIANTS.items():
            b = body
            b = b.replace("window=C3_SMOOTH", f"window={n}")
            b = b.replace("C3_SMOOTH)", f"{n})")
            b = re.sub(r"(class\s+)(\w+)(\(BaseFactor\):)", rf"\g<1>\g<2>{suf}\g<3>", b, count=1)
            b = b.replace(f'factor_code = "{code}"', f'factor_code = "{code}_{suf}"')
            b = re.sub(r'(factor_name = "[^"]*?)·10日"', lambda m, ns=name_suf: m.group(1) + "·" + ns + '"', b)
            b = b.replace("10 日均值", desc_suf)
            b = re.sub(r'("""[^\n]*?)·10日', rf"\g<1>·{name_suf}", b, count=1)
            if f'factor_code = "{code}_{suf}"' not in b or "C3_SMOOTH" in b or f"{suf}(BaseFactor)" not in b:
                raise SystemExit(f"替换失败: {code} N={n}")
            parts.append(b.rstrip() + "\n\n")
            n_made += 1

    OUT.write_text("".join(parts))
    print(f"写出 {OUT}: {n_made} 个变体, {OUT.read_text().count(chr(10))} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
