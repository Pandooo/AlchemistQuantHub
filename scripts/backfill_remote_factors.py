"""远程因子历史数据批量补拉脚本。

用法: nohup .venv/bin/python3 scripts/backfill_remote_factors.py <broker> &
broker: gf | zxjt | df | fz

逻辑:
  1. 扫描 raw 目录, 跳过已有足够历史的因子
  2. 从远端拉取历史数据, 与现有 raw 合并
  3. 重建 matrix (overwrite)
  4. reseed standard factor
"""
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data.pipeline.sources.remote_factor.client import RemoteFactorClient
from data.pipeline.sources.remote_factor.fetcher import build_matrix

LOG_DIR = Path("logs/runs")
LOG_DIR.mkdir(parents=True, exist_ok=True)

BROKER = sys.argv[1] if len(sys.argv) > 1 else None
if BROKER not in ("gf", "zxjt", "df", "fz"):
    print(f"Usage: python {__file__} <gf|zxjt|df|fz>")
    sys.exit(1)

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{BROKER.upper()}] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / f"backfill_{BROKER}.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

RAW_DIR = Path(".data/raw/remote_factor") / BROKER

BROKER_CFG = {
    "gf":   {"start": "20070101", "end": "20250110", "skip_before": "20150101"},
    "zxjt": {"start": "20100101", "end": "20250110", "skip_before": "20110101"},
    "df":   {"start": "20170101", "end": "20250110", "skip_before": "20190101"},
    "fz":   {"start": "20170101", "end": "20250110", "skip_before": "20180101"},
}
cfg = BROKER_CFG[BROKER]


def backfill_mysql():
    factors = sorted(
        d.name for d in RAW_DIR.iterdir()
        if d.is_dir() and (d / "score.parquet").exists()
    )
    log.info(f"开始补拉 {len(factors)} 个因子, 历史区间 {cfg['start']}~{cfg['end']}")

    done, skipped, failed = [], [], {}
    t0 = time.time()

    for i, fc in enumerate(factors):
        raw_path = RAW_DIR / fc / "score.parquet"
        try:
            old = pd.read_parquet(raw_path)
            old.index = old.index.astype(str)

            if old.index.min() < cfg["skip_before"]:
                log.info(f"[{i+1}/{len(factors)}] {fc}: 已有历史 ({old.index.min()}), 跳过")
                skipped.append(fc)
                continue

            with RemoteFactorClient(BROKER) as client:
                hist = client.fetch_factor(fc, start=cfg["start"], end=cfg["end"])

            if hist.empty:
                log.info(f"[{i+1}/{len(factors)}] {fc}: 历史段无数据, 跳过")
                skipped.append(fc)
                continue

            hist.index = hist.index.astype(str)
            merged = pd.concat([hist, old])
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
            added = len(merged) - len(old)

            if added == 0:
                log.info(f"[{i+1}/{len(factors)}] {fc}: 无新增行, 跳过")
                skipped.append(fc)
                continue

            merged.to_parquet(raw_path)
            build_matrix(BROKER, fc, overwrite=True)
            log.info(f"[{i+1}/{len(factors)}] {fc}: +{added} 行, {merged.index.min()}~{merged.index.max()} ({len(merged)} rows)")
            done.append(fc)
        except Exception as e:
            log.error(f"[{i+1}/{len(factors)}] {fc}: FAILED - {e}")
            failed[fc] = str(e)

    return done, skipped, failed, t0


def backfill_fz():
    hy_matrix = pd.read_parquet(Path(".data/matrix/remote_hy_scores_v3.parquet"))
    all_dates = sorted(hy_matrix.index.get_level_values("ann_date").unique().tolist())
    hist_dates = [d for d in all_dates if d < "20250101"]
    log.info(f"交易日历: {len(hist_dates)} 个历史交易日 ({hist_dates[0]} ~ {hist_dates[-1]})")
    del hy_matrix

    factors = sorted(
        d.name for d in RAW_DIR.iterdir()
        if d.is_dir() and (d / "score.parquet").exists()
    )
    log.info(f"开始补拉 {len(factors)} 个因子")

    done, skipped, failed = [], [], {}
    t0 = time.time()

    with RemoteFactorClient("fz") as client:
        reader = client.connect()

        for i, fc in enumerate(factors):
            raw_path = RAW_DIR / fc / "score.parquet"
            old = pd.read_parquet(raw_path)
            old.index = old.index.astype(str)

            if old.index.min() < cfg["skip_before"]:
                log.info(f"[{i+1}/{len(factors)}] {fc}: 已有历史 ({old.index.min()}), 跳过")
                skipped.append(fc)
                continue

            log.info(f"[{i+1}/{len(factors)}] {fc}: 开始拉取 ({len(hist_dates)} 天)...")
            tf = time.time()
            frames = []
            errors = 0

            for j, dt in enumerate(hist_dates):
                try:
                    data = reader.read_factor(fc, trade_date=dt)
                    if data is not None and len(data) > 0:
                        row = data.T.squeeze()
                        row.name = dt
                        frames.append(row)
                    errors = 0
                except Exception:
                    errors += 1
                    if errors > 50:
                        log.warning(f"  {fc}: 连续错误过多, 中断")
                        break

                if (j + 1) % 500 == 0:
                    log.info(f"  {fc}: {j+1}/{len(hist_dates)} 天, {len(frames)} 有效, {(time.time()-tf)/60:.1f}min")

            if not frames:
                log.info(f"[{i+1}/{len(factors)}] {fc}: 历史段无数据")
                skipped.append(fc)
                continue

            hist = pd.DataFrame(frames)
            hist.index = hist.index.astype(str)
            hist.index.name = "trade_dt"

            merged = pd.concat([hist, old])
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
            added = len(merged) - len(old)

            merged.to_parquet(raw_path)
            build_matrix("fz", fc, overwrite=True)
            log.info(f"[{i+1}/{len(factors)}] {fc}: +{added} 行, {merged.index.min()}~{merged.index.max()}, {(time.time()-tf)/60:.1f}min")
            done.append(fc)

    return done, skipped, failed, t0


if __name__ == "__main__":
    if BROKER == "fz":
        done, skipped, failed, t0 = backfill_fz()
    else:
        done, skipped, failed, t0 = backfill_mysql()

    elapsed = time.time() - t0
    log.info(f"\n=== {BROKER.upper()} 补拉完成 ({elapsed/60:.1f} min) ===")
    log.info(f"  成功: {len(done)}, 跳过: {len(skipped)}, 失败: {len(failed)}")
    if failed:
        for fc, err in failed.items():
            log.info(f"  ❌ {fc}: {err}")

    if done:
        log.info("开始 reseed standard...")
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        for fc in done:
            code = f"REMOTE_{BROKER.upper()}_{fc.upper()}"
            raw_path = RAW_DIR / fc / "score.parquet"
            try:
                pipeline.seed_factor_from_score(
                    code, source_score=raw_path,
                    source_label=f"remote_factor:{BROKER}:{fc} (backfill)",
                    force=True, update_after=False, run_backtest=False,
                )
                log.info(f"  seed {code}: done")
            except Exception as e:
                log.error(f"  seed {code}: FAILED - {e}")

    log.info("全部完成。")
