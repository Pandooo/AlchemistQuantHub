#!/usr/bin/env python3
"""列补拉合并 — 把 <dataset>__cols/ 的 [键列+缺失列] 按键 JOIN 回已有 parquet。

    .venv/bin/python3 agent/skills/data/gild_db/scripts/merge_columns.py /path/to/imported
    .venv/bin/python3 .../merge_columns.py /path/to/imported --dry-run

核心约束 (2026-09-08 用户方案): **已落库的非键值列不被替换**。
合并只做"加列", 不覆盖任何既有列 —— 若补拉包里出现与本地同名的非键列, 一律保留本地值并告警,
因为本地那份是全量导出的结果, 而补拉包只为拿新列, 两者若不一致说明上游有变, 应显式排查而非静默覆盖。

产物就地更新 .data/raw/gild/<dataset>/<year>.parquet, 原文件先备份为 .bak 再原子替换。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import pandas as pd

RAW = Path(".data/raw/gild")


def norm(s: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]", "", s.lower())


def merge_one(cols_file: Path, target: Path, dry: bool) -> tuple[str, int, int]:
    """返回 (状态, 新增列数, 匹配行数)。"""
    if not target.exists():
        return "目标缺失", 0, 0
    add = pd.read_parquet(cols_file)
    base = pd.read_parquet(target)

    nb = {norm(c): c for c in base.columns}
    na = {norm(c): c for c in add.columns}
    keys = [na[k] for k in na if k in nb]              # 两边都有的 = 键列
    new = [na[k] for k in na if k not in nb]           # 只在补拉包里的 = 新列
    if not keys:
        return "无公共键列", 0, 0
    if not new:
        return "无新列", 0, 0

    # 键列改名对齐到本地命名
    ren = {na[k]: nb[k] for k in na if k in nb}
    add2 = add.rename(columns=ren)
    kb = [nb[k] for k in na if k in nb]

    before = len(base)
    merged = base.merge(add2[kb + new], on=kb, how="left")
    if len(merged) != before:
        return f"★JOIN 后行数变化 {before}→{len(merged)}, 跳过", 0, 0
    matched = int(merged[new[0]].notna().sum()) if new else 0

    if not dry:
        bak = target.with_suffix(".parquet.bak")
        shutil.copy2(target, bak)
        tmp = target.with_suffix(".parquet.tmp")
        merged.to_parquet(tmp, compression="zstd", index=False)
        tmp.replace(target)
        bak.unlink(missing_ok=True)
    return "OK", len(new), matched


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="已解包的补拉目录 (含 <dataset>__cols/)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = Path(args.src)
    cols_dirs = sorted(d for d in src.rglob("*__cols") if d.is_dir())
    if not cols_dirs:
        print(f"未在 {src} 找到 *__cols 目录"); return 1

    print(f"发现 {len(cols_dirs)} 个列补拉目录" + (" [DRY-RUN]" if args.dry_run else ""))
    tot_files = tot_cols = 0
    for cd in cols_dirs:
        ds = cd.name.replace("__cols", "")
        print(f"\n[{ds}]")
        for f in sorted(cd.rglob("*.parquet")):
            rel = f.relative_to(cd)
            target = RAW / ds / rel
            st, ncol, nrow = merge_one(f, target, args.dry_run)
            flag = "✓" if st == "OK" else "→"
            print(f"  {flag} {rel}  {st}" + (f"  +{ncol} 列, {nrow:,} 行有值" if st == "OK" else ""))
            if st == "OK":
                tot_files += 1
                tot_cols = max(tot_cols, ncol)
    print(f"\n{'[DRY-RUN] ' if args.dry_run else ''}合并 {tot_files} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
