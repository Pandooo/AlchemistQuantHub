#!/usr/bin/env python3
"""把 .data/raw/wind/ 与Wind库快照逐表对账。

    .venv/bin/python3 agent/skills/data/gild/scripts/diff_wind.py \
        --snapshot ~/Downloads/gild_db_snapshot.json

快照由 snapshot_wind_db.py 在Wind环境跑出。对账四项:

  ① 表存在性  库里有、本地没有 → 整表缺失 (要补搬)
  ② 列覆盖    库列 − 本地列 = 缺列; 本地列 − 库列 = 多余列 (可能是转换错误, 严重)
  ③ 分年行数  逐年比对 —— 精确定位缺了哪一年、哪一年行数对不上
  ④ 数值校验和 库的 SUM(数值列) vs 本地同列 SUM, 验证数值没有被静默改动

判定分级:
  FATAL  本地有库里没有的列 / 某年本地行数 > 库行数  → 转换逻辑有 bug, 必须修
  GAP    本地缺表 / 缺列 / 缺年份                    → 数据没搬全, 需补拉
  DRIFT  校验和对不上但行数一致                       → 数值精度或类型问题
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]

#: 库表名 → 本地落地目录。gild 改成了原表镜像 (目录即表名), 这三个源
#: 仍按业务路径存 (如 con_forecast_stk → consensus), 靠这张表把两边对上。
TABLE_DIR = {
    "AIndexDescription": "cn_eq_index_basicinfo",
    "AIndexEODPrices": "cn_eq_index_mktinfo_1d",
    "AIndexMembers": "cn_eq_index_members",
    "AIndexMembersWIND": "cn_eq_index_wind_members",
    "AIndexValuation": "cn_eq_index_valinfo",
    "AIndexWindIndustriesEOD": "cn_eq_index_wind_industries_mktinfo_1d",
    "ASHARESTOCKREPO": "cn_eq_stock_repo",
    "ASHARETYPECODE": "cn_meta_wind_typecode",
    "AShareBalanceSheet": "cn_eq_stock_fininfo/bs/MRQ",
    "AShareCapitalization": "cn_eq_stock_capitalization",
    "AShareCashFlow": "cn_eq_stock_fininfo/cf/MRQ",
    "AShareConsensusData": "cn_eq_stock_consensus",
    "AShareConsensusRollingData": "cn_eq_stock_consensus_rolling",
    "AShareDescription": "cn_eq_stock_basicinfo",
    "AShareDividend": "cn_eq_stock_dividinfo",
    "AShareEODDerivativeIndicator": "cn_eq_stock_valinfo",
    "AShareEODPrices": "cn_eq_stock_mktinfo_1d",
    "AShareFinancialIndicator": "cn_eq_stock_finind",
    "AShareFinancialderivative": "cn_eq_stock_finderiv",
    "AShareFreeFloat": "cn_eq_stock_freefloat",
    "AShareIncome": "cn_eq_stock_fininfo/is/MRQ",
    "AShareIndustriesClass": "cn_eq_stock_industries",
    "AShareMarginTrade": "cn_eq_margin_1d",
    "AShareMoneyFlow": "cn_eq_stock_moneyflow_1d",
    "AShareProfitExpress": "cn_eq_stock_profitexpress",
    "AShareProfitNotice": "cn_eq_stock_profitnotice",
    "ChinaMutualFundAssetPortfolio": "cn_fund_asset_portfolio",
    "ChinaMutualFundDescription": "cn_fund_basicinfo",
    "ChinaMutualFundNAV": "cn_fund_nav",
    "ChinaMutualFundStockPortfolio": "cn_fund_stock_portfolio",
    "HKGSDBalanceSheet": "hk_eq_stock_fininfo/bs/MRQ",
    "HKGSDCashFlow": "hk_eq_stock_fininfo/cf/MRQ",
    "HKGSDIncome": "hk_eq_stock_fininfo/is/MRQ",
    "HKShareDescription": "hk_eq_stock_basicinfo",
    "WIND": "cn_eq_strange_trade_1d_raw",
}
DST = ROOT / ".data/raw/wind"


def local_tables():
    out = {}
    if not DST.is_dir():
        return out
    # 递归找"含 parquet 的目录", 键用相对 DST 的路径。
    # 只扫一级不行: gild 改成原表镜像后目录就是表名 (一级), 但这个源仍按业务路径存,
    # 有 cn_eq_barra_cne5/rsk 这样的二级目录, 只扫一级会全判成"整表缺失"。
    for p in sorted(DST.rglob("*")):
        if not p.is_dir():
            continue
        fs = sorted(glob.glob(str(p / "*.parquet")))
        if fs:
            out[str(p.relative_to(DST))] = fs
    return out


def year_of(path: str):
    m = re.search(r"(\d{4})\.parquet$", os.path.basename(path))
    return int(m.group(1)) if m else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--checksums", action="store_true", help="也比数值校验和 (要读数据, 慢)")
    ap.add_argument("--out", default=str(ROOT / ".data/raw/wind_diff.json"))
    args = ap.parse_args()

    snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    local = local_tables()
    print(f"库快照 {len(snap)} 张表 / 本地 wind {len(local)} 张表\n")

    report = {"fatal": [], "gap": [], "drift": [], "ok": []}

    for tbl, s in sorted(snap.items()):
        if not s.get("exists"):
            continue                                   # 库里就没有, 已在 UNAVAILABLE 登记
        fs = local.get(TABLE_DIR.get(tbl, tbl))
        if not fs:
            report["gap"].append({"table": tbl, "kind": "整表缺失",
                                  "db_rows": s.get("rows")})
            continue

        # ② 列覆盖
        schema = pq.read_schema(max(fs, key=lambda f: pq.ParquetFile(f).metadata.num_rows))
        lcols = set(schema.names)
        dcols = {c["name"] for c in s.get("columns", [])}
        # 库列名是大写, 本地用字典原名 (大小写不同) → 归一化比
        n = lambda x: {c.upper() for c in x}
        miss = sorted(n(dcols) - n(lcols))
        extra = sorted(n(lcols) - n(dcols))
        if extra:
            report["fatal"].append({"table": tbl, "kind": "本地有库里没有的列",
                                    "cols": extra})
        if miss:
            report["gap"].append({"table": tbl, "kind": "缺列",
                                  "n": len(miss), "cols": miss[:20],
                                  "db_cols": len(dcols), "local_cols": len(lcols)})

        # ③ 行数 / 分年行数
        lrows = sum(pq.ParquetFile(f).metadata.num_rows for f in fs)
        drows = s.get("rows")
        # ★ 年份列为 NULL 的行, 按年导出根本取不到 (WHERE EXTRACT(YEAR FROM col) = :year
        #   对 NULL 恒为假), 本地也没有对应分片文件。这不是"少搬了", 是导出方式的固有盲区,
        #   单独报出来 —— 修法是给这些表补一次无 WHERE 的全量导出。
        nully = s.get("rows_null_year") or 0
        if nully:
            report["gap"].append({"table": tbl, "kind": "年份列为 NULL 的行导不出",
                                  "rows": nully, "year_col": s.get("year_col")})

        by_year = s.get("rows_by_year") or {}
        if by_year:
            lby = defaultdict(int)
            for f in fs:
                y = year_of(f)
                if y is not None:
                    lby[y] += pq.ParquetFile(f).metadata.num_rows
            miss_y, bad_y = [], []
            for y, dn in sorted(by_year.items()):
                ln = lby.get(int(y), 0)
                if ln == 0 and dn > 0:
                    miss_y.append([int(y), dn])
                elif ln != dn:
                    bad_y.append([int(y), dn, ln])
            if miss_y:
                report["gap"].append({"table": tbl, "kind": "缺年份",
                                      "n": len(miss_y), "years": miss_y[:15],
                                      "missing_rows": sum(x[1] for x in miss_y)})
            over = [x for x in bad_y if x[2] > x[1]]
            under = [x for x in bad_y if x[2] < x[1]]
            if over:
                report["fatal"].append({"table": tbl, "kind": "本地行数多于库",
                                        "years": over[:10]})
            if under:
                report["gap"].append({"table": tbl, "kind": "行数少于库",
                                      "years": under[:10],
                                      "diff": sum(x[1]-x[2] for x in under)})
        elif isinstance(drows, int):
            if lrows > drows:
                report["fatal"].append({"table": tbl, "kind": "本地行数多于库",
                                        "db": drows, "local": lrows})
            elif lrows < drows:
                report["gap"].append({"table": tbl, "kind": "行数少于库",
                                      "db": drows, "local": lrows,
                                      "diff": drows - lrows})

        # ④ 校验和
        if args.checksums and s.get("checksums"):
            up = {c.upper(): c for c in schema.names}
            for col, dv in s["checksums"].items():
                lc = up.get(col.upper())
                if lc is None or dv is None:
                    continue
                tot = 0.0
                for f in fs:
                    t = pq.read_table(f, columns=[lc])
                    v = pc.sum(t.column(lc)).as_py()
                    if v is not None:
                        tot += float(v)
                if not math.isclose(tot, dv, rel_tol=1e-9, abs_tol=1e-6):
                    report["drift"].append({"table": tbl, "col": col,
                                            "db": dv, "local": tot,
                                            "rel": abs(tot-dv)/max(abs(dv), 1e-9)})

        if not any(tbl == x.get("table") for k in ("fatal", "gap", "drift")
                   for x in report[k]):
            report["ok"].append(tbl)

    for k, label in (("fatal", "❌ FATAL (转换逻辑有 bug, 必须修)"),
                     ("gap", "⚠ GAP (数据没搬全, 需补拉)"),
                     ("drift", "◇ DRIFT (数值对不上)")):
        items = report[k]
        print(f"{label}: {len(items)} 项")
        for x in items[:15]:
            print(f"   {x}")
        if len(items) > 15:
            print(f"   ... 还有 {len(items)-15} 项")
        print()
    print(f"✓ 完全一致: {len(report['ok'])} 张表")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"→ {args.out}")
    return 1 if report["fatal"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
