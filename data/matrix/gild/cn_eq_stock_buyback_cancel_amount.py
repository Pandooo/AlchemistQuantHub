"""gild cn_eq_stock_buyback dataset 的 matrix 类 (一 dataset 一文件, 共享 raw/fx 装载)。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_buyback/all.parquet``
改为原表镜像 ``LC_Buyback`` + ``SecuMain`` (公司轴)。原表按 CompanyCode 组织,
上一代在导出侧 JOIN 出 secucode / exchange 两列, 这层 JOIN 挪到构建层; 口径过滤、
外币折算、日历密集化全部不动。

★ 顺带修一处目录纪律: 上一代两个 build() 都直接 `pd.read_parquet(<硬编码路径>)`,
  绕过 ctx.load_raw —— 依赖声明与实际读的文件不一致也没人发现。现在走 ctx。

★ 换码公司的回购计划现在两个代码都能取到。上一代 SQL 用
  `ROW_NUMBER() OVER (PARTITION BY CompanyCode ORDER BY ListedDate) = 1`,
  一个 CompanyCode 只落一个 SecuCode, 取的是**上市最早**的那个 —— 对换码公司
  正好是已退市的旧代码, 于是活跃的新代码取不到自家回购。涉及 5 家公司 15 条计划:
  600087/601975 招商南油、601268/601399 国机重装、000765/001267 汇绿生态、
  833994/301321 与 831204/603409 两家转板公司。
  代价是这 15 条计划在两个代码上各出现一次, 做截面金额加总的下游要去重。

- ``GildBuybackEventMatrix``  → gild_cn_eq_stock_buyback_event (raw_state 事件长表, 通用资产)
- ``GildCancelAmountMatrix``  → gild_cn_eq_stock_buyback_1d_cancel_amount (注销口径化派生宽表 v3)

孤儿消融迁移 (2026-07-02): 源脚本 ``build_event_stream_matrices.py`` 的
``build_cancel_amount_gild`` / ``build_gild_buyback_event`` 于管线收束时随脚本删除,
本文件自 git 历史 (d45e3335~1) 取回逻辑真搬。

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

from data.matrix.gild.cn_identity import COMPANY_MARKETS, DEFAULT_CATEGORIES
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_symbol_series

_CALENDAR_MATRIX = "ricequant_cn_all_market_trading_calendar_1d_is_open"

_BUYBACK = ".data/raw/gild/LC_Buyback"
_SECU = ".data/raw/gild/SecuMain"
_SECU_COLS = ("companycode", "secucode", "secumarket", "secucategory")

#: 交易所字面量 —— 拼进 `<代码>.<后缀>` 交给 normalize_symbol_series
_EXCHANGE = {83: "SH", 90: "SZ", 18: "BJ"}


def _load_buyback(ctx, raw_dep, secu_dep) -> pd.DataFrame:
    """LC_Buyback 原表 + 公司轴 → 补上 secucode / exchange 两列。

    ★ 用 merge 不用 map: 一个 companycode 可以对应多个 A 股代码 (换码/转板),
      这类计划在每个代码上各出现一行。
    """
    raw = ctx.load_raw(raw_dep, loader={"select_columns": list(raw_dep.fields)})
    secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})
    codes = secu[
        secu["secucategory"].isin(DEFAULT_CATEGORIES)
        & secu["secumarket"].isin(COMPANY_MARKETS)
    ].copy()
    codes = codes[codes["secucode"].astype(str).str.match(r"^\d{6}$")]
    codes["exchange"] = codes["secumarket"].astype(int).map(_EXCHANGE)
    codes = codes[["companycode", "secucode", "exchange"]].dropna()
    return raw.merge(codes, on="companycode", how="inner")


def _load_fx_tables(project_root) -> tuple[pd.DataFrame, pd.DataFrame]:
    """装载 HKDCNY (米筐中间价) / USDCNY (ifind EDB) 汇率表 (本 dataset 两类共用)。"""
    fx = pd.read_parquet(project_root / ".data/raw/ricequant/cn_fx_exchange_rate/snapshot.parquet")
    hkd = (
        fx[fx["currency_pair"] == "HKDCNY"][["date", "middle_referrence_rate"]]
        .dropna()
        .sort_values("date")
    )
    hkd["date"] = pd.to_datetime(hkd["date"])
    usd = pd.read_parquet(project_root / ".data/raw/ifind/edb_data/cn_fx_usdcny_mid_1d.parquet")
    usd = usd[["date", "value"]].dropna().sort_values("date")
    usd["date"] = pd.to_datetime(usd["date"])
    return hkd, usd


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


# ⚠ 上游 matrix 已删除 (2026-09-18): `wind_cn_eq_stock_buyback_1d_cancel_amount`
#   原建自上一代 wind raw (wind_legacy), 该 raw 已退役删除, matrix 类与产物一并移除。
#   需要这些数据就基于新的 wind 原表镜像 (.data/raw/wind/, 90 张表) 重建 matrix ——
#   不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 导出时做过 WHERE 裁剪)。
class GildCancelAmountMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_buyback_1d_cancel_amount"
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
        "★ 2026-09-16 起换码/转板公司的回购计划在新旧两个代码上各出现一次 (5 家公司 "
        "15 条计划), 做截面金额加总的下游要去重; 上一代只落上市最早的那个代码, "
        "对换码公司正好是已退市的旧代码。",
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
            ref=_BUYBACK,
            ref_type="raw",
            fields=(
                "companycode",
                "writeoffpubldate",
                "buybackpurpose",
                "percentage",
                "buybackmoney",
                "currencyunit",
                "eventprocedure",
            ),
        ),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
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
        raw = _load_buyback(ctx, self.dependencies[0], self.dependencies[1])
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

        hkd, usd = _load_fx_tables(ctx.project_root)
        sel["buy_back_value"] = _fx_cny_convert(
            sel["buybackmoney"], sel["wo"], sel["currencyunit"], hkd=hkd, usd=usd
        )
        sel = sel[sel["buy_back_value"].notna()]

        wide = (
            sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
        )
        cal_raw = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return _densify_to_calendar(wide, cal_raw)


_EVENT_RENAME = {
    "firstpubldate": "first_publ_date",
    "advancedate": "advance_date",
    "meetpassdate": "meet_pass_date",
    "startdate": "start_date",
    "enddate": "end_date",
    "writeoffpubldate": "write_off_publ_date",
    "changeregdate": "change_reg_date",
    "buybacksum": "buyback_sum",
    "buybackmoney": "buyback_money",
    "buybackprice": "buyback_price",
    "buybackpurpose": "buyback_purpose",
    "eventprocedure": "event_procedure",
    "eventprocedesc": "event_proc_desc",
    "sharetype": "share_type",
    "currencyunit": "currency_unit",
}


class GildBuybackEventMatrix(BaseMatrix):
    """聚源回购计划事件长表 (通用资产, 策略级消费入口, 2026-06-12)。

    孤儿消融迁移: 逻辑真搬自 git 历史 ``build_event_stream_matrices.py``
    ``build_gild_buyback_event`` (d45e3335~1); symbol 归一由逐行 map 换
    ``normalize_symbol_series`` (输出逐字节一致), fx 折算复用本文件矢量化
    ``_fx_cny_convert`` (仅对 write_off_publ_date 非空行折算 — 无注销公告即无折算锚点,
    原值进 buyback_money_cny)。消费方 = 策略 persistent_buyback_cancel (SPEC D7/D9)。
    """

    matrix_name = "gild_cn_eq_stock_buyback_event"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.cn_eq_stock_buyback (LC_Buyback) - A股回购计划事件长表 (权威生产源)"
    transform_desc = (
        "事件长表 raw_state (非 OTV pivot): 保留全部计划行 (含未注销/外币计价 — "
        "通用资产不绑定策略过滤), symbol 归一 Wind 格式, 列名 snake_case。"
        "字段语义经巨潮金标准验证 (2026-06-12, 002001/000925 全生命周期对账): "
        "write_off_publ_date=注销完成公告日(ann, 信号安全锚点) / change_reg_date=注销登记日(真 biz) / "
        "buyback_sum=实际注销股数(逐位一致) / buyback_money=实际回购金额(精确到分)。"
        "★ buyback_money_cny=人民币折算金额 (D9 补充裁决: H/B 股外币回购注销的股本收缩"
        "增厚真实, 按注销公告日历史汇率中间价折算 — HKD 米筐 get_exchange_rate / "
        "USD ifind EDB; 下游统一消费此列)。"
        "★ 快照表 PIT 纪律: purpose/procedure/金额为终态补全值, 仅在 write_off_publ_date "
        "锚定下 PIT 安全; first_publ_date 锚定+终态字段过滤=结构性前视 (米筐 INT 教训)。"
    )
    scope = "A 股全市场 (含科创板; 含 H/B 股回购行 — 金额已折算入 buyback_money_cny)"
    adjusted = "不复权 (事件流)"
    frequency = "event"
    time_range_col = "first_publ_date"
    known_limitations = (
        "快照表 (一计划一行渐进补全): 终态字段以 write_off_publ_date 锚定才 PIT 安全",
        "buyback_money 在'变更用途部分注销'案例 (美的型) 按整计划金额高估",
        "注销策略口径 (D9): write_off_publ_date notna & buyback_purpose∉{5,9} & "
        "event_procedure==1022 & percentage>=0.005, 金额用 buyback_money_cny",
        "percentage 为小数 (0.005=0.5%); buyback_money 原币元, buyback_money_cny 人民币元",
        "外币折算: 2014 前 6 笔 (2009-2013) 用最早可得汇率回填 — 均在 2020 起回测窗口外; "
        "USDCNY 截至 2026-04, 新 USD 事件 as-of 用末值 (B 股美元回购近年绝迹, 风险可忽略)",
    )
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_buy_back_event",
            "diff_desc": "米筐事件长表 (文本 purpose 无结构化码, write_off_date 2026 回填滞后): 退为对照源",
        },
    )
    same_source_other = (
        {
            "path": "matrix/gild_cn_eq_stock_buyback_1d_cancel_amount",
            "diff_desc": "本表的注销口径化派生宽表 (date×symbol 金额), 供 factor Dependency 消费",
        },
    )
    dependencies = (
        MatrixDependency(
            ref=_BUYBACK,
            ref_type="raw",
            fields=(*_EVENT_RENAME, "companycode", "percentage"),
        ),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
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
    )

    def build(self, ctx):
        raw = _load_buyback(ctx, self.dependencies[0], self.dependencies[1])
        df = raw[raw["firstpubldate"].notna() & raw["secucode"].notna()].copy()
        code = df["secucode"].astype(str).str.zfill(6)
        df["symbol"] = normalize_symbol_series(code + "." + df["exchange"].astype(str), "stock")
        df = df.rename(columns=_EVENT_RENAME)
        cols = ["symbol", *_EVENT_RENAME.values(), "percentage"]
        df = df[cols].sort_values(["symbol", "first_publ_date"]).reset_index(drop=True)
        # D9 补充裁决 (2026-06-12): 外币 (H/B 股) 回购金额按注销公告日历史汇率折算人民币
        #   — 仅 write_off_publ_date 非空行有折算锚点; 其余行原值进 buyback_money_cny
        hkd, usd = _load_fx_tables(ctx.project_root)
        has_wo = df["write_off_publ_date"].notna()
        df["buyback_money_cny"] = df["buyback_money"].astype(float)
        df.loc[has_wo, "buyback_money_cny"] = _fx_cny_convert(
            df.loc[has_wo, "buyback_money"],
            df.loc[has_wo, "write_off_publ_date"],
            df.loc[has_wo, "currency_unit"],
            hkd=hkd,
            usd=usd,
        )
        return df
