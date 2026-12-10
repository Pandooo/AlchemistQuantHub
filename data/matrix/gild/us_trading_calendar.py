"""gild 美股全市场交易日历 matrix (class-base)。

背景 (2026-09-11): `quant_core.factor.execute` / `factor.backtest` 的日频时间轴统一走
"地区标准交易日历" matrix (`TRADING_CALENDAR_MATRIX_BY_REGION`), 此前只有 cn / hk 两个地区,
美股因子被回退到 CN 日历 —— 每年丢约 16 个美股交易日 (春节周 / 清明 / 五一 / 端午 / 中秋 / 国庆周)、
插入约 8 个空行 (MLK / 总统日 / 耶稣受难日 / 阵亡将士日 / 独立日 / 劳动节 / 感恩节 / 圣诞)。
本 matrix 提供 `us` 地区的标准日历, 与 `ricequant_cn_all_market_trading_calendar_1d_is_open`
同构: MultiIndex(ann_date=biz_date=交易日) × [region] 的 is_open=1.0 宽表, 只列开市日。

日轴来源: 直接投影 `gild_us_eq_stock_1d_close` 的日期轴 —— 该轴由 gild 美股日行情按
"当日 ≥ 100 只报价" 阈值剔除休市日得到 (见 matrix/gild/us_eq_stock_chain.py::trading_day_axis),
1990-01-02 起。用 close matrix 而非重新从 raw 推导, 是为了保证日历与价格轴**逐日恒等**
(执行器按日历切窗, 日历与价格轴不一致会再次制造空行/丢日)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_CLOSE = "gild_us_eq_stock_1d_close"
MIN_SESSIONS = 5000   # fail-closed: 1990-2026 应有 ~9,200 个交易日


class GildUsAllMarketTradingCalendar1dIsOpenMatrix(BaseMatrix):
    matrix_name = "gild_us_all_market_trading_calendar_1d_is_open"
    source = "gild"
    author = "panyue"
    matrix_source = f"{_CLOSE} 的日期轴 (gild US_DailyQuote, ≥100 只报价的交易日)"
    transform_desc = (
        "close matrix 的 ann_date 轴 → MultiIndex(ann_date=biz_date=trading_date) × [us] is_open=1.0"
    )
    derivation = (
        "source_normalized: 开市日 = 价格事实矩阵存在的日期 (行情层已按 100 只报价阈值剔休市日); "
        "matrix 只列开市日, 值 1.0"
    )
    owner_code = "data/matrix/gild/us_trading_calendar.py"
    rebuild_hint = f"{_CLOSE} 重建或增量更新后一起重建本矩阵 (日历必须与价格轴逐日恒等)"
    scope = "美股 (NYSE/NASDAQ/AMEX 主板) 全市场交易日 1990-至今; quant_core 执行器/回测 `us` 地区标准日历"
    adjusted = "not applicable"
    frequency = "1d"
    known_limitations = (
        "只到 gild 行情水位 (无未来日期); 与 ricequant CN 日历可延伸到年末不同, 跨水位的持有期在回测中会被截断。",
        "早收市日 (如感恩节次日) 按正常 session 计; 不表示个股当日可交易。",
        "日轴按 ≥100 只报价阈值定义, 1990 年代早期 (覆盖稀薄) 若某开市日报价 <100 只会被判为休市 (实测 1990-2026 仅 7 个稀疏日, 且全是真实休市日)。",
        "FMP 官方日历 (fmp_us_all_market_trading_calendar_1d_is_open, 2005 起) 可作交叉校验, 本矩阵不依赖它以保留 1990-2004 历史。",
    )
    same_source_other = (
        {"name": _CLOSE, "relation": "本日历即其日期轴; 消费端 (execute_factor) 用本日历切窗时与价格轴逐日一致"},
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE, ref_type="matrix", fields=("close",)),
    )

    _region = "us"

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE, keep_ann=True)
        idx = close.index
        if isinstance(idx, pd.MultiIndex):
            level = "ann_date" if "ann_date" in idx.names else idx.names[0]
            idx = idx.get_level_values(level)
        dates = pd.DatetimeIndex(pd.to_datetime(idx, errors="coerce")).dropna().normalize()
        # 只保留至少有一只标的有报价的日期 (close 矩阵本身已如此, 此处为防御)
        has_quote = close.notna().any(axis=1).to_numpy()
        dates = pd.DatetimeIndex(dates[has_quote]).unique().sort_values()
        if len(dates) < MIN_SESSIONS:
            raise MatrixBuildError(
                f"gild 美股交易日历仅 {len(dates)} 个开市日 (< {MIN_SESSIONS}), 上游 {_CLOSE} 可能不完整"
            )
        index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
        return pd.DataFrame(
            1.0,
            index=index,
            columns=pd.Index([self._region], name="symbol"),
            dtype="float32",
        )
