#!/usr/bin/env python3
"""FactorGCL r1 特征/标签/申万二级 PIT 超图构包脚本 (SPEC v0.2.0 §4.1 / §4.3 / §5)。

职责边界 (construct/SKILL.md §4.8):
- 仅负责经 MatrixAdapter 装载 matrix、构造 2D 基础特征面板、复权 VWAP 四周期标签、
  T 日可投节点掩码、PIT 申万二级行业编码及精确滚动切分校验，输出 pack 落盘；
- 严禁包含神经网络前向、训练循环或 BaseFactor 类；严禁直读 .data/raw。

产出目录 (rounds/<round>/cache/pack/):
  feat_raw.npy    float32 [D, S, 6]  后复权 (high, open, low, close, vwap) + 复权 volume (停牌/无效置 NaN)
  labels_std.npy  float32 [D, S, 4]  4 周期 [1,5,10,20] 复权 VWAP 收益先去极值再当日截面 Z-score 再 clip ±5 (缺失 NaN)
  labels_raw.npy  float32 [D, S, 4]  4 周期 [1,5,10,20] 原始复权 VWAP 收益 (缺失 NaN, 供回测/核对)
  member.npy      bool    [D, S]     严格由 T 日收盘可见条件决定的可投图节点掩码 V_t
  sw2_code.npy    int32   [D, S]     PIT 申万二级行业整数索引 (-1 表示无行业归属 -> 全 0 行)
  first_idx.npy   int32   [S]        该股首个有效行情日下标
  meta.json       日期轴 / 股票轴 / 申万二级词表 / 切分校验 / 数据质量统计 / 代码指纹

用法 (AQH 根目录):
  PYTHONPATH=. .venv/bin/python3 factor/panyue/factorgcl_research/exploration/feature_r1.py \
      --round r1 --start 2013-09-01 --end 2023-08-31
  # 阶段二全历史构包 (涵盖 r1 + r2 全部数据, 唯一数据起点 2010-01-04, 预热 2009-09-01):
  PYTHONPATH=. .venv/bin/python3 factor/panyue/factorgcl_research/exploration/feature_r1.py \
      --round r1 --start 2009-09-01 --end 2026-12-02
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "factor/panyue/factorgcl_research"

FEATURE_NAMES = ("high", "open", "low", "close", "vwap", "volume")
HORIZONS = (1, 5, 10, 20)
SEQ_LEN = 60
FUTURE_SEQ_LEN = 20
MIN_VALID_RATIO = 0.8
MIN_LIST_TRADING_DAYS = 60
PURGE_GAP_IDX = 22  # 索引差 >= 22 -> 严格空出 21 个完整交易日 (覆盖 t+21 VWAP)

# SPEC.5.1 数据合约矩阵名
MATRICES = {
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "high": "ricequant_cn_eq_stock_quote_1d_high",
    "low": "ricequant_cn_eq_stock_quote_1d_low",
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "vwap": "ricequant_cn_eq_stock_vwap_1d_vwap",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "total_turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "st": "ricequant_cn_cs_st",
    "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
    "listed_date": "ricequant_cn_cs_basicinfo_listed_date",
    "circ_mv": "ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation",
    "all_market": "ricequant_cn_eq_stock_universe_1d_all_market_member",
    "sw2_industry": "gild_cn_eq_stock_industry_sw2_secondindustrycode",
}


def _log(msg: str) -> None:
    print(f"[factorgcl-pack {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _flat_panel(df: pd.DataFrame) -> pd.DataFrame:
    """将 MatrixAdapter 返回结果规范为唯一升序 DatetimeIndex x str columns。"""
    if isinstance(df.index, pd.MultiIndex):
        drop_levels = [n for n in df.index.names if n != "biz_date"]
        if drop_levels:
            df = df.droplevel(drop_levels)
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.columns = [str(c) for c in df.columns]
    return df


@dataclass(frozen=True)
class SplitSpec:
    """单个滚动折次的严格索引切分。"""

    name: str
    train_start_idx: int
    train_end_idx: int
    val_start_idx: int
    val_end_idx: int
    test_start_idx: int
    test_end_idx: int
    train_start: str
    train_end: str
    val_start: str
    val_end: str
    test_start: str
    test_end: str


def compute_splits(
    dates: pd.DatetimeIndex,
    mode: str,
    purge_gap_idx: int = PURGE_GAP_IDX,
) -> list[SplitSpec]:
    """按 SPEC.4.3 精确计算并硬断言 r1 (5:1:2 两折) 或 r2 (2016~2026 逐年冷启动) 切分。"""
    cal = pd.DatetimeIndex(pd.to_datetime(dates)).sort_values()
    if purge_gap_idx < max(HORIZONS) + 2:
        raise ValueError(
            f"purge_gap_idx={purge_gap_idx} 小于安全下限 {max(HORIZONS) + 2}"
        )

    def _first_ge(dt: str) -> int:
        idx = int(cal.searchsorted(pd.Timestamp(dt), side="left"))
        if idx >= len(cal):
            raise ValueError(f"日期 {dt} 超出日历末端 {cal[-1].date()}")
        return idx

    def _last_le(dt: str) -> int:
        idx = int(cal.searchsorted(pd.Timestamp(dt), side="right")) - 1
        if idx < 0:
            raise ValueError(f"日期 {dt} 早于日历起点 {cal[0].date()}")
        return idx

    specs: list[SplitSpec] = []
    if mode == "r1":
        raw_defs = [
            ("fold1", "2014-01-01", "2019-01-01", "2020-01-01", "2021-12-31"),
            ("fold2", "2016-01-01", "2021-01-01", "2022-01-01", "2023-06-30"),
        ]
    elif mode == "r2":
        raw_defs = [
            (
                f"y{y}",
                "2010-01-04",
                f"{y - 1}-01-01",
                f"{y}-01-01",
                f"{y}-12-31" if y < 2026 else str(cal[-1].date()),
            )
            for y in range(2016, 2027)
        ]
    else:
        raise ValueError(f"未知切分模式: {mode} (仅支持 r1 / r2)")

    for name, tr_s, va_s, te_s, te_e in raw_defs:
        tr_si = _first_ge(tr_s)
        va_si = _first_ge(va_s)
        te_si = _first_ge(te_s)
        te_ei = _last_le(te_e)
        tr_ei = va_si - purge_gap_idx
        va_ei = te_si - purge_gap_idx

        # 严格硬断言: 杜绝 off-by-one 泄漏
        assert tr_si >= SEQ_LEN - 1, f"{name}: 预热窗口不足 ({tr_si} < {SEQ_LEN - 1})"
        assert tr_ei > tr_si, f"{name}: 训练集为空"
        assert va_ei > va_si, f"{name}: 验证集为空"
        assert te_ei >= te_si, f"{name}: 测试集为空"
        assert va_si - tr_ei >= purge_gap_idx, f"{name}: 训-验隔离带不足"
        assert te_si - va_ei >= purge_gap_idx, f"{name}: 验-测隔离带不足"
        assert tr_ei + 21 < va_si, f"{name}: 训练集 20d 标签终点触碰验证集"
        assert va_ei + 21 < te_si, f"{name}: 验证集 20d 标签终点触碰测试集"

        specs.append(
            SplitSpec(
                name=name,
                train_start_idx=tr_si,
                train_end_idx=tr_ei,
                val_start_idx=va_si,
                val_end_idx=va_ei,
                test_start_idx=te_si,
                test_end_idx=te_ei,
                train_start=str(cal[tr_si].date()),
                train_end=str(cal[tr_ei].date()),
                val_start=str(cal[va_si].date()),
                val_end=str(cal[va_ei].date()),
                test_start=str(cal[te_si].date()),
                test_end=str(cal[te_ei].date()),
            )
        )
    return specs


def standardize_labels_cross_section(
    raw_returns: np.ndarray,
    member: np.ndarray,
    horizons: tuple[int, ...] = HORIZONS,
) -> np.ndarray:
    """按 SPEC.4.1(二) 先去极值再截面 Z-score 再兜底 clip ±5。

    只在当日可投节点 member[t] 且非 NaN 的集合上估计 MAD / 均值 / 标准差，
    严禁跨日或引入非可投股污染当日截面统计量。
    """
    d_len, s_len, h_len = raw_returns.shape
    out = np.full((d_len, s_len, h_len), np.nan, dtype=np.float32)

    for h_i, dt in enumerate(horizons):
        lo_phys, hi_phys = (-0.5, 1.0) if dt == 1 else (-0.8, 3.0)
        for t in range(d_len):
            row = raw_returns[t, :, h_i]
            valid = member[t] & np.isfinite(row)
            if valid.sum() < 2:
                continue
            vals = np.clip(row[valid].astype(np.float64), lo_phys, hi_phys)
            med = float(np.median(vals))
            mad = float(np.median(np.abs(vals - med)))
            if mad > 1e-12:
                band = 5.0 * 1.4826 * mad
                vals = np.clip(vals, med - band, med + band)
            mu = float(vals.mean())
            sd = float(vals.std(ddof=0))
            z = (vals - mu) / (sd + 1e-12)
            out[t, valid, h_i] = np.clip(z, -5.0, 5.0).astype(np.float32)
    return out


def compute_rolling_valid_mask(valid_day: np.ndarray, window: int, min_ratio: float) -> np.ndarray:
    """计算过去 window 日内有效交易日占比 >= min_ratio 的布尔矩阵 [D, S]。"""
    d_len, s_len = valid_day.shape
    csum = np.cumsum(valid_day.astype(np.int32), axis=0)
    win_cnt = csum.copy()
    win_cnt[window:] = csum[window:] - csum[:-window]
    min_cnt = int(np.ceil(window * min_ratio - 1e-9))
    ok = win_cnt >= min_cnt
    ok[: window - 1, :] = False
    return ok


def build_pack(
    round_name: str,
    start: str,
    end: str,
    max_symbols: int | None = None,
    output_dir: Path | None = None,
) -> Path:
    """从 MatrixAdapter 装载数据并构建 FactorGCL 2D 常驻训练包。"""
    t0 = time.time()
    adapter = MatrixAdapter()

    _log(f"加载日历锚 close ({start} ~ {end})...")
    close_df = _flat_panel(adapter.get_matrix(MATRICES["close"], start=start, end=end))
    cal = pd.DatetimeIndex(close_df.index)
    all_market_df = _flat_panel(
        adapter.get_matrix(MATRICES["all_market"], start=start, end=end)
    ).reindex(index=cal)

    # 股票轴: 取区间内曾出现在全市场成员中且在 close 中存在的股票并升序排列
    active_syms = sorted(
        set(all_market_df.columns[(all_market_df == 1).any(axis=0)])
        & set(close_df.columns)
    )
    if max_symbols is not None:
        active_syms = active_syms[:max_symbols]
    d_len, s_len = len(cal), len(active_syms)
    _log(f"日历={d_len} 日 ({cal[0].date()} ~ {cal[-1].date()}), 股票={s_len} 只")

    def _load_aligned(key: str) -> np.ndarray:
        df = _flat_panel(adapter.get_matrix(MATRICES[key], start=start, end=end))
        return df.reindex(index=cal, columns=active_syms).to_numpy(dtype=np.float64)

    _log("加载 OHLCV + VWAP + adj_factor + turnover + circ_mv + ST + suspended...")
    open_raw = _load_aligned("open")
    high_raw = _load_aligned("high")
    low_raw = _load_aligned("low")
    close_raw = close_df.reindex(index=cal, columns=active_syms).to_numpy(dtype=np.float64)
    vwap_raw = _load_aligned("vwap")
    vol_raw = _load_aligned("volume")
    turnover = _load_aligned("total_turnover")
    adj_raw = _load_aligned("adj_factor")
    circ_mv = _load_aligned("circ_mv")
    st_arr = _load_aligned("st")
    susp_arr = _load_aligned("suspended")
    all_mkt_arr = (
        all_market_df.reindex(index=cal, columns=active_syms).to_numpy(dtype=np.float64)
        == 1.0
    )

    # adj_factor 沿时间轴做前向 as-of 填充 (历史累积复权因子, 无前视)
    adj_df = pd.DataFrame(adj_raw, index=cal, columns=active_syms).ffill()
    adj = adj_df.to_numpy(dtype=np.float64)

    # 停牌判定: 稀疏 OTV, 1.0 = 停牌, NaN = 非停牌 (SPEC.5.1/5.2)
    is_suspended = np.isfinite(susp_arr) & (susp_arr == 1.0)
    is_st = np.isfinite(st_arr) & (st_arr == 1.0)

    # 上市日期静态表 -> 逐日已上市交易日数 (>= 60 交易日门槛)
    listed_df = adapter.get_matrix(MATRICES["listed_date"])
    listed_s = pd.to_datetime(listed_df.iloc[0], errors="coerce").reindex(active_syms)
    cal_ns = cal.asi8
    listed_ns = listed_s.to_numpy(dtype="datetime64[ns]").astype("int64")
    # 对每只股票找首个 >= listed_date 的交易日下标
    listed_idx = np.searchsorted(cal_ns, listed_ns, side="left")
    # NaT 在 int64 为最小负数, 设为极大值防止误放行
    listed_idx = np.where(listed_s.isna().to_numpy(), d_len + 9999, listed_idx)
    day_idx_col = np.arange(d_len, dtype=np.int64)[:, None]
    # 已上市满 MIN_LIST_TRADING_DAYS 个交易日
    listed_ok = (day_idx_col - listed_idx[None, :]) >= MIN_LIST_TRADING_DAYS

    # 后复权价格与复权成交量 (停牌或无效交易日置 NaN, 严禁给 vwap_adj 填 0!)
    valid_px = (
        (~is_suspended)
        & np.isfinite(close_raw) & (close_raw > 0)
        & np.isfinite(adj) & (adj > 0)
        & np.isfinite(vol_raw) & (vol_raw > 0)
        & np.isfinite(turnover) & (turnover > 0)
    )
    high_adj = np.where(valid_px, high_raw * adj, np.nan)
    open_adj = np.where(valid_px, open_raw * adj, np.nan)
    low_adj = np.where(valid_px, low_raw * adj, np.nan)
    close_adj = np.where(valid_px, close_raw * adj, np.nan)
    vwap_adj = np.where(valid_px & np.isfinite(vwap_raw) & (vwap_raw > 0), vwap_raw * adj, np.nan)
    vol_adj = np.where(valid_px, vol_raw / adj, np.nan)

    # 6 通道顺序严格对齐 SPEC.3 / SPEC.4.1: (high, open, low, close, vwap, volume)
    feat_raw = np.stack(
        [high_adj, open_adj, low_adj, close_adj, vwap_adj, vol_adj], axis=-1
    ).astype(np.float32)

    # 当日历史窗口有效交易日占比 >= 0.8 (以 6 通道均有限为有效日)
    day_feat_valid = np.isfinite(feat_raw).all(axis=-1)
    hist_ratio_ok = compute_rolling_valid_mask(day_feat_valid, SEQ_LEN, MIN_VALID_RATIO)

    # 严格仅由 T 日收盘可见信息决定的图节点集合 V_t (绝不看未来 x' 或未来标签!)
    member = (
        all_mkt_arr
        & (~is_st)
        & (~is_suspended)
        & np.isfinite(turnover) & (turnover > 0)
        & np.isfinite(circ_mv) & (circ_mv > 0)
        & listed_ok
        & day_feat_valid
        & hist_ratio_ok
    )

    # 每只股票首个有效行情日下标
    has_any = day_feat_valid.any(axis=0)
    first_idx = np.where(has_any, day_feat_valid.argmax(axis=0), d_len).astype(np.int32)

    # 多周期复权 VWAP 原始远期收益 (完整日历 shift, 缺失严格保留 NaN)
    _log("计算 1/5/10/20 日复权 VWAP 远期收益与当日截面标准化标签...")
    labels_raw = np.full((d_len, s_len, len(HORIZONS)), np.nan, dtype=np.float32)
    for h_i, dt in enumerate(HORIZONS):
        end_offset = dt + 1
        if d_len > end_offset:
            v_entry = vwap_adj[1 : d_len - dt]         # t + 1
            v_exit = vwap_adj[end_offset:d_len]        # t + dt + 1
            ok = np.isfinite(v_entry) & (v_entry > 0) & np.isfinite(v_exit) & (v_exit > 0)
            ret = np.full_like(v_entry, np.nan, dtype=np.float64)
            ret[ok] = (v_exit[ok] - v_entry[ok]) / v_entry[ok]
            labels_raw[: d_len - end_offset, :, h_i] = ret.astype(np.float32)

    labels_std = standardize_labels_cross_section(labels_raw, member, HORIZONS)

    # 申万二级 PIT 行业状态面板 (行级 as-of 展开, 严禁列级 ffill!)
    _log("经 load_state_panel 行级 as-of 展开申万二级 PIT 行业矩阵...")
    sw2_df = adapter.load_state_panel(
        MATRICES["sw2_industry"], calendar=cal
    ).reindex(index=cal, columns=active_syms)
    sw2_vals = sw2_df.to_numpy(dtype=object)
    # 规范为字符串编码词表 (-1 表示无行业归属 -> 全 0 行)
    sw2_code = np.full((d_len, s_len), -1, dtype=np.int32)
    vocab_map: dict[str, int] = {}
    for t in range(d_len):
        row = sw2_vals[t]
        for s in range(s_len):
            val = row[s]
            if val is None or (isinstance(val, float) and np.isnan(val)):
                continue
            if pd.isna(val):
                continue
            code_str = str(int(val)) if isinstance(val, (int, np.integer, float, np.floating)) and float(val).is_integer() else str(val).strip()
            if not code_str or code_str.lower() == "nan":
                continue
            idx_v = vocab_map.get(code_str)
            if idx_v is None:
                idx_v = len(vocab_map)
                vocab_map[code_str] = idx_v
            sw2_code[t, s] = idx_v
    sw2_vocab = [k for k, _ in sorted(vocab_map.items(), key=lambda kv: kv[1])]

    # 输出落盘 (原子写 meta.json)
    pack_dir = output_dir or (PROJECT / "rounds" / round_name / "cache" / "pack")
    pack_dir.mkdir(parents=True, exist_ok=True)
    np.save(pack_dir / "feat_raw.npy", feat_raw)
    np.save(pack_dir / "labels_std.npy", labels_std)
    np.save(pack_dir / "labels_raw.npy", labels_raw)
    np.save(pack_dir / "member.npy", member)
    np.save(pack_dir / "sw2_code.npy", sw2_code)
    np.save(pack_dir / "first_idx.npy", first_idx)

    # 切分预检 (按日期覆盖范围自动校验 r1 / r2)
    splits_meta: dict[str, list[dict]] = {}
    if cal[0] <= pd.Timestamp("2013-10-01") and cal[-1] >= pd.Timestamp("2023-06-30"):
        splits_meta["r1"] = [asdict(sp) for sp in compute_splits(cal, "r1")]
    if cal[0] <= pd.Timestamp("2009-10-01") and cal[-1] >= pd.Timestamp("2026-12-01"):
        splits_meta["r2"] = [asdict(sp) for sp in compute_splits(cal, "r2")]

    # 数据质量统计
    daily_member_cnt = member.sum(axis=1)
    sw2_cov = (sw2_code[member] >= 0).mean() if member.any() else 0.0
    label_cov = {
        f"{dt}d": float(np.isfinite(labels_std[:, :, i][member]).mean()) if member.any() else 0.0
        for i, dt in enumerate(HORIZONS)
    }

    here = Path(__file__).resolve()
    meta = {
        "round": round_name,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "start": str(cal[0].date()),
        "end": str(cal[-1].date()),
        "n_days": d_len,
        "n_symbols": s_len,
        "n_features": len(FEATURE_NAMES),
        "n_labels": len(HORIZONS),
        "feature_names": list(FEATURE_NAMES),
        "horizons": list(HORIZONS),
        "seq_len": SEQ_LEN,
        "future_seq_len": FUTURE_SEQ_LEN,
        "min_valid_ratio": MIN_VALID_RATIO,
        "min_list_trading_days": MIN_LIST_TRADING_DAYS,
        "purge_gap_idx": PURGE_GAP_IDX,
        "dates": [str(d.date()) for d in cal],
        "symbols": active_syms,
        "sw2_vocab": sw2_vocab,
        "source_matrices": MATRICES,
        "splits": splits_meta,
        "data_stats": {
            "member_days_nonzero": int((daily_member_cnt > 0).sum()),
            "member_median_after_warmup": int(np.median(daily_member_cnt[SEQ_LEN:])) if d_len > SEQ_LEN else 0,
            "member_min_2020_plus": int(daily_member_cnt[cal >= "2020-01-01"].min()) if (cal >= "2020-01-01").any() else 0,
            "sw2_coverage_in_member": round(float(sw2_cov), 6),
            "label_coverage_in_member": {k: round(v, 6) for k, v in label_cov.items()},
        },
        "code_sha256": {
            here.name: _sha256_file(here),
        },
        "files_sha256": {
            fn: _sha256_file(pack_dir / fn)
            for fn in (
                "feat_raw.npy",
                "labels_std.npy",
                "labels_raw.npy",
                "member.npy",
                "sw2_code.npy",
                "first_idx.npy",
            )
        },
    }
    tmp_meta = pack_dir / "meta.json.tmp"
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_meta, pack_dir / "meta.json")

    elapsed = time.time() - t0
    _log(
        f"构包完成 ({elapsed:.1f}s) -> {pack_dir} | "
        f"member中位数={meta['data_stats']['member_median_after_warmup']} | "
        f"sw2覆盖={sw2_cov:.4f} | 20d标签覆盖={label_cov['20d']:.4f}"
    )
    return pack_dir


def main() -> None:
    ap = argparse.ArgumentParser(description="构建 FactorGCL r1/r2 2D 常驻训练包")
    ap.add_argument("--round", default="r1", help="轮次目录名 (默认 r1)")
    ap.add_argument("--start", default="2009-09-01", help="数据起点 (含 60 日预热)")
    ap.add_argument("--end", default="2026-12-02", help="数据终点")
    ap.add_argument("--max-symbols", type=int, default=None, help="冒烟用限制股票数")
    ap.add_argument("--output-dir", type=Path, default=None, help="自定义输出目录")
    args = ap.parse_args()
    build_pack(
        round_name=args.round,
        start=args.start,
        end=args.end,
        max_symbols=args.max_symbols,
        output_dir=args.output_dir,
    )


if __name__ == "__main__":
    main()
