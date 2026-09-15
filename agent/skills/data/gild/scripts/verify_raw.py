#!/usr/bin/env python3
"""验收 .data/raw/gild —— 回答「这份 raw 到底还缺什么」, 一条命令出结论。

    .venv/bin/python3 agent/skills/data/gild/scripts/verify_raw.py
    .venv/bin/python3 agent/skills/data/gild/scripts/verify_raw.py --root .data/raw/gild

为什么要有它 (2026-09-15 用户要求「下次必须一次完成」):
  一批数据来回折腾了一周, 每次都是我临时写脚本查一遍, 结论散在对话里。缺口有五类,
  性质完全不同 —— 必须分开报, 否则"还缺 8 张"这种说法既吓人又没法行动:
    · 真缺       表没落地 → 要重导
    · 缺身份列   有数据但无法定位到证券 → 要重导
    · 实例没有   字典有而库里没有 → **重导也拿不到**, 不是缺口
    · 类型漂移   同表各年份类型打架 → 本地就能修, 不用重导
    · 列名没还原 SQLAlchemy 把全大写折成小写 → 本地就能修

五道门, 只有前两类判 FAIL。
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import pathlib
import sys

import pyarrow.parquet as pq

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[4]
DICT_DIR = HERE.parents[1] / "gild_db/references/_raw/dict/tables"

#: 缺了它就无法把行定位到证券/主体 —— 这类缺列是致命的, 必须重导
IDENTITY_COLS = {"ID", "INNERCODE", "SECUCODE", "COMPANYCODE", "OBJECT_ID",
                 "INDEXCODE", "ITEMCODE"}


def load_dict() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = (d.get("meta") or {}).get("tableName")
        if name:
            out[name.upper()] = [c["columnName"] for c in (d.get("columns") or [])
                                 if c.get("columnName")]
    return out


def load_registered() -> dict:
    spec = importlib.util.spec_from_file_location("ge", HERE / "gild_export.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules["ge"] = m
    spec.loader.exec_module(m)
    return m.TABLES


def scan(root: pathlib.Path, table: str) -> dict | None:
    d = root / table
    files = sorted(d.glob("*.parquet")) if d.is_dir() else []
    if not files:
        return None
    types: dict[str, set[str]] = collections.defaultdict(set)
    unreadable, rows = [], 0
    biggest, biggest_sz = None, -1
    for f in files:
        try:
            pf = pq.ParquetFile(f)
        except Exception:                    # noqa: BLE001
            unreadable.append(f.name)
            continue
        rows += pf.metadata.num_rows
        if f.stat().st_size > biggest_sz:
            biggest, biggest_sz = pf, f.stat().st_size
        for n in pf.schema_arrow.names:
            types[n].add(str(pf.schema_arrow.field(n).type))
    if biggest is None:
        return {"files": len(files), "rows": 0, "cols": [], "drift": {}, "unreadable": unreadable}
    return {
        "files": len(files), "rows": rows,
        "cols": list(biggest.schema_arrow.names),
        "drift": {k: sorted(v) for k, v in types.items() if len(v) > 1},
        "unreadable": unreadable,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".data/raw/gild")
    a = ap.parse_args()
    root = (ROOT / a.root) if not pathlib.Path(a.root).is_absolute() else pathlib.Path(a.root)
    if not root.is_dir():
        sys.exit(f"目录不存在: {root}")

    dicts, tables = load_dict(), load_registered()
    # 实测「本实例没有这张表」的结论写在 raw 的 _provenance.json 里 ——
    # 这类表重导也拿不到, 混进"要重导"会把人往错的方向赶
    prov_f = root / "_provenance.json"
    instance_missing = {}
    if prov_f.exists():
        try:
            instance_missing = json.loads(prov_f.read_text(encoding="utf-8")).get("instance_missing") or {}
        except Exception:                    # noqa: BLE001
            pass
    absent, no_identity, thin, drifted, lowercased, unreadable, nodict = [], [], [], [], [], [], []
    total_rows = 0

    for t in sorted(tables):
        info = scan(root, t)
        if info is None or info["rows"] == 0:
            absent.append(t)
            continue
        total_rows += info["rows"]
        if info["unreadable"]:
            unreadable.append((t, info["unreadable"]))
        if info["drift"]:
            drifted.append((t, len(info["drift"])))
        low = [c for c in info["cols"] if c == c.lower() and c != c.upper()]
        if low:
            lowercased.append((t, low))
        dcols = dicts.get(t.upper())
        if dcols is None:
            nodict.append(t)
            continue
        have = {c.upper() for c in info["cols"]}
        miss = [c for c in dcols if c.upper() not in have]
        crit = [c for c in miss if c.upper() in IDENTITY_COLS]
        if crit:
            no_identity.append((t, len(info["cols"]), len(dcols), crit))
        elif miss:
            thin.append((t, len(info["cols"]), len(dcols), miss))

    print(f"\n{'='*64}\n  gild raw 验收 — {root}\n{'='*64}")
    print(f"登记 {len(tables)} 张 / 已落地 {len(tables)-len(absent)} 张 / {total_rows:,} 行\n")

    fatal = 0
    absent_real = [t for t in absent if t not in instance_missing]
    absent_gone = [t for t in absent if t in instance_missing]
    print(f"【① 未落地】{len(absent)} 张 (其中 {len(absent_real)} 张要重导)")
    for t in absent_real:
        print(f"    ✗ {t}  —— 要重导")
    for t in absent_gone:
        print(f"    · {t}  —— 本实例没有这张表, 重导也拿不到")
        print(f"        {instance_missing[t]}")
    fatal += len(absent_real)

    print(f"\n【② 缺身份列】{len(no_identity)} 张" + (" —— 要重导 (行无法定位到证券)" if no_identity else ""))
    for t, nh, nd, crit in no_identity:
        print(f"    ✗ {t:<26s} {nh}/{nd} 列, 缺 {crit}")
    fatal += len(no_identity)

    print(f"\n【③ 缺普通列】{len(thin)} 张 —— **重导也拿不到**: 导出是 SELECT *, "
          f"落地列 = 库里的列, 说明本地字典版本比实例新")
    for t, nh, nd, miss in thin:
        print(f"    · {t:<26s} {nh}/{nd} 列, 缺 {miss[:6]}{'…' if len(miss) > 6 else ''}")

    print(f"\n【④ 跨年类型漂移】{len(drifted)} 张 —— 本地可修, 不用重导")
    for t, n in drifted:
        print(f"    · {t:<26s} {n} 列类型跨分片不一致")

    print(f"\n【⑤ 列名未还原】{len(lowercased)} 张 —— 本地可修; 字典写法是大写/驼峰, "
          f"全小写是 SQLAlchemy 折叠后没还原")
    for t, low in lowercased[:10]:
        print(f"    · {t:<26s} {low[:6]}{'…' if len(low) > 6 else ''}")
    if len(lowercased) > 10:
        print(f"    … 共 {len(lowercased)} 张")

    if unreadable:
        print(f"\n【坏片】{len(unreadable)} 张")
        for t, fs in unreadable:
            print(f"    ✗ {t}: {fs}")
        fatal += len(unreadable)
    if nodict:
        print(f"\n【字典未收录】{len(nodict)} 张 (无法对账, 非缺口): {nodict}")

    print(f"\n{'='*64}")
    print(f"结论: {'✓ 无需再导出' if fatal == 0 else f'★ {fatal} 项需要重新导出'}")
    print(f"{'='*64}\n")
    return 1 if fatal else 0


if __name__ == "__main__":
    sys.exit(main())
