"""风格指数的成分与扣费 (SPEC.4.100 / 4.101 公共函数)。

与风格子项目的指数引擎 (style_lib.Engine) 同一套选股与加权; 额外给出每期成分、期初权重、期末漂移后权重,
以及按单边费率扣掉指数自身调成分费用的日收益。第五十一、五十二轮共用。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

C1 = 0.0015                                    # 单边费率 (P13)


@dataclass
class IndexBook:
    picks: list            # 每期成分 (股票列下标)
    w0: list               # 每期期初权重 (与 picks 对齐)
    wend: list             # 每期期末漂移后权重 (归一)
    turn: np.ndarray       # 每期单边换手 (首期记 1)
    gross: pd.Series       # 日收益 (不扣费, 与存档风格指数一致)
    net: pd.Series         # 日收益 (换仓日按 Σ|Δw| × 单边费率扣费, 记在新持有段第一天)


def build_index(E, picks, weight: str = "sqrt_mv", c1: float = C1) -> IndexBook:
    sg, sn, w0s, wends, turns, prev = [], [], [], [], [], None
    for k, p in enumerate(picks):
        w0 = E._w(k, p, weight); seg = E._hold(k, p, w0)
        t = 1.0 if prev is None else 0.5 * pd.Series(w0, index=p).sub(prev, fill_value=0).abs().sum()
        blk = E.px[E.e[k]: E.x[k] + 1][:, p]; end = w0 * blk[-1] / blk[0]; end = end / end.sum()
        prev = pd.Series(end, index=p)
        net = seg.copy(); net[0] = (1 + net[0]) * (1 - 2 * t * c1) - 1
        sg.append(seg); sn.append(net); w0s.append(w0); wends.append(end); turns.append(t)
    return IndexBook(list(picks), w0s, wends, np.array(turns),
                     pd.Series(np.concatenate(sg), index=E.out_days), pd.Series(np.concatenate(sn), index=E.out_days))


def style_books(P, E, src_dir, styles) -> dict[str, IndexBook]:
    """从存档的风格得分重建各风格指数 (与存档日收益逐日核对)。"""
    out = {}
    for s in styles:
        sc = pd.read_parquet(src_dir / f"style_score_{s}.parquet").reindex(index=P["univ"].index, columns=P["univ"].columns)
        out[s] = build_index(E, E.picks(sc.rank(axis=1)))
    arc = pd.read_csv(src_dir / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
    gap = max(float((out[s].gross - arc[s].reindex(out[s].gross.index)).abs().max()) for s in styles)
    assert gap < 1e-12, gap
    return out
