"""mamba factorvae 日频 intraday 微结构特征 matrix (owner: MAMBA_FVAE_INTRADAY, 22 产出)。

考证源 (逻辑真搬进类, 不 import 原脚本):
``factor/panyue/mamba_factorvae/exploration/build_intraday_matrix.py``
(provisional_matrix_builder, 2026-06-19 产出现存 22 个 ``.data/matrix`` 产物)。

口径: 从 ricequant 1m raw (cn_cs_quote_1m, 按年分区 ~51GB) 聚合 22 个日频
intraday 特征 (mamba_factorvae SPEC §5.1.C #1-#22); groupby(secu_code, date)
全向量化, 特征间无跨日依赖 (唯一例外 overnight_ret 由日线 open/close matrix 派生)。

装载决策 (与通用 ``ctx.load_raw`` 全目录 concat 的显式偏差):
- 1m raw 全量 ~50 亿行, 单帧 concat 内存不可行 — build 内按年文件逐块
  ``pd.read_parquet(columns=8列)`` + 季度分片聚合, 忠实原脚本
  ``_process_year_vectorized`` (年内 volume>0 过滤 → 全年 sort → 按季分块,
  分片仅为内存控制, 特征无跨日依赖故分片不改值)。dependencies 声明 raw 目录
  ``.data/raw/ricequant/cn_cs_quote_1m`` 为整体依赖 (年分块是物理分区细节)。
- overnight_ret 上游走 ``ctx.load_matrix`` (MatrixAdapter 默认 PIT 塌缩):
  已实测与原脚本直读 parquet + 取 biz_date 层逐值一致 (行情 ann==biz 单版本,
  wind code_style 出口翻译幂等, float32 保持)。原脚本在 1d matrix 缺失时
  WARN + 保持 NaN; 本类声明了 matrix 依赖, 缺失即抛错 (拓扑构建下上游必在),
  不静默降级。

成形口径: 逐特征 long → ``OTVHandler.fit`` (ann=biz=date 双 index, 去重 pivot,
sort, float32), 与原脚本完全同链 (原 ``handler.write`` 与 runner ``_build_frame``
均为裸 ``to_parquet``, 值级零改动)。

parity 结论 (2026-07-02, 同当前 raw): 2005 短窗口 (旧脚本 --years 2005-2005 vs
本类同窗口, 242 日 × 1366 股) 22/22 产出 parquet **逐字节一致** (filecmp +
assert_frame_equal(check_exact=True)); 另以现存生产 matrix (2026-06-19 全量构建)
的 2005 年切片与新产物比对 22/22 exact。全量 2005-2026 重建需数小时未做全量
逐字节, parity 级别 SAMPLED (短窗口 byte-parity + 生产切片 exact)。
"""

from __future__ import annotations

import gc
import time
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler

_RAW_1M = ".data/raw/ricequant/cn_cs_quote_1m"
_RAW_1M_COLS = (
    "secu_code",
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "total_turnover",
)
_MX_1D_OPEN = "ricequant_cn_eq_stock_quote_1d_open"
_MX_1D_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
_PREFIX = "mamba_fvae_intraday_"

# 22 特征 (顺序 = SPEC §5.1.C #1-#22, 原脚本 FEATURE_NAMES 原样)
_FEATURE_NAMES = (
    "ret_mean", "ret_std", "ret_skew", "ret_kurt",
    "rvol", "rskew",
    "vol_mean", "vol_std", "vol_morning_pct", "vol_close_pct",
    "sdvhhi", "sdvvol", "up_vol_ratio",
    "intraday_ret", "overnight_ret", "high_low_range",
    "body_pct", "upper_shadow", "lower_shadow",
    "extreme_ret_sum", "jump_count", "vwap_close_ratio",
)

_KNOWN_LIMITS = (
    "1m 转译段 (2010-2025) 有分钱级 bar 边界残差 (不影响日级聚合)",
    "2005/2006/2008 少量 RQ 1m 空返回导致个别标的缺失",
    "停牌日 volume=0 已过滤",
    "多产出类统一维护 (owner_code 类级): 22 特征一次构建同落, 单特征重建 = 全量重建 (全 1m raw 扫描, 数小时级)",
    "2026-07-02 由 factor/panyue/mamba_factorvae/exploration/build_intraday_matrix.py 迁移为 class-base, 聚合口径不变",
)


def _aggregate_chunk(df: pd.DataFrame) -> pd.DataFrame:
    """聚合一个 1m bar 分片 → (secu_code, date, 21 特征). 无跨日依赖 (原脚本原样)。

    口径要点:
    - ret_1m = 组内 close.pct_change() (每日首 bar NaN, 不跨日); inf → NaN
    - ret_skew/ret_kurt: 样本偏度/超额峰度 (pandas skew/kurt 同式), n>2 / n>3 才有值
    - rvol = sqrt(sum(ret²)); rskew = sum(ret³)/rvol^1.5 (rvol<=1e-12 → NaN)
    - vol_morning_pct: hhmm<=1130 (上午盘) 占比; vol_close_pct: hhmm>=1430 (尾盘 30min) 占比
    - sdvhhi/sdvvol: 按 bar 序 8 等分桶的 volume/total_turnover 份额平方和 (HHI, 约 30min/桶)
    - K 线形态 (body/shadow): 分母 (high-low) 为 0 → NaN
    - extreme/jump: |ret| > 3×当日 ret 样本 std
    """
    gk = ["secu_code", "date"]

    df["ret_1m"] = df.groupby(gk, sort=False)["close"].pct_change()
    df["ret_1m"] = df["ret_1m"].replace([np.inf, -np.inf], np.nan)
    df["ret2"] = df["ret_1m"] ** 2
    df["ret3"] = df["ret_1m"] ** 3
    df["abs_ret"] = df["ret_1m"].abs()
    df["_up_vol"] = np.where(df["ret_1m"] > 0, df["volume"], 0.0)

    hour = df["datetime"].dt.hour
    minute = df["datetime"].dt.minute
    hhmm = hour * 100 + minute
    df["_morning_vol"] = np.where(hhmm <= 1130, df["volume"], 0.0)
    df["_close30_vol"] = np.where(hhmm >= 1430, df["volume"], 0.0)

    agg = df.groupby(gk, sort=False).agg(
        ret_mean=("ret_1m", "mean"),
        ret_std=("ret_1m", "std"),
        ret_count=("ret_1m", "count"),
        ret2_sum=("ret2", "sum"),
        ret3_sum=("ret3", "sum"),
        vol_mean=("volume", "mean"),
        vol_std=("volume", "std"),
        vol_sum=("volume", "sum"),
        amt_sum=("total_turnover", "sum"),
        day_high=("high", "max"),
        day_low=("low", "min"),
        first_open=("open", "first"),
        last_close=("close", "last"),
        n_bars=("close", "count"),
        up_vol_total=("_up_vol", "sum"),
        morning_vol=("_morning_vol", "sum"),
        close30_vol=("_close30_vol", "sum"),
    ).reset_index()

    df = df.merge(
        agg[["secu_code", "date", "ret_mean", "ret_std"]].rename(
            columns={"ret_mean": "_grp_mean", "ret_std": "_grp_std"}
        ),
        on=gk, how="left",
    )
    df["_dev"] = df["ret_1m"] - df["_grp_mean"]
    df["_dev3"] = df["_dev"] ** 3
    df["_dev4"] = df["_dev"] ** 4

    moment_agg = df.groupby(gk, sort=False).agg(
        dev3_sum=("_dev3", "sum"),
        dev4_sum=("_dev4", "sum"),
    ).reset_index()
    agg = agg.merge(moment_agg, on=gk, how="left")

    n = agg["ret_count"]
    s = agg["ret_std"].replace(0, np.nan)
    agg["ret_skew"] = np.where(
        n > 2,
        (n / ((n - 1) * (n - 2))) * agg["dev3_sum"] / (s ** 3),
        np.nan,
    )
    agg["ret_kurt"] = np.where(
        n > 3,
        (n * (n + 1) / ((n - 1) * (n - 2) * (n - 3))) * agg["dev4_sum"] / (s ** 4)
        - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)),
        np.nan,
    )

    agg["rvol"] = np.sqrt(agg["ret2_sum"].clip(lower=0))
    agg["rskew"] = np.where(agg["rvol"] > 1e-12, agg["ret3_sum"] / (agg["rvol"] ** 1.5), np.nan)

    agg["vol_morning_pct"] = np.where(agg["vol_sum"] > 0, agg["morning_vol"] / agg["vol_sum"], np.nan)
    agg["vol_close_pct"] = np.where(agg["vol_sum"] > 0, agg["close30_vol"] / agg["vol_sum"], np.nan)
    agg["up_vol_ratio"] = np.where(agg["vol_sum"] > 0, agg["up_vol_total"] / agg["vol_sum"], np.nan)

    agg["intraday_ret"] = np.where(agg["first_open"] > 0, agg["last_close"] / agg["first_open"] - 1, np.nan)
    agg["high_low_range"] = np.where(agg["last_close"] > 0, (agg["day_high"] - agg["day_low"]) / agg["last_close"], np.nan)
    hl_safe = (agg["day_high"] - agg["day_low"]).replace(0, np.nan)
    max_oc = np.maximum(agg["first_open"], agg["last_close"])
    min_oc = np.minimum(agg["first_open"], agg["last_close"])
    agg["body_pct"] = np.abs(agg["first_open"] - agg["last_close"]) / hl_safe
    agg["upper_shadow"] = (agg["day_high"] - max_oc) / hl_safe
    agg["lower_shadow"] = (min_oc - agg["day_low"]) / hl_safe
    agg["vwap_close_ratio"] = np.where(
        (agg["vol_sum"] > 0) & (agg["last_close"] > 0),
        (agg["amt_sum"] / agg["vol_sum"]) / agg["last_close"], np.nan,
    )

    # 分时段量分布 HHI: 按 bar 序 8 等分桶 (241 bar/日 → 约 30min/桶)
    n_b = 8
    df["_rank"] = df.groupby(gk, sort=False).cumcount()
    grp_max = df.groupby(gk, sort=False)["_rank"].transform("max").clip(lower=1)
    df["_bucket"] = ((df["_rank"] * n_b) // grp_max).clip(upper=n_b - 1).astype(np.int8)

    bk = gk + ["_bucket"]
    bvol = df.groupby(bk, sort=False)["volume"].sum()
    bvol_total = bvol.groupby(level=[0, 1]).transform("sum")
    bvol_share_sq = (bvol / bvol_total.replace(0, np.nan)) ** 2
    hhi_vol = bvol_share_sq.groupby(level=[0, 1]).sum().reset_index(name="sdvhhi")
    hhi_vol.columns = ["secu_code", "date", "sdvhhi"]
    agg = agg.merge(hhi_vol, on=gk, how="left")

    bamt = df.groupby(bk, sort=False)["total_turnover"].sum()
    bamt_total = bamt.groupby(level=[0, 1]).transform("sum")
    bamt_share_sq = (bamt / bamt_total.replace(0, np.nan)) ** 2
    hhi_amt = bamt_share_sq.groupby(level=[0, 1]).sum().reset_index(name="sdvvol")
    hhi_amt.columns = ["secu_code", "date", "sdvvol"]
    agg = agg.merge(hhi_amt, on=gk, how="left")

    # 极端收益: |ret| > 3σ (σ = 当日 1m ret 样本 std)
    df["_thresh"] = df["_grp_std"] * 3
    df["_is_extreme"] = df["abs_ret"] > df["_thresh"]
    df["_extreme_abs"] = np.where(df["_is_extreme"], df["abs_ret"], 0.0)
    extreme_agg = df.groupby(gk, sort=False).agg(
        extreme_ret_sum=("_extreme_abs", "sum"),
        jump_count=("_is_extreme", "sum"),
    ).reset_index()
    agg = agg.merge(extreme_agg, on=gk, how="left")

    return agg


def _process_year_file(path: Path) -> pd.DataFrame:
    """处理一个年度 1m 分区 → (secu_code, date, 22 特征) long 表 (原脚本原样)。

    年内: volume>0 过滤 (停牌) → 全年 (secu_code, datetime) sort → 按季度分片
    聚合 (仅内存控制, 不改值) → concat; overnight_ret 先占位 NaN (年循环后由
    日线 matrix 统一回填)。
    """
    t0 = time.time()
    print(f"  读取 {path.name} ...", end="", flush=True)
    df = pd.read_parquet(path, columns=list(_RAW_1M_COLS))
    print(f" {len(df):,} 行, {time.time()-t0:.1f}s", flush=True)

    df = df[df["volume"] > 0].copy()
    if df.empty:
        return pd.DataFrame()

    df["date"] = df["datetime"].dt.normalize()
    df.sort_values(["secu_code", "datetime"], inplace=True)

    print("  向量化聚合 ...", end="", flush=True)

    quarter = df["date"].dt.quarter
    parts = []
    for q in sorted(quarter.unique()):
        dfq = df.loc[quarter == q].copy()
        parts.append(_aggregate_chunk(dfq))
        del dfq
    del df
    gc.collect()

    agg = pd.concat(parts, ignore_index=True)
    del parts
    agg["overnight_ret"] = np.nan

    out_cols = ["secu_code", "date", *_FEATURE_NAMES]
    result = agg[out_cols].copy()
    print(f" {len(result):,} 行, {result['secu_code'].nunique()} 只, {time.time()-t0:.1f}s")
    return result


def _attach_overnight(ctx, all_data: pd.DataFrame) -> pd.DataFrame:
    """overnight_ret = open_today / close_prev - 1 (日线 open/close matrix 派生)。

    上游读取走 ``ctx.load_matrix`` 默认 PIT 塌缩 (index=biz_date) — 行情 ann==biz
    单版本, 与原脚本直读 parquet 取 biz_date 层逐值一致 (float32 保持)。
    prev_close 按 1d matrix 全交易日历 shift(1), 再 reindex 到 1m 聚合的
    (date, symbol) 网格 merge 回 long 表。
    """
    open_mx = ctx.load_matrix(_MX_1D_OPEN)
    close_mx = ctx.load_matrix(_MX_1D_CLOSE)

    prev_close = close_mx.shift(1)
    overnight = (open_mx / prev_close - 1).replace([np.inf, -np.inf], np.nan)

    all_data["date"] = pd.to_datetime(all_data["date"])
    dates_needed = all_data["date"].unique()
    syms_needed = all_data["secu_code"].unique()

    overnight_sub = overnight.reindex(index=dates_needed, columns=syms_needed)
    olong = overnight_sub.stack(future_stack=True)
    olong.index.names = ["date", "secu_code"]
    olong = olong.reset_index()
    olong.columns = ["date", "secu_code", "_overnight"]

    n_before = len(all_data)
    all_data = all_data.drop(columns=["overnight_ret"], errors="ignore")
    all_data = all_data.merge(olong, on=["date", "secu_code"], how="left")
    all_data = all_data.rename(columns={"_overnight": "overnight_ret"})
    if len(all_data) != n_before:
        raise ValueError("overnight merge 不应改变行数")

    filled = all_data["overnight_ret"].notna().sum()
    print(f"  overnight_ret 填充: {filled}/{n_before} ({filled/n_before*100:.1f}%)")
    return all_data


def _out(matrix_name: str, feat: str, derivation: str, spec_no: int, extra_limits: tuple = ()) -> MatrixOutput:
    """单特征产出声明 (§1/§2 逐产出覆盖, 模板 = 原脚本 _build_and_write 的 md_meta)。"""
    overrides = {
        "transform_desc": f"OTV dual index (ann==biz=date); 1m bars grouped by (symbol, date) -> {feat}",
        "derivation": derivation,
        "raw_path": _RAW_1M,
        "extract_snippet": f"groupby(secu_code, date) -> {feat}; SPEC §5.1.C #{spec_no}",
        "update_reason": "class-base 迁移 (原 exploration/build_intraday_matrix.py, 口径不变)",
    }
    if extra_limits:
        overrides["known_limitations"] = list(_KNOWN_LIMITS) + list(extra_limits)
    return MatrixOutput(matrix_name=matrix_name, md_overrides=overrides)


class MambaFvaeIntradayMatrix(BaseMatrix):
    """22 个日频 intraday 微结构特征 (1m OHLCV 聚合, 一次构建多产出)。

    公式见各 MatrixOutput derivation (与原脚本 _get_derivation 一致);
    σ 阈值特征 (extreme_ret_sum / jump_count) 的 σ = 当日 1m ret 样本 std;
    sdvhhi / sdvvol 为按 bar 序 8 等分桶 (约 30min/桶) 的量/额 HHI。
    """

    matrix_name = "mamba_fvae_intraday_ret_mean"
    matrix_class = "factor"
    source = "mamba"  # mamba factorvae 管线命名空间 (raw 实际来自 ricequant)
    author = "panyue"
    owner_code = "MAMBA_FVAE_INTRADAY"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build mamba_fvae_intraday_ret_mean"
    matrix_source = "ricequant.cn_cs_quote_1m (1分钟行情聚合)"
    transform_desc = (
        "OTV dual index (ann==biz=date); 1m bars grouped by (symbol, date) -> 22 日频微结构特征"
    )
    derivation = "mean(close_1m.pct_change())"  # 主产出 ret_mean; 其余见 outputs
    scope = "A 股全市场"
    adjusted = "不复权 (1m raw 未复权)"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    dependencies = (
        MatrixDependency(ref=_RAW_1M, ref_type="raw", fields=_RAW_1M_COLS),
        MatrixDependency(ref=_MX_1D_OPEN, ref_type="matrix"),
        MatrixDependency(ref=_MX_1D_CLOSE, ref_type="matrix"),
    )
    outputs = (
        _out("mamba_fvae_intraday_ret_mean", "ret_mean", "mean(close_1m.pct_change())", 1),
        _out("mamba_fvae_intraday_ret_std", "ret_std", "std(close_1m.pct_change())", 2),
        _out("mamba_fvae_intraday_ret_skew", "ret_skew", "skew(close_1m.pct_change())", 3),
        _out("mamba_fvae_intraday_ret_kurt", "ret_kurt", "kurt(close_1m.pct_change())", 4),
        _out("mamba_fvae_intraday_rvol", "rvol", "sqrt(sum(ret_1m²))", 5),
        _out("mamba_fvae_intraday_rskew", "rskew", "sum(ret_1m³) / rvol^1.5", 6),
        _out("mamba_fvae_intraday_vol_mean", "vol_mean", "mean(volume_1m)", 7),
        _out("mamba_fvae_intraday_vol_std", "vol_std", "std(volume_1m)", 8),
        _out("mamba_fvae_intraday_vol_morning_pct", "vol_morning_pct", "sum(vol 9:30-11:30) / sum(vol)", 9),
        _out("mamba_fvae_intraday_vol_close_pct", "vol_close_pct", "sum(vol 14:30-15:00) / sum(vol)", 10),
        _out("mamba_fvae_intraday_sdvhhi", "sdvhhi", "HHI(vol_30min_buckets)", 11),
        _out("mamba_fvae_intraday_sdvvol", "sdvvol", "HHI(amt_30min_buckets)", 12),
        _out("mamba_fvae_intraday_up_vol_ratio", "up_vol_ratio", "sum(vol where ret>0) / sum(vol)", 13),
        _out("mamba_fvae_intraday_intraday_ret", "intraday_ret", "close_15:00 / open_9:30 - 1", 14),
        _out(
            "mamba_fvae_intraday_overnight_ret", "overnight_ret", "open_today / close_yesterday - 1", 15,
            extra_limits=(
                "overnight_ret 由日线 open/close matrix 派生 (open_t / close_{t-1} - 1), 非 1m 聚合; "
                "覆盖随 1d matrix 水位",
            ),
        ),
        _out("mamba_fvae_intraday_high_low_range", "high_low_range", "(high_max - low_min) / close", 16),
        _out("mamba_fvae_intraday_body_pct", "body_pct", "abs(open - close) / (high - low)", 17),
        _out("mamba_fvae_intraday_upper_shadow", "upper_shadow", "(high - max(open,close)) / (high - low)", 18),
        _out("mamba_fvae_intraday_lower_shadow", "lower_shadow", "(min(open,close) - low) / (high - low)", 19),
        _out("mamba_fvae_intraday_extreme_ret_sum", "extreme_ret_sum", "sum(abs(ret_1m) where abs(ret_1m) > 3σ)", 20),
        _out("mamba_fvae_intraday_jump_count", "jump_count", "count(abs(ret_1m) > 3σ)", 21),
        _out("mamba_fvae_intraday_vwap_close_ratio", "vwap_close_ratio", "sum(amount) / sum(vol) / close", 22),
    )

    def build(self, ctx):
        raw_dir = ctx.project_root / self.dependencies[0].ref
        year_files = sorted(p for p in raw_dir.glob("*.parquet") if p.stem.isdigit())
        if not year_files:
            raise FileNotFoundError(f"1m raw 目录无年度 parquet: {raw_dir}")

        all_parts = []
        for path in year_files:
            part = _process_year_file(path)
            if not part.empty:
                all_parts.append(part)
        if not all_parts:
            raise ValueError(f"1m raw 全部年份为空: {raw_dir}")

        all_data = pd.concat(all_parts, ignore_index=True)
        del all_parts
        gc.collect()
        print(f"  合计: {len(all_data):,} 行, {all_data['secu_code'].nunique()} 只, {all_data['date'].nunique()} 日")

        all_data = _attach_overnight(ctx, all_data)

        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for feat in _FEATURE_NAMES:
            sub = all_data[["date", "secu_code", feat]].dropna(subset=[feat]).copy()
            fitted = handler.fit(
                sub,
                {
                    "date_col": "date",
                    "ann_date_col": "date",
                    "biz_date_col": "date",
                    "symbol_col": "secu_code",
                    "field": feat,
                },
            )
            handler.validate(fitted)
            frames[f"{_PREFIX}{feat}"] = fitted
            del sub
        del all_data
        gc.collect()
        return frames
