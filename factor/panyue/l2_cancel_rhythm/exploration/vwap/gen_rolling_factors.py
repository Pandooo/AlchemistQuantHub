"""生成滚动 VWAP 截面因子 120 个 → exploration/factor_rolling_vwap.py (SPEC E19 第二阶段, 用户 2026-10-13「五档全铺开」)

因子 = 某滚动 15 分钟 VWAP 距离档的撤单笔数 (买卖合计, 全天) ÷ 同体量全天全部撤单笔数 (含无参照档)
维度: 距离 5 档 (0.2 / 0.5 / 1 / 2 %) × 体量 2 (小单 <4 万 / 大单 ≥100 万) × 时点 2 (下单 / 撤单)
      × 存活 2 (全部 / ≤10 秒) × 平滑 3 (不平滑 / 5 日 / 10 日)
依赖 matrix: matrix/ugreen/l2_cancel_vwdir.py 的 `vr_day_*` 类 (42 个)。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/vwap/gen_rolling_factors.py
"""
from __future__ import annotations

import pathlib

OUT = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_rolling_vwap.py")
MX = "ugreen_cn_eq_stock_l2cancel_1d_vr_day_{}_{}_c"
VOL = {"vs": ("VS", "小单"), "vx": ("VX", "大单")}
TP = {"o": ("O", "下单时刻"), "c": ("C", "撤单时刻")}
SV = {"a": ("A", "全部撤单"), "h": ("H", "≤10秒撤单")}
BAND = {"0": "≤0.2%", "1": "0.2–0.5%", "2": "0.5–1%", "3": "1–2%", "4": ">2%"}
SM = {1: "不平滑", 5: "5日", 10: "10日"}

HEAD = '''"""撤单研究 · 滚动 VWAP 截面因子 (SPEC E19 第二阶段, 120 个; 由 exploration/vwap/gen_rolling_factors.py 生成, 勿手改)

因子 = 某滚动 15 分钟 VWAP 距离档的撤单笔数 (买卖合计, 全天) ÷ 同体量全天全部撤单笔数 (含无参照档),
逐日比值 → N 日均 (min_periods=N) → 全市场截面 z-score。参照价 = 过去 15 根交易分钟 bar 的成交额 ÷ 成交量,
取测量时刻已收盘 bar; 距离档 0.2 / 0.5 / 1 / 2 %。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, STANDARDIZE_ZSCORE


def _window_mean(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个 bar 的均值; 不足 n 个 bar 或窗口内有缺失 → NaN (SPEC.4.4 D5 min_periods=N)。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].mean(axis=0, skipna=False)

def _safe_ratio(num: pd.DataFrame, den: pd.DataFrame) -> pd.DataFrame:
    """比例口径: 分母为 0 的标的当日置 NaN, 不给 0 也不给 1 (0 撤单不代表比例为 0)。"""
    d = den.reindex(columns=num.columns)
    return num.where(d > 0) / d.where(d > 0)
'''

CLS = '''

class {cls}(BaseFactor):
    """{name} — {desc}"""

    factor_code = "{code}"
    factor_name = "{name}"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "{desc}"
    origin = "self_built"

    dependencies = (
        Dependency("{num}", window={n}),
        Dependency("{den}", window={n}),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["{num}"], data["{den}"]), {n})
'''


def main() -> int:
    parts, n_cls = [HEAD], 0
    for v, (vc, vl) in VOL.items():
        for tp, (tc, tl) in TP.items():
            for sv, (sc, sl) in SV.items():
                for b, bl in BAND.items():
                    for n, nl in SM.items():
                        code = f"L2C6_RV_{vc}_{tc}{sc}_B{b}_N{n}"
                        name = f"滚动VWAP·{vl}·{tl}离滚动VWAP{bl}·{sl}占比·{nl}"
                        desc = (f"{vl}{sl}中{tl}委托价离滚动 15 分钟 VWAP {bl} 的笔数 ÷ 全天{vl}全部撤单笔数, "
                                f"逐日比值后 {'当日值' if n == 1 else f'{n} 日均值'}; 全市场截面 z-score。")
                        parts.append(CLS.format(cls=f"L2c6Rv{vc.title()}{tc}{sc}B{b}N{n}", code=code, name=name, desc=desc, n=n,
                                                num=MX.format(v, f"w{tp}{sv}{b}"), den=MX.format(v, "all")))
                        n_cls += 1
    OUT.write_text("".join(parts))
    print(f"写出 {OUT} · {n_cls} 个因子类")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
