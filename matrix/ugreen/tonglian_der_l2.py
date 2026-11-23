"""通联 DER 日频特征 · 逐笔成交 / 逐笔委托类 (owner: TONGLIAN_H2L_DER; 研究项目 factor/panyue/tonglian_factors §13.6)。

上游 raw ``.data/raw/derived/cn_eq_stock_tonglian_der_l2/<yyyymmdd>.parquet``
(管线 data/pipeline/sources/ugreen/tonglian_der/build_l2.py, NAS 成交配对 + 撤单配对逐股逐日算出; 公式按通联 DER 真值反推)。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW = ".data/raw/derived/cn_eq_stock_tonglian_der_l2"
_PREFIX = "ugreen_cn_eq_stock_tlder_1d_"
DESC = {'ACT': '中+大+特大单 (主动买 − 主动卖) / (主动买 + 主动卖); 分档按委托当日累计成交额', 'S_ACT': '小单 (<4 万) 主动净买入占比', 'M_ACT': '中单 (4~20 万) 主动净买入占比', 'L_ACT': '大单 (20~100 万) 主动净买入占比', 'X_ACT': '特大单 (≥100 万) 主动净买入占比', 'NET_ACTIVE_INT_OPEN': '[09:30,10:00) (主动买 − 主动卖) / 成交额', 'INTENT_RATIO_OPEN': '同 NET_ACTIVE_INT_OPEN', 'INTENT_INT_OPEN': '同 NET_ACTIVE_INT_OPEN (近似)', 'ACTIVE_NET_BUY_INT_OPEN': '[09:30,09:59) (主动买 − 主动卖) / 成交额', 'ACTIVE_NET_BUY_INT_INTRA': '[10:00,14:26) (主动买 − 主动卖) / 成交额', 'ACTIVE_BUY_RATIO_INTRA': '[10:00,14:26) 主动买 / (主动买 + 主动卖) (近似)', 'BUY_ACTIVE_RATE': '连续竞价主动买 / (主动买 + 主动卖) (近似)', 'SELL_ACTIVE_RATE': '连续竞价主动卖 / (主动买 + 主动卖) (近似)', 'BUY_NUMBER': '当日有成交的不同买单数', 'SELL_NUMBER': '当日有成交的不同卖单数', 'SELL_PLUS_BUY': '买单数 + 卖单数', 'SELL_SUB_BUY': '卖单数 − 买单数', 'WEIGHTED_PRICE': '全天成交额 / 成交量', 'BUY_CONCENTRATE': '成交额前 500 笔买单占全部买单成交额', 'SELL_CONCENTRATE': '成交额前 500 笔卖单占比', 'ORDER_CONCENTRATE': '前 500 笔买 + 卖单占比', 'NET_BUY_CONCENTRATE': '买单集中度 − 卖单集中度', 'APT_EIGHTY': '委托平均单笔成交额的 80 分位', 'BUYSELL_SHEET': '(卖单数 − 买单数) / √(卖单数 + 买单数) (近似)', 'BIGBUY_BIGSELL_1P0': '成交额 ≥ 均值 + 1 倍标准差 的委托成交额占比 (近似)', 'NET_BUY_RATIO_L': '2 万以上买单成交额占比 − 2 万以上卖单占比 (近似)', 'BUY_RATIO_L': '前 500 笔买单成交额占比 (近似)', 'SELL_RATIO_L': '前 500 笔卖单成交额占比 (近似)', 'MARKET_OR': '市价委托量 / 全部委托量 (深市)', 'MARKET_LIMIT_OR': '市价委托量 / 限价委托量', 'MARKET_BUY_MARKET_OR': '市价买量 / 市价委托量', 'MARKET_B_LIMIT_B_OR': '市价买量 / 限价买量', 'MARKET_S_LIMIT_S_OR': '市价卖量 / 限价卖量', 'MARKET_B_LIMIT_S_OR': '市价买量 / 限价卖量', 'MARKET_S_LIMIT_B_OR': '市价卖量 / 限价买量', 'LIMIT_BUY_LIMIT_OR': '限价买量 / 限价委托量 (近似)', 'S_ORDER_RATIO': '<4 万委托金额占比', 'M_ORDER_RATIO': '4~20 万委托金额占比', 'L_ORDER_RATIO': '20~100 万委托金额占比', 'XLS_ORDER_RATIO': '≥100 万委托金额占比', 'TRADE_CBUY_RATIO': '买撤单量 / 成交量 (近似)', 'TRADE_CSELL_RATIO': '卖撤单量 / 成交量 (近似)', 'TRADE_CRATIO': '撤单量 / 成交量 (近似)'}
GROUPS = {"Trade": ['ACT', 'S_ACT', 'M_ACT', 'L_ACT', 'X_ACT', 'NET_ACTIVE_INT_OPEN', 'INTENT_RATIO_OPEN', 'INTENT_INT_OPEN', 'ACTIVE_NET_BUY_INT_OPEN', 'ACTIVE_NET_BUY_INT_INTRA', 'ACTIVE_BUY_RATIO_INTRA', 'BUY_ACTIVE_RATE', 'SELL_ACTIVE_RATE', 'BUY_NUMBER', 'SELL_NUMBER', 'SELL_PLUS_BUY', 'SELL_SUB_BUY', 'WEIGHTED_PRICE', 'BUY_CONCENTRATE', 'SELL_CONCENTRATE', 'ORDER_CONCENTRATE', 'NET_BUY_CONCENTRATE', 'APT_EIGHTY', 'BUYSELL_SHEET', 'BIGBUY_BIGSELL_1P0', 'NET_BUY_RATIO_L', 'BUY_RATIO_L', 'SELL_RATIO_L'], "Order": ['MARKET_OR', 'MARKET_LIMIT_OR', 'MARKET_BUY_MARKET_OR', 'MARKET_B_LIMIT_B_OR', 'MARKET_S_LIMIT_S_OR', 'MARKET_B_LIMIT_S_OR', 'MARKET_S_LIMIT_B_OR', 'LIMIT_BUY_LIMIT_OR', 'S_ORDER_RATIO', 'M_ORDER_RATIO', 'L_ORDER_RATIO', 'XLS_ORDER_RATIO', 'TRADE_CBUY_RATIO', 'TRADE_CSELL_RATIO', 'TRADE_CRATIO']}
_KNOWN_LIMITS = (
    "2020-01-02 起; 沪市 2021-07-23 前无委托流 (主动方判定 / 委托类列在沪市缺失或失真)",
    "主动方: 一侧委托缺失 → 缺失侧主动, 两侧都在 → 委托号较大一侧; 委托分档按该委托当日累计成交额",
    "委托提交表 = 成交配对首笔成交行 ∪ 撤单配对中从未成交的委托; 收盘仍挂着的委托不可见",
    "说明里标「近似」的列对通联真值未达 0.95",
)


def _out(col: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"{_PREFIX}{col.lower()}",
        md_overrides={
            "transform_desc": f"OTV (ann==biz=交易日); 逐股逐日逐笔派生 → {col}",
            "derivation": DESC[col],
            "raw_path": _RAW,
            "extract_snippet": f"build_l2.compute_day → {col}; SPEC factor/panyue/tonglian_factors §13.6",
        },
    )


def _build(ctx, cols: list[str]) -> dict[str, pd.DataFrame]:
    import duckdb

    root = Path(ctx.project_root)
    con = duckdb.connect()
    con.execute("SET threads=8")
    sel = ", ".join(f'"{c}"' for c in cols)
    df = con.execute(f"""
        SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, symbol, {sel}
        FROM read_parquet('{root / _RAW}/*.parquet', filename=true, union_by_name=true)""").df()
    con.close()
    if df.empty:
        raise ValueError(f"raw 为空: {root / _RAW}")
    df["date"] = pd.to_datetime(df["date"])
    if ctx.since is not None:
        df = df[df["date"] >= ctx.since]
    days = pd.DatetimeIndex(sorted(df["date"].unique()))
    frames = {}
    for c in cols:
        long = df[["date", "symbol", c]].rename(columns={c: "v"})
        long = long[np.isfinite(long["v"])]
        pit = ctx.to_pit(long, symbol="symbol", value="v", ann_date="date")
        full = pd.MultiIndex.from_arrays([days, days], names=pit.index.names)
        frames[f"{_PREFIX}{c.lower()}"] = pit.reindex(full)
    return frames


class _TonglianDerL2Base(BaseMatrix):
    """逐笔类 2 组共用属性与构建逻辑。"""

    matrix_class = "source_normalized"
    source = "ugreen"
    author = "panyue"
    owner_code = "TONGLIAN_H2L_DER"
    matrix_source = "raw cn_eq_stock_tonglian_der_l2 (NAS 成交配对 + 撤单配对派生)"
    scope = "A 股沪深, 2020-01-02 起 (沪市 2021-07-23 前委托类缺失)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    _group = ""

    def build(self, ctx):
        return _build(ctx, GROUPS[self._group])


class TonglianDerL2TradeMatrix(_TonglianDerL2Base):
    """通联 DER 逐笔类 · Trade 组 28 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_act"
    _group = "Trade"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli l2-range <YYYYMMDD> <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_act --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日逐笔成交 / 委托派生 → 通联 DER Trade 组"
    derivation = DESC["ACT"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Trade"])),)
    outputs = (
        _out("ACT"),
        _out("S_ACT"),
        _out("M_ACT"),
        _out("L_ACT"),
        _out("X_ACT"),
        _out("NET_ACTIVE_INT_OPEN"),
        _out("INTENT_RATIO_OPEN"),
        _out("INTENT_INT_OPEN"),
        _out("ACTIVE_NET_BUY_INT_OPEN"),
        _out("ACTIVE_NET_BUY_INT_INTRA"),
        _out("ACTIVE_BUY_RATIO_INTRA"),
        _out("BUY_ACTIVE_RATE"),
        _out("SELL_ACTIVE_RATE"),
        _out("BUY_NUMBER"),
        _out("SELL_NUMBER"),
        _out("SELL_PLUS_BUY"),
        _out("SELL_SUB_BUY"),
        _out("WEIGHTED_PRICE"),
        _out("BUY_CONCENTRATE"),
        _out("SELL_CONCENTRATE"),
        _out("ORDER_CONCENTRATE"),
        _out("NET_BUY_CONCENTRATE"),
        _out("APT_EIGHTY"),
        _out("BUYSELL_SHEET"),
        _out("BIGBUY_BIGSELL_1P0"),
        _out("NET_BUY_RATIO_L"),
        _out("BUY_RATIO_L"),
        _out("SELL_RATIO_L"),
    )


class TonglianDerL2OrderMatrix(_TonglianDerL2Base):
    """通联 DER 逐笔类 · Order 组 15 列。"""

    matrix_name = "ugreen_cn_eq_stock_tlder_1d_market_or"
    _group = "Order"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli l2-range <YYYYMMDD> <YYYYMMDD> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_tlder_1d_market_or --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日逐笔成交 / 委托派生 → 通联 DER Order 组"
    derivation = DESC["MARKET_OR"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Order"])),)
    outputs = (
        _out("MARKET_OR"),
        _out("MARKET_LIMIT_OR"),
        _out("MARKET_BUY_MARKET_OR"),
        _out("MARKET_B_LIMIT_B_OR"),
        _out("MARKET_S_LIMIT_S_OR"),
        _out("MARKET_B_LIMIT_S_OR"),
        _out("MARKET_S_LIMIT_B_OR"),
        _out("LIMIT_BUY_LIMIT_OR"),
        _out("S_ORDER_RATIO"),
        _out("M_ORDER_RATIO"),
        _out("L_ORDER_RATIO"),
        _out("XLS_ORDER_RATIO"),
        _out("TRADE_CBUY_RATIO"),
        _out("TRADE_CSELL_RATIO"),
        _out("TRADE_CRATIO"),
    )
