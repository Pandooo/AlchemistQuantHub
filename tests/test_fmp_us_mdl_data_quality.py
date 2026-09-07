"""FMP 美股可建模池: 三项数据质量门 —— 单日波动 / 市值跳跃 / universe 身份。

用户 2026-09-03 训练前检查项:
  ① 单日波动是否还有异常跳升
  ② 市值是否还有异常跳跃
  ③ universe 是否已经是正确的美股普通股

两种用法::

    .venv/bin/pytest tests/test_fmp_us_mdl_data_quality.py           # 回归门
    .venv/bin/python tests/test_fmp_us_mdl_data_quality.py           # 人读报告

★ 与 test_fmp_us_mdl_extreme_moves.py 的分工: 那个做**逐条排查**并出 CSV 供人核,
本文件做**聚合体检**并给出可回归的断言。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MX = "fmp_us_acs_eod_mdl_1d_{}"
MX_CAP = "fmp_us_acs_mkt_cap_mdl_1d_market_cap"
MX_MODELABLE = "fmp_us_security_static_is_modelable"
MX_GILD_CATEGORY = "gild_us_eq_stock_static_secu_category"
MX_GILD_ACTIVE = "gild_us_eq_stock_1d_is_active"

# ① 单日波动: matrix 层已把 |r| > +1000% 置空, 池层理应一条不剩
HARD_CAP = 10.0
# 真实股票单日物理上限参考: 生物科技二元事件顶到 +500~800%, meme 挤空同量级
REVIEW_CAP = 5.0
# ② 市值: 隐含股数 (cap / 名义价) 的日变化超过该倍数即可疑 (拆股不改变市值)
CAP_JUMP_RATIO = 3.0
CAP_JUMP_MAX_FRACTION = 0.0005      # 允许的可疑占比上限
# ③ universe: 池内非普通股容忍度 (应为 0)
COMMON_CATEGORY = 74.0


def _load(name: str) -> pd.DataFrame:
    from quant_core.data.adapter import MatrixAdapter

    frame = MatrixAdapter(ROOT / ".data" / "matrix").get_matrix(name)
    if isinstance(frame.index, pd.MultiIndex):
        idx = pd.to_datetime(frame.index.get_level_values(0))
        frame = frame.copy()
        frame.index = idx
        frame = frame[~frame.index.duplicated(keep="last")]
    frame.index = pd.to_datetime(frame.index)
    return frame.sort_index()


def _adjusted_returns() -> tuple[pd.DataFrame, np.ndarray]:
    """复权价与日收益 —— 复权在消费层做 (名义价 x 因子)。"""
    close = _load(MX.format("close"))
    factor = _load(MX.format("total_return_adj_factor")).reindex(
        index=close.index, columns=close.columns
    )
    adjusted = close.to_numpy(dtype="float64") * factor.to_numpy(dtype="float64")
    step = np.full(adjusted.shape, np.nan)
    step[1:] = adjusted[1:] / adjusted[:-1] - 1.0
    return close, step


def check_daily_moves() -> dict[str, object]:
    """① 单日波动。"""
    close, step = _adjusted_returns()
    finite = np.isfinite(step)
    values = step[finite]
    over_hard = int((np.abs(values) > HARD_CAP).sum())
    over_review = int((np.abs(values) > REVIEW_CAP).sum())
    rows, cols = np.nonzero(finite & (np.abs(step) > REVIEW_CAP))
    worst = sorted(
        (
            (float(step[r, c]), str(close.columns[c]), close.index[r].date().isoformat())
            for r, c in zip(rows, cols)
        ),
        key=lambda item: abs(item[0]),
        reverse=True,
    )[:12]
    return {
        "observations": int(finite.sum()),
        "std": float(np.nanstd(values)),
        "max": float(np.nanmax(values)) if values.size else float("nan"),
        "min": float(np.nanmin(values)) if values.size else float("nan"),
        "over_hard_cap": over_hard,
        "over_review_cap": over_review,
        "quantiles": {
            f"q{p}": float(np.nanquantile(values, p / 100))
            for p in (0.01, 1, 50, 99, 99.99)
        },
        "worst": worst,
    }


def check_market_cap() -> dict[str, object]:
    """② 市值跳跃 —— 用隐含股数 (cap / 名义价) 的日变化, 拆股不改变市值。"""
    try:
        cap = _load(MX_CAP)
    except Exception as error:                     # noqa: BLE001
        return {"available": False, "reason": f"{type(error).__name__}: {error}"}
    close = _load(MX.format("close"))
    cap = cap.reindex(index=close.index, columns=close.columns)
    price = close.to_numpy(dtype="float64")
    values = cap.to_numpy(dtype="float64")
    with np.errstate(invalid="ignore", divide="ignore"):
        shares = np.where((values > 0) & (price > 0), values / price, np.nan)
        ratio = np.full(shares.shape, np.nan)
        ratio[1:] = shares[1:] / shares[:-1]
    finite = np.isfinite(ratio)
    suspicious = finite & (
        (ratio > CAP_JUMP_RATIO) | (ratio < 1.0 / CAP_JUMP_RATIO)
    )
    cap_finite = np.isfinite(values)
    return {
        "available": True,
        "cap_bars": int(cap_finite.sum()),
        "coverage_vs_price": float(cap_finite.sum() / max(np.isfinite(price).sum(), 1)),
        "shares_observations": int(finite.sum()),
        "suspicious_jumps": int(suspicious.sum()),
        "suspicious_fraction": float(suspicious.sum() / max(finite.sum(), 1)),
        "suspicious_symbols": int((suspicious.sum(axis=0) > 0).sum()),
        "empty_columns": int((cap_finite.sum(axis=0) == 0).sum()),
    }


def check_universe() -> dict[str, object]:
    """③ universe 身份 —— 池内是否全是美股主板普通股。"""
    close = _load(MX.format("close"))
    pool = [str(c) for c in close.columns]
    flag = pd.to_numeric(_load(MX_MODELABLE).iloc[-1], errors="coerce")
    category = pd.to_numeric(_load(MX_GILD_CATEGORY).iloc[-1], errors="coerce")
    active = _load(MX_GILD_ACTIVE)

    marked = set(flag.index[flag.eq(1.0)].astype(str))
    cat = category.reindex(pool)
    non_common = sorted(cat.index[cat.notna() & cat.ne(COMMON_CATEGORY)].astype(str))
    unknown = sorted(cat.index[cat.isna()].astype(str))
    outside_gild = sorted(set(pool) - set(active.columns.astype(str)))
    return {
        "pool_symbols": len(pool),
        "modelable_flag_symbols": len(marked),
        "pool_equals_flag": sorted(marked) == sorted(pool),
        "non_common_in_pool": non_common,
        "unknown_category_in_pool": len(unknown),
        "outside_gild_universe": len(outside_gild),
        "empty_columns": int((close.notna().sum() == 0).sum()),
    }


def check_axes() -> dict[str, object]:
    """契约: 所有日度产出同 columns / 同 index; 有效 bar 不出掩码。"""
    fields = ("close", "open", "high", "low", "volume", "is_active",
              "total_return_adj_factor", "ipo_days", "delist_days", "chain_index")
    frames: dict[str, pd.DataFrame] = {}
    missing: list[str] = []
    for field in fields:
        try:
            frames[field] = _load(MX.format(field))
        except Exception:                          # noqa: BLE001
            missing.append(field)
    base = frames["close"]
    active = frames["is_active"].to_numpy(dtype="float64") > 0.5
    outside = {
        field: int((frames[field].notna().to_numpy() & ~active).sum())
        for field in ("close", "open", "high", "low", "volume")
        if field in frames
    }
    mask = base.notna().to_numpy()
    identical = {
        field: int((frames[field].notna().to_numpy() == mask).all(axis=0).sum())
        for field in ("open", "high", "low", "volume")
        if field in frames
    }
    ohlc_ok = True
    if all(f in frames for f in ("open", "high", "low", "close")):
        o, h, l, c = (frames[f].to_numpy(dtype="float64") for f in ("open", "high", "low", "close"))
        ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
        ohlc_ok = bool(
            ((h[ok] >= o[ok] - 1e-6) & (h[ok] >= c[ok] - 1e-6) & (h[ok] >= l[ok] - 1e-6)
             & (l[ok] <= o[ok] + 1e-6) & (l[ok] <= c[ok] + 1e-6)).all()
        )
    return {
        "shape": list(base.shape),
        "missing_outputs": missing,
        "columns_identical": all(list(f.columns) == list(base.columns) for f in frames.values()),
        "index_identical": all(f.index.equals(base.index) for f in frames.values()),
        "valid_bars_outside_mask": outside,
        "mask_identical_symbols": identical,
        "ohlc_ordering_ok": ohlc_ok,
    }


# ── pytest 门 ─────────────────────────────────────────────────
def test_no_return_over_hard_cap() -> None:
    result = check_daily_moves()
    assert result["over_hard_cap"] == 0, (
        f"池层出现 |r| > {HARD_CAP*100:.0f}% 的日收益 {result['over_hard_cap']} 条; "
        f"最极端: {result['worst'][:3]}"
    )


def test_axes_and_ohlc_contract() -> None:
    result = check_axes()
    assert not result["missing_outputs"], f"缺产出: {result['missing_outputs']}"
    assert result["columns_identical"], "日度产出 columns 不一致"
    assert result["index_identical"], "日度产出 index 不一致"
    assert all(v == 0 for v in result["valid_bars_outside_mask"].values()), (
        f"有效 bar 落在掩码外: {result['valid_bars_outside_mask']}"
    )
    assert result["ohlc_ordering_ok"], "OHLC 序关系被破坏 (high>=open/close/low, low<=open/close)"


def test_universe_is_us_common_stock() -> None:
    result = check_universe()
    assert result["pool_equals_flag"], "池 columns 与 is_modelable 标记不一致"
    assert not result["non_common_in_pool"], (
        f"池内含非普通股 {len(result['non_common_in_pool'])} 只: "
        f"{result['non_common_in_pool'][:20]}"
    )
    assert result["outside_gild_universe"] == 0, (
        f"池内有 {result['outside_gild_universe']} 只不在 gild 域"
    )


def test_market_cap_jumps_bounded() -> None:
    result = check_market_cap()
    if not result.get("available"):
        import pytest

        pytest.skip(f"市值 matrix 不可用: {result.get('reason')}")
    assert result["suspicious_fraction"] <= CAP_JUMP_MAX_FRACTION, (
        f"隐含股数日变化 > {CAP_JUMP_RATIO}x 的占比 "
        f"{result['suspicious_fraction']:.4%} 超过上限 {CAP_JUMP_MAX_FRACTION:.4%}; "
        f"涉及 {result['suspicious_symbols']} 只"
    )


def main() -> int:
    import json

    print("═══ ① 单日波动 ═══")
    moves = check_daily_moves()
    print(f"  观测 {moves['observations']:,}   std {moves['std']:.4f}   "
          f"max {moves['max']:+.2%}   min {moves['min']:+.2%}")
    print(f"  |r| > {HARD_CAP*100:.0f}% : {moves['over_hard_cap']}      "
          f"|r| > {REVIEW_CAP*100:.0f}% : {moves['over_review_cap']}")
    print("  分位 " + "  ".join(f"{k}={v:+.2%}" for k, v in moves["quantiles"].items()))
    if moves["worst"]:
        print(f"  最极端 (前 {min(len(moves['worst']),12)}):")
        for ret, symbol, date in moves["worst"]:
            print(f"    {date}  {symbol:8s} {ret:+.2%}")

    print("\n═══ ② 市值跳跃 ═══")
    cap = check_market_cap()
    if not cap.get("available"):
        print(f"  不可用: {cap.get('reason')}")
    else:
        print(f"  市值 bar {cap['cap_bars']:,}   覆盖价格 bar 的 {cap['coverage_vs_price']:.1%}   "
              f"全空列 {cap['empty_columns']}")
        print(f"  隐含股数日变化 > {CAP_JUMP_RATIO}x : {cap['suspicious_jumps']:,} 处 "
              f"({cap['suspicious_fraction']:.4%})   涉及 {cap['suspicious_symbols']} 只")

    print("\n═══ ③ universe 身份 ═══")
    universe = check_universe()
    print(f"  池 {universe['pool_symbols']:,} 只   与 is_modelable 一致={universe['pool_equals_flag']}")
    print(f"  池内非普通股 {len(universe['non_common_in_pool'])} 只"
          + (f": {universe['non_common_in_pool'][:20]}" if universe["non_common_in_pool"] else " ✓"))
    print(f"  类别未知 {universe['unknown_category_in_pool']}   不在 gild 域 {universe['outside_gild_universe']}   "
          f"零 bar 列 {universe['empty_columns']}")

    print("\n═══ 契约 ═══")
    axes = check_axes()
    print(f"  shape {axes['shape']}   cols同={axes['columns_identical']}  idx同={axes['index_identical']}")
    print(f"  缺产出 {axes['missing_outputs'] or '无'}")
    print(f"  有效 bar 落在掩码外 {axes['valid_bars_outside_mask']}")
    print(f"  掩码与 close 完全一致的标的 {axes['mask_identical_symbols']}")
    print(f"  OHLC 序关系 {'OK' if axes['ohlc_ordering_ok'] else '★破坏'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
