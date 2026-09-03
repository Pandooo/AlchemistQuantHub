"""Build r9 RESTRICTED AI-factor panel (monthly or weekly).

r9 因子池 = 43 个 internal_ai 槽位 (slot key 保留 internal 名); 其中 12 个按
替换名单换 *数据源* 为外部 remote 版 (内部 AI 因子被外部因子替换的存量更新)。
用户确认保留 43 槽位含 2 对塌缩重复 (V4/V4_HY → remote_hy_scores_v4,
V4_STYLE/V4_STYLE_HY → remote_hy_scores_v4_style)。

与 _build_r8_panel.py 同款 ETL (period-end 截面采样 → 每 slot 一 parquet),
唯一差异: factor_paths 由固定 43-slot 白名单 + 替换映射生成, 输出到 rounds/r9。
slot key 用 internal 名 → strategy.py 消费时 fkey 即 internal 名, 数据已是替换后。

Usage: python _build_r9_panel.py [M|W]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

RESULT_DIR = PROJECT_ROOT / ".data" / "factor" / "result"
ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r9"

# AI 池起点早于回测起点, 给 LB=12 留足回看 (2020-01 首信号需 ~2019 月度收益)
MIN_START = pd.Timestamp("2018-01-01")
MAX_END = pd.Timestamp("2026-12-31")

# ── 43 个 internal_ai 槽位 (slot key, 全部带 other/ 前缀) ──
_INTERNAL_AI = [
    "internal_ai_agru_dailyquote_public", "internal_ai_attn_public",
    "internal_ai_deep_gru", "internal_ai_deep_gru_10d", "internal_ai_deep_gru_20d",
    "internal_ai_deep_gru_only_day", "internal_ai_dl_1_public",
    "internal_ai_factorgcl_public", "internal_ai_factorvae_new_public",
    "internal_ai_factorvae_public", "internal_ai_fimage_public",
    "internal_ai_ftrans9_public", "internal_ai_gru_beta", "internal_ai_gru_beta_20d",
    "internal_ai_gru_growth", "internal_ai_gru_highdiv_20d", "internal_ai_gru_pb",
    "internal_ai_gru_roe", "internal_ai_gru_roe_20d", "internal_ai_hist_public",
    "internal_ai_mamba_10", "internal_ai_mdd_gru", "internal_ai_rnncombbeta",
    "internal_ai_rnncombhs300sz50_public", "internal_ai_rnncombzz500zz1000_public",
    "internal_ai_rnnfund_beta_public", "internal_ai_rnnfund_momentum",
    "internal_ai_rnnfund_public", "internal_ai_rnnfund_t20_public",
    "internal_ai_rnnfundbeta_public", "internal_ai_scores_citic1_hy_public",
    "internal_ai_scores_v0_hy_public", "internal_ai_scores_v0_public",
    "internal_ai_scores_v1_public", "internal_ai_scores_v2_hy_public",
    "internal_ai_scores_v2_public", "internal_ai_scores_v3_hy_public",
    "internal_ai_scores_v3_public", "internal_ai_scores_v4_hy_public",
    "internal_ai_scores_v4_public", "internal_ai_scores_v4_style_hy_public",
    "internal_ai_scores_v4_style_public", "internal_ai_tra_public",
]
assert len(_INTERNAL_AI) == 43, f"expect 43 slots, got {len(_INTERNAL_AI)}"

# ── 12 个替换: slot key → 数据源 (V4/V4_STYLE 各 2 槽塌缩同源) ──
_REPLACE = {
    "internal_ai_scores_v0_hy_public": "remote_hy_scores_v0",
    "internal_ai_scores_v2_hy_public": "remote_hy_scores_v2",
    "internal_ai_scores_v3_hy_public": "remote_hy_scores_v3",
    "internal_ai_scores_v4_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_hy_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_style_public": "remote_hy_scores_v4_style",
    "internal_ai_scores_v4_style_hy_public": "remote_hy_scores_v4_style",
    "internal_ai_factorgcl_public": "remote_df_factorgcl",
    "internal_ai_factorvae_public": "remote_df_factorvae",
    "internal_ai_factorvae_new_public": "remote_df_factorvae_new",
    "internal_ai_hist_public": "remote_df_hist",
    "internal_ai_tra_public": "remote_df_tra",
}


def _r9_slots() -> list[tuple[str, Path]]:
    """Return [(slot_key, source_score_path)] for the 43 r9 slots."""
    out = []
    for slot in _INTERNAL_AI:
        src_name = _REPLACE.get(slot, slot)
        src = RESULT_DIR / "other" / src_name / "score.parquet"
        out.append((f"other/{slot}", src))
    return out


def _get_period_ends(close_path: Path, freq: str = "M") -> pd.DatetimeIndex:
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(close_path)
    col0 = pf.schema.names[0]
    close = pd.read_parquet(close_path, columns=[col0])
    idx = close.index
    if isinstance(idx, pd.MultiIndex):
        idx = idx.get_level_values(-1)
    idx = pd.DatetimeIndex(idx)
    pe = idx.to_series().groupby(idx.to_period(freq)).transform("max")
    return pd.DatetimeIndex(sorted(set(pe.values)))


def build_panel(freq: str = "M"):
    out_sub = "panel" if freq == "M" else "panel_weekly"
    out_dir = ROUND_DIR / "results" / out_sub / "factors"
    period_name = "month" if freq == "M" else "week"
    min_avail = 12 if freq == "M" else 50

    close_path = PROJECT_ROOT / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close_adj.parquet"
    if not close_path.exists():
        close_path = PROJECT_ROOT / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close.parquet"

    print(f"Loading {period_name}-end dates from close matrix (freq={freq})...")
    period_ends = _get_period_ends(close_path, freq)
    period_ends = period_ends[(period_ends >= MIN_START) & (period_ends <= MAX_END)]
    print(f"  {len(period_ends)} {period_name}-end dates: "
          f"{period_ends[0].date()} ~ {period_ends[-1].date()}")

    slots = _r9_slots()
    print(f"r9 pool: {len(slots)} slots (12 replaced → remote source)")

    out_dir.mkdir(parents=True, exist_ok=True)

    loaded = skipped = 0
    factor_keys: list[str] = []
    inert: list[str] = []
    t0 = time.time()

    for slot_key, fpath in slots:
        try:
            if not fpath.exists():
                print(f"  WARN: missing source {fpath}")
                skipped += 1
                continue
            df = pd.read_parquet(fpath)
            if isinstance(df.index, pd.MultiIndex):
                df = df.droplevel(0)
            df.index = pd.DatetimeIndex(df.index)

            avail = df.index.intersection(period_ends)
            if len(avail) < min_avail:
                skipped += 1
                inert.append(f"{slot_key} (avail={len(avail)}<{min_avail})")
                print(f"  SKIP {slot_key}: only {len(avail)} {period_name}-ends")
                continue

            sampled = df.loc[avail].astype(np.float32)
            key = slot_key.replace("/", "__")
            sampled.to_parquet(out_dir / f"{key}.parquet")
            factor_keys.append(slot_key)
            loaded += 1
        except Exception as e:
            skipped += 1
            print(f"  WARN: {slot_key}: {e}")

    meta_path = out_dir.parent / "factor_list.json"
    with open(meta_path, "w") as f:
        json.dump({"factors": factor_keys, "count": loaded,
                   "period_ends": len(period_ends), "freq": freq,
                   "month_ends": len(period_ends),
                   "inert_skipped": inert,
                   "pool": "r9_restricted_ai_43slots",
                   "replace_map": _REPLACE}, f, indent=2, ensure_ascii=False)

    elapsed = time.time() - t0
    total_mb = sum(p.stat().st_size for p in out_dir.glob("*.parquet")) / 1024 / 1024
    print(f"\nDone: {loaded} slots loaded, {skipped} skipped in {elapsed:.0f}s")
    if inert:
        print(f"Inert/skipped slots: {inert}")
    print(f"Output: {out_dir} ({total_mb:.1f} MB total)")


if __name__ == "__main__":
    freq = sys.argv[1] if len(sys.argv) > 1 else "M"
    build_panel(freq)
