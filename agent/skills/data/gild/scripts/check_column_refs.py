#!/usr/bin/env python3
"""用「远端实测 DDL + 本地字典」校验所有 SQL 的列引用 —— 远端跑之前拦 ORA-00904。

    .venv/bin/python3 agent/skills/data/gild/scripts/check_column_refs.py
    .venv/bin/python3 agent/skills/data/gild/scripts/check_column_refs.py --ddl <remote_ddl.json>

与 check_export_sql.py 的分工:
  check_export_sql.py  只看 SQL 自身结构 (括号/WHERE 位置/GROUP BY/UNION 列数/ORDER BY 别名),
                       不需要任何外部知识, 改完 SQL 必跑。
  本脚本               需要外部表结构知识, 能抓前者抓不到的「列名根本不存在」。

两级证据, 权重不同 (2026-09-08 事故教训):
  ① 远端实测 (权威)  —— 失败日志 _failures/*.json 里 capture_failure() 查
     ALL_TAB_COLUMNS 抓回的真实结构。**这是唯一能定音的证据**。
  ② 本地字典 (预警)  —— dd.gildata.com 抓的 1583 张表。已实证与实例存在版本差异
     (字典说 LC_BalanceSheetPSCN 与 LC_STIBBalanceSheetPS 列数一致, 远端实测 26 vs 25),
     故字典判出的问题只作预警, 不作定论; 反之字典说没问题也不代表远端一定没问题。

用法建议: 每次拿到新的搬运包, 先把包里 _failures/*.json 汇进 DDL 库再跑本脚本 ——
远端证据是越攒越多的, 攒到哪就能校验到哪。
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gild_export as G  # noqa: E402

DICT_DIR = Path(__file__).resolve().parents[2] / "gild_db/references/_raw/dict/tables"

# FROM/JOIN 后面跟的这些词是子句关键字, 不是别名
_NOT_ALIAS = {"ON", "WHERE", "GROUP", "ORDER", "UNION", "LEFT", "INNER",
              "JOIN", "AS", "AND", "OR", "HAVING"}


def load_remote(paths: list[str]) -> dict[str, set[str]]:
    """从失败日志或已汇总的 DDL 库读远端实测结构。"""
    out: dict[str, set[str]] = {}
    for p in paths:
        for f in glob.glob(p):
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            # 形态 A: capture_failure 写的单条失败
            for t, r in (d.get("tables") or {}).items():
                cols = {c["name"].upper() for c in (r.get("columns") or [])}
                if cols:
                    out.setdefault(t.upper(), cols)
            # 形态 B: 已汇总的 remote_ddl.json
            for t, r in d.items():
                if isinstance(r, dict) and r.get("cols"):
                    out.setdefault(t.upper(), {c[0].upper() for c in r["cols"]})
    return out


def load_dict() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = (d.get("meta") or {}).get("tableName")
        cols = {c["columnName"].upper() for c in (d.get("columns") or [])
                if c.get("columnName")}
        if name and cols:
            out[name.upper()] = cols
    return out


def alias_map(sql: str) -> dict[str, str]:
    m: dict[str, str] = {}
    for hit in re.finditer(r"(?i)\b(?:FROM|JOIN)\s+([A-Za-z_]\w*)\s+(\w+)\b", sql):
        alias = hit.group(2).upper()
        if alias in _NOT_ALIAS:
            continue
        m[alias] = hit.group(1).upper()
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ddl", nargs="*", default=[],
                    help="远端 DDL 来源: 汇总过的 remote_ddl.json, 或 _failures/*.json 通配")
    ap.add_argument("--no-dict", action="store_true", help="只用远端实测证据")
    args = ap.parse_args()

    remote = load_remote(args.ddl) if args.ddl else {}
    dicts = {} if args.no_dict else load_dict()
    print(f"证据: 远端实测 {len(remote)} 张表 / 本地字典 {len(dicts)} 张表")

    bad_r, bad_d, none_ev = set(), set(), collections.Counter()
    total = cov_r = cov_d = 0
    for key, ds in G.DATASETS.items():
        fn = ds.get("sql_fn")
        if not fn:
            continue
        sql = re.sub(r"--[^\n]*", "", fn())     # 行尾注释会把注释末词当列名
        a2t = alias_map(sql)
        # \b 收尾: 否则 DBMS_LOB.SUBSTR( 会回溯成 SUBST 绕过前瞻
        for hit in re.finditer(r"\b(\w+)\.(\w+)\b(?!\s*\()", sql):
            tbl = a2t.get(hit.group(1).upper())
            if not tbl:
                continue
            col = hit.group(2).upper()
            total += 1
            if tbl in remote:
                cov_r += 1
                if col not in remote[tbl]:
                    bad_r.add((key, f"{hit.group(1)}.{hit.group(2)}", tbl))
            elif tbl in dicts:
                cov_d += 1
                if col not in dicts[tbl]:
                    bad_d.add((key, f"{hit.group(1)}.{hit.group(2)}", tbl))
            else:
                none_ev[tbl] += 1

    if not total:
        print("没有可校验的列引用")
        return 0
    ne = sum(none_ev.values())
    print(f"列引用 {total} 个 → 远端 {cov_r} ({cov_r/total:.1%}) / "
          f"字典 {cov_d} ({cov_d/total:.1%}) / 无证据 {ne} ({ne/total:.1%})")

    if bad_r:
        print(f"\n❌ 远端实测判死 {len(bad_r)} 处 (远端跑必炸 ORA-00904):")
        for k, ref, t in sorted(bad_r):
            print(f"   {k:26s} {ref:28s} → {t} 无此列")
    if bad_d:
        print(f"\n⚠ 字典判疑 {len(bad_d)} 处 (字典与实例有版本差, 需远端确认):")
        for k, ref, t in sorted(bad_d):
            print(f"   {k:26s} {ref:28s} → 字典里的 {t} 无此列")
    if none_ev:
        print(f"\nℹ 无任何证据的表 {len(none_ev)} 张 (既不在远端 DDL 也不在字典):")
        for t, n in none_ev.most_common():
            print(f"   {t:34s} {n:>4d} 个引用")

    if not bad_r and not bad_d:
        print("\n✓ 全部通过 —— 有证据的列引用一个都没问题")
    return 1 if bad_r else 0


if __name__ == "__main__":
    sys.exit(main())
