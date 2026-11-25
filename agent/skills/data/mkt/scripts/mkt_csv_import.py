#!/usr/bin/env python3
"""MKT 表的手工 CSV 导出 → raw parquet (本地执行)。

用途: 有些 MKT 表不是经 ``mkt_export.py`` 的分片包搬回来的, 而是在授权环境里用数据库客户端直接
导成 CSV (整表或用户挑的子集) 带回。本脚本把这样的 CSV 落成与其他 MKT 数据集同形的 raw:
``.data/raw/mkt/<dataset>/{year}.parquet`` (按年分区) 或 ``all.parquet`` (不分区), 并写清单。

只做格式转换, 不做任何业务裁剪:
  - 列名转小写; 日期列 (默认 DT, 形如 20261031) 解析成 datetime 并改名 trade_date;
  - 以 ``N_`` / ``SCORE_`` 开头的列与 --numeric 指定的列转成数值; 其余保持字符串;
  - 逐分区先写 ``.tmp`` 再原子替换; 已有同名分区按 --mode 处理 (replace 整分区覆盖 / skip 跳过)。

用法:
  .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_csv_import.py <csv> --dataset cn_eq_other_labelreplay \\
      --table MKT.CN_EQ_OTHER_LABELREPLAY --partition year --sort trade_date,trade_code
  .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_csv_import.py <csv> --dataset cn_eq_index_basicinfo --partition all --no-date
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[5]
RAW = ROOT / ".data" / "raw" / "mkt"


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--dataset", required=True, help="raw 数据集目录名 (.data/raw/mkt/<dataset>)")
    ap.add_argument("--table", default="", help="来源 Oracle 表名, 只写进清单")
    ap.add_argument("--date-col", default="DT")
    ap.add_argument("--no-date", action="store_true", help="该表没有逐行的业务日期 (字典表)")
    ap.add_argument("--partition", choices=("year", "all"), default="year")
    ap.add_argument("--numeric", default="", help="额外转数值的列 (逗号分隔, 原始列名)")
    ap.add_argument("--sort", default="", help="分区内排序列 (逗号分隔, 小写列名)")
    ap.add_argument("--mode", choices=("replace", "skip"), default="replace")
    ap.add_argument("--note", default="", help="写进清单的说明 (如: 用户手工导出的子集)")
    a = ap.parse_args()

    src = Path(a.csv).resolve()
    out = RAW / a.dataset
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'; SET threads=4")
    rd = f"read_csv('{src}', header=true, all_varchar=true)"
    cols = [r[0].lstrip("﻿") for r in con.execute(f"DESCRIBE SELECT * FROM {rd}").fetchall()]
    extra_num = {c.strip().upper() for c in a.numeric.split(",") if c.strip()}
    sel = []
    for c in cols:
        u, q = c.upper(), f'"{c}"'
        if not a.no_date and u == a.date_col.upper():
            sel.append(f"CAST(strptime({q}, '%Y%m%d') AS TIMESTAMP) AS trade_date")
        elif u.startswith(("N_", "SCORE_")) or u in extra_num:
            sel.append(f"TRY_CAST({q} AS DOUBLE) AS {c.lower()}")
        else:
            sel.append(f"NULLIF({q}, '') AS {c.lower()}")
    base = f"SELECT {', '.join(sel)} FROM {rd}"
    order = f" ORDER BY {a.sort}" if a.sort else ""
    n_src = con.execute(f"SELECT count(*) FROM {rd}").fetchone()[0]
    if not a.no_date:
        bad = con.execute(f"SELECT count(*) FROM ({base}) WHERE trade_date IS NULL").fetchone()[0]
        if bad:
            raise SystemExit(f"日期列解析失败 {bad} 行, 不落盘")

    parts = [("all", "")] if a.partition == "all" else [
        (str(y), f" WHERE year(trade_date) = {y}") for (y,) in con.execute(f"SELECT DISTINCT year(trade_date) FROM ({base}) ORDER BY 1").fetchall()]
    files, total = [], 0
    for name, where in parts:
        dst = out / f"{name}.parquet"
        if dst.exists() and a.mode == "skip":
            print(f"  跳过已有分区 {dst.name}")
            continue
        tmp = dst.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM ({base}){where}{order}) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
        rows = con.execute(f"SELECT count(*) FROM read_parquet('{tmp}')").fetchone()[0]
        os.replace(tmp, dst)
        files.append({"path": f"{a.dataset}/{dst.name}", "rows": rows, "size": dst.stat().st_size, "md5": _md5(dst)})
        total += rows
        print(f"  {dst.name}: {rows:,} 行, {dst.stat().st_size / 1e6:.1f} MB")
    if total != n_src and a.mode == "replace":
        raise SystemExit(f"行数对不上: CSV {n_src:,} 行, 落盘 {total:,} 行")
    man = {"import_time": datetime.now().isoformat(timespec="seconds"), "source": "MKT Oracle, 手工导出的 CSV", "table": a.table, "csv": src.name, "csv_rows": n_src,
           "dataset": a.dataset, "partition": a.partition, "columns": [c.lower() if (a.no_date or c.upper() != a.date_col.upper()) else "trade_date" for c in cols],
           "note": a.note, "files": files}
    (RAW / f"manifest_{a.dataset}.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成: {a.dataset} {total:,} 行 → {out}")


if __name__ == "__main__":
    main()
