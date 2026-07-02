"""RNN 多频率因子族微结构日频特征 22 matrix (1min→1d 聚合, class-base 迁移, 单类多产出)。

迁移源 (逻辑真搬进 ``build()``, 不 import 原脚本; 契约 blocked_temp 的孤儿收束):
``data/pipeline/sources/internal/cn_eq_stock_ms_1d/build_ms_matrices.py``
— "Build 22 daily microstructure matrices from RiceQuant A-share 1min bars",
RNN multifrequency 因子族内部派生管线 (故归 ``matrix/derived/``; 现存产物 .md §1
无 owner_code, matrix 类型 = raw_direct, 按其对齐)。

原脚本结构 = 逐年流式聚合 (year parts 临时 parquet) → 逐特征 ``build_from_raw(OTV)``。
本类改为**单类 22 产出**: 年度特征帧全程驻内存 (禁 build 内落盘), 每特征 pivot 复用
``OTVHandler().fit`` + ``normalize_columns`` (与 ``raw_to_matrix.convert`` 同一批
quant_core 构建工具; cn_cs_quote_1m raw README header 无 ann/biz 声明, convert 原走
ann==biz==date 回退, 本类显式等价声明) — 与旧脚本产物逐字节 parity。

口径注释 (原脚本语义, 逐条保留):
- 日内收益 ret = 组内 close.pct_change (首根 NaN); 极端收益阈值 = |ret| > 3σ(当日)。
- 中心矩法 skew/kurt (E[x^k] 组内均值组合), kurt 为超额峰度 (−3)。
- 上下影线/实体占比分母 = 开盘价/全幅 (0 → NaN); vwap = amount_sum/volume_sum。
- volume_morning_pct = 前 120 根占比; volume_close_pct = 尾 30 根占比 (按组内行号)。
- corr_ret_vol / corr_ret_dvol 用 E[xy]−E[x]E[y] 均值组合式, 且 volume/dvol 的
  平方均值仅在 ret 非空行参与 (``*_for_ret`` 列), 与逐日 pandas corr 的样本口径对齐。
- overnight_ret = 当日 open / 上一交易日 close − 1, 跨年用上一年末 close 接续。
- 分块流式装载 (pyarrow iter_batches, batch_size=2,000,000) 仅为内存管理; 组内计算
  全部 groupby 矢量化, 尾部不完整 symbol 结转下一块 (``_split_complete_symbols``)。
- matrix 名保留 legacy ``manual_`` 前缀 (下游 Dependency 兼容), raw 实际为
  ricequant cn_cs_quote_1m 混源 (2026-06-15 起 manual 1min raw 已删除并转译并入;
  现存 2026-06-11 产物基于旧 manual raw 构建, 起点 2010; 按本类全量重建后起点随
  raw 扩展至 2005)。

产物 (matrix_class=raw_direct, OTV, ann=biz=date, float32):
manual_cn_eq_stock_ms_1d_{ret_mean, ret_std, ret_skew, ret_kurt, intraday_ret,
overnight_ret, high_low_range, upper_shadow, lower_shadow, body_pct, volume_mean,
volume_std, volume_morning_pct, volume_close_pct, vwap_close_ratio, corr_ret_vol,
corr_ret_dvol, up_vol_ratio, extreme_ret_sum, jump_count, sdvhhi, sdvvol}
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_RAW_REL_DIR = "ricequant/cn_cs_quote_1m"
_RAW_COLUMNS = (
    "secu_code",
    "datetime",
    "open",
    "close",
    "high",
    "low",
    "volume",
    "total_turnover",
)
_BATCH_SIZE = 2_000_000  # 旧脚本默认 --batch-size (分块流式装载, 非逐行循环)


def _ms_output(matrix_name: str, feature: str) -> MatrixOutput:
    """单产出声明 — feature 存 fields_spec 供 build 循环取用 (outputs 即名单唯一事实源)。"""
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": feature},
        md_overrides={
            "transform_desc": f"1min daily aggregation to ms feature {feature}",
        },
    )


def _safe_div(num: pd.Series, den: pd.Series) -> pd.Series:
    den = den.replace(0, np.nan)
    out = num / den
    return out.replace([np.inf, -np.inf], np.nan)


def _corr_from_means(
    ex: pd.Series,
    ey: pd.Series,
    exy: pd.Series,
    ex2: pd.Series,
    ey2: pd.Series,
) -> pd.Series:
    vx = (ex2 - ex * ex).clip(lower=0)
    vy = (ey2 - ey * ey).clip(lower=0)
    cov = exy - ex * ey
    return cov / np.sqrt(vx * vy).replace(0, np.nan)


def _process_intraday_frame(df: pd.DataFrame) -> pd.DataFrame:
    """单块 1min bar → 日频 22 特征 (+ 首末价辅助列); 原脚本同名函数原样。"""
    df = df.dropna(subset=["secu_code", "datetime"])
    if df.empty:
        return pd.DataFrame()

    df = df.sort_values(["secu_code", "datetime"], kind="mergesort").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["datetime"]).dt.strftime("%Y-%m-%d")

    group_keys = ["secu_code", "date"]
    g = df.groupby(group_keys, sort=False)
    ret = g["close"].pct_change().replace([np.inf, -np.inf], np.nan)
    dvol = g["volume"].diff().replace([np.inf, -np.inf], np.nan)
    pos_vol = df["volume"].where(ret > 0, 0.0)
    row_no = g.cumcount()
    row_count = g["close"].transform("size")
    morning_vol = df["volume"].where(row_no < 120, 0.0)
    close_vol = df["volume"].where(row_no >= (row_count - 30), 0.0)

    vol_sum = g["volume"].transform("sum").replace(0, np.nan)
    ret_std_row = ret.groupby([df["secu_code"], df["date"]], sort=False).transform("std")
    extreme_mask = ret.abs() > (3.0 * ret_std_row)

    work = pd.DataFrame(
        {
            "secu_code": df["secu_code"],
            "date": df["date"],
            "ret": ret,
            "ret2": ret * ret,
            "ret3": ret * ret * ret,
            "ret4": ret * ret * ret * ret,
            "volume": df["volume"],
            "vol2": df["volume"] * df["volume"],
            "dvol": dvol,
            "dvol2": dvol * dvol,
            "ret_vol": ret * df["volume"],
            "ret_dvol": ret * dvol,
            "vol_for_ret": df["volume"].where(ret.notna()),
            "vol2_for_ret": (df["volume"] * df["volume"]).where(ret.notna()),
            "dvol_for_ret": dvol.where(ret.notna()),
            "dvol2_for_ret": (dvol * dvol).where(ret.notna()),
            "pos_vol": pos_vol,
            "morning_vol": morning_vol,
            "close_vol": close_vol,
            "extreme_ret": ret.where(extreme_mask, 0.0),
            "jump": extreme_mask.astype("float32"),
            "vol_share2": (df["volume"] / vol_sum) ** 2,
        }
    )

    base = g.agg(
        open_first=("open", "first"),
        close_last=("close", "last"),
        high_max=("high", "max"),
        low_min=("low", "min"),
        volume_sum=("volume", "sum"),
        volume_mean=("volume", "mean"),
        volume_std_raw=("volume", "std"),
        amount_sum=("total_turnover", "sum"),
    )
    stats = work.groupby(group_keys, sort=False).mean(numeric_only=True)
    sums = work.groupby(group_keys, sort=False)[
        ["pos_vol", "morning_vol", "close_vol", "extreme_ret", "jump", "vol_share2"]
    ].sum()
    out = base.join(stats, how="left").join(sums, rsuffix="_sum", how="left")

    mu = out["ret"]
    m2 = (out["ret2"] - mu * mu).clip(lower=0)
    m3 = out["ret3"] - 3 * mu * out["ret2"] + 2 * mu * mu * mu
    m4 = out["ret4"] - 4 * mu * out["ret3"] + 6 * mu * mu * out["ret2"] - 3 * mu**4
    ret_std = np.sqrt(m2)

    price_open = out["open_first"].replace(0, np.nan)
    price_range = (out["high_max"] - out["low_min"]).replace(0, np.nan)
    max_oc = pd.concat([out["open_first"], out["close_last"]], axis=1).max(axis=1)
    min_oc = pd.concat([out["open_first"], out["close_last"]], axis=1).min(axis=1)
    vwap = _safe_div(out["amount_sum"], out["volume_sum"])

    result = pd.DataFrame(index=out.index)
    result["ret_mean"] = mu
    result["ret_std"] = ret_std
    result["ret_skew"] = m3 / (m2 ** 1.5).replace(0, np.nan)
    result["ret_kurt"] = m4 / (m2 * m2).replace(0, np.nan) - 3.0
    result["intraday_ret"] = _safe_div(out["close_last"], out["open_first"]) - 1.0
    result["high_low_range"] = _safe_div(out["high_max"] - out["low_min"], price_open)
    result["upper_shadow"] = _safe_div(out["high_max"] - max_oc, price_open)
    result["lower_shadow"] = _safe_div(min_oc - out["low_min"], price_open)
    result["body_pct"] = _safe_div((out["close_last"] - out["open_first"]).abs(), price_range)
    result["volume_mean"] = out["volume_mean"]
    result["volume_std"] = _safe_div(out["volume_std_raw"], out["volume_mean"])
    result["volume_morning_pct"] = _safe_div(out["morning_vol_sum"], out["volume_sum"])
    result["volume_close_pct"] = _safe_div(out["close_vol_sum"], out["volume_sum"])
    result["vwap_close_ratio"] = _safe_div(vwap, out["close_last"]) - 1.0
    result["corr_ret_vol"] = _corr_from_means(
        out["ret"], out["vol_for_ret"], out["ret_vol"], out["ret2"], out["vol2_for_ret"]
    )
    result["corr_ret_dvol"] = _corr_from_means(
        out["ret"], out["dvol_for_ret"], out["ret_dvol"], out["ret2"], out["dvol2_for_ret"]
    )
    result["up_vol_ratio"] = _safe_div(out["pos_vol_sum"], out["volume_sum"])
    result["extreme_ret_sum"] = out["extreme_ret_sum"]
    result["jump_count"] = out["jump_sum"]
    result["sdvhhi"] = out["vol_share2_sum"]
    result["sdvvol"] = _safe_div(dvol.groupby([df["secu_code"], df["date"]], sort=False).std(), out["volume_mean"])
    result["_open_first"] = out["open_first"]
    result["_close_last"] = out["close_last"]

    result = result.reset_index()
    numeric = [c for c in result.columns if c not in ("date", "secu_code")]
    result[numeric] = result[numeric].astype("float32")
    return result.replace([np.inf, -np.inf], np.nan)


def _split_complete_symbols(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """尾部 symbol 可能跨块截断 → 结转下一块 (原脚本同名函数原样)。"""
    if df.empty:
        return df, df
    last_code = df["secu_code"].iloc[-1]
    tail_mask = df["secu_code"].eq(last_code)
    return df.loc[~tail_mask].copy(), df.loc[tail_mask].copy()


def _years(raw_dir: Path) -> list[int]:
    """全量年度分区 (全量铁律: 不预切窗口; parity 短窗验证时 monkeypatch 本函数)。"""
    return sorted(int(p.stem) for p in raw_dir.glob("*.parquet") if p.stem.isdigit())


def _build_year(path: Path, batch_size: int) -> pd.DataFrame:
    """单年 1min → 日频特征帧 (原脚本 _build_year 原样, 仅 path 显式传入)。"""
    if not path.exists():
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    carry = pd.DataFrame()
    pf = pq.ParquetFile(path)

    for batch in pf.iter_batches(columns=list(_RAW_COLUMNS), batch_size=batch_size):
        df = batch.to_pandas()
        if not carry.empty:
            df = pd.concat([carry, df], ignore_index=True)
        df = df.dropna(subset=["secu_code", "datetime"])
        if df.empty:
            carry = df
            continue
        df = df.sort_values(["secu_code", "datetime"], kind="mergesort").reset_index(drop=True)
        complete, carry = _split_complete_symbols(df)
        if not complete.empty:
            frames.append(_process_intraday_frame(complete))

    if not carry.empty:
        frames.append(_process_intraday_frame(carry))

    if not frames:
        return pd.DataFrame()

    year_df = pd.concat(frames, ignore_index=True)
    year_df["date"] = pd.to_datetime(year_df["date"])
    return year_df.sort_values(["date", "secu_code"], kind="mergesort").reset_index(drop=True)


def _assemble_daily_features(raw_dir: Path, batch_size: int) -> pd.DataFrame:
    """逐年聚合 + overnight_ret 跨年 prev_close 接续 (原 build_year_parts 语义,
    去掉 year-part 临时落盘: 帧全程驻内存, 与 parquet float32 往返逐字节等价)。"""
    year_frames: list[pd.DataFrame] = []
    prev_close: pd.Series | None = None
    for year in _years(raw_dir):
        print(f"[ms_1d] build year {year}", flush=True)
        year_df = _build_year(raw_dir / f"{year}.parquet", batch_size)
        if year_df.empty:
            continue

        shifted = year_df.groupby("secu_code", sort=False)["_close_last"].shift(1)
        if prev_close is not None and not prev_close.empty:
            first_mask = shifted.isna()
            shifted.loc[first_mask] = year_df.loc[first_mask, "secu_code"].map(prev_close)
        year_df["overnight_ret"] = (
            year_df["_open_first"] / shifted.replace(0, np.nan) - 1.0
        ).astype("float32")

        last_date = year_df["date"].max()
        prev_close = year_df.loc[year_df["date"] == last_date].set_index("secu_code")["_close_last"]
        year_frames.append(year_df)

    if not year_frames:
        raise FileNotFoundError(f"no yearly 1min raw partitions under {raw_dir}")
    return pd.concat(year_frames, ignore_index=True)


class RnnMultifreqMs1dMatrix(BaseMatrix):
    matrix_name = "manual_cn_eq_stock_ms_1d_ret_mean"
    matrix_class = "raw_direct"  # 对齐现存 .md §1 (matrix 类型: raw_direct)
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = _RAW_REL_DIR
    matrix_source = "ricequant cn_cs_quote_1m"
    transform_desc = "1min daily aggregation to ms feature (22 microstructure features)"
    scope = "A股全市场"
    adjusted = "不复权; 特征为日内结构, factor.py 与 day rawbar 分开标准化"
    frequency = "1d"
    known_limitations = (
        "matrix name keeps the legacy manual prefix for downstream Dependency compatibility",
        "cn_cs_quote_1m is mixed true RiceQuant and translated historical minute bars; read raw README before use",
        "feature list is a report-informed r1 reconstruction of disclosed ms feature families",
    )
    version = "r1"
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _ms_output("manual_cn_eq_stock_ms_1d_ret_mean", "ret_mean"),
        _ms_output("manual_cn_eq_stock_ms_1d_ret_std", "ret_std"),
        _ms_output("manual_cn_eq_stock_ms_1d_ret_skew", "ret_skew"),
        _ms_output("manual_cn_eq_stock_ms_1d_ret_kurt", "ret_kurt"),
        _ms_output("manual_cn_eq_stock_ms_1d_intraday_ret", "intraday_ret"),
        _ms_output("manual_cn_eq_stock_ms_1d_overnight_ret", "overnight_ret"),
        _ms_output("manual_cn_eq_stock_ms_1d_high_low_range", "high_low_range"),
        _ms_output("manual_cn_eq_stock_ms_1d_upper_shadow", "upper_shadow"),
        _ms_output("manual_cn_eq_stock_ms_1d_lower_shadow", "lower_shadow"),
        _ms_output("manual_cn_eq_stock_ms_1d_body_pct", "body_pct"),
        _ms_output("manual_cn_eq_stock_ms_1d_volume_mean", "volume_mean"),
        _ms_output("manual_cn_eq_stock_ms_1d_volume_std", "volume_std"),
        _ms_output("manual_cn_eq_stock_ms_1d_volume_morning_pct", "volume_morning_pct"),
        _ms_output("manual_cn_eq_stock_ms_1d_volume_close_pct", "volume_close_pct"),
        _ms_output("manual_cn_eq_stock_ms_1d_vwap_close_ratio", "vwap_close_ratio"),
        _ms_output("manual_cn_eq_stock_ms_1d_corr_ret_vol", "corr_ret_vol"),
        _ms_output("manual_cn_eq_stock_ms_1d_corr_ret_dvol", "corr_ret_dvol"),
        _ms_output("manual_cn_eq_stock_ms_1d_up_vol_ratio", "up_vol_ratio"),
        _ms_output("manual_cn_eq_stock_ms_1d_extreme_ret_sum", "extreme_ret_sum"),
        _ms_output("manual_cn_eq_stock_ms_1d_jump_count", "jump_count"),
        _ms_output("manual_cn_eq_stock_ms_1d_sdvhhi", "sdvhhi"),
        _ms_output("manual_cn_eq_stock_ms_1d_sdvvol", "sdvvol"),
    )
    dependencies = (
        MatrixDependency(
            ref=f".data/raw/{_RAW_REL_DIR}",
            ref_type="raw",
            fields=_RAW_COLUMNS,
        ),
    )

    def build(self, ctx):
        # 直读 raw parquet 流式分块 (1min 全量 51GB, ctx.load_raw 整表装载不可行;
        # 直读口径与旧脚本逐字节 parity — 参照 remote_* 类的直读先例)
        raw_dir = Path(ctx.project_root) / ".data" / "raw" / _RAW_REL_DIR
        daily = _assemble_daily_features(raw_dir, _BATCH_SIZE)

        handler = OTVHandler()
        asset_cat = parse_asset_cat(self.matrix_name)
        frames: dict[str, pd.DataFrame] = {}
        for name, feature in ((out.matrix_name, out.fields_spec["field"]) for out in self.outputs):
            sub = daily[["date", "secu_code", feature]].dropna(subset=["date", "secu_code"])
            # cn_cs_quote_1m README header 无 ann/biz 声明 → 旧 convert 回退 ann==biz==date,
            # 此处显式等价声明
            wide = handler.fit(
                sub,
                {
                    "date_col": "date",
                    "ann_date_col": "date",
                    "biz_date_col": "date",
                    "symbol_col": "secu_code",
                    "field": feature,
                },
            )
            frames[name] = normalize_columns(wide, asset_cat)
            del sub, wide
        return frames
