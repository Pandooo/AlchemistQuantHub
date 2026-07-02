"""gild 注销回购金额日度宽表 — 权威生产口径 v3 (source_normalized)。

孤儿消融迁移 (2026-07-02): 源脚本 ``build_event_stream_matrices.py`` 的
``build_cancel_amount_gild`` 于管线收束时随脚本删除, 本文件自 git 历史
(d45e3335~1) 取回逻辑真搬。

背景: Wind 落地库断更 (水位 2025-01-25, 不再采购) → 聚源确立为唯一权威生产源。
字段语义经巨潮金标准验证 (002001 新和成 / 000925 众合科技 全生命周期对账):
    WriteOffPublDate = 注销完成公告日 (ann_date, 市场可见) — 锚定日
    ChangeRegDate    = 注销登记日 (真 biz, 本表未用但可追溯)
    BuybackSum       = 实际注销股数 (002001: 17,485,676 与公告逐位一致)
    BuybackMoney     = 实际回购金额 (002001: 500,019,703.22 精确到分, 终态补全)
口径 v3 (D9 补充裁决: 外币折算纳入):
    WriteOffPublDate 非空 + 排除 purpose∈{5 未达激励条件, 9 业绩补偿}
    + 外币 (H 股港币/B 股美元) 金额按注销公告日历史汇率中间价折算人民币
    + eventprocedure==1022 (实施完成) + percentage>=0.5%

fx 折算: 原脚本为逐行 as-of 循环 (仅外币小集合), 本类矢量化为按币种 merge_asof
(backward), 早于汇率起点回填最早值 — 迁移时与原实现逐字节 parity 验证。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_symbol_series

_CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"


def _fx_cny_convert(
    amounts: pd.Series,
    dates: pd.Series,
    currency_units: pd.Series,
    *,
    hkd: pd.DataFrame,
    usd: pd.DataFrame,
) -> pd.Series:
    """外币金额折算人民币 (币种码: 1420=CNY 原值 / 1100=HKD / 1000=USD; 其余 NaN)。

    按币种 merge_asof backward 取事件日最近中间价; 早于起点回填最早值
    (仅 6 笔 2009-2013 事件, 均在 2020 起回测窗口外)。
    """
    out = amounts.astype(float).copy()
    for cu, (table, col) in {
        1100: (hkd, "middle_referrence_rate"),
        1000: (usd, "value"),
    }.items():
        mask = (currency_units == cu).fillna(False)
        if not mask.any():
            continue
        events = pd.DataFrame(
            {
                "_ts": pd.to_datetime(dates[mask].values).astype("datetime64[ns]"),
                "_idx": dates[mask].index,
            }
        ).sort_values("_ts")
        fx_table = table.rename(columns={"date": "_ts", col: "_rate"})[["_ts", "_rate"]].copy()
        fx_table["_ts"] = pd.to_datetime(fx_table["_ts"]).astype("datetime64[ns]")
        rates = pd.merge_asof(events, fx_table, on="_ts", direction="backward")
        rates["_rate"] = rates["_rate"].fillna(float(table[col].iloc[0]))
        rate_by_idx = pd.Series(rates["_rate"].values, index=rates["_idx"].values)
        out.loc[rate_by_idx.index] = amounts.loc[rate_by_idx.index].astype(float) * rate_by_idx
    unknown = currency_units.notna() & ~currency_units.isin([1420, 1100, 1000])
    out[unknown.fillna(False)] = float("nan")
    return out


def _densify_to_calendar(wide: pd.DataFrame, cal_raw: pd.DataFrame) -> pd.DataFrame:
    """稀疏事件宽表 → A 股交易日历密集化 (原脚本逻辑原样搬运)。"""
    cal_df = cal_raw
    if isinstance(cal_df.index, pd.MultiIndex):
        cal_df = cal_df.copy()
        cal_df.index = pd.DatetimeIndex(cal_df.index.get_level_values("biz_date"))
    cal = pd.DatetimeIndex(cal_df[cal_df["cn"] == 1].index.unique()).sort_values()
    cal = cal[(cal >= wide.index.min()) & (cal <= max(wide.index.max(), cal[-1]))]
    off_cal = wide.index.difference(cal)
    if len(off_cal):
        next_td = pd.Series(cal, index=cal).reindex(wide.index.union(cal)).bfill().reindex(off_cal)
        mapped = wide.index.to_series()
        mapped.loc[off_cal] = next_td
        wide = wide.groupby(mapped.values).sum(min_count=1)
        wide.index = pd.DatetimeIndex(wide.index)
    wide = wide.reindex(cal)
    wide.index.name = "biz_date"
    return wide


class GildCancelAmountMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_buyback_1d_cancel_amount"
    matrix_class = "source_normalized"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.cn_eq_stock_buyback (LC_Buyback) - 注销回购金额日度宽表 (权威生产口径 v3)"
    transform_desc = (
        "source_normalized 稀疏宽表: WriteOffPublDate (注销完成公告日, ann) 锚定 + "
        "结构化目的码排除 purpose∈{5,9} + 外币 (H/B 股) 金额按注销公告日历史汇率折算人民币 "
        "(D9 补充裁决) + eventprocedure==1022 (实施完成) + percentage>=0.5%; "
        "同日多计划金额求和 pivot; 密集化到 A 股交易日历 (非事件日 NaN); "
        "ann==biz=注销公告日 (公告日才可见, 保守 PIT)。"
        "字段语义经巨潮金标准验证 (2026-06-12, 002001/000925 全生命周期对账)。"
        "Wind 落地库断更 (水位 2025-01-25 不再采购) → 聚源为唯一权威生产源。"
    )
    derivation = (
        "filter(WriteOffPublDate notna & purpose not in (5,9) & eventprocedure==1022 "
        "& percentage>=0.005) → fx_cny_convert(BuybackMoney, currencyunit, 汇率 as-of "
        "WriteOffPublDate) → groupby(WriteOffPublDate,symbol).sum() → pivot → reindex(交易日历)"
    )
    scope = "A 股全市场 (含科创板; 含 H/B 股外币回购 — 金额已按历史汇率折算人民币)"
    adjusted = "不复权 (事件金额, 外币已折算人民币)"
    frequency = "1d (稀疏)"
    known_limitations = (
        "稀疏宽表: 窗口 sum 后 0 应转 NaN (事件池外)",
        "BuybackMoney 多数案例为终态补全的实际回购金额 (002001 精确到分验证); "
        "但'变更用途部分注销'案例 (美的型: 大额回购计划仅部分股份注销) 仍按整计划金额高估",
        "快照表结构: purpose/eventprocedure 为终态值 — 仅在 WriteOffPublDate 锚定下 PIT 安全; "
        "若改用 FirstPublDate 锚定则构成前视 (终态码在方案公告日不可知)",
        "外币折算 (D9 补充): HKD 米筐中间价 (2014-01 起) / USD ifind EDB (2011-01 起); "
        "2014 前 6 笔用最早可得汇率回填 (均在 2020 起回测窗口外, 影响为零)",
    )
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact",
            "diff_desc": "米筐事实口径 (登记日锚定, 文本排除): 时点同日率 96%, 但 2026 年回填滞后少 36%",
        },
        {
            "path": "matrix/wind_cn_eq_stock_buyback_1d_cancel_amount",
            "diff_desc": "Wind 口径 (回购完毕公告锚定, 早注销公告 ~52 天): 数据止 2025-01-25 已断更, 仅存档对照",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_buyback",
            ref_type="raw",
            fields=(
                "secucode",
                "exchange",
                "writeoffpubldate",
                "buybackpurpose",
                "percentage",
                "buybackmoney",
                "currencyunit",
                "eventprocedure",
            ),
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_fx_exchange_rate",
            ref_type="raw",
            fields=("currency_pair", "date", "middle_referrence_rate"),
        ),
        MatrixDependency(
            ref=".data/raw/ifind/edb_data",
            ref_type="raw",
            fields=("date", "value"),
        ),
        MatrixDependency(ref=_CALENDAR_MATRIX, ref_type="matrix"),
    )

    def build(self, ctx):
        raw = pd.read_parquet(ctx.project_root / ".data/raw/gild/cn_eq_stock_buyback/all.parquet")
        raw["wo"] = pd.to_datetime(raw["writeoffpubldate"])
        sel = raw[
            raw["wo"].notna()
            & ~raw["buybackpurpose"].isin([5, 9])
            & (raw["eventprocedure"] == 1022)
            & (raw["percentage"] >= 0.005)
            & raw["buybackmoney"].notna()
            & (raw["buybackmoney"] > 0)
        ].copy()
        sel["event_date"] = sel["wo"]
        code = sel["secucode"].astype(str).str.zfill(6)
        sel["symbol"] = normalize_symbol_series(code + "." + sel["exchange"].astype(str), "stock")

        fx = pd.read_parquet(ctx.project_root / ".data/raw/ricequant/cn_fx_exchange_rate/snapshot.parquet")
        hkd = (
            fx[fx["currency_pair"] == "HKDCNY"][["date", "middle_referrence_rate"]]
            .dropna()
            .sort_values("date")
        )
        hkd["date"] = pd.to_datetime(hkd["date"])
        usd = pd.read_parquet(ctx.project_root / ".data/raw/ifind/edb_data/cn_fx_usdcny_mid_1d.parquet")
        usd = usd[["date", "value"]].dropna().sort_values("date")
        usd["date"] = pd.to_datetime(usd["date"])
        sel["buy_back_value"] = _fx_cny_convert(
            sel["buybackmoney"], sel["wo"], sel["currencyunit"], hkd=hkd, usd=usd
        )
        sel = sel[sel["buy_back_value"].notna()]

        wide = (
            sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
        )
        cal_raw = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return _densify_to_calendar(wide, cal_raw)
