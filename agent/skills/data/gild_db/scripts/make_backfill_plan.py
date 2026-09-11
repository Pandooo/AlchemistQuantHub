#!/usr/bin/env python3
"""生成补拉计划 — 四类缺口统一成一份 plan, 远端按 plan 执行。

    .venv/bin/python3 agent/skills/data/gild_db/scripts/make_backfill_plan.py

四类缺口 (2026-09-08 用户方案: 已落库的非键值列不重下):
  ① 缺失数据表   —— 导出失败/空目录的数据集       → 整集重导 (--only)
  ② 常量/维表   —— 被 JOIN 但本体从未落地的 21 张 → dim_* 数据集 (已注册)
  ③ 缺失历史     —— 年份空洞                      → --years
  ④ **缺失列**   —— 只导 [键列 + 缺失列], 本地按键 JOIN 回已有 parquet

④ 的 SQL 在本地生成而非远端拼: 键列表达式要从原 SQL 里精确摘 (可能是 JOIN 带出的
sm.SecuCode 而非事实表列), 本地生成可审阅、可过 check_export_sql 校验, 远端只管执行。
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
sys.path.insert(0, str(SKILL.parents[0] / "gild" / "scripts"))
sys.path.insert(0, str(SKILL.parents[3]))
import gild_export as G  # noqa: E402
from quant_core.state_index.db import get_session  # noqa: E402
from sqlalchemy import text  # noqa: E402

DICT_DIR = SKILL / "references" / "_raw" / "dict" / "tables"
TECH = {"id", "jsid", "inserttime", "updatetime", "xgrq"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def split_select_items(body: str) -> list[str]:
    """按顶层逗号切 SELECT 项 (跳过括号内的逗号, 如 CASE/函数调用)。"""
    items, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            items.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        items.append("".join(cur))
    return [i.strip() for i in items if i.strip()]


def out_name(item: str) -> str:
    """SELECT 项的输出列名 (parquet 里的列名, 规范化后)。"""
    m = re.search(r"\bAS\s+([\w\"]+)\s*$", item, re.I)
    if m:
        return norm(m.group(1).strip('"'))
    m = re.search(r"([\w]+)\s*$", item)
    return norm(m.group(1)) if m else ""


def load_dict() -> dict[str, list[tuple[str, str]]]:
    out = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        nm = (d["meta"].get("tableName") or "").strip()
        if not nm:
            continue
        cols = [(c["columnName"], c.get("columnChiName", ""))
                for c in d["columns"] if isinstance(c, dict) and c.get("columnName")]
        if cols:
            out[nm.lower()] = cols
    return out


def registry() -> dict[str, dict]:
    with get_session() as s:
        rows = s.execute(text(
            "SELECT dataset, payload_json FROM raw_registry WHERE source='gild'")).fetchall()
    return {d: json.loads(p) for d, p in rows if p}


def parquet_cols(path_tmpl: str) -> list[str]:
    base = ".data/raw/gild/" + path_tmpl.split("{year}")[0].rstrip("/").replace("/all", "")
    # 取行数最多的文件 (空的 {当前年+1}.parquet 会让列清单全错)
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


def build_column_sql(sql: str, fact_alias: str, key_items: list[str],
                     missing: list[str]) -> str | None:
    """[键列 + 缺失列] 的补拉 SQL: 保留原 FROM/JOIN/WHERE, 只换 SELECT。"""
    up = sql.upper()
    i_from = up.find("\nFROM")
    if i_from < 0:
        return None
    tail = sql[i_from:]
    # ORDER BY 去掉 (补列不需要排序, 省远端开销)
    tail = re.sub(r"(?mi)\nORDER BY .*$", "", tail)
    sel = ",\n    ".join(key_items + [f"{fact_alias}.{c}" for c in missing])
    return f"\nSELECT\n    {sel}{tail}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="agent/skills/data/gild_db/references/backfill_plan.json")
    ap.add_argument("--max-cols", type=int, default=0,
                    help="只为缺列数 >= N 的数据集生成补列任务 (0=全部)")
    args = ap.parse_args()

    dicts, reg = load_dict(), registry()
    plan: dict[str, object] = {
        "generated": "2026-09-09",
        "note": "四类缺口补拉计划; 远端 gild_export.py --plan 执行",
        # 维表只列**还没落地**的 —— 已经搬回来的不该再出现在补拉计划里,
        # 否则下一轮会照着重导一遍 (2026-09-09: p1 装完 21 张维表后 plan 仍全列, 会白跑)。
        # 底表在本实例不存在的 (UNAVAILABLE_TABLES) 一律排除, 导了也是 ORA-00942。
        "dim_tables": sorted(
            k for k in G.DATASETS
            if k.startswith("dim_")
            and k not in G.UNAVAILABLE_TABLES
            and not parquet_cols(G.DATASETS[k]["path"])),
        "unavailable": {k: t for k, t in sorted(G.UNAVAILABLE_TABLES.items())},
        "missing_datasets": [],
        "column_backfill": {},
        "skipped": [],
    }

    for k, ds in G.DATASETS.items():
        if k.startswith("dim_"):
            continue
        if k in G.UNAVAILABLE_TABLES:      # 本实例无底表, 不列入任何补拉类别
            continue
        fn = ds.get("sql_fn")
        if not fn:
            continue
        try:
            sql = fn()
        except Exception:  # noqa: BLE001
            continue

        have = parquet_cols(ds["path"])
        if not have:
            plan["missing_datasets"].append(k)      # ① 整集缺失
            continue

        fm = re.search(r"(?mi)^FROM\s+([\w.]+)\s+(\w+)", sql)
        if not fm:
            plan["skipped"].append([k, "无法解析 FROM"])
            continue
        tbl, alias = fm.group(1).split(".")[-1], fm.group(2)
        if tbl.lower() not in dicts:
            plan["skipped"].append([k, f"字典无 {tbl}"])
            continue

        havn = {norm(c) for c in have}
        missing = [c for c, _ in dicts[tbl.lower()][:]
                   if norm(c) not in havn and c.lower() not in TECH]
        if not missing or (args.max_cols and len(missing) < args.max_cols):
            continue

        # 键列: registry unique_key 对应的原 SELECT 表达式
        uk = [norm(c) for c in (reg.get(f"gild_{ds['path'].split('/{year}')[0].replace('/all','').replace('/','_')}", {}).get("unique_key") or [])]
        body = sql[:sql.upper().find("\nFROM")]
        body = re.sub(r"(?is)^\s*SELECT\s+", "", body.strip())
        items = split_select_items(body)
        key_items = [it for it in items if out_name(it) in uk] if uk else []
        if not key_items:
            plan["skipped"].append([k, f"定位不到键列表达式 (uk={uk})"])
            continue

        csql = build_column_sql(sql, alias, key_items, missing)
        if not csql:
            plan["skipped"].append([k, "SQL 构造失败"])
            continue
        plan["column_backfill"][k] = {
            "fact_table": tbl, "alias": alias,
            "key_cols": [out_name(it) for it in key_items],
            "missing_cols": missing,
            "n_missing": len(missing),
            "type": ds.get("type"),
            "path": ds["path"],
            "sql": csql,
        }

    Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    cb = plan["column_backfill"]
    print(f"① 整集缺失      {len(plan['missing_datasets'])} 个")
    print(f"② 维表待补      {len(plan['dim_tables'])} 张 (已落地的不列)")
    print(f"   本实例无底表  {len(plan['unavailable'])} 个 (ORA-00942 实证, 导了也是白跑)")
    print(f"④ 缺列补拉      {len(cb)} 个数据集, 合计缺 {sum(v['n_missing'] for v in cb.values())} 列")
    print(f"   跳过          {len(plan['skipped'])} 个")
    print(f"\n→ {args.out}")
    for k, v in sorted(cb.items(), key=lambda x: -x[1]["n_missing"])[:10]:
        print(f"   {k:24s} 缺 {v['n_missing']:>3d} 列  键={v['key_cols']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
