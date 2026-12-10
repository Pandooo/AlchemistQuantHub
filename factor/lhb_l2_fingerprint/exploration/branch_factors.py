"""营业部因子的筛选轮 (SPEC §6.2, E28): 读分营业部强度 (research 结果域) → 三种定义 × 当日 / 5 日 → 每个因子一个因子值文件。

定义 (s = ln(强度)):
    强度本身        LHBB_<编号>_BUY_N<n> / _SELL_N<n>      s(b, 侧)
    去掉共同成分    LHBB_<编号>_BUYR_N<n> / _SELLR_N<n>    s(b, 侧) − 同一票-日同侧全部营业部 s 的均值
    买卖差          LHBB_<编号>_NET_N<n>                   s(b, 买) − s(b, 卖)
只保留 2022–2026 年进过沪深300 的股票 (§4.33; 范围由强度表的日期决定) (回测只在沪深300 上做; 「共同成分」按票-日算, 与截面范围无关)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/branch_factors.py
产出: factor/panyue/lhb_l2_fingerprint/rounds/r18/factors/<代码>/score.parquet
之后: sweep_bt.py --round-dir …/rounds/r18 --universe hs300 --rebalance-mode month_end --rebalance-period 21 --n-groups 20 --prefix LHBB_

外资投行因子 (SPEC §6.4, E34):  … branch_factors.py fx  → rounds/r21/factors/LHBFX_*/score.parquet (全 A 股票; r22–r24 软链同一批因子值)
中性化版本 (SPEC §6.5, E35):   … branch_factors.py fxn → rounds/r25 (中证1000) / r26 (全市场) 的 LHBFXN_*/score.parquet
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
SRC = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint/branch"
RD = ROOT / "factor/panyue/lhb_l2_fingerprint/rounds/r18"
NS = (1, 5)


def hs300_columns(index: pd.DatetimeIndex, columns: pd.Index) -> pd.Index:
    """强度表日期范围内 (2022–2026) 进过沪深300 的股票 (与回测用同一个成分来源)。"""
    from quant_core.factor import FactorRunner
    runner = FactorRunner(user="sweep", factor_name="lhb_l2_fingerprint", close_field="ricequant_cn_eq_stock_quote_1d_close", adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor")
    ctx = runner.resolve_universe_context(factor=None, factor_code="LHBB_PROBE", universe="hs300")
    tu = runner.load_target_universe_frame(ctx, index, columns=columns)
    return columns[np.asarray(tu.fillna(False).astype(bool).any(axis=0))]


def smooth(x: np.ndarray, n: int) -> np.ndarray:
    """[天, 股票] 过去 n 日均值, 窗口内任一日缺失则为空。"""
    if n == 1:
        return x
    return pd.DataFrame(x).rolling(n, min_periods=n).mean().to_numpy()


def write(code: str, x: np.ndarray, index: pd.DatetimeIndex, cols: pd.Index) -> None:
    d = RD / "factors" / code
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(x.astype(np.float32), index=index, columns=cols)
    df.index.name = "date"
    df.to_parquet(d / "score.parquet")


def main() -> None:
    t0 = time.time()
    br = pd.read_parquet(SRC / "branches.parquet")
    first = pd.read_parquet(SRC / f"strength_{br['编号'].iloc[0]}_buy.parquet")
    index = pd.to_datetime(first.index)
    cols = hs300_columns(index, first.columns)
    print(f"交易日 {len(index)}, 进过沪深300 的股票 {len(cols)}, {time.time() - t0:.0f}s", flush=True)
    S = {}
    for side in ("buy", "sell"):
        ids = [i for i in br["编号"] if (SRC / f"strength_{i}_{side}.parquet").exists()]
        arr = np.stack([np.log(pd.read_parquet(SRC / f"strength_{i}_{side}.parquet", columns=list(cols)).to_numpy(dtype=np.float64)) for i in ids])   # [营业部, 天, 股票]
        with np.errstate(all="ignore"):
            common = np.nanmean(arr, axis=0)
        S[side] = (ids, arr, common)
        print(f"{side}: {len(ids)} 个营业部; 共同成分有值占比 {np.isfinite(common).mean():.3f}, {time.time() - t0:.0f}s", flush=True)
    n_written = 0
    for side, tag in (("buy", "BUY"), ("sell", "SELL")):
        ids, arr, common = S[side]
        for k, i in enumerate(ids):
            for n in NS:
                write(f"LHBB_{i}_{tag}_N{n}", smooth(arr[k], n), index, cols)
                write(f"LHBB_{i}_{tag}R_N{n}", smooth(arr[k] - common, n), index, cols)
                n_written += 2
    bi, ba, _ = S["buy"]
    si, sa, _ = S["sell"]
    spos = {i: k for k, i in enumerate(si)}
    for k, i in enumerate(bi):
        if i in spos:
            net = ba[k] - sa[spos[i]]
            if np.isfinite(net).any():
                for n in NS:
                    write(f"LHBB_{i}_NET_N{n}", smooth(net, n), index, cols)
                    n_written += 1
    print(f"写出 {n_written} 个因子值文件, {time.time() - t0:.0f}s", flush=True)


FX_SRC = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint/foreign"
FX_RD = ROOT / "factor/panyue/lhb_l2_fingerprint/rounds/r21"
FX_SINGLE = ("BR0018", "BR0016")   # 摩根大通上海银城中路 / 瑞银上海花园石桥路 (§4.34)


def fx() -> None:
    global RD
    RD = FX_RD
    t0 = time.time()
    s = {side: pd.read_parquet(FX_SRC / f"strength_fx_{side}.parquet") for side in ("buy", "sell")}
    index, cols = pd.to_datetime(s["buy"].index), s["buy"].columns
    assert s["sell"].columns.equals(cols)
    lb, ls = (np.log(s[k].to_numpy(dtype=np.float64)) for k in ("buy", "sell"))
    for n in (1, 5, 20):
        write(f"LHBFX_BUY_N{n}", smooth(lb, n), index, cols)
        write(f"LHBFX_SELL_N{n}", smooth(ls, n), index, cols)
        write(f"LHBFX_NET_N{n}", smooth(lb - ls, n), index, cols)
        write(f"LHBFX_ALL_N{n}", smooth(np.log(np.exp(lb) + np.exp(ls)), n), index, cols)
    # 单家合成对照: 两家 × 买卖 4 个强度各自当日截面分位 (全 A) 的均值, 缺的不计
    pct = []
    for b in FX_SINGLE:
        for side in ("buy", "sell"):
            df = pd.read_parquet(SRC / f"strength_{b}_{side}.parquet")
            df.index = pd.to_datetime(df.index)
            pct.append(df.reindex(index=index, columns=cols).rank(axis=1, pct=True).to_numpy(dtype=np.float64))
    with np.errstate(all="ignore"):
        avg = np.nanmean(np.stack(pct), axis=0)
    for n in (1, 5):
        write(f"LHBFX_SUMB_N{n}", smooth(avg, n), index, cols)
    print(f"写出 14 个因子值文件 ({len(index)} 天 × {len(cols)} 只), {time.time() - t0:.0f}s", flush=True)


FXN = {"r25": "csi1000", "r26": "all_market"}
FXN_SRC = ("BUY", "SELL", "ALL", "SUMB")


def universe_frame(universe: str, index: pd.DatetimeIndex, columns: pd.Index) -> pd.DataFrame:
    """回测用的同一个成分来源 (sweep_bt 传给回测的 target_universe): [交易日 × 股票] 是否在域内。
    成分表比因子日期短的日子 (聚源中证1000 成分只到 2026-07-08) 记为不在域内; 全市场无成分表 → 全部在域内。"""
    from quant_core.factor import FactorRunner
    runner = FactorRunner(user="sweep", factor_name="lhb_l2_fingerprint", close_field="ricequant_cn_eq_stock_quote_1d_close", adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor")
    ctx = runner.resolve_universe_context(factor=None, factor_code="LHBFXN_PROBE", universe=universe)
    tu = runner.load_target_universe_frame(ctx, index, columns=columns, strict=True) if ctx is not None else None
    if tu is None:
        return pd.DataFrame(True, index=index, columns=columns)
    tu.index = pd.to_datetime(tu.index)
    return tu.reindex(index=index, columns=columns).fillna(False).astype(bool)


def neutralize(x: np.ndarray, Z: np.ndarray, mem: np.ndarray, min_n: int = 60) -> np.ndarray:
    """逐日: 域内 (mem) 且因子与变量都有值的股票上, 因子分位对变量分位做最小二乘, 返回残差 [天, 股票]。"""
    out = np.full(x.shape, np.nan)
    for d in range(x.shape[0]):
        m = mem[d] & np.isfinite(x[d]) & np.isfinite(Z[:, d]).all(axis=0)
        k = int(m.sum())
        if k < min_n:
            continue
        rk = lambda v: (pd.Series(v).rank(pct=True).to_numpy())          # noqa: E731
        y = rk(x[d, m])
        A = np.column_stack([np.ones(k)] + [rk(z) for z in Z[:, d, m]])
        out[d, m] = y - A @ np.linalg.lstsq(A, y, rcond=None)[0]
    return out


def fxn() -> None:
    from branch_deep import daily_controls
    from quant_core.matrix import MatrixAdapter
    t0 = time.time()
    first = pd.read_parquet(FX_RD / "factors" / "LHBFX_BUY_N1" / "score.parquet")
    index, cols = pd.to_datetime(first.index), first.columns
    _, _, ctrl = daily_controls(MatrixAdapter(), board=True)
    Z = np.stack([c.reindex(index=index, columns=cols).to_numpy(dtype=np.float64) for c in ctrl.values()])   # [变量, 天, 股票]
    print(f"中性化变量 {list(ctrl)} 就绪, {time.time() - t0:.0f}s", flush=True)
    global RD
    for r, uni in FXN.items():
        mem = universe_frame(uni, index, cols).to_numpy()
        RD = FX_RD.parent / r
        for kind in FXN_SRC:
            for n in (1, 5):
                x = pd.read_parquet(FX_RD / "factors" / f"LHBFX_{kind}_N{n}" / "score.parquet").to_numpy(dtype=np.float64)
                write(f"LHBFXN_{kind}_N{n}", neutralize(x, Z, mem), index, cols)
        print(f"[{r} {uni}] 8 个中性化因子写出, 域内日均 {mem.sum(axis=1).mean():.0f} 只, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1:2]
    fx() if cmd == ["fx"] else fxn() if cmd == ["fxn"] else main()
