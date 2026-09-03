"""Strategy: LIANGYI_SIXIANG_CTA — 两仪四象自适应趋势择时 (多/平长头版)

SPEC: strategy/panyue/timing/liangyi_sixiang_cta/SPEC.md

市场效率 (EF) → 平滑效率 (EFMA) → 动态自适应周期 (MER) → 成交量加权价格动能 (LY)
→ 两仪四象信号 (LYSX). LYSX>0 满仓持 ETF, LYSX<=0 清仓持现金 (标准版不做空; 空头
股指期货腿见临时研究脚本 scripts/short_leg_overlay.py, 不入引擎/不入库).

3 子类 (同一方法 × 3 个宽基 ETF):
  Strategy        — 沪深300 510300.XSHG (主类)
  StrategyCSI500  — 中证500 510500.XSHG
  StrategyCSI1000 — 中证1000 512100.XSHG (2016-11 起)

★ P13 时点铁律 (T0 出信号 / T+1 收盘调仓):
  prepare() 一次性算出 LYSX 因果全序列 (每个 LYSX[d] 只用 close/vol ≤ d, 由 rolling/
  ewm/cumsum 的因果性保证). handle_bar(T) 取 **严格早于 T 的最后一个** 信号值 (= T-1),
  当根 T 以 current_bar 收盘价撮合 → 等价 "T0=T-1 出信号 / T0+1=T 收盘成交". 杜绝当日
  信号当日成交的前视.

★ 数据: ETF 后复权 close + volume (matrix), 信号与撮合同源 (量价动能在所交易 ETF 自身
  序列上算, 符合原 TDX 公式 CLOSE/VOL 同源语义).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.data.matrix import MatrixAdapter  # ★ 仅 prepare() 内使用; handle_bar 禁用
from quant_core.strategy import StrategyBase

CLOSE_MATRIX = "ricequant_cn_etf_quote_1d_close"
VOLUME_MATRIX = "ricequant_cn_etf_quote_1d_volume"


def compute_lysx_series(close: np.ndarray, vol: np.ndarray, N1: int, N2: int) -> pd.Series:
    """两仪四象 LYSX 因果全序列 (TDX 公式逐字落地).

    EF   = MAX(HHV(C,N1)-LLV(C,N1), |C-REF(C,N1)|) / SUM(|C-REF(C,1)|, N1)
    EFMA = EMA(EF, N1)                              # 标准指数平滑 alpha=2/(N1+1)
    MER  = clip(INTPART(N1-(EFMA-0.5)*N2), 1, N1+ceil(0.5*N2))   # 动态窗口, trunc 向零取整
    LY   = SUM((C-REF(C,1))*V, MER)                 # 动态窗口累加 (cumsum 差分)
    LYSX = EMA(LY, N1)

    返回与输入等长的 pandas Series (前 warmup 段为 NaN). 每个 LYSX[t] 仅依赖 ≤t 数据.
    """
    c = pd.Series(np.asarray(close, dtype=float))
    v = pd.Series(np.asarray(vol, dtype=float))
    n = len(c)
    if n < N1 + 2:
        return pd.Series(np.full(n, np.nan))

    # 1) EF — 市场效率系数
    hhv = c.rolling(N1).max()
    llv = c.rolling(N1).min()
    numer = np.maximum((hhv - llv).to_numpy(), (c - c.shift(N1)).abs().to_numpy())
    denom = c.diff().abs().rolling(N1).sum()
    denom_arr = denom.to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        ef_arr = np.where(denom_arr != 0, numer / denom_arr, 0.0)
    ef = pd.Series(ef_arr)

    # 2) EFMA — 平滑效率 (TDX EMA = 标准指数, adjust=False 递归)
    efma = ef.ewm(span=N1, adjust=False).mean()
    efma_arr = efma.to_numpy()

    # 3) MER — 动态自适应周期 (整数 + clip 护栏)
    mer_max = N1 + math.ceil(0.5 * N2)
    mer_raw = np.trunc(N1 - (efma_arr - 0.5) * N2)        # INTPART = 向零取整
    mer = np.clip(mer_raw, 1, mer_max)
    mer = np.where(np.isnan(mer), 1, mer).astype(int)

    # 4) LY — 成交量加权价格动能 (动态窗口累加)
    pv = (c.diff() * v).fillna(0.0).to_numpy()            # (C[i]-C[i-1])*V[i]
    cum = np.cumsum(pv)
    ly = np.full(n, np.nan)
    for t in range(N1, n):
        if np.isnan(efma_arr[t]):
            continue
        lo = t - mer[t]                                   # 累加 [t-MER+1 .. t] = cum[t]-cum[t-MER]
        prev = cum[lo] if lo >= 0 else 0.0
        ly[t] = cum[t] - prev

    # 5) LYSX — 两仪四象信号
    lysx = pd.Series(ly).ewm(span=N1, adjust=False).mean()
    return lysx


class _LiangyiSixiangMixin:
    """两仪四象趋势择时共享逻辑 mixin.

    ★ 故意**不继承 StrategyBase** — 使 registry.load_strategy_classes 的 issubclass 过滤
      跳过本 mixin (不当作可运行策略), 仅收集下方 3 个具体子类. 具体类多继承
      (_LiangyiSixiangMixin, StrategyBase), MRO 保证 mixin 的方法/属性优先于 StrategyBase 默认.
    """

    author = "panyue"
    version = "0.1.0"
    category = "timing"
    market = "CN_STOCK"           # ETF 经 bridge 注册为 CS, market 标 CN_STOCK
    frequency = "D"
    origin = "self_designed"
    tags = {"horizon": "D", "asset": "fund", "turnover": "mid"}

    OBID: str | None = None       # 子类覆盖: 交易 ETF
    N1: int = 10                  # 网格搜索定版后覆盖
    N2: int = 20

    def prepare(self, context: dict) -> None:
        """rqalpha event loop 启动前一次性预算 LYSX 因果全序列 (MatrixAdapter 唯一合法落点)."""
        matrix_root = context.get("matrix_root") or ".data/matrix"
        ma = MatrixAdapter(matrix_root)
        close_panel = ma.load_panel(CLOSE_MATRIX)
        vol_panel = ma.load_panel(VOLUME_MATRIX)

        obid = self.OBID
        if obid not in close_panel.columns:               # 兼容 .SH 命名兜底
            alt = obid.replace(".XSHG", ".SH").replace(".XSHE", ".SZ")
            obid = alt if alt in close_panel.columns else obid

        c = close_panel[obid].dropna()
        v = vol_panel[obid].reindex(c.index)
        sig = compute_lysx_series(c.to_numpy(), v.to_numpy(), self.N1, self.N2)
        sig.index = c.index                               # 按日期索引 (因果信号)
        self._signal = sig
        self._universe_obids = [self.OBID]                # StrategyRunner 读此设 universe

    def init(self, context) -> None:
        context.obid = self.OBID
        context.cur_target = None

    def handle_bar(self, context, bar_dict) -> None:
        sig = self._signal
        cutoff = pd.Timestamp(context.now).normalize()    # 当前 bar 日期 T
        prior = sig.index < cutoff                        # 严格早于 T → 取 T-1 的信号
        if not prior.any():
            return
        val = sig.to_numpy()[prior][-1]
        if val is None or np.isnan(val):
            return
        target = 1.0 if val > 0.0 else 0.0                # LYSX>0 满仓 / <=0 清仓
        if target != context.cur_target:
            order_target_percent(context.obid, target)
            context.cur_target = target


class Strategy(_LiangyiSixiangMixin, StrategyBase):
    """主类 — 两仪四象·沪深300 (510300 ETF)."""

    strategy_code = "LIANGYI_SIXIANG_CTA_HS300_V1"
    strategy_name = "两仪四象·沪深300择时"
    description = "两仪四象自适应趋势择时 — 沪深300 (510300ETF), LYSX>0 满仓 / ≤0 清仓"
    OBID = "510300.XSHG"
    N1 = 12  # 网格定版 (统一稳健高地)
    N2 = 20


class StrategyCSI500(_LiangyiSixiangMixin, StrategyBase):
    """两仪四象·中证500 (510500 ETF)."""

    strategy_code = "LIANGYI_SIXIANG_CTA_CSI500_V1"
    strategy_name = "两仪四象·中证500择时"
    description = "两仪四象自适应趋势择时 — 中证500 (510500ETF), LYSX>0 满仓 / ≤0 清仓"
    OBID = "510500.XSHG"
    N1 = 12  # 网格定版 (CSI500 最佳: Sh0.40>买入持有0.32)
    N2 = 20


class StrategyCSI1000(_LiangyiSixiangMixin, StrategyBase):
    """两仪四象·中证1000 (512100 ETF, 2016-11 起)."""

    strategy_code = "LIANGYI_SIXIANG_CTA_CSI1000_V1"
    strategy_name = "两仪四象·中证1000择时"
    description = "两仪四象自适应趋势择时 — 中证1000 (512100ETF, 2016-11起), LYSX>0 满仓 / ≤0 清仓"
    OBID = "512100.XSHG"
    N1 = 12  # 网格定版 (统一稳健高地)
    N2 = 20
