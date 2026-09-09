#!/usr/bin/env python3
"""缺列比对: 聚源字典的完整字段清单 × parquet 实际列 → 决定要不要补拉。

    .venv/bin/python3 agent/skills/data/gild_db/scripts/column_gap.py
    .venv/bin/python3 .../column_gap.py --only stock_quote_1d
    .venv/bin/python3 .../column_gap.py --md out.md      # 出报告

背景 (2026-09-08): gild_export.py 的 133 个 SQL 里只有 33 个用 `t.*` (事实表全列),
其余 100 个是显式列清单 —— parquet 只有被 SELECT 的列。要判断"能不能从 raw 反解出原表",
必须逐个比对字典字段清单。raw README 里只有 14/148 记录了未导出字段, 不能靠个别样例外推。

分流规则:
  · 技术列 (ID/JSID/InsertTime/UpdateTime/XGRQ) 缺失 → 不补, 对分析无价值
  · 业务列缺失 → 进补拉清单
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

import pyarrow.parquet as pq

SKILL = Path(__file__).resolve().parents[1]
DICT_DIR = SKILL / "references" / "_raw" / "dict" / "tables"
sys.path.insert(0, str(SKILL.parents[0] / "gild" / "scripts"))
import gild_export as G  # noqa: E402

# 技术列: 缺了也不影响分析
TECH = {"id", "jsid", "inserttime", "updatetime", "xgrq"}


def norm(s: str) -> str:
    """列名规范化 —— 字典是 CamelCase, parquet 是 snake/连写, 去下划线后比。"""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def load_dict() -> dict[str, dict]:
    out = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        nm = (d["meta"].get("tableName") or "").strip()
        if nm:
            out[nm.lower()] = d
    return out


def fact_table(sql: str) -> str | None:
    m = re.search(r"(?mi)^FROM\s+(?:\{T\('([\w]+)'\)\}|([\w.]+))", sql)
    if not m:
        return None
    return (m.group(1) or m.group(2) or "").split(".")[-1]


def parquet_cols(path_tmpl: str) -> list[str]:
    base = ".data/raw/gild/" + path_tmpl.split("{year}")[0].rstrip("/").replace("/all", "")
    # 取行数最多的文件: 按名取最后会拿到 {当前年+1}.parquet 空文件 (2026-09-08 踩过)
    cand = []
    for f in (glob.glob(f"{base}/**/*.parquet", recursive=True) or glob.glob(f"{base}.parquet")):
        try:
            n = pq.read_metadata(f).num_rows
        except Exception:  # noqa: BLE001
            continue
        if n > 0:
            cand.append((n, f))
    if not cand:
        return []
    cand.sort(reverse=True)
    try:
        return list(pq.read_schema(cand[0][1]).names)
    except Exception:  # noqa: BLE001
        return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--md", help="写 markdown 报告")
    args = ap.parse_args()

    dicts = load_dict()
    rows, no_dict, no_data = [], [], []

    for k, ds in G.DATASETS.items():
        if args.only and k not in args.only:
            continue
        fn = ds.get("sql_fn")
        if not fn:
            continue
        try:
            sql = fn()
        except Exception:  # noqa: BLE001
            continue
        tbl = fact_table(sql)
        if not tbl or tbl.lower() not in dicts:
            no_dict.append((k, tbl))
            continue
        have = parquet_cols(ds["path"])
        if not have:
            no_data.append(k)
            continue
        havn = {norm(c) for c in have}
        # 字典返回结构有变体: 少数表的字段项没有 columnName (只有 columnOrderId 等), 跳过
        official = [(c["columnName"], c.get("columnChiName", ""))
                    for c in dicts[tbl.lower()]["columns"]
                    if isinstance(c, dict) and c.get("columnName")]
        if not official:
            no_dict.append((k, f"{tbl} (字典字段结构异常)"))
            continue
        missing = [(c, cn) for c, cn in official if norm(c) not in havn]
        biz = [(c, cn) for c, cn in missing if c.lower() not in TECH]
        tech = [c for c, _ in missing if c.lower() in TECH]
        rows.append((k, tbl, len(official), len(have), biz, tech))

    rows.sort(key=lambda r: -len(r[4]))
    n_biz = sum(1 for r in rows if r[4])
    print(f"比对 {len(rows)} 个数据集 (字典缺表 {len(no_dict)}, 无数据 {len(no_data)})")
    print(f"★ 缺业务列的: {n_biz} 个\n")
    print(f"{'数据集':24s} {'事实表':26s} {'官方':>5s} {'本地':>5s} {'缺业务':>7s} {'缺技术':>7s}")
    print("=" * 96)
    for k, t, no, nh, biz, tech in rows[:30]:
        if not biz and not tech:
            continue
        print(f"{k:24s} {t:26s} {no:>5d} {nh:>5d} {len(biz):>7d} {len(tech):>7d}")

    if args.md:
        L = ["# gild 缺列比对报告", "",
             f"> 字典 {len(dicts)} 张表 × parquet 实际列; 技术列 {sorted(TECH)} 缺失不计入补拉", "",
             f"比对 {len(rows)} 个数据集, 其中 **{n_biz} 个缺业务列**。", ""]
        for k, t, no, nh, biz, tech in rows:
            if not biz:
                continue
            L += [f"## {k} — `{t}`", "",
                  f"官方 {no} 列 / 本地 {nh} 列 / 缺业务列 {len(biz)} 个"
                  + (f" (另缺技术列 {tech})" if tech else ""), "",
                  "| 缺失列 | 中文名 |", "|---|---|"]
            L += [f"| `{c}` | {cn} |" for c, cn in biz]
            L.append("")
        Path(args.md).write_text("\n".join(L), encoding="utf-8")
        print(f"\n报告 → {args.md}")
    if no_dict:
        print(f"\n字典查不到事实表的 {len(no_dict)} 个: {[k for k, _ in no_dict[:8]]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
