#!/usr/bin/env python3
"""实测推断各数据集的最小唯一键 — 全表导出改造后 raw_registry 主键批量失效的修复依据。

    .venv/bin/python3 agent/skills/data/gild_db/scripts/infer_pk.py            # 全扫
    .venv/bin/python3 .../infer_pk.py --only gild_cn_eq_stock_quote_1d         # 单查
    .venv/bin/python3 .../infer_pk.py --emit-yaml out.yaml                     # 出 registry 声明

背景 (2026-09-08): 全表导出铁律去掉库侧裁剪后, 原主键在多个维度上不再唯一 ——
  · 财报删掉 `IfMerged=1 AND IfAdjusted=2` → 同一 (公司,报告期) 有合并/母公司 × 调整前/后 多版本
    (实测 secucode+enddate 单年重复 249 万行)
  · A 股行情删掉 `SecuMarket IN (83,90)` → 跨市场存在相同证券代码
    (实测 secu_code+trading_day 单年重复 13.7 万行, 加 secu_market 后归零)
本脚本不猜, 逐列实测: 从注册主键出发, 按语义优先级依次加候选列, 找到第一个真唯一的组合。
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from quant_core.state_index.db import get_session  # noqa: E402
from sqlalchemy import text  # noqa: E402

RAW = Path(".data/raw/gild")

# 候选扩展列, 按"语义上属于主键维度"的优先级排序
CANDIDATES = [
    # 财报口径 (全表导出后放开的维度)
    # gild_export._sql_pit_fininfo docstring 记载业务唯一性 =
    #   (CompanyCode, EndDate, InfoPublDate, BulletinType, AccountingStandards)
    "ifmerged", "ifadjusted", "if_merged", "if_adjusted",
    "bulletintype", "bulletin_type", "accountingstandards", "accounting_standards",
    "reporttype", "report_type", "mark",
    # 市场 / 类别 (删市场裁剪后需要)
    "secu_market", "secumarket", "secu_category", "secucategory",
    # PIT 多版本
    "infopubldate", "info_publ_date", "pubdate",
    # 明细维度
    "itemcode", "item_code", "servicetypecode", "quote_type", "quotetype",
    "serialnumber", "serial_number", "sequencenumber",
    "classification", "indicatortype", "forecastyeartype", "forecastyear",
    "statperiod", "statisperiod", "statistype", "timespan",
    "rehabilitype", "eventtype", "bonustype", "infotypecode",
    "currencycode", "currency_code", "ula_type", "if_real",
    # 兜底身份列 (不含 id/jsid: 那是技术主键, 用它等于放弃业务主键, 宁可报"仍重复")
    "innercode", "companycode",
]


def load_registry() -> dict[str, dict]:
    with get_session() as s:
        rows = s.execute(text(
            "SELECT dataset, payload_json FROM raw_registry WHERE source='gild'")).fetchall()
    return {d: json.loads(p) for d, p in rows if p}


def pick_file(cache_dir: str) -> Path | None:
    """取该数据集**行数最多**的 parquet。

    坑 (2026-09-08): 按文件名取最后一个会拿到 {当前年+1}.parquet —— 那是导出上界产生的
    空文件, 零行自然零重复, 会把真正主键失效的数据集误判为"已唯一"
    (cn_eq_stock_quote_1d 实测 2026 年有 13.7 万重复, 却因此漏判)。
    """
    import pyarrow.parquet as pq
    base = RAW.parent / cache_dir
    best, best_n = None, 0
    for f in glob.glob(f"{base}/**/*.parquet", recursive=True) or glob.glob(f"{base}.parquet"):
        try:
            n = pq.read_metadata(f).num_rows
        except Exception:  # noqa: BLE001
            continue
        if n > best_n:
            best, best_n = Path(f), n
    return best


def _dyn_candidates(cols: dict[str, str]) -> list[str]:
    """动态发现维度列 —— 固定表覆盖不到改造时新起的名字。

    例: index_weight 的市场列叫 index_secu_market / stock_secu_market (双 JOIN 各带一份),
    固定候选里的 secu_market 匹配不上, 导致加完候选仍重复 110 万行。
    """
    import re
    # 含 exchange: index_weight 的市场列就叫 stockexchange, 只匹配 _market$ 会漏
    pat = re.compile(r"(_(secu_market|secu_category|market|category|type|code)|exchange)$")
    return [c for c in cols if pat.search(c) and not c.endswith(("_name", "_abbr"))]


def infer(df: pd.DataFrame, base_pk: list[str]) -> tuple[list[str], int, int]:
    """返回 (最小唯一键, 原主键重复数, 最终重复数)。"""
    cols = {c.lower(): c for c in df.columns}
    pk = [cols[c.lower()] for c in base_pk if c.lower() in cols]
    if not pk:
        return [], -1, -1
    dup0 = int(df.duplicated(subset=pk).sum())
    if dup0 == 0:
        return pk, 0, 0
    cur = list(pk)
    for cand in CANDIDATES + _dyn_candidates(cols):
        if cand not in cols or cols[cand] in cur:
            continue
        cur.append(cols[cand])
        d = int(df.duplicated(subset=cur).sum())
        if d == 0:
            return cur, dup0, 0
    return cur, dup0, int(df.duplicated(subset=cur).sum())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="只查指定数据集")
    ap.add_argument("--emit-yaml", help="把修正后的主键写成 registry-import 用的 yaml")
    args = ap.parse_args()

    reg = load_registry()
    keys = args.only or sorted(reg)
    fixed, ok, skipped, unresolved = {}, 0, [], []

    print(f"{'数据集':44s} {'原重复':>10s}  结论")
    print("=" * 108)
    for ds in keys:
        p = reg.get(ds)
        if not p:
            continue
        f = pick_file(p.get("cache_dir", ""))
        if f is None:
            skipped.append(ds)
            continue
        base = p.get("unique_key") or []
        try:
            df = pd.read_parquet(f)
        except Exception as e:  # noqa: BLE001
            skipped.append(f"{ds} (读失败 {type(e).__name__})")
            continue
        pk, dup0, dupN = infer(df, base)
        if dup0 == 0:
            ok += 1
            continue
        if dup0 < 0:
            skipped.append(f"{ds} (注册主键列不在 parquet 中)")
            continue
        added = [c for c in pk if c.lower() not in {b.lower() for b in base}]
        if dupN == 0:
            fixed[ds] = pk
            print(f"{ds:44s} {dup0:>10,}  + {added}")
        else:
            unresolved.append((ds, dup0, dupN, pk))
            print(f"{ds:44s} {dup0:>10,}  ★ 加完候选仍重复 {dupN:,} → {pk}")

    print("\n" + "=" * 108)
    print(f"主键已唯一: {ok}   可修复: {len(fixed)}   仍重复: {len(unresolved)}   跳过: {len(skipped)}")
    if skipped:
        print(f"跳过: {skipped[:8]}{' ...' if len(skipped) > 8 else ''}")

    if args.emit_yaml and fixed:
        import yaml
        out = {"datasets": {}}
        for ds, pk in fixed.items():
            p = dict(reg[ds])
            p["unique_key"] = pk
            note = p.get("note", "")
            p["note"] = (note + " " if note else "") + (
                "2026-09-08 全表导出改造后主键实测修正: 去掉库侧裁剪使原主键不再唯一, "
                f"经逐列实测扩展为 {pk}。")
            out["datasets"][ds] = p
        Path(args.emit_yaml).write_text(
            yaml.safe_dump(out, allow_unicode=True, sort_keys=False), encoding="utf-8")
        print(f"\n已写 {args.emit_yaml} ({len(fixed)} 条), 用 registry-import raw 导入")
    return 0


if __name__ == "__main__":
    sys.exit(main())
