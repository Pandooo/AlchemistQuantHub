"""FMP 通用取数 — 任意 stable endpoint → 预览 / json / csv / parquet / 按年分区落盘.

用法示例:
  # 预览 (默认打印 shape + 列 + 前 5 行)
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
      --endpoint historical-price-eod/full --params symbol=AAPL from=2024-01-01 to=2026-07-07

  # 多标的循环 + 单文件落盘
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
      --endpoint ratios --params period=annual limit=10 \
      --symbols AAPL,MSFT,NVDA --output /tmp/ratios.parquet

  # 分页 endpoint (news / insider-trading 等)
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
      --endpoint news/stock --params symbols=AAPL limit=100 --paginate --max-pages 5

  # 按年分区落 raw (须先按 SKILL.md 与用户协商 dataset 命名)
  .venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
      --endpoint historical-price-eod/full --params symbol=AAPL \
      --output-dir .data/raw/fmp/us_eq_quote_1d --date-col date --dedup-keys symbol,date

注意: 落 .data/raw/fmp/ 前必须已与用户协商 dataset 命名 (见 SKILL.md Phase 5), 禁止自行起名。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from data.pipeline.clients.fmp_client import mask_key, request  # noqa: E402


def parse_params(pairs: list[str]) -> dict:
    params = {}
    for pair in pairs:
        if "=" not in pair:
            raise SystemExit(f"参数格式错误 (应为 k=v): {pair}")
        k, v = pair.split("=", 1)
        params[k] = v
    return params


def fetch_one(endpoint: str, params: dict, *, paginate: bool, max_pages: int, sleep: float) -> list:
    """单组参数取数; paginate 时按 page=0..N 连续翻页直到空页."""
    if not paginate:
        data = request(endpoint, params)
        if isinstance(data, str):
            raise SystemExit("该 endpoint 返回 CSV (bulk 类), 请用 --raw-csv 落盘")
        return data if isinstance(data, list) else [data]

    all_rows: list = []
    for page in range(max_pages):
        data = request(endpoint, {**params, "page": page})
        rows = data if isinstance(data, list) else [data]
        if not rows:
            break
        all_rows.extend(rows)
        print(f"[fmp] page {page}: +{len(rows)} 行 (累计 {len(all_rows)})", file=sys.stderr)
        if sleep:
            time.sleep(sleep)
    return all_rows


def flatten(rows: list) -> "pandas.DataFrame":  # noqa: F821
    import pandas as pd

    return pd.json_normalize(rows)


def write_year_partitions(df, out_dir: Path, date_col: str, dedup_keys: list[str] | None) -> None:
    """按 date_col 的年份切块, 与已有 {year}.parquet 合并去重后回写."""
    import pandas as pd

    if date_col not in df.columns:
        raise SystemExit(f"--date-col {date_col} 不在结果列中: {list(df.columns)}")
    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col])
    out_dir.mkdir(parents=True, exist_ok=True)
    for year, chunk in df.groupby(df[date_col].dt.year):
        path = out_dir / f"{year}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            old[date_col] = pd.to_datetime(old[date_col])
            chunk = pd.concat([old, chunk], ignore_index=True)
        if dedup_keys:
            chunk = chunk.drop_duplicates(subset=dedup_keys, keep="last")
        chunk = chunk.sort_values(date_col).reset_index(drop=True)
        chunk.to_parquet(path, index=False, compression="snappy")
        print(f"[fmp] {path} <- {len(chunk)} 行")


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP 通用取数", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--endpoint", required=True, help="stable endpoint 路径 (如 quote / historical-price-eod/full)")
    parser.add_argument("--params", nargs="*", default=[], help="k=v 形式的请求参数")
    parser.add_argument("--symbols", default=None, help="多标的循环 (逗号分隔), 逐个注入 --symbol-param")
    parser.add_argument("--symbol-param", default="symbol", help="多标的循环时的参数名 (默认 symbol)")
    parser.add_argument("--paginate", action="store_true", help="按 page=0..N 翻页直到空页")
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument("--sleep", type=float, default=0.2, help="连续请求间隔秒数")
    parser.add_argument("--preview", type=int, default=5, help="预览行数 (无 --output 时生效)")
    parser.add_argument("--output", default=None, help="单文件输出 (.json/.csv/.parquet)")
    parser.add_argument("--output-dir", default=None, help="按年分区输出目录 (配合 --date-col)")
    parser.add_argument("--date-col", default="date", help="分区/排序用日期列 (默认 date)")
    parser.add_argument("--dedup-keys", default=None, help="写盘去重主键 (逗号分隔, 如 symbol,date)")
    parser.add_argument("--raw-csv", default=None, help="bulk 类 endpoint 的 CSV 原文落盘路径")
    args = parser.parse_args()

    params = parse_params(args.params)

    if args.raw_csv:
        body = request(args.endpoint, params)
        if not isinstance(body, str):
            raise SystemExit("该 endpoint 返回 JSON, 去掉 --raw-csv")
        out = Path(args.raw_csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")
        print(f"[fmp] CSV -> {out} ({len(body)} bytes)")
        return 0

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else [None]
    all_rows: list = []
    for i, sym in enumerate(symbols):
        p = {**params, args.symbol_param: sym} if sym else params
        rows = fetch_one(args.endpoint, p, paginate=args.paginate, max_pages=args.max_pages, sleep=args.sleep)
        # 单标的 endpoint 返回行中常缺 symbol 列, 循环模式下补上以便 panel 合并
        if sym and rows and isinstance(rows[0], dict) and "symbol" not in rows[0]:
            for r in rows:
                r["symbol"] = sym
        all_rows.extend(rows)
        if sym:
            print(f"[fmp] {sym}: {len(rows)} 行 ({i + 1}/{len(symbols)})", file=sys.stderr)
        if sym and args.sleep and i < len(symbols) - 1:
            time.sleep(args.sleep)

    if not all_rows:
        print("结果为空。检查参数拼写 / 日期范围 / symbol 是否存在 (先跑 fmp_search.py)")
        return 1

    df = flatten(all_rows)
    dedup_keys = [k.strip() for k in args.dedup_keys.split(",")] if args.dedup_keys else None

    if args.output_dir:
        write_year_partitions(df, Path(args.output_dir), args.date_col, dedup_keys)
        return 0

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        if dedup_keys:
            df = df.drop_duplicates(subset=dedup_keys, keep="last")
        if out.suffix == ".json":
            out.write_text(json.dumps(all_rows, ensure_ascii=False, indent=1), encoding="utf-8")
        elif out.suffix == ".csv":
            df.to_csv(out, index=False)
        elif out.suffix == ".parquet":
            df.to_parquet(out, index=False, compression="snappy")
        else:
            raise SystemExit(f"不支持的输出格式: {out.suffix} (用 .json/.csv/.parquet)")
        print(f"[fmp] {df.shape[0]} 行 x {df.shape[1]} 列 -> {out}")
        return 0

    # 预览模式
    print(f"shape: {df.shape[0]} 行 x {df.shape[1]} 列")
    print(f"columns: {list(df.columns)}")
    with_pd_options_show_all(df.head(args.preview))
    return 0


def with_pd_options_show_all(df) -> None:
    import pandas as pd

    with pd.option_context("display.max_columns", None, "display.width", 200):
        print(df)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(mask_key(str(e)), file=sys.stderr)
        sys.exit(1)
