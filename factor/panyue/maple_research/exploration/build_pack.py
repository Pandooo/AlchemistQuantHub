"""MAPLE 训练包 (SPEC.4.1 (一)(二), SPEC.5.1): 本机经 MatrixAdapter 读行情与沪深300 成分, 输出 rounds/<轮次>/cache/pack/。

产物 (日期 D × 股票 N, 股票 = 2008-01-01 起曾入沪深300 的全部股票):
  feat.npy   float32 [D, N, 8]  当日特征: 开高低收量各自 20 日滚动标准化 + 5/10/20 日均线偏离 (只在该股有行情的日子上滚动)
  valid.npy  bool    [D, N]     可作样本: 当日沪深300 成分 且 t−19..t 共 20 天特征全部有值 (含 t 日未停牌)
  label.npy  float32 [D, N]     C_{t+5}/C_t − 1 (后复权收盘; t+5 停牌则缺失)
  ret1.npy   float32 [D, N]     C_{t+1}/C_t − 1 (原文口径组合评估用)
  member.npy bool    [D, N]     当日沪深300 成分 (聚源, 按生效日)
  meta.json                     日期、股票、特征名、来源 matrix、代码指纹
用法 (AQH 根目录): .venv/bin/python3 factor/panyue/maple_research/exploration/build_pack.py [--round r1] [--max-symbols 40]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[2]
sys.path.insert(0, str(ROOT))
from quant_core.matrix import MatrixAdapter  # noqa: E402

M = {"open": "ricequant_cn_eq_stock_quote_1d_open", "high": "ricequant_cn_eq_stock_quote_1d_high",
     "low": "ricequant_cn_eq_stock_quote_1d_low", "close": "ricequant_cn_eq_stock_quote_1d_close",
     "volume": "ricequant_cn_eq_stock_quote_1d_volume", "adj": "ricequant_cn_eq_stock_quote_1d_adj_factor",
     "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
     "member": "gild_cn_eq_stock_universe_1d_hs300_member"}
FEATURES = ["z_open", "z_high", "z_low", "z_close", "z_volume", "ma5_dev", "ma10_dev", "ma20_dev"]
SEQ_LEN, Z_WIN, MA_WINS, H = 20, 20, (5, 10, 20), 5
START, FIT_START, END = "2007-06-01", "2008-01-01", "2026-08-17"


def _log(msg: str) -> None:
    print(f"[pack {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _flat(m: pd.DataFrame) -> pd.DataFrame:
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel([n for n in m.index.names if n != "biz_date"])
    m.index = pd.to_datetime(m.index)
    m = m[~m.index.duplicated(keep="last")].sort_index()
    m.columns = [str(c) for c in m.columns]
    return m


def _observed_rolling(df: pd.DataFrame, fn) -> pd.DataFrame:
    """逐股只在有值的日子上滚动 (停牌日跳过, 结果在停牌日为空)。fn(压缩后的序列) → 同索引序列。"""
    out = {}
    for c in df.columns:
        s = df[c].dropna()
        out[c] = fn(s) if len(s) else s
    return pd.DataFrame(out, columns=df.columns).reindex(df.index)


def build_features(o, h, l, c, v):
    """输入后复权 O/H/L/C 与复权成交量 [日期 × 股票] (停牌为空) → {特征名: DataFrame}。"""
    f = {}
    for name, x in (("z_open", o), ("z_high", h), ("z_low", l), ("z_close", c), ("z_volume", v)):
        f[name] = _observed_rolling(x, lambda s: (s - s.rolling(Z_WIN, min_periods=Z_WIN).mean())
                                    / (s.rolling(Z_WIN, min_periods=Z_WIN).std() + 1e-8))
    for k in MA_WINS:
        f[f"ma{k}_dev"] = _observed_rolling(c, lambda s, k=k: s.rolling(k, min_periods=k).mean() / s - 1)
    return f


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--max-symbols", type=int, default=0, help="冒烟用: 只取前 N 只")
    ap.add_argument("--end", default=END)
    a = ap.parse_args(argv)
    out = PROJECT / "rounds" / a.round / "cache" / "pack"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ad = MatrixAdapter(str(ROOT / ".data" / "matrix"))
    raw = {k: _flat(ad.get_matrix(v)) for k, v in M.items()}
    _log(f"matrix 载入 {time.time() - t0:.0f}s: " + ", ".join(f"{k}{raw[k].shape}" for k in raw))

    cal = raw["close"].index
    dates = cal[(cal >= START) & (cal <= a.end)]
    lab_dates = cal[cal >= START][: len(dates) + H + 1]                  # 标签需要 t+5, 向后多取几天行情
    member = raw["member"].reindex(dates).fillna(0) > 0.5
    symbols = sorted(member.columns[member.loc[dates >= FIT_START].any(axis=0)])
    if a.max_symbols:
        symbols = symbols[: a.max_symbols]
    member = member.reindex(columns=symbols, fill_value=False)
    _log(f"日期 {len(dates)} ({dates[0].date()}~{dates[-1].date()}), 股票 {len(symbols)}, "
         f"每日成分中位数 {int(member.loc[dates >= FIT_START].sum(1).median())}")

    def grid(k, idx=lab_dates):
        return raw[k].reindex(index=idx, columns=symbols).astype("float64")

    adj = grid("adj").ffill()
    vol = grid("volume")
    halt = grid("suspended").fillna(0).gt(0.5) | ~(vol > 0)               # 停牌或无成交 → 当日行情置空
    px = {k: grid(k).mask(halt) * adj for k in ("open", "high", "low", "close")}
    v_adj = (vol / adj).mask(halt)
    feats = build_features(px["open"], px["high"], px["low"], px["close"], v_adj)
    feat = np.stack([feats[n].reindex(dates).to_numpy(np.float32) for n in FEATURES], -1)   # [D, N, 8]
    row_ok = np.isfinite(feat).all(-1)
    win_ok = (pd.DataFrame(row_ok).rolling(SEQ_LEN, min_periods=SEQ_LEN).sum() == SEQ_LEN).to_numpy()
    valid = member.to_numpy() & win_ok
    close = px["close"]
    label = (close.shift(-H) / close - 1).reindex(dates).to_numpy(np.float32)
    ret1 = (close.shift(-1) / close - 1).reindex(dates).to_numpy(np.float32)
    feat = np.nan_to_num(feat, nan=0.0)                                   # 无效位置不会被取用

    for name, arr in (("feat", feat), ("valid", valid), ("label", label), ("ret1", ret1), ("member", member.to_numpy())):
        tmp = out / f"{name}.tmp.npy"
        np.save(tmp, arr)
        tmp.replace(out / f"{name}.npy")
    fit = dates >= FIT_START
    zmax = float(np.abs(feat[..., :5][valid]).max()) if valid.any() else float("nan")
    meta = {"dates": [str(d.date()) for d in dates], "symbols": symbols, "features": FEATURES,
            "seq_len": SEQ_LEN, "label_horizon": H, "matrices": M, "start": START, "end": a.end,
            "max_symbols": a.max_symbols, "code_sha": _sha(Path(__file__)),
            "stats": {"valid_per_day_median": int(np.median(valid[fit].sum(1))),
                      "member_per_day_median": int(np.median(member.to_numpy()[fit].sum(1))),
                      "label_finite_in_valid": float(np.isfinite(label[valid]).mean()),
                      "zscore_abs_max": zmax}}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    _log(f"完成 {time.time() - t0:.0f}s → {out}; 样本股/日中位数 {meta['stats']['valid_per_day_median']} "
         f"(成分 {meta['stats']['member_per_day_median']}), 标签可得 {meta['stats']['label_finite_in_valid']:.4f}, "
         f"标准化特征绝对值最大 {zmax:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
