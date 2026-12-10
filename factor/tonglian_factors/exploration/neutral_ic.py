"""风格中性后的月末 Rank IC: 因子截面秩对 Barra CNE5 十个风格回归取残差, 再算残差与下月收益的秩相关。

回答「IC 里有多少是已知风格」: 同一样本上并列 原始 IC / 中性 IC / 保留比例。
样本: 月末信号 2020-02 ~ 2026-07 (Barra 截至 2026-08-17), 收益 = T+1 收盘 → 下一信号日 T+1 收盘 (米筐收盘价 × 复权因子), 方向按 FAA 脚本。
不剔 ST / 停牌 / 涨跌停 (与平台回测略有出入), 只作原始 vs 中性的同口径对照。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/neutral_ic.py [--out rounds/r5/results/neutral_ic.csv]

方向取各因子最新一轮回测记录 (r4 尾盘新口径 / r3 两个翻转因子 / r2 其余 H2L); 尾盘分数用 r4 (SPEC 0.3.0)。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
STYLES = ["beta", "momentum", "size", "earnings_yield", "residual_volatility", "growth", "book_to_price",
          "leverage", "liquidity", "non_linear_size"]
TAIL = [("L2_TAIL_LCVOLES1", "小单卖出反弹占比", -1, "r4"), ("L2_TAIL_HCVOLES2", "小单买入浮亏占比", 1, "r4"),
        ("L2_TAIL_LCPES", "小单卖出反弹偏离", 1, "r4")]


def _latest_dir(code: str, default: int) -> int:
    """最新一轮回测记录的方向 (high=+1 / low=-1)。"""
    for rnd in ("r4", "r3", "r2"):
        p = HERE.parent / "rounds" / rnd / "factors" / code / "params.json"
        if p.exists():
            return 1 if json.loads(p.read_text(encoding="utf-8"))["direction"] in ("high", "descending") else -1
    return default


def _flat(m: pd.DataFrame) -> pd.DataFrame:
    if isinstance(m.index, pd.MultiIndex):
        m = m.groupby(level=-1).last()
    m.index = pd.to_datetime(m.index)
    cols = pd.Index(m.columns.astype(str))
    m.columns = cols.str.replace(r"\.SZ$", ".XSHE", regex=True).str.replace(r"\.SH$", ".XSHG", regex=True)
    return m


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE.parent / "rounds" / "r2" / "charts" / "neutral_ic.csv"))
    ap.add_argument("--round", default="r2", help="r6 起: 因子与方向取 exploration/_factor_specs.csv, 分数取该轮 (含尾盘)")
    args = ap.parse_args()
    from quant_core.factor.factor_class_registry import load_factor_classes
    from quant_core.matrix import MatrixAdapter
    M = MatrixAdapter()
    # 收益 = 收盘价 × 复权因子 (与平台回测同口径; 后复权价 matrix 只到 2026-08-17)
    close = _flat(M.get_matrix("ricequant_cn_eq_stock_quote_1d_close", start="2020-01-01"))
    adj = _flat(M.get_matrix("ricequant_cn_eq_stock_quote_1d_adj_factor", start="2020-01-01")).reindex_like(close).ffill()
    px = close * adj
    cal = px.index
    me = [d for d in pd.Series(cal, index=cal).groupby(cal.to_period("M")).max()
          if pd.Timestamp("2020-02-01") <= d <= pd.Timestamp("2026-07-31")]
    entry = {d: cal[cal.searchsorted(d, side="right")] for d in me + [pd.Timestamp("2026-08-31")]}
    nxt = dict(zip(me, me[1:] + [pd.Timestamp("2026-08-31")]))
    ret = {d: px.loc[entry[nxt[d]]] / px.loc[entry[d]] - 1 for d in me}
    sty = {s: _flat(M.get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{s}", start="2020-01-01", end="2026-08-17")).reindex(me) for s in STYLES}

    live = {c.factor_code for c in load_factor_classes(HERE / "factor.py")}       # 去重后仍在 factor.py 里的因子
    if args.round == "r2":
        specs = [(c, n, _latest_dir(c, dr), "r2") for c, n, d, t, dr in json.loads((HERE / "_h2l_specs.json").read_text(encoding="utf-8"))]
        todo = [s for s in specs if s[0] in live] + TAIL
    else:
        fs = pd.read_csv(HERE / "_factor_specs.csv")
        todo = [(r.code, r.cn, 1 if r.direction == "high" else -1, args.round) for r in fs.itertuples() if r.code in live]
        todo += [(c, n, d, args.round) for c, n, d, _ in TAIL]
    rows = []
    for code, name, dr, rnd in todo:
        sc = pd.read_parquet(HERE.parent / "rounds" / rnd / "factors" / code / "score.parquet")
        sc.index = pd.to_datetime(sc.index)
        raw_ic, neu_ic = [], []
        for d in me:
            if d not in sc.index:
                continue
            X = pd.DataFrame({s: sty[s].loc[d] for s in STYLES})
            df = pd.concat([sc.loc[d].rename("f"), ret[d].rename("r"), X], axis=1).dropna()
            if len(df) < 300:
                continue
            f = dr * df["f"].rank(pct=True)
            A = np.column_stack([np.ones(len(df)), df[STYLES].to_numpy()])
            beta, *_ = np.linalg.lstsq(A, f.to_numpy(), rcond=None)
            resid = pd.Series(f.to_numpy() - A @ beta, index=df.index)
            rr = df["r"].rank()
            raw_ic.append(f.corr(rr, method="spearman"))
            neu_ic.append(resid.corr(rr, method="spearman"))
        a, b = pd.Series(raw_ic), pd.Series(neu_ic)
        t = lambda x: x.mean() / x.std() * np.sqrt(len(x))  # noqa: E731
        rows.append({"因子": code, "中文名": name, "月数": len(a), "原始IC": a.mean(), "原始t": t(a),
                     "中性IC": b.mean(), "中性t": t(b), "中性胜率": (b > 0).mean(), "保留比例": b.mean() / a.mean() if a.mean() else np.nan})
    tab = pd.DataFrame(rows).sort_values("中性t", ascending=False)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tab.to_csv(out, index=False)
    pd.set_option("display.width", 200)
    print(tab.round(4).to_string(index=False))
    print(out)


if __name__ == "__main__":
    main()
