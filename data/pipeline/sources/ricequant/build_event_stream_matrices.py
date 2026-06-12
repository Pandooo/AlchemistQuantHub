"""ricequant 事件流 matrix 专用 builder (raw_state 长表, 非 OTV pivot).

registry 契约 (matrix_registry/core.yaml) 中 dividend_event_stream /
ricequant_split_event_stream 的 runner 落点 — 事件长表不走 raw_to_matrix 5 形态
pivot handler, 由本脚本完成 required_transform + 落盘 + .md 4 节生成.

构建产物 (matrix_class=raw_state, 事件长表, 消费端自过滤):
- ricequant_cn_eq_stock_dividend_event   ← raw cn_cs_dividend
    rqalpha bridge DividendConfig(mode=matrix) 消费 (get_dividend 逐笔事件)
    列: order_book_id / announcement_date / ex_dividend_date / book_closure_date
        / payable_date / dividend_cash_before_tax / round_lot
    语义验证 (2026-06-10): dividend_cash_before_tax 为"每 round_lot(=10) 股"口径,
    与 rqalpha sys_accounts 入账公式 shares/round_lot*cash 配对, 原样传递即正确.
- ricequant_cn_eq_stock_split_event      ← raw cn_cs_split
    rqalpha bridge SplitConfig(mode=matrix) 消费 (get_split)
    列: order_book_id / ex_date / split_factor
    语义验证 (2026-06-10): raw cum_factor 实为单次比例 (000001.SZ 多次送转样本
    1.1/1.3/1.6 非连乘), 本脚本用 to/from 显式重算, 不依赖 cum_factor 命名.
- ricequant_cn_eq_stock_buy_back_event   ← raw cn_cs_buy_back
    策略 prepare() 经 MatrixAdapter.get_matrix 消费 (事件长表自过滤)
    列: symbol / date / procedure / purpose / buy_back_volume / buy_back_value
        / buy_back_percent / value_floor / value_ceiling / write_off_date
    保留全部 procedure 阶段行 (预案/实施/完成/终止) — matrix 为通用资产,
    不绑定单一策略的过滤逻辑.

用法:
    .venv/bin/python3 data/pipeline/sources/ricequant/build_event_stream_matrices.py \
        [--only dividend|split|buy_back] [--matrix-root .data/matrix]
"""

from __future__ import annotations

import argparse
import glob
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]

from quant_core.data.adapter.md_generator import (  # noqa: E402
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)
from quant_core.data.adapter.symbol_normalize import normalize_symbol  # noqa: E402


def _load_raw_all(dataset: str) -> pd.DataFrame:
    """全量加载 raw 年度分区 (全量铁律: 不切时间窗)."""
    raw_dir = PROJECT_ROOT / ".data" / "raw" / "ricequant" / dataset
    files = sorted(glob.glob(str(raw_dir / "*.parquet")))
    if not files:
        raise FileNotFoundError(f"raw 数据集为空: {raw_dir}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _write_event_matrix(
    df: pd.DataFrame,
    matrix_name: str,
    md: MatrixMd,
    matrix_root: Path,
) -> Path:
    md.validate_complete()
    matrix_root.mkdir(parents=True, exist_ok=True)
    pq_path = matrix_root / f"{matrix_name}.parquet"
    df.to_parquet(pq_path, index=False)
    md.write(root=matrix_root)
    print(f"[OK] {matrix_name}: {len(df)} 事件行 → {pq_path}")
    return pq_path


def _time_range(series: pd.Series) -> str:
    d = pd.to_datetime(series.dropna())
    return f"{d.min().date()} - {d.max().date()}"


def _fx_cny_convert(amounts: pd.Series, dates: pd.Series, currency_units: pd.Series) -> pd.Series:
    """外币回购金额折算人民币 (D9 补充裁决 2026-06-12: 外币事件纳入+历史汇率折算).

    currency_unit 聚源币种码: 1420=人民币(原值) / 1100=港币 / 1000=美元。
    汇率: HKDCNY 米筐 get_exchange_rate 中间价 (2014-01 起);
          USDCNY ifind EDB 外汇交易中心中间价 (2011-01 起)。
    as-of backward 取事件日最近可得中间价; 早于汇率起点的事件用最早可得值回填
    (仅 6 笔 2009-2013 事件, 均在 2020 起回测窗口外, 影响为零)。
    """
    fx = pd.read_parquet(PROJECT_ROOT / ".data/raw/ricequant/cn_fx_exchange_rate/snapshot.parquet")
    hkd = (fx[fx["currency_pair"] == "HKDCNY"][["date", "middle_referrence_rate"]]
           .dropna().sort_values("date"))
    hkd["date"] = pd.to_datetime(hkd["date"])
    usd = pd.read_parquet(PROJECT_ROOT / ".data/raw/ifind/edb_data/cn_fx_usdcny_mid_1d.parquet")
    usd = usd[["date", "value"]].dropna().sort_values("date")
    usd["date"] = pd.to_datetime(usd["date"])

    def asof_rate(table: pd.DataFrame, col: str, ts: pd.Timestamp) -> float:
        sub = table[table["date"] <= ts]
        return float(sub.iloc[-1][col]) if len(sub) else float(table.iloc[0][col])

    out = amounts.astype(float).copy()
    for i in amounts.index:
        cu = currency_units.loc[i]
        if pd.isna(cu) or cu == 1420:
            continue
        ts = pd.to_datetime(dates.loc[i])
        if cu == 1100:
            out.loc[i] = amounts.loc[i] * asof_rate(hkd, "middle_referrence_rate", ts)
        elif cu == 1000:
            out.loc[i] = amounts.loc[i] * asof_rate(usd, "value", ts)
        else:  # 未知币种码: 保守置 NaN (勿混入未折算金额)
            out.loc[i] = float("nan")
    return out


def build_dividend_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_dividend")
    df = raw.rename(columns={"declaration_announcement_date": "announcement_date"})
    # 契约 required_transform: ex_dividend_date 非空且现金分红 > 0
    df = df[df["ex_dividend_date"].notna() & (df["dividend_cash_before_tax"] > 0)]
    df["order_book_id"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    cols = [
        "order_book_id", "announcement_date", "ex_dividend_date",
        "book_closure_date", "payable_date", "dividend_cash_before_tax", "round_lot",
    ]
    df = df[cols].sort_values(["order_book_id", "ex_dividend_date"]).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_dividend_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_dividend - 分红事件流",
            transform_desc=(
                "事件长表 raw_state (非 OTV pivot): 过滤 ex_dividend_date 非空且 "
                "dividend_cash_before_tax>0, 列映射 declaration_announcement_date→"
                "announcement_date, symbol 归一 Wind 格式。dividend_cash_before_tax 为"
                "每 round_lot(=10) 股口径, 与 rqalpha 入账公式 shares/round_lot*cash 配对。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only dividend"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_dividend",
            raw_fields=[
                "secu_code", "declaration_announcement_date", "ex_dividend_date",
                "book_closure_date", "payable_date", "dividend_cash_before_tax", "round_lot",
            ],
            extract_snippet="load all yearly parquet; filter ex_date notna & cash>0; rename + normalize",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["ex_dividend_date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "rqalpha get_dividend 消费, 事件粒度=每次除息",
                "round_lot=10 为派息基数 (每10股派 cash 元), 非送转比例 — raw README 字段注释有误",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "matrix/ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share",
                "diff_desc": "OTV 宽表版 (ann=宣告日/biz=除权日, 每股口径), 信号端用; 本事件流为 rqalpha 入账用",
            }],
        ),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_dividend_event", md, matrix_root)


def build_split_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_split")
    df = raw.copy()
    # 契约 required_transform: 有效送转事件; split_factor 用 to/from 显式重算
    df = df[
        df["ex_dividend_date"].notna()
        & (df["split_coefficient_from"] > 0)
        & (df["split_coefficient_to"] > 0)
    ]
    df["split_factor"] = df["split_coefficient_to"] / df["split_coefficient_from"]
    df = df[df["split_factor"] != 1.0]
    df["order_book_id"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    df = df.rename(columns={"ex_dividend_date": "ex_date"})
    df = df[["order_book_id", "ex_date", "split_factor"]].sort_values(
        ["order_book_id", "ex_date"]
    ).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_split_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_split - 送转事件流",
            transform_desc=(
                "事件长表 raw_state: 过滤有效送转 (from/to>0, factor≠1), "
                "split_factor=to/from 显式重算 (raw cum_factor 实为单次比例, 不依赖其命名), "
                "ex_dividend_date→ex_date, symbol 归一 Wind 格式。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only split"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_split",
            raw_fields=[
                "secu_code", "ex_dividend_date",
                "split_coefficient_from", "split_coefficient_to",
            ],
            extract_snippet="load all yearly parquet; split_factor=to/from; filter factor!=1",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["ex_date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "rqalpha get_split 消费, split_factor=单次拆股倍数 (持仓股数×factor)",
            ],
        ),
        alternatives=AlternativeRefs(),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_split_event", md, matrix_root)


def build_buy_back_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_buy_back")
    df = raw.copy()
    df = df[df["date"].notna() & df["secu_code"].notna()]
    df["symbol"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    cols = [
        "symbol", "date", "procedure", "purpose", "share_type", "buy_back_mode",
        "buy_back_volume", "buy_back_value", "buy_back_percent",
        "volume_floor", "volume_ceiling", "value_floor", "value_ceiling",
        "buy_back_start_date", "buy_back_end_date", "write_off_date",
    ]
    df = df[cols].sort_values(["symbol", "date"]).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_buy_back_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_buy_back (rqdatac.get_buy_back) - A股股份回购事件流",
            transform_desc=(
                "事件长表 raw_state (非 OTV pivot): 保留全部 procedure 阶段行 "
                "(预案/决案/实施中/实施完成/终止 — 通用资产不绑定单一策略过滤), "
                "symbol 归一 Wind 格式, 按 (symbol, date) 排序。ann 语义列=date (公告日)。"
                "消费端按 procedure/purpose/date 自过滤 (如注销型回购: procedure=='实施完成' "
                "且 purpose 含注销语义且 date<=T)。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only buy_back"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_buy_back",
            raw_fields=[
                "secu_code", "date", "procedure", "purpose", "buy_back_volume",
                "buy_back_value", "buy_back_percent", "value_floor", "value_ceiling",
                "write_off_date",
            ],
            extract_snippet="load all yearly parquet; keep all procedure rows; normalize symbol",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "预案行仅 ~341 条 vs 实施完成 ~14546 条, 无计划 ID — 预案↔完成无法关联, 不支持计划级完成率",
                "purpose 为公告原文自由文本 (非枚举), 注销语义需关键词匹配 + 激励注销排除",
                "buy_back_value/volume/percent 在预案阶段为 NaN, 实施完成后填充",
                "PIT 消费: 按 date (公告日) <= T 过滤; write_off_date 滞后且部分缺失, 不可作信号时点",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "raw/gild/README",
                "diff_desc": "聚源 LC_SharesRepurchase 专题表 (源端存在未落地, 预案+实施双行可支持计划级完成率, 待接入)",
            }],
        ),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_buy_back_event", md, matrix_root)


def _build_cancel_amount_wide(matrix_root: Path, basis: str) -> Path:
    """注销回购金额日度宽表 (date×symbol, 值=当日有效注销事件 buy_back_value 合计, 元).

    口径复用 strategy/panyue/active/persistent_buyback_cancel SPEC v0.3.2 D1 已验证规则:
    - fact: write_off_date (注销登记日) 锚定 + 排除激励/业绩承诺 + percent>=0.5%
    - int : 实施完成公告日 date 锚定 + 强注销文本 + 排除激励/条件性注销 + percent>=0.5%
    稀疏宽表 (无事件日为 NaN), ann==biz=事件日 (公告/登记即可见, PIT 干净)。
    消费端: factor Dependency(window=N) 窗口切片后 sum 即滚动累计金额。
    """
    raw = _load_raw_all("cn_cs_buy_back")
    done = raw[raw["procedure"] == "实施完成"].copy()
    purpose = done["purpose"].fillna("")
    not_incentive = ~purpose.str.contains("激励对象|限制性股票")
    pct_ok = done["buy_back_percent"] >= 0.005
    if basis == "fact":
        sel = done[
            done["write_off_date"].notna()
            & not_incentive
            & ~purpose.str.contains("业绩承诺|业绩补偿")
            & pct_ok
        ].copy()
        sel["event_date"] = pd.to_datetime(sel["write_off_date"])
        basis_desc = "事实口径: write_off_date (注销登记日) 锚定, 排除激励对象/限制性股票/业绩承诺, percent>=0.5%"
    elif basis == "int":
        strong = purpose.str.contains("减少注册资本|用于注销|予以注销|全部注销|注销减资")
        cond_only = (
            purpose.str.contains("未能|逾期|尚未|未使用完毕|未转让|未出售")
            & purpose.str.contains("员工持股|股权激励")
            & ~purpose.str.contains("减少注册资本")
        )
        sel = done[strong & not_incentive & ~cond_only & pct_ok].copy()
        sel["event_date"] = pd.to_datetime(sel["date"])
        basis_desc = (
            "意图口径 ✗作废 (r6 巨潮对账): date 实为方案首公告日 (非完成公告日), "
            "完成行 procedure/buy_back_value 为终态回填 → 本口径=方案公告日使用终态金额=双重前视; "
            "强注销文本匹配, 排除激励/条件性注销, percent>=0.5%"
        )
    else:
        raise ValueError(f"未知 basis: {basis}")

    sel["symbol"] = sel["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    sel = sel[sel["buy_back_value"].notna() & (sel["buy_back_value"] > 0)]
    wide = (
        sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
    )
    # ★ 密集化到 A 股交易日历 (非事件日=NaN 行):
    #   execute_factor 的 Dependency 窗口按交易日 .loc 切片, 稀疏 index 会触发逐 bar
    #   KeyError 回退 + warning 噪音; 密集化后走连续 iloc 快路径, 语义不变 (sum skipna)。
    #   非交易日事件 (登记日偶落周末) 顺延到下一交易日 (可见性保守方向)。
    cal_df = pd.read_parquet(PROJECT_ROOT / ".data/matrix/ricequant_cn_all_market_trading_calendar_1d_is_open.parquet")
    if isinstance(cal_df.index, pd.MultiIndex):
        cal_df.index = pd.DatetimeIndex(cal_df.index.get_level_values("biz_date"))
    cal = pd.DatetimeIndex(cal_df[cal_df["cn"] == 1].index.unique()).sort_values()
    cal = cal[(cal >= wide.index.min()) & (cal <= max(wide.index.max(), cal[-1]))]
    off_cal = wide.index.difference(cal)
    if len(off_cal):
        next_td = pd.Series(cal, index=cal).reindex(
            wide.index.union(cal)).bfill().reindex(off_cal)
        mapped = wide.index.to_series()
        mapped.loc[off_cal] = next_td
        wide = wide.groupby(mapped.values).sum(min_count=1)
        wide.index = pd.DatetimeIndex(wide.index)
    wide = wide.reindex(cal)
    wide.index.name = "biz_date"

    name = f"ricequant_cn_eq_stock_buyback_1d_cancel_amount_{basis}"
    md = MatrixMd(
        matrix_name=name,
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_buy_back - 注销回购金额日度宽表",
            transform_desc=(
                f"source_normalized 稀疏宽表: {basis_desc}; "
                "同日多事件金额求和 pivot 为 date×symbol; 无事件日为 NaN (消费端勿填 0 — 事件池语义); "
                + ("事件日=注销公告/登记日即可见日 (ann==biz, PIT 干净)。" if basis == "fact" else
                   "★事件日=方案首公告日, 行内金额为终态回填 — 非 PIT, 消费即前视 (仅留审计对照)。")
            ),
            matrix_class="source_normalized",
            derivation=(
                "filter(procedure=='实施完成' & 口径规则) → groupby(event_date,symbol).buy_back_value.sum() → pivot"
            ),
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                f"build_event_stream_matrices.py --only cancel_amount_{basis}"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_buy_back",
            raw_fields=[
                "secu_code", "date", "procedure", "purpose",
                "buy_back_value", "buy_back_percent", "write_off_date",
            ],
            extract_snippet=f"basis={basis}; 口径详见 strategy persistent_buyback_cancel SPEC D1",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(sel["event_date"]),
            adjusted="不复权 (事件金额)",
            frequency="1d (稀疏)",
            known_limitations=[
                "稀疏宽表: 仅事件日有值, 全 NaN 行不补 — 消费端窗口 sum 后 0 应转 NaN (事件池外)",
                "buy_back_value 单位元; 与 wind s_val_mv (万元) 运算需 ×1e4",
                "供应商 2019-2023 段为 2024 年批量回填, 回测有效, 实盘可得性需另验",
            ],
        ),
        alternatives=AlternativeRefs(
            same_source_other=[{
                "path": "matrix/ricequant_cn_eq_stock_buy_back_event",
                "diff_desc": "事件长表 (全 procedure 行, 通用资产); 本宽表为其口径化派生, 供 factor Dependency 消费",
            }],
        ),
    )
    md.validate_complete()
    matrix_root.mkdir(parents=True, exist_ok=True)
    pq = matrix_root / f"{name}.parquet"
    wide.to_parquet(pq)
    md.write(root=matrix_root)
    print(f"[OK] {name}: {wide.shape[0]} 事件日 × {wide.shape[1]} 股票 → {pq}")
    return pq


def build_cancel_amount_fact(matrix_root: Path) -> Path:
    return _build_cancel_amount_wide(matrix_root, "fact")


def build_cancel_amount_int(matrix_root: Path) -> Path:
    return _build_cancel_amount_wide(matrix_root, "int")


def build_cancel_amount_gild(matrix_root: Path) -> Path:
    """聚源口径注销回购金额宽表 (权威生产口径 v3, 2026-06-12 外币折算纳入).

    背景: Wind 落地库断更 (水位 2025-01-25, 不再采购) → 聚源确立为唯一权威生产源。
    字段语义经巨潮金标准验证 (002001 新和成 / 000925 众合科技 全生命周期对账):
        WriteOffPublDate = 注销完成公告日 (ann_date, 市场可见)  — 锚定日
        ChangeRegDate    = 注销登记日     (biz_date, 业务发生; 三源中唯一记录真 biz 的字段)
        BuybackSum       = 实际注销股数   (002001: 17,485,676 与公告逐位一致)
        BuybackMoney     = 实际回购金额   (002001: 500,019,703.22 精确到分, 终态补全为实际值)
    口径 v3 (D9 补充裁决: v2 的'剔除外币'改为'折算纳入'):
          WriteOffPublDate 非空 (注销公告事实锚定)
          + 排除 purpose∈{5 未达激励条件, 9 业绩补偿} (纯被动回收)
        ★ + 外币 (H 股港币/B 股美元) 事件保留, 金额按注销公告日历史汇率中间价折算人民币
            (H/B 股注销对 A 股股东的股本收缩增厚真实 — 中石化/中远海/张裕等 A+H/A+B 案例)
          + eventprocedure==1022 (实施完成 — 防御 8 行'实施中'+1 行'提前终止'却带注销日期的脏行)
          + percentage>=0.5% (与米筐 FACT 口径同门槛, 可比)
    事件日 = WriteOffPublDate (ann==biz 保守口径: 公告日才可见); 金额 = BuybackMoney 折算人民币 (元)。
    """
    raw = pd.read_parquet(PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_buyback/all.parquet")
    raw["wo"] = pd.to_datetime(raw["writeoffpubldate"])
    sel = raw[
        raw["wo"].notna()
        & ~raw["buybackpurpose"].isin([5, 9])
        & (raw["eventprocedure"] == 1022)
        & (raw["percentage"] >= 0.005)
        & raw["buybackmoney"].notna() & (raw["buybackmoney"] > 0)
    ].copy()
    sel["event_date"] = sel["wo"]
    code = sel["secucode"].astype(str).str.zfill(6)
    sel["symbol"] = code + "." + sel["exchange"].astype(str)
    sel["symbol"] = sel["symbol"].map(lambda s: normalize_symbol(s, "stock"))
    sel["buy_back_value"] = _fx_cny_convert(
        sel["buybackmoney"], sel["wo"], sel["currencyunit"])
    sel = sel[sel["buy_back_value"].notna()]

    wide = (
        sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
    )
    cal_df = pd.read_parquet(PROJECT_ROOT / ".data/matrix/ricequant_cn_all_market_trading_calendar_1d_is_open.parquet")
    if isinstance(cal_df.index, pd.MultiIndex):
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

    name = "gild_cn_eq_stock_buyback_1d_cancel_amount"
    md = MatrixMd(
        matrix_name=name,
        source_info=SourceInfo(
            matrix_source="gild.cn_eq_stock_buyback (LC_Buyback) - 注销回购金额日度宽表 (权威生产口径 v3)",
            transform_desc=(
                "source_normalized 稀疏宽表: WriteOffPublDate (注销完成公告日, ann) 锚定 + "
                "结构化目的码排除 purpose∈{5,9} + 外币 (H/B 股) 金额按注销公告日历史汇率折算人民币 "
                "(D9 补充裁决: 股本收缩增厚真实, 中石化/中远海/张裕等 A+H/A+B 案例纳入) + "
                "eventprocedure==1022 (实施完成) + percentage>=0.5%; 同日多计划金额求和 pivot; "
                "密集化到 A 股交易日历 (非事件日 NaN); ann==biz=注销公告日 (公告日才可见, 保守 PIT)。"
                "字段语义经巨潮金标准验证 (2026-06-12, 002001/000925 全生命周期对账): "
                "WriteOffPublDate=注销公告(ann) / ChangeRegDate=注销登记(真 biz, 本表未用但可追溯) / "
                "BuybackSum=实际注销股数(逐位一致) / BuybackMoney=实际回购金额(精确到分)。"
                "Wind 落地库断更 (水位 2025-01-25 不再采购) → 聚源为唯一权威生产源。"
            ),
            matrix_class="source_normalized",
            derivation=(
                "filter(WriteOffPublDate notna & purpose not in (5,9) "
                "& eventprocedure==1022 & percentage>=0.005) "
                "→ fx_cny_convert(BuybackMoney, currencyunit, 汇率 as-of WriteOffPublDate) "
                "→ groupby(WriteOffPublDate,symbol).sum() → pivot → reindex(交易日历)"
            ),
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only cancel_amount_gild"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/gild/cn_eq_stock_buyback",
            raw_fields=[
                "secucode", "exchange", "writeoffpubldate", "buybackpurpose",
                "percentage", "buybackmoney", "currencyunit", "eventprocedure",
            ],
            extract_snippet="LC_Buyback 计划级快照表 (一计划一行渐进补全, 14 个日期列显式映射生命周期节点); 口径详见 factor buyback_cancel_intensity SPEC r6",
        ),
        limits=Limits(
            scope="A 股全市场 (含科创板; 含 H/B 股外币回购 — 金额已按历史汇率折算人民币)",
            time_range=_time_range(sel["event_date"]),
            adjusted="不复权 (事件金额, 外币已折算人民币)",
            frequency="1d (稀疏)",
            known_limitations=[
                "稀疏宽表: 窗口 sum 后 0 应转 NaN (事件池外)",
                "BuybackMoney 多数案例为终态补全的实际回购金额 (002001 精确到分验证); "
                "但'变更用途部分注销'案例 (美的型: 大额回购计划仅部分股份注销) 仍按整计划金额高估",
                "快照表结构: purpose/eventprocedure 为终态值 — 仅在 WriteOffPublDate 锚定下 PIT 安全; "
                "若改用 FirstPublDate 锚定则构成前视 (终态码在方案公告日不可知)",
                "外币折算 (D9 补充): HKD 米筐中间价 (2014-01 起) / USD ifind EDB (2011-01 起); "
                "2014 前 6 笔用最早可得汇率回填 (均在 2020 起回测窗口外, 影响为零)",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "matrix/ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact",
                "diff_desc": "米筐事实口径 (登记日锚定, 文本排除): 时点同日率 96%, 但 2026 年回填滞后少 36%",
            }, {
                "path": "matrix/wind_cn_eq_stock_buyback_1d_cancel_amount",
                "diff_desc": "Wind 口径 (回购完毕公告锚定, 早注销公告 ~52 天): 数据止 2025-01-25 已断更, 仅存档对照",
            }],
        ),
    )
    md.validate_complete()
    matrix_root.mkdir(parents=True, exist_ok=True)
    pq = matrix_root / f"{name}.parquet"
    wide.to_parquet(pq)
    md.write(root=matrix_root)
    print(f"[OK] {name}: {wide.shape[0]} 交易日 × {wide.shape[1]} 股票 → {pq}")
    return pq


def build_cancel_amount_wind(matrix_root: Path) -> Path:
    """Wind 口径注销回购金额宽表 (r5 杂交口径的天然实现, 2026-06-12).

    源: .data/raw/wind/cn_eq_stock_repo (ASHARESTOCKREPO 事件流)
    口径: objective=289001000 (市值管理注销, 预案时即声明 — PIT 干净)
          + status∈{324004000 实施完成, 324004001 完成后续态} 取每 event 完成态首行
          + total_share_ratio>=0.5 (★Wind 为百分比单位: 0.5%=0.5, 区别于米筐/聚源小数)
    事件日 = 完成态首行 ann_dt (完成公告日锚定 — 与 INT 同时点层级, 判定却是结构化)。
    ⚠ Wind 落地库数据止于 2025-01 — 因子 2025-01 后窗口逐渐失血, 对比限共同区间。
    """
    raw = pd.read_parquet(PROJECT_ROOT / ".data/raw/wind/cn_eq_stock_repo/all.parquet")
    raw["d"] = pd.to_datetime(raw["ann_dt"], format="%Y%m%d", errors="coerce")
    done = raw[
        raw["status"].isin([324004000, 324004001])
        & (raw["stock_repo_objective_code"] == 289001000)
        & (raw["total_share_ratio"] >= 0.5)
        & raw["amt"].notna() & (raw["amt"] > 0)
        & raw["d"].notna()
    ].copy()
    # 每 event 完成态首行: 最早完成公告日 + 该 event 完成态最大金额 (累计口径)
    grp = done.sort_values("d").groupby("event_id")
    sel = grp.agg(event_date=("d", "first"), amt=("amt", "max"),
                  wind_code=("wind_code", "first")).reset_index()
    sel["symbol"] = sel["wind_code"].map(lambda s: normalize_symbol(str(s), "stock"))
    sel["buy_back_value"] = sel["amt"].astype(float)

    wide = (
        sel.groupby(["event_date", "symbol"])["buy_back_value"].sum().unstack("symbol").sort_index()
    )
    cal_df = pd.read_parquet(PROJECT_ROOT / ".data/matrix/ricequant_cn_all_market_trading_calendar_1d_is_open.parquet")
    if isinstance(cal_df.index, pd.MultiIndex):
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

    name = "wind_cn_eq_stock_buyback_1d_cancel_amount"
    md = MatrixMd(
        matrix_name=name,
        source_info=SourceInfo(
            matrix_source="wind.cn_eq_stock_repo (ASHARESTOCKREPO) - 注销回购金额日度宽表 (结构化判定×完成公告时点)",
            transform_desc=(
                "source_normalized 稀疏宽表: objective_code=289001000 (市值管理注销, 预案声明 PIT 干净) + "
                "status 完成态 {324004000,324004001} 每 event 首行 ann_dt 锚定 + total_share_ratio>=0.5 (百分比单位); "
                "金额取 event 完成态 max(amt); 密集化到交易日历。码义经聚源列联反推 (2026-06-12)。"
                "⚠ 落地库数据止于 2025-01, 因子对比限共同区间。"
            ),
            matrix_class="source_normalized",
            derivation=(
                "filter(status in (324004000,324004001) & objective=289001000 & ratio>=0.5) "
                "→ groupby(event_id).first(ann_dt)/max(amt) → pivot → reindex(交易日历)"
            ),
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only cancel_amount_wind"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/wind/cn_eq_stock_repo",
            raw_fields=["wind_code", "event_id", "ann_dt", "status",
                        "stock_repo_objective_code", "amt", "total_share_ratio"],
            extract_snippet="码义反推与口径详见 factor buyback_cancel_intensity SPEC r5",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(sel["event_date"]),
            adjusted="不复权 (事件金额)",
            frequency="1d (稀疏)",
            known_limitations=[
                "★落地库同步水位 2025-01 — 此后事件缺失, W12 窗口因子 2026-01 后枯竭",
                "total_share_ratio 百分比单位 (0.5%=0.5), 区别于米筐/聚源小数单位",
                "objective=289001000 纯市值管理口径; 289005000 (维护股东权益型, 部分注销) 未含 — 偏保守",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "matrix/gild_cn_eq_stock_buyback_1d_cancel_amount",
                "diff_desc": "聚源权威口径 (注销公告书锚定, 时点晚 1-3 月但数据到 2026-06)",
            }],
        ),
    )
    md.validate_complete()
    matrix_root.mkdir(parents=True, exist_ok=True)
    pq = matrix_root / f"{name}.parquet"
    wide.to_parquet(pq)
    md.write(root=matrix_root)
    print(f"[OK] {name}: {wide.shape[0]} 交易日 × {wide.shape[1]} 股票 → {pq}")
    return pq


def build_gild_buyback_event(matrix_root: Path) -> Path:
    """聚源回购计划事件长表 (通用资产, 策略级消费入口, 2026-06-12).

    背景: Wind 落地库断更 (水位 2025-01-25) → 聚源 LC_Buyback 确立为权威生产源;
    策略 persistent_buyback_cancel 数据源自米筐切换至此表 (SPEC D7)。
    字段语义经巨潮金标准全生命周期对账 (002001 新和成 / 000925 众合科技):
        first_publ_date    = 方案首次公告日 (ann; 与米筐 date 同日率 96%)
        write_off_publ_date = 注销完成公告日 (ann — 信号安全锚点)
        change_reg_date    = 注销登记日 (真 biz; 三源唯一)
        buyback_sum / buyback_money = 实际注销股数 / 实际回购金额 (终态补全, 002001 逐位验证)
        buyback_purpose    = 结构化目的码 (1转让 2注销 3有条件 4其他 5未达激励 6市值管理 9业绩补偿)
        event_procedure    = 进程码 (1022=实施完成)
        currency_unit      = 计价货币 (1420=人民币 1100=港币[H股] 1000=美元)
    保留全部计划行 (含未注销/外币) — 通用资产不绑定单一策略过滤;
    消费端自过滤 (注销策略: write_off_publ_date notna & purpose∉{5,9}
    & currency_unit==1420 & event_procedure==1022 & percentage>=门槛)。
    ★ 快照表 PIT 纪律: purpose/procedure/金额为终态值, 仅在 write_off_publ_date
    锚定下安全; 以 first_publ_date 锚定+终态字段过滤 = 结构性前视 (米筐 INT 教训)。
    """
    raw = pd.read_parquet(PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_buyback/all.parquet")
    df = raw[raw["firstpubldate"].notna() & raw["secucode"].notna()].copy()
    code = df["secucode"].astype(str).str.zfill(6)
    df["symbol"] = (code + "." + df["exchange"].astype(str)).map(
        lambda s: normalize_symbol(s, "stock"))
    rename = {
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
    df = df.rename(columns=rename)
    cols = ["symbol", *rename.values(), "percentage"]
    df = df[cols].sort_values(["symbol", "first_publ_date"]).reset_index(drop=True)
    # D9 补充裁决 (2026-06-12): 外币 (H/B 股) 回购金额按注销公告日历史汇率折算人民币
    #   — H/B 股注销对 A 股股东的股本收缩增厚真实, 仅金额币种需折算; 折算列供下游统一消费
    has_wo = df["write_off_publ_date"].notna()
    df["buyback_money_cny"] = df["buyback_money"].astype(float)
    df.loc[has_wo, "buyback_money_cny"] = _fx_cny_convert(
        df.loc[has_wo, "buyback_money"],
        df.loc[has_wo, "write_off_publ_date"],
        df.loc[has_wo, "currency_unit"],
    )

    name = "gild_cn_eq_stock_buyback_event"
    md = MatrixMd(
        matrix_name=name,
        source_info=SourceInfo(
            matrix_source="gild.cn_eq_stock_buyback (LC_Buyback) - A股回购计划事件长表 (权威生产源)",
            transform_desc=(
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
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only gild_buyback_event"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/gild/cn_eq_stock_buyback",
            raw_fields=list(rename) + ["secucode", "exchange", "percentage"],
            extract_snippet="load all.parquet; keep all plan rows; rename snake_case; normalize symbol",
        ),
        limits=Limits(
            scope="A 股全市场 (含科创板; 含 H/B 股回购行 — 金额已折算入 buyback_money_cny)",
            time_range=_time_range(df["first_publ_date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "快照表 (一计划一行渐进补全): 终态字段以 write_off_publ_date 锚定才 PIT 安全",
                "buyback_money 在'变更用途部分注销'案例 (美的型) 按整计划金额高估",
                "注销策略口径 (D9): write_off_publ_date notna & buyback_purpose∉{5,9} & "
                "event_procedure==1022 & percentage>=0.005, 金额用 buyback_money_cny",
                "percentage 为小数 (0.005=0.5%); buyback_money 原币元, buyback_money_cny 人民币元",
                "外币折算: 2014 前 6 笔 (2009-2013) 用最早可得汇率回填 — 均在 2020 起回测窗口外; "
                "USDCNY 截至 2026-04, 新 USD 事件 as-of 用末值 (B 股美元回购近年绝迹, 风险可忽略)",
            ],
        ),
        alternatives=AlternativeRefs(
            same_source_other=[{
                "path": "matrix/gild_cn_eq_stock_buyback_1d_cancel_amount",
                "diff_desc": "本表的注销口径化派生宽表 (date×symbol 金额), 供 factor Dependency 消费",
            }],
            same_type_diff_source=[{
                "path": "matrix/ricequant_cn_eq_stock_buy_back_event",
                "diff_desc": "米筐事件长表 (文本 purpose 无结构化码, write_off_date 2026 回填滞后): 退为对照源",
            }],
        ),
    )
    return _write_event_matrix(df, name, md, matrix_root)


BUILDERS = {
    "dividend": build_dividend_event,
    "split": build_split_event,
    "buy_back": build_buy_back_event,
    "cancel_amount_fact": build_cancel_amount_fact,
    "cancel_amount_int": build_cancel_amount_int,
    "cancel_amount_gild": build_cancel_amount_gild,
    "cancel_amount_wind": build_cancel_amount_wind,
    "gild_buyback_event": build_gild_buyback_event,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=list(BUILDERS), default=None, help="只构建指定事件流")
    parser.add_argument("--matrix-root", default=str(PROJECT_ROOT / ".data" / "matrix"))
    args = parser.parse_args()

    targets = [args.only] if args.only else list(BUILDERS)
    root = Path(args.matrix_root)
    for name in targets:
        BUILDERS[name](root)


if __name__ == "__main__":
    main()
