"""
Re-pull RQ performance_forecast (预告) and current_performance (快报) with
rolling-date PIT strategy.

The RQ APIs are PIT-based: calling with info_date=X returns the LATEST
forecast/express as of X per stock. To get all historical records we query
at monthly intervals and deduplicate.

Usage:
    .venv/bin/python3 scripts/repull_rq_forecast_express.py forecast
    .venv/bin/python3 scripts/repull_rq_forecast_express.py express
    .venv/bin/python3 scripts/repull_rq_forecast_express.py both
"""
import sys, json, time, warnings
from pathlib import Path
from datetime import datetime

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(line_buffering=True)

import yaml
import numpy as np
import pandas as pd
import rqdatac

PROJECT_ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

RAW_ROOT = PROJECT_ROOT / ".data" / "raw" / "ricequant"
PROGRESS_DIR = RAW_ROOT / ".progress"
PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

BATCH_SIZE = 500
START_YEAR = 2005
END_YEAR = 2026


def init_rq():
    cfg = yaml.safe_load(open(PROJECT_ROOT / "config" / "settings.yaml"))
    key = cfg["data_sources"]["ricequant"]["license_key"]
    rqdatac.init("license", key)


def get_all_codes():
    df = rqdatac.all_instruments(type="CS")
    return sorted(df["order_book_id"].tolist())


def normalize_code(code):
    if ".XSHE" in str(code):
        return str(code).replace(".XSHE", ".SZ")
    if ".XSHG" in str(code):
        return str(code).replace(".XSHG", ".SH")
    return str(code)


def build_date_grid(start_year, end_year):
    dates = []
    for y in range(start_year, end_year + 1):
        for m in range(1, 13):
            d = f"{y}-{m:02d}-15"
            if pd.Timestamp(d) <= pd.Timestamp("today"):
                dates.append(d)
    return dates


def chunk_list(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i : i + n]


def load_progress(name):
    p = PROGRESS_DIR / f"repull_{name}.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"completed_dates": [], "total_rows": 0}


def save_progress(name, progress):
    p = PROGRESS_DIR / f"repull_{name}.json"
    p.write_text(json.dumps(progress, indent=2, default=str))


def pull_forecast(codes, date_grid, progress):
    dataset = "cn_cs_forecast"
    out_dir = RAW_ROOT / dataset
    out_dir.mkdir(parents=True, exist_ok=True)

    completed = set(progress["completed_dates"])
    remaining = [d for d in date_grid if d not in completed]
    print(f"[forecast] {len(remaining)} dates remaining out of {len(date_grid)}")

    all_rows = []
    for di, qdate in enumerate(remaining):
        t0 = time.time()
        date_rows = []
        for batch in chunk_list(codes, BATCH_SIZE):
            try:
                df = rqdatac.performance_forecast(batch, info_date=qdate)
                if df is not None and not df.empty:
                    df = df.reset_index()
                    date_rows.append(df)
            except Exception as e:
                if "quota" in str(e).lower() or "limit" in str(e).lower():
                    print(f"  [QUOTA] {e} — stopping")
                    return all_rows
                print(f"  [WARN] batch error at {qdate}: {e}")

        n_rows = sum(len(d) for d in date_rows)
        elapsed = time.time() - t0
        print(f"  [{di+1}/{len(remaining)}] {qdate}: {n_rows} rows ({elapsed:.1f}s)")

        if date_rows:
            all_rows.extend(date_rows)

        progress["completed_dates"].append(qdate)

        if (di + 1) % 12 == 0 or di == len(remaining) - 1:
            flush_forecast(all_rows, out_dir)
            progress["total_rows"] += sum(len(d) for d in all_rows)
            save_progress("forecast", progress)
            all_rows = []

    return []


def flush_forecast(dfs, out_dir):
    if not dfs:
        return
    combined = pd.concat(dfs, ignore_index=True)
    if "order_book_id" in combined.columns:
        combined["secu_code"] = combined["order_book_id"].map(normalize_code)
        combined.drop(columns=["order_book_id"], inplace=True, errors="ignore")

    combined["info_date"] = pd.to_datetime(combined["info_date"])
    combined["end_date"] = pd.to_datetime(combined["end_date"])
    combined.drop_duplicates(subset=["secu_code", "info_date", "end_date"], keep="last", inplace=True)

    for year, grp in combined.groupby(combined["info_date"].dt.year):
        pf = out_dir / f"{year}.parquet"
        if pf.exists():
            existing = pd.read_parquet(pf)
            existing["info_date"] = pd.to_datetime(existing["info_date"])
            existing["end_date"] = pd.to_datetime(existing["end_date"])
            merged = pd.concat([existing, grp], ignore_index=True)
            merged.drop_duplicates(subset=["secu_code", "info_date", "end_date"], keep="last", inplace=True)
        else:
            merged = grp
        merged.sort_values(["secu_code", "info_date", "end_date"], inplace=True)
        merged.to_parquet(pf, index=False)
    print(f"  [FLUSH] {len(combined)} unique rows written")


def pull_express(codes, date_grid, progress):
    dataset = "cn_cs_performance"
    out_dir = RAW_ROOT / dataset
    out_dir.mkdir(parents=True, exist_ok=True)

    completed = set(progress["completed_dates"])
    remaining = [d for d in date_grid if d not in completed]
    print(f"[express] {len(remaining)} dates remaining out of {len(date_grid)}")

    all_rows = []
    for di, qdate in enumerate(remaining):
        t0 = time.time()
        date_rows = []
        for batch in chunk_list(codes, BATCH_SIZE):
            try:
                df = rqdatac.current_performance(batch, info_date=qdate)
                if df is not None and not df.empty:
                    df = df.reset_index()
                    date_rows.append(df)
            except Exception as e:
                if "quota" in str(e).lower() or "limit" in str(e).lower():
                    print(f"  [QUOTA] {e} — stopping")
                    return all_rows
                print(f"  [WARN] batch error at {qdate}: {e}")

        n_rows = sum(len(d) for d in date_rows)
        elapsed = time.time() - t0
        print(f"  [{di+1}/{len(remaining)}] {qdate}: {n_rows} rows ({elapsed:.1f}s)")

        if date_rows:
            all_rows.extend(date_rows)

        progress["completed_dates"].append(qdate)

        if (di + 1) % 12 == 0 or di == len(remaining) - 1:
            flush_express(all_rows, out_dir)
            progress["total_rows"] += sum(len(d) for d in all_rows)
            save_progress("express", progress)
            all_rows = []

    return []


def flush_express(dfs, out_dir):
    if not dfs:
        return
    combined = pd.concat(dfs, ignore_index=True)
    if "order_book_id" in combined.columns:
        combined["secu_code"] = combined["order_book_id"].map(normalize_code)
        combined.drop(columns=["order_book_id"], inplace=True, errors="ignore")

    combined["info_date"] = pd.to_datetime(combined["info_date"])
    combined["end_date"] = pd.to_datetime(combined["end_date"])
    combined.drop_duplicates(subset=["secu_code", "info_date", "end_date"], keep="last", inplace=True)

    for year, grp in combined.groupby(combined["info_date"].dt.year):
        pf = out_dir / f"{year}.parquet"
        if pf.exists():
            existing = pd.read_parquet(pf)
            existing["info_date"] = pd.to_datetime(existing["info_date"])
            existing["end_date"] = pd.to_datetime(existing["end_date"])
            merged = pd.concat([existing, grp], ignore_index=True)
            merged.drop_duplicates(subset=["secu_code", "info_date", "end_date"], keep="last", inplace=True)
        else:
            merged = grp
        merged.sort_values(["secu_code", "info_date", "end_date"], inplace=True)
        merged.to_parquet(pf, index=False)
    print(f"  [FLUSH] {len(combined)} unique rows written")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "both"
    assert mode in ("forecast", "express", "both"), f"Usage: {sys.argv[0]} forecast|express|both"

    init_rq()
    codes = get_all_codes()
    print(f"Total A-share codes: {len(codes)}")

    date_grid = build_date_grid(START_YEAR, END_YEAR)
    print(f"Date grid: {len(date_grid)} monthly points ({date_grid[0]} ~ {date_grid[-1]})")

    if mode in ("forecast", "both"):
        prog = load_progress("forecast")
        pull_forecast(codes, date_grid, prog)
        save_progress("forecast", prog)
        print()

    if mode in ("express", "both"):
        prog = load_progress("express")
        pull_express(codes, date_grid, prog)
        save_progress("express", prog)

    print("Done.")


if __name__ == "__main__":
    main()
