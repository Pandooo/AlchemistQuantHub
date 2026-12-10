"""聚源美股 chain 轴流动性度量: 过去 252 个交易日日均成交额 (ADV252)。

## 用途 (us_abcm SPEC 0.5.0, 用户 2026-09-06 裁定)

Stage-1 训练域由"可建模池全体"收窄为**流动性域**: `ADV252 ≥ $1M 或 当日截面前 80%`。
0.4.9 诊断显示宽域因子的 RankIC 随流动性单调下降 (ADV 前 1000 名 0.042 / 3000 名后 0.125),
模型主要学到了低流动段的形态; 该段在交易维度不可用。

本 matrix **只出 ADV252 这个事实** (美元), 阈值 / 分位等域判据放在消费侧
(`train_r1.cmd_build_pack`), 与 "matrix 不做业务的事" 的分工一致。

## 口径

    ADV252(t, i) = mean_{s ∈ 过去 252 个交易日, s ≤ t} ( nominal_close(s, i) × volume(s, i) )

- 名义收盘价与成交量**均未复权**, 乘积即当日成交额 (美元); 不用 gild `turnovervalue`
  (2022 年前几乎全缺, 见 gild_us_eq_stock_1d_volume 的 known_limitations ⑤)。
- 窗内至少 63 个有效日 (一个季度), 否则 NaN —— 新上市不足一季的标的不入域。
- 只用 ≤ t 的历史, **PIT 安全**。
- 与 `gild_us_eq_stock_1d_close` 同 index (ann==biz) / 同 columns (chain_id)。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixBuildError, MatrixDependency, MatrixOutput

ADV_WINDOW_SESSIONS = 252
ADV_MIN_PERIODS = 63
_CLOSE = "gild_us_eq_stock_1d_close"
_VOLUME = "gild_us_eq_stock_1d_volume"


def _as_biz_frame(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    """统一成单层日期索引, 校验唯一单调。"""
    if frame.empty:
        raise MatrixBuildError(f"{name} 为空")
    view = frame
    if isinstance(view.index, pd.MultiIndex):
        levels = [lv for lv in view.index.names if lv != "biz_date"]
        if "biz_date" not in (view.index.names or ()):
            raise MatrixBuildError(f"{name} 缺 biz_date 索引层")
        view = view.droplevel(levels)
    idx = pd.DatetimeIndex(view.index).normalize()
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise MatrixBuildError(f"{name} 日期轴必须唯一且单调递增")
    out = view.copy()
    out.index = idx
    return out


def rolling_mean_dollar_volume(
    close: pd.DataFrame,
    volume: pd.DataFrame,
    *,
    window: int = ADV_WINDOW_SESSIONS,
    min_periods: int = ADV_MIN_PERIODS,
) -> pd.DataFrame:
    """按列 (chain) 的滚动均值; 用前缀和实现, 避免 pandas rolling 在 9,000+ 列上的开销。"""
    price = close.to_numpy(dtype="float64", copy=False)
    shares = volume.reindex(index=close.index, columns=close.columns).to_numpy(
        dtype="float64", copy=False
    )
    both = np.isfinite(price) & np.isfinite(shares) & (price > 0) & (shares >= 0)
    dollar = np.where(both, price * shares, 0.0)
    cs = np.vstack([np.zeros((1, dollar.shape[1])), np.cumsum(dollar, axis=0)])
    cc = np.vstack([np.zeros((1, dollar.shape[1])), np.cumsum(both, axis=0)])
    total, _ = dollar.shape
    idx = np.arange(1, total + 1)
    lo = np.maximum(idx - window, 0)
    win_sum = cs[idx] - cs[lo]
    win_cnt = cc[idx] - cc[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        adv = np.where(win_cnt >= min_periods, win_sum / win_cnt, np.nan)
    return pd.DataFrame(adv, index=close.index, columns=close.columns)


def build_liquidity_views(close_in: pd.DataFrame, volume_in: pd.DataFrame) -> dict[str, pd.DataFrame]:
    close = _as_biz_frame(close_in, _CLOSE)
    volume = _as_biz_frame(volume_in, _VOLUME)
    adv = rolling_mean_dollar_volume(close, volume)
    finite = np.isfinite(adv.to_numpy())
    if finite.sum() == 0:
        raise MatrixBuildError("ADV252 全空")
    per_day = finite.sum(axis=1)
    recent = per_day[-252:]
    print(
        f"[gild liquidity] ADV252: {adv.shape}, 有值 stock-day {int(finite.sum()):,}, "
        f"近一年逐日有值中位 {int(np.median(recent))}, "
        f"近一年 ≥$1M 中位 {int(np.median((np.nan_to_num(adv.to_numpy()[-252:], nan=0.0) >= 1e6).sum(axis=1)))}"
    )
    dates = pd.DatetimeIndex(adv.index)
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = pd.Index(adv.columns, name="symbol")
    return {
        "gild_us_eq_stock_1d_adv252": pd.DataFrame(
            adv.to_numpy(dtype="float32"), index=index, columns=columns
        )
    }


class GildUsEqStockLiquidityMatrix(BaseMatrix):
    """chain 轴 ADV252 (过去 252 日日均成交额, 美元), us_abcm 0.5.0 流动性域的判据输入。"""

    matrix_name = "gild_us_eq_stock_1d_adv252"
    source = "gild"
    author = "panyue"
    form = "OTV"
    matrix_source = "gild_us_eq_stock_1d_close × gild_us_eq_stock_1d_volume (均为 chain 轴未复权事实)"
    transform_desc = (
        f"ADV252 = 过去 {ADV_WINDOW_SESSIONS} 个交易日 (含当日) 名义收盘价×成交量 的均值 (美元), "
        f"窗内有效日 < {ADV_MIN_PERIODS} 置 NaN; 只用 ≤ t 的历史 (PIT)"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/gild/us_eq_stock_liquidity.py"
    rebuild_hint = "先确保 gild_us_eq_stock_1d_{close,volume} 就绪 (同源同轴), 再 build 本矩阵"
    scope = "美股主板普通股 chain 轴日度流动性度量 1990-2026; 供 us_abcm 流动性域 (SPEC 0.5.0) 与回测流动性分层"
    adjusted = "未复权价 × 未复权成交量 = 成交额, 无需复权"
    frequency = "1d"
    known_limitations = (
        "成交额用 close×volume 自算, 不是交易所成交额 (gild turnovervalue 2022 年前几乎全缺); "
        "与 volume×avgprice 相比会有日内均价与收盘价之差, 对 252 日均值影响可忽略。",
        "窗内成交量为 0 的日按 0 成交额计入均值 (是真实的低流动性), 价格缺失日不计入。",
        "阈值 / 分位等域判据不在本 matrix; 消费端 (us_abcm train_r1.cmd_build_pack) 按 SPEC 参数判定。",
        "1990-1999 覆盖稀薄 (继承 close 的局限 ④), 早期截面分位口径的样本基数小。",
    )
    outputs = (
        MatrixOutput(
            "gild_us_eq_stock_1d_adv252",
            md_overrides={
                "transform_desc": "过去 252 个交易日日均成交额 (美元), min_periods=63, PIT",
                "extract_snippet": (
                    "域判据示例 (us_abcm 0.5.0): 当日 identity_support 内 "
                    "adv >= 1e6 或 按 adv 降序分位 <= 0.80"
                ),
            },
        ),
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_VOLUME, ref_type="matrix", fields=("volume",)),
    )

    def build(self, ctx):
        return build_liquidity_views(
            ctx.load_matrix(_CLOSE, keep_ann=True),
            ctx.load_matrix(_VOLUME, keep_ann=True),
        )
