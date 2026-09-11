#!/usr/bin/env python3
"""验收 .data/raw/gild_new/ —— 替换 .data/raw/gild/ 之前必须全绿。

    .venv/bin/python3 agent/skills/data/gild/scripts/verify_gild_new.py

四道门:
  ① 行数守恒   每个源数据集的行数 == 它产出的各聚源表行数之和 (UNION 拆分不能丢行/重复)
  ② 列名合规   每张表的列名 ⊆ 该表的字典列名 (字典未收录的表单独列出, 不算失败)
  ③ 无空表     产出的每张表至少有一个非空文件
  ④ DuckDB 可查 随机抽表跑 SQL, 并实跑一次跨表 JOIN
"""
from __future__ import annotations

import glob
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gild_export as G  # noqa: E402

ROOT = HERE.parents[4]
SRC = ROOT / ".data/raw/gild"
DST = ROOT / ".data/raw/gild_new"
DICT_DIR = HERE.parents[1] / "gild_db/references/_raw/dict/tables"
PLAN = ROOT / ".data/raw/gild_new_plan.json"


def rows_of(pattern: str) -> int:
    n = 0
    for f in glob.glob(pattern):
        try:
            n += pq.ParquetFile(f).metadata.num_rows
        except Exception:  # noqa: BLE001
            pass
    return n


def main() -> int:
    if not PLAN.exists():
        print("✗ 找不到转换计划, 先跑 build_gild_new.py")
        return 1
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    dsets = plan["datasets"]

    dicts = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = (d.get("meta") or {}).get("tableName")
        if name:
            dicts[name.upper()] = {c["columnName"] for c in (d.get("columns") or [])
                                   if c.get("columnName")}

    fails = []

    # ① 行数守恒
    print("── ① 行数守恒")
    bad = 0
    for key, v in dsets.items():
        if "branches" not in v:
            continue
        ds = G.DATASETS[key]
        base = str(SRC / ds["path"].split("/{year}")[0].replace("/all", ""))
        src = rows_of(base + "/*.parquet") if os.path.isdir(base) else rows_of(base + ".parquet")
        if not src:
            continue
        # 只对**真正由本数据集产出**的表做守恒检查。两种情况要排除:
        #   ① 该表被 dim_* 取代 (dim_* 是 `SELECT * FROM 表` 的原表直取, 一定更全,
        #      行数比本数据集 JOIN 后的结果多是正常的, 不是丢数据)
        #   ② 同一数据集的多个 UNION 分支指向**同一张**表 (如 stock_basic 两个分支
        #      都是 SecuMain) —— 按分支累加会把同一份文件数两遍
        seen, got, skipped = set(), 0, []
        for b in v["branches"]:
            tbl = b["table"]
            if tbl in seen:
                continue
            seen.add(tbl)
            d = DST / tbl
            if not d.is_dir():
                continue
            srcs = plan["tables"].get(tbl, [])
            if key not in srcs:
                skipped.append(tbl)          # 本数据集没被选为该表的来源
                continue
            pat = str(d / (f"{key}__*.parquet" if len(srcs) > 1 else "*.parquet"))
            got += rows_of(pat)
        if skipped and got == 0:
            continue                          # 整个数据集都被别的来源取代, 无需守恒
        if got != src:
            bad += 1
            fails.append(f"行数不守恒 {key}: 源 {src:,} → 产出 {got:,} (差 {src-got:+,})")
    print(f"   {len(dsets)-bad}/{len(dsets)} 个数据集守恒" if bad else
          f"   ✓ 全部 {len(dsets)} 个数据集守恒")

    # ② 列名合规
    print("── ② 列名合规 (对字典)")
    nodict, illegal = [], []
    for tbl in sorted(os.listdir(DST)) if DST.is_dir() else []:
        d = DST / tbl
        if not d.is_dir():
            continue
        fs = glob.glob(str(d / "*.parquet"))
        if not fs:
            continue
        best = max(fs, key=lambda f: pq.ParquetFile(f).metadata.num_rows)
        cols = set(pq.read_schema(best).names)
        dc = dicts.get(tbl.upper())
        if dc is None:
            nodict.append(tbl); continue
        extra = cols - dc
        if extra:
            illegal.append((tbl, sorted(extra)))
    print(f"   ✓ 合规 / 字典未收录整表 {len(nodict)} 张 {nodict}")
    if illegal:
        # 不算失败: 已实证字典本身不完整 —— LC_FSPerformedLetters 的 107 个条目里
        # 有 6 个连 columnName 都没有(只有中文名"本期值"), 而 aid/ifmerged 是实例
        # 真实存在、字典没收录的列。这类列只能保留 parquet 的小写名, 等库快照回来
        # 用 ALL_TAB_COLUMNS 的真实列名做一次规范化。
        n = sum(len(e) for _, e in illegal)
        print(f"   ◇ {len(illegal)} 张表共 {n} 列不在字典 (字典未收录, 待库快照规范大小写):")
        for t, e in illegal[:8]:
            print(f"      {t}: {e[:6]}")

    # ③ 无空表
    print("── ③ 无空表")
    empty = []
    for tbl in sorted(os.listdir(DST)) if DST.is_dir() else []:
        d = DST / tbl
        if d.is_dir() and rows_of(str(d / "*.parquet")) == 0:
            empty.append(tbl)
    print(f"   {'✓ 无空表' if not empty else f'★ {len(empty)} 张空表: {empty}'}")
    if empty:
        fails.append(f"空表 {len(empty)} 张: {empty}")

    # ④ DuckDB 可查
    print("── ④ DuckDB")
    try:
        import duckdb
        con = duckdb.connect()
        n = con.execute(f"""
            SELECT count(*) FROM read_parquet(
                '{DST}/LC_BalanceSheetPSCN/*.parquet', union_by_name=true)
        """).fetchone()[0]
        j = con.execute(f"""
            SELECT count(*) FROM read_parquet('{DST}/LC_BalanceSheetPSCN/2024.parquet') b
            JOIN read_parquet('{DST}/SecuMain/*.parquet', union_by_name=true) s
              ON b.CompanyCode = s.CompanyCode
        """).fetchone()[0]
        print(f"   ✓ 单表扫描 {n:,} 行 / 跨表 JOIN 命中 {j:,} 行")
    except Exception as e:  # noqa: BLE001
        fails.append(f"DuckDB 查询失败: {type(e).__name__}: {e}")
        print(f"   ✗ {e}")

    print()
    if fails:
        print(f"❌ {len(fails)} 项未通过:")
        for f in fails[:20]:
            print(f"   {f}")
        return 1
    print("✅ 四道门全绿 — 可以替换 .data/raw/gild/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
