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
        basis_desc = "意图口径: 实施完成公告日 date 锚定, 强注销文本匹配, 排除激励/条件性注销, percent>=0.5%"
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
                "事件日=公告/登记日即可见日 (ann==biz, PIT 干净)。"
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
    """聚源口径注销回购金额宽表 (三源交叉验证后的权威口径, 2026-06-12).

    源: .data/raw/gild/cn_eq_stock_buyback (LC_Buyback 计划级)
    口径: WriteOffPublDate 非空 (注销公告书发布日锚定 — 比米筐工商登记日早且回填更全)
          + 排除 purpose∈{5 未达激励条件, 9 业绩补偿} (纯被动回收)
          + percentage>=0.5% (与米筐 FACT 口径同门槛, 可比)
    事件日 = WriteOffPublDate; 金额 = BuybackMoney (计划级回购总金额, 元)。
    """
    raw = pd.read_parquet(PROJECT_ROOT / ".data/raw/gild/cn_eq_stock_buyback/all.parquet")
    raw["wo"] = pd.to_datetime(raw["writeoffpubldate"])
    sel = raw[
        raw["wo"].notna()
        & ~raw["buybackpurpose"].isin([5, 9])
        & (raw["percentage"] >= 0.005)
        & raw["buybackmoney"].notna() & (raw["buybackmoney"] > 0)
    ].copy()
    sel["event_date"] = sel["wo"]
    code = sel["secucode"].astype(str).str.zfill(6)
    sel["symbol"] = code + "." + sel["exchange"].astype(str)
    sel["symbol"] = sel["symbol"].map(lambda s: normalize_symbol(s, "stock"))
    sel["buy_back_value"] = sel["buybackmoney"].astype(float)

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
            matrix_source="gild.cn_eq_stock_buyback (LC_Buyback) - 注销回购金额日度宽表 (权威口径)",
            transform_desc=(
                "source_normalized 稀疏宽表: WriteOffPublDate (注销公告书发布日) 锚定 + "
                "结构化目的码排除 purpose∈{5,9} + percentage>=0.5%; 同日多计划金额求和 pivot; "
                "密集化到 A 股交易日历 (非事件日 NaN); ann==biz=注销公告日 (PIT 干净)。"
                "三源交叉验证 (2026-06-12): 2024/2025 与米筐互证 (297vs268/334vs307), "
                "时点早于米筐登记日且回填更全 (徐工 2026-05 案例米筐未回填)。"
            ),
            matrix_class="source_normalized",
            derivation=(
                "filter(WriteOffPublDate notna & purpose not in (5,9) & percentage>=0.005) "
                "→ groupby(WriteOffPublDate,symbol).BuybackMoney.sum() → pivot → reindex(交易日历)"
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
                "percentage", "buybackmoney",
            ],
            extract_snippet="LC_Buyback 计划级; 口径详见 factor buyback_cancel_intensity SPEC r4",
        ),
        limits=Limits(
            scope="A 股全市场 (含科创板)",
            time_range=_time_range(sel["event_date"]),
            adjusted="不复权 (事件金额)",
            frequency="1d (稀疏)",
            known_limitations=[
                "稀疏宽表: 窗口 sum 后 0 应转 NaN (事件池外)",
                "BuybackMoney 为计划级回购总金额 — purpose=3 (激励或持股) 且实际部分注销时高估注销金额 (美的百亿案例)",
                "buybackmoney 缺失率 ~2% 的计划已剔除",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "matrix/ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact",
                "diff_desc": "米筐事实口径 (登记日锚定, 文本排除): 时点晚 ~2 天, 2026 年覆盖少 36% (回填滞后)",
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


BUILDERS = {
    "dividend": build_dividend_event,
    "split": build_split_event,
    "buy_back": build_buy_back_event,
    "cancel_amount_fact": build_cancel_amount_fact,
    "cancel_amount_int": build_cancel_amount_int,
    "cancel_amount_gild": build_cancel_amount_gild,
    "cancel_amount_wind": build_cancel_amount_wind,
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
