#!/usr/bin/env python3
"""米筐 RQData 时序数据集批量增量更新编排脚本。

为所有已注册的时序型数据集统一执行 N 天增量拉取, 利用 rq_fetcher 的
_write_parquet 机制 (先读 existing → concat → dedup_keys 去重 → 重写)
保证「落库去重」+「同名年份文件不直接替换」两个核心要求。

设计要点:
1. 默认窗口 lookback 20 个自然日 (start = today - 20, end = today)
2. 跑前清空对应 dataset 的 batch progress (因 batch_id 不含日期, 否则会跳过)
3. 跳过快照型 cn_*_instrument 和 calendar 等无法增量的数据集
4. 按 dataset 命名前缀路由到 rq_fetcher 已实现的 4 类 fetcher
5. 配额超限自动 break, 输出汇总报告
6. 未注册数据集列在 UNSUPPORTED, 供后续扩展

用法:
    # dry-run: 列出所有时序数据集 + 计划, 不实拉
    .venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --dry-run

    # 真跑 (今日多账号配额需有空间)
    .venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --window 20

    # 仅跑指定 tier
    .venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --tier price,factor

    # 仅跑指定 dataset (逗号分隔)
    .venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --datasets cn_cs_quote_1d

支持的 4 类 fetcher (覆盖 ~15 个核心 dataset):
- price       → fetch_price_data        (cn_*_quote_1d, asset_type 自动推断)
- factor      → fetch_factor_data       (cn_cs_factor_*_1d, factors 从 schema 推断)
- financial   → fetch_financial_data    (cn_cs_fin_pit, fields 从 schema 推断, 改用季度窗)
- by_date     → fetch_by_date(index_weights) (cn_indx_weight*, 只支持指数权重类)
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from rq_fetcher import (  # noqa: E402
    CACHE_ROOT,
    PROGRESS_DIR,
    fetch_by_date,
    fetch_factor_data,
    fetch_financial_data,
    fetch_price_data,
    generic_fetch_by_symbols,
    generic_fetch_market_wide,
    generic_fetch_per_symbol,
    _init_rq,
    _progress_path,
)
from rq_quota import (  # noqa: E402
    check_level,
    find_available_account,
    get_remaining_bytes,
    get_total_remaining_all,
    get_account_count,
    print_status,
)


# ─── 数据集 → fetcher 路由 ───────────────────────────────────────────

# tier 1: price (get_price 类) — 按 dataset 名前缀和 asset_type 映射
PRICE_DATASETS = {
    "cn_cs_quote_1d":             {"asset_type": "CS",          "frequency": "1d"},
    "cn_indx_quote_1d":           {"asset_type": "INDX",        "frequency": "1d"},
    "cn_cb_quote_1d":             {"asset_type": "Convertible", "frequency": "1d"},
    "cn_spot_quote_1d":           {"asset_type": "Spot",        "frequency": "1d"},
    "cn_opt_quote_1d":            {"asset_type": "Option",      "frequency": "1d"},
}

# tier 2: factor (get_factor 类) — factors 从 schema 自动推断
FACTOR_DATASETS = [
    "cn_cs_factor_valuation_1d",
    "cn_cs_factor_profitability_1d",
    "cn_cs_factor_technical_1d",
]

# tier 3: financial (get_pit_financials_ex) — fields 从 schema 自动推断
FINANCIAL_DATASETS = [
    "cn_cs_fin_pit",
]

# tier 4: by_date (api_func=index_weights) — 仅指数权重类
BY_DATE_INDEX_WEIGHT_DATASETS = {
    # dataset → 单个指数代码 (cn_indx_weight 是聚合, 单独处理)
    "cn_indx_weight_ex_000016": "000016.XSHG",
    "cn_indx_weight_ex_000300": "000300.XSHG",
    "cn_indx_weight_ex_000688": "000688.XSHG",
    "cn_indx_weight_ex_000852": "000852.XSHG",
    "cn_indx_weight_ex_000905": "000905.XSHG",
}
# cn_indx_weight 是聚合数据集 — 历史数据可能含申万行业 + 多套体系, 不能 hardcode.
# 在 _update_indx_weight_agg 里从最新 parquet 自动读 index_id 列表用作 update 范围.


# 已知不可直接增量的 (跳过, 列在 SKIPPED):
SKIP_PATTERNS = [
    "_instrument",        # 快照型
    "trading_calendar",    # 整体 rebuild 类
    "cn_trading_calendar", # legacy: 旧 A 股单市场 calendar
    "cn_cs_basic_info",    # 快照
    "cn_cs_concept",       # 快照
    "cn_cs_industry",      # 快照
    "cn_cs_industry_sws",
    "cn_cs_industry_zx",
    "cn_cs_st",            # 快照
    "cn_cs_special_treatment",
    "cn_cs_margin_eligible",
    "cn_cs_margin_stocks",
    "cn_cb_industry",
    "cn_fut_commission_margin",
    "cn_fut_multiplier",
    "cn_fut_trading_params",
    "cn_opt_property",
    # 以下 README 无 API 信息 / 米筐无对应 API, 暂不支持
    "cn_cs_consensus_change",
    "cn_cs_consensus_exceed",
    "cn_cs_consensus_momentum",
    "cn_cs_share_transformation",
    "cn_cs_fin",  # 与 cn_cs_fin_pit 重复 (PIT 已覆盖), 跳过避免歧义
    "cn_cs_forecast_date",  # 偏快照
    # 以下 API 签名特殊 (start_quarter / fiscal_year / 无时段参数), 不在
    # generic_by_symbols 通用模板覆盖范围, 后续按需单独实现:
    "cn_cs_audit_opinion",        # get_audit_opinion 用 start_quarter, 不是 start_date
    "cn_cs_consensus_indicator",  # get_consensus_indicator 需 fiscal_year 必填
    "cn_cs_dividend_amount",      # get_dividend_amount 无 start_date 入参 (一次拉全)
    "cn_cs_dividend",             # 历史 quarter 列 dtype 与米筐返回冲突, 需深度处理
    "cn_cs_industry_change",      # get_industry_change(industry, source, ...) 按行业类别, 非时段
    "cn_cs_symbol_change",        # get_symbol_change_info(codes, market) 无时段, snapshot 类
    "cn_cs_forecast",             # performance_forecast(codes, info_date, end_date) 用 info_date, 非 start_date
    "cn_cs_performance",          # current_performance(codes, info_date, quarter, ...) 用 quarter
]


# tier 5: generic_by_symbols — 按标的批量, (codes, start, end) 接口的 API
# kwargs: {api: 米筐 API 名, codes_param: 默认 'order_book_ids', extra: dict}
GENERIC_BY_SYMBOLS = {
    "cn_cs_adj_factor":         {"api": "get_ex_factor"},
    "cn_cs_allotment":          {"api": "get_allotment"},
    "cn_cs_announcement":       {"api": "get_announcement"},
    "cn_cs_block_trade":        {"api": "get_block_trade"},
    "cn_cs_buy_back":           {"api": "get_buy_back"},
    "cn_cs_capital_flow_1d":    {"api": "get_capital_flow"},
    "cn_cs_connect_holding":    {"api": "get_stock_connect_holding_details"},
    "cn_cs_consensus_comp":     {"api": "get_consensus_comp_indicators"},
    "cn_cs_consensus_price":    {"api": "get_consensus_price"},
    "cn_cs_dividend_info":      {"api": "get_dividend_info"},
    "cn_cs_holder_number":      {"api": "get_holder_number"},
    "cn_cs_incentive_plan":     {"api": "get_incentive_plan"},
    "cn_cs_investor_ra":        {"api": "get_investor_ra"},
    "cn_cs_leader_shares":      {"api": "get_leader_shares_change"},
    "cn_cs_main_shareholder":   {"api": "get_main_shareholder"},
    "cn_cs_margin_1d":          {"api": "get_securities_margin"},
    "cn_cs_private_placement":  {"api": "get_private_placement"},
    "cn_cs_restricted_shares":  {"api": "get_restricted_shares"},
    "cn_cs_shares_1d":          {"api": "get_shares"},
    "cn_cs_split":              {"api": "get_split"},
    "cn_cs_staff_count":        {"api": "get_staff_count"},
    "cn_cs_suspended_1d":       {"api": "is_suspended"},
    "cn_cs_turnover_1d":        {"api": "get_turnover_rate"},
    "cn_cs_vwap_1d":            {"api": "get_vwap"},
    "cn_cs_auction_1d":         {"api": "get_auction_info"},
    "cn_cs_close_auction":      {"api": "get_close_auction_info"},
    "cn_cs_open_auction":       {"api": "get_open_auction_info"},
    "cn_cs_connect_1d":         {"api": "get_stock_connect"},
    "cn_cs_st_warning":         {"api": "st_warning"},
    "cn_cs_abnormal_detail":    {"api": "get_abnormal_stocks_detail"},
}

# tier 6: generic_market_wide — 全市场单次 API, 无 codes 参数
# 注意: 米筐 v3.5 API get_stock_connect_quota 用 'connect' 参数, 不是 'market'
GENERIC_MARKET_WIDE = {
    "cn_cs_abnormal":                  {"api": "get_abnormal_stocks"},
    "cn_cs_connect_quota_hk_to_sh":    {"api": "get_stock_connect_quota",
                                         "extra_kwargs": {"connect": "hk_to_sh"}},
    "cn_cs_connect_quota_hk_to_sz":    {"api": "get_stock_connect_quota",
                                         "extra_kwargs": {"connect": "hk_to_sz"}},
    "cn_cs_connect_quota_sh_to_hk":    {"api": "get_stock_connect_quota",
                                         "extra_kwargs": {"connect": "sh_to_hk"}},
    "cn_cs_connect_quota_sz_to_hk":    {"api": "get_stock_connect_quota",
                                         "extra_kwargs": {"connect": "sz_to_hk"}},
}

# tier 7: generic_per_symbol — 单标的逐次调用
# (米筐 v3.5 API 多数接受 order_book_ids 复数, 真正单标的 API 罕见, 暂留空)
GENERIC_PER_SYMBOL = {}


# ─── Schema 推断 ─────────────────────────────────────────────────────

def _latest_parquet(dataset_dir: Path) -> Path | None:
    files = sorted(dataset_dir.glob("*.parquet"))
    return files[-1] if files else None


def _infer_meta(dataset_name: str, dataset_dir: Path) -> dict | None:
    """从最新 parquet schema 推断 dataset 元信息。

    返回 {date_col, dedup_keys, columns, last_date} 或 None (空数据集)。
    """
    pf = _latest_parquet(dataset_dir)
    if pf is None:
        return None
    df = pd.read_parquet(pf)
    cols = df.columns.tolist()

    date_col = None
    for cand in ["date", "trading_date", "datetime", "trade_date",
                 "info_date", "end_date", "report_quarter", "quarter",
                 "declaration_announcement_date"]:
        if cand in cols:
            date_col = cand
            break

    dedup_keys = []
    if "secu_code" in cols:
        dedup_keys.append("secu_code")
    if "index_id" in cols:
        dedup_keys.append("index_id")
    if date_col and date_col not in dedup_keys:
        dedup_keys.append(date_col)

    last_date = None
    if date_col and date_col in df.columns:
        try:
            last_date = pd.to_datetime(df[date_col]).max()
        except Exception:
            pass

    return {
        "date_col": date_col,
        "dedup_keys": dedup_keys,
        "columns": cols,
        "last_date": last_date,
        "rows": len(df),
        "latest_file": pf.name,
    }


# ─── Progress 重置 ───────────────────────────────────────────────────

def _reset_progress(dataset: str):
    """清空 dataset 的 batch progress 记录。

    必要原因: rq_fetcher 的 batch_id = 'batch_{i}_{first}_{last}' 不含日期,
    每次 update 跑同一 universe 的 batch 会被跳过, 导致不会拉新数据。
    fresh window run 必须重置 progress, 由 _write_parquet 的 dedup 保证去重。
    """
    p = _progress_path(dataset)
    if p.exists():
        p.unlink()


# ─── Dataset 路由 ────────────────────────────────────────────────────

def _classify(dataset: str) -> str:
    """根据 dataset 名分类到 tier。

    返回: 'price' | 'factor' | 'financial' | 'by_date_indx_weight' |
          'by_date_indx_weight_agg' | 'generic_by_symbols' |
          'generic_market_wide' | 'generic_per_symbol' |
          'SKIP' | 'UNSUPPORTED'
    """
    # SKIP 优先级最高 (避免 cn_cs_industry_change 被 cn_cs_industry SKIP 误命中)
    if dataset in SKIP_PATTERNS:
        return "SKIP"
    for pat in SKIP_PATTERNS:
        # SKIP_PATTERNS 含完整 dataset 名和子串 (如 "_instrument"), 用包含匹配
        if pat.startswith("_") and pat in dataset:
            return "SKIP"
    if dataset in PRICE_DATASETS:
        return "price"
    if dataset in FACTOR_DATASETS:
        return "factor"
    if dataset in FINANCIAL_DATASETS:
        return "financial"
    if dataset == "cn_indx_weight":
        return "by_date_indx_weight_agg"
    if dataset in BY_DATE_INDEX_WEIGHT_DATASETS:
        return "by_date_indx_weight"
    if dataset in GENERIC_BY_SYMBOLS:
        return "generic_by_symbols"
    if dataset in GENERIC_MARKET_WIDE:
        return "generic_market_wide"
    if dataset in GENERIC_PER_SYMBOL:
        return "generic_per_symbol"
    return "UNSUPPORTED"


# ─── Update 单数据集 ─────────────────────────────────────────────────

def _update_price(dataset: str, start: str, end: str, force: bool, batch_size: int) -> dict:
    cfg = PRICE_DATASETS[dataset]
    print(f"\n────── [price] {dataset} ──────")
    print(f"  asset_type={cfg['asset_type']}, frequency={cfg['frequency']}")
    print(f"  window: {start} ~ {end}")
    _reset_progress(dataset)
    return fetch_price_data(
        api_name="get_price",
        dataset=dataset,
        start_date=start,
        end_date=end,
        frequency=cfg["frequency"],
        batch_size=batch_size,
        asset_type=cfg["asset_type"],
        symbols=None,
        adjust_type="none",
        force=force,
    )


def _update_factor(dataset: str, start: str, end: str, force: bool,
                   batch_size: int, meta: dict) -> dict:
    # factors = 列名 - {date, secu_code, secu_codeolite}
    factors = [c for c in meta["columns"]
               if c not in ("date", "secu_code", "trading_date", "datetime")]
    print(f"\n────── [factor] {dataset} ──────")
    print(f"  factors ({len(factors)}): {factors}")
    print(f"  window: {start} ~ {end}")
    _reset_progress(dataset)
    return fetch_factor_data(
        dataset=dataset,
        factors=factors,
        start_date=start,
        end_date=end,
        batch_size=batch_size,
        symbols=None,
        asset_type="CS",
        force=force,
    )


def _update_financial(dataset: str, start: str, end: str, force: bool,
                      batch_size: int, meta: dict) -> dict:
    # 财务窗用 quarter, 不是日期. lookback 20d ≈ 0~1 个 quarter, 至少拉最新两个 quarter 兜底
    # 推断当前 quarter 和上一 quarter
    today = date.today()
    cur_q = (today.month - 1) // 3 + 1
    cur_year = today.year
    prev_q = cur_q - 1
    prev_year = cur_year
    if prev_q == 0:
        prev_q = 4
        prev_year -= 1

    start_q = f"{prev_year}q{prev_q}"
    end_q = f"{cur_year}q{cur_q}"

    # fields = 列名 - {secu_code, quarter, info_date, if_adjusted, rice_create_tm}
    skip_cols = {"secu_code", "quarter", "info_date", "if_adjusted", "rice_create_tm"}
    fields = [c for c in meta["columns"] if c not in skip_cols]

    print(f"\n────── [financial] {dataset} ──────")
    print(f"  fields ({len(fields)}): {fields[:6]}...")
    print(f"  quarter window: {start_q} ~ {end_q}")
    _reset_progress(dataset)
    return fetch_financial_data(
        dataset=dataset,
        fields=fields,
        start_quarter=start_q,
        end_quarter=end_q,
        batch_size=batch_size,
        symbols=None,
        asset_type="CS",
        force=force,
    )


def _update_generic_by_symbols(dataset: str, start: str, end: str, force: bool,
                                batch_size: int, meta: dict) -> dict:
    cfg = GENERIC_BY_SYMBOLS[dataset]
    api = cfg["api"]
    codes_param = cfg.get("codes_param", "order_book_ids")
    extra_kwargs = cfg.get("extra_kwargs", {})
    partition = cfg.get("partition", "year")
    dedup_keys = (meta or {}).get("dedup_keys")
    date_col = (meta or {}).get("date_col", "date")
    print(f"\n────── [generic_by_symbols] {dataset} → {api} ──────")
    print(f"  window: {start} ~ {end}, dedup_keys={dedup_keys}, date_col={date_col}")
    _reset_progress(dataset)
    return generic_fetch_by_symbols(
        api_name=api,
        dataset=dataset,
        start_date=start,
        end_date=end,
        batch_size=batch_size,
        symbols=None,
        asset_type="CS",
        dedup_keys=dedup_keys,
        date_col=date_col,
        force=force,
        codes_param=codes_param,
        extra_kwargs=extra_kwargs,
        partition=partition,
    )


def _update_generic_market_wide(dataset: str, start: str, end: str, force: bool,
                                 meta: dict) -> dict:
    cfg = GENERIC_MARKET_WIDE[dataset]
    api = cfg["api"]
    extra_kwargs = cfg.get("extra_kwargs", {})
    partition = cfg.get("partition", "year")
    dedup_keys = (meta or {}).get("dedup_keys")
    date_col = (meta or {}).get("date_col", "date")
    print(f"\n────── [generic_market_wide] {dataset} → {api} ──────")
    print(f"  window: {start} ~ {end}, extra={extra_kwargs}")
    _reset_progress(dataset)
    return generic_fetch_market_wide(
        api_name=api,
        dataset=dataset,
        start_date=start,
        end_date=end,
        dedup_keys=dedup_keys,
        date_col=date_col,
        force=force,
        extra_kwargs=extra_kwargs,
        partition=partition,
    )


def _update_generic_per_symbol(dataset: str, force: bool, meta: dict) -> dict:
    cfg = GENERIC_PER_SYMBOL[dataset]
    api = cfg["api"]
    code_param = cfg.get("code_param", "order_book_id")
    extra_kwargs = cfg.get("extra_kwargs", {})
    partition = cfg.get("partition", "year")
    dedup_keys = (meta or {}).get("dedup_keys")
    date_col = (meta or {}).get("date_col", "date")
    print(f"\n────── [generic_per_symbol] {dataset} → {api} ──────")
    print(f"  逐标的拉, dedup_keys={dedup_keys}")
    _reset_progress(dataset)
    return generic_fetch_per_symbol(
        api_name=api,
        dataset=dataset,
        symbols=None,
        asset_type="CS",
        dedup_keys=dedup_keys,
        date_col=date_col,
        force=force,
        code_param=code_param,
        extra_kwargs=extra_kwargs,
        partition=partition,
    )


def _update_indx_weight_single(dataset: str, start: str, end: str, force: bool) -> dict:
    """单个指数权重 (cn_indx_weight_ex_*)。"""
    rq = _init_rq()
    index_code = BY_DATE_INDEX_WEIGHT_DATASETS[dataset]
    print(f"\n────── [by_date.index_weight] {dataset} ──────")
    print(f"  index: {index_code}, window: {start} ~ {end}")
    _reset_progress(dataset)
    return fetch_by_date(
        api_func=rq.index_weights,
        dataset=dataset,
        start_date=start,
        end_date=end,
        date_col="date",
        dedup_keys=["secu_code", "date"],
        force=force,
        order_book_id=index_code,
    )


def _update_indx_weight_agg(dataset: str, start: str, end: str, force: bool) -> dict:
    """cn_indx_weight 聚合 — 从历史数据读 index_id 列表 (申万 + 国证等混合)。

    fetch_by_date 默认 Series 模式不会自动写 index_id 列, 但历史 cn_indx_weight 是
    多 index 聚合 (申万 + 国证 + 中证). 单纯 fetch_by_date 拉到的数据 index_id 列会缺失,
    污染历史 schema. 因此每个 index 我手动包一层, fetch 后写入并补齐 index_id.
    """
    from rq_fetcher import _new_stats, _record_fail
    stats = _new_stats()
    rq = _init_rq()
    ds_dir = CACHE_ROOT / dataset

    # 从历史数据读出实际用过的 index_id 列表
    files = sorted(ds_dir.glob("*.parquet"))
    if not files:
        print(f"  ⚠️ {dataset}: 无历史数据, 跳过 (无法推断 index 列表)")
        _record_fail(stats, RuntimeError("无历史数据, 无法推断 index 列表"))
        return stats
    hist = pd.read_parquet(files[-1])
    if "index_id" not in hist.columns:
        print(f"  ⚠️ {dataset}: 无 index_id 列, 跳过")
        _record_fail(stats, RuntimeError("历史 parquet 无 index_id 列"))
        return stats
    indices = hist["index_id"].dropna().unique().tolist()
    print(f"\n────── [by_date.index_weight_agg] {dataset} ──────")
    print(f"  从历史推断 {len(indices)} 个 index, window: {start} ~ {end}")

    # 项目代码 → 米筐代码: .SH → .XSHG, .SZ → .XSHE, .INDX 保留
    EX_BACK = {"SH": "XSHG", "SZ": "XSHE"}
    def to_rq(c):
        if "." not in c:
            return c
        code, ex = c.rsplit(".", 1)
        return f"{code}.{EX_BACK.get(ex, ex)}"

    trading_dates = rq.get_trading_dates(start, end)
    print(f"  交易日: {len(trading_dates)} 天")

    for idx_proj in indices:
        stats["total"] += 1
        idx_rq = to_rq(idx_proj)
        # 逐日拉, 拼出 (secu_code, weight, index_id, date)
        all_rows = []
        day_errors = 0
        for td in trading_dates:
            day_str = td.strftime("%Y-%m-%d")
            try:
                ser = rq.index_weights(order_book_id=idx_rq, date=day_str)
                if ser is None or (hasattr(ser, "empty") and ser.empty):
                    continue
                df = ser.reset_index()
                df.columns = ["secu_code", "weight"]
                # normalize 米筐代码 → 项目标准
                from rq_fetcher import normalize_code
                df["secu_code"] = df["secu_code"].map(normalize_code)
                df["index_id"] = idx_proj
                df["date"] = pd.to_datetime(day_str)
                all_rows.append(df)
            except Exception as e:
                if "quota" in str(e).lower() or "flow" in str(e).lower():
                    print(f"    🔴 {idx_proj} {day_str}: 配额超限")
                    _record_fail(stats, e)
                    return stats
                day_errors += 1
                # 部分 index 可能在某些日期不存在, 静默跳过

        if not all_rows:
            print(f"    {idx_proj}: 无新数据")
            stats["empty"] += 1
            continue
        new_df = pd.concat(all_rows, ignore_index=True)

        # 直接走 _partition_by_year (会调 _write_parquet 的 dedup)
        from rq_fetcher import _partition_by_year, _record_quota
        df_bytes = new_df.memory_usage(deep=True).sum()
        _partition_by_year(new_df, "date", ds_dir,
                           dedup_keys=["secu_code", "index_id", "date"])
        _record_quota("index_weights_agg", dataset, len(new_df),
                      len(new_df), int(df_bytes))
        stats["ok"] += 1
        stats["rows_written"] += len(new_df)
        print(f"    ✓ {idx_proj}: {len(new_df)} 行")

    print(f"  (stats: ok={stats['ok']}, failed={stats['failed']}, empty={stats['empty']})")
    return stats


# ─── 主流程 ──────────────────────────────────────────────────────────

def list_datasets() -> list[str]:
    """列出 .data/raw/ricequant/ 下所有数据集目录 (排除隐藏)。"""
    return sorted(
        d.name for d in CACHE_ROOT.iterdir()
        if d.is_dir() and not d.name.startswith(".")
    )


def plan(window: int = 20, tiers: set[str] | None = None,
         only_datasets: set[str] | None = None) -> dict:
    """生成更新计划 (不实拉)。返回分类汇总。"""
    today = date.today()
    start = (today - timedelta(days=window)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")

    EXEC_TIERS = {"price", "factor", "financial",
                  "by_date_indx_weight", "by_date_indx_weight_agg",
                  "generic_by_symbols", "generic_market_wide",
                  "generic_per_symbol"}
    by_tier = {t: [] for t in EXEC_TIERS}
    by_tier["SKIP"] = []
    by_tier["UNSUPPORTED"] = []

    for ds in list_datasets():
        if only_datasets and ds not in only_datasets:
            continue
        tier = _classify(ds)
        if tiers and tier not in tiers and tier in EXEC_TIERS:
            continue
        d_dir = CACHE_ROOT / ds
        meta = _infer_meta(ds, d_dir) if tier not in {"SKIP"} else None
        by_tier[tier].append({"dataset": ds, "meta": meta})

    return {"start": start, "end": end, "by_tier": by_tier}


def run_update(window: int = 20, tiers: set[str] | None = None,
               only_datasets: set[str] | None = None,
               batch_size: int = 200, force: bool = False):
    """执行批量更新。"""
    p = plan(window, tiers, only_datasets)
    start, end = p["start"], p["end"]
    by_tier = p["by_tier"]

    # 配额预检
    n_acct = get_account_count()
    if n_acct == 0:
        print("❌ 未配置 license_key (config/settings.yaml 或 AQH__RICEQUANT__LICENSE_KEY)")
        return
    total_remain = get_total_remaining_all()
    print(f"\n📊 配额检查: {n_acct} 账号, 剩余 {total_remain // 1024 // 1024} MB / "
          f"{n_acct * 1024} MB 总额度")
    if total_remain < 50 * 1024 * 1024 and not force:
        print("🔴 剩余配额不足 50 MB, 默认拒绝执行 (--force 强制跑)")
        avail = find_available_account()
        if avail is None:
            print("   所有账号已达 STOP 阈值, 等待明日配额重置")
            return

    summary = {"OK": [], "PARTIAL": [], "FAIL": [], "QUOTA_STOP": [], "SKIPPED": []}

    # 按 tier 顺序执行
    tier_order = ["price", "factor", "financial",
                  "by_date_indx_weight", "by_date_indx_weight_agg",
                  "generic_by_symbols", "generic_market_wide",
                  "generic_per_symbol"]
    for tier in tier_order:
        items = by_tier.get(tier, [])
        if not items:
            continue
        print(f"\n{'═' * 60}\n  Tier: {tier} ({len(items)} 数据集)\n{'═' * 60}")
        for it in items:
            ds = it["dataset"]
            meta = it["meta"]
            stats = None
            try:
                if tier == "price":
                    stats = _update_price(ds, start, end, force, batch_size)
                elif tier == "factor":
                    if not meta:
                        print(f"  ⚠️ {ds}: 无 schema 可推断 factors, 跳过")
                        summary["SKIPPED"].append(ds)
                        continue
                    stats = _update_factor(ds, start, end, force, batch_size, meta)
                elif tier == "financial":
                    if not meta:
                        print(f"  ⚠️ {ds}: 无 schema, 跳过")
                        summary["SKIPPED"].append(ds)
                        continue
                    stats = _update_financial(ds, start, end, force, batch_size, meta)
                elif tier == "by_date_indx_weight":
                    stats = _update_indx_weight_single(ds, start, end, force)
                elif tier == "by_date_indx_weight_agg":
                    stats = _update_indx_weight_agg(ds, start, end, force)
                elif tier == "generic_by_symbols":
                    stats = _update_generic_by_symbols(ds, start, end, force, batch_size, meta)
                elif tier == "generic_market_wide":
                    stats = _update_generic_market_wide(ds, start, end, force, meta)
                elif tier == "generic_per_symbol":
                    stats = _update_generic_per_symbol(ds, force, meta)

                # 汇总口径: 仅当至少 1 batch 成功 (ok>0) 或 全是 empty (没有错误) 时计入 OK.
                # 关键: total>0 且 ok==0 且 failed>0 → 全部 batch 失败, 归入 FAIL.
                if stats is None:
                    summary["OK"].append(ds)
                elif stats.get("total", 0) > 0 and stats.get("ok", 0) == 0 \
                        and stats.get("failed", 0) > 0:
                    examples = "; ".join(stats.get("fail_examples", []))
                    err_msg = (f"all {stats['total']} batches failed: {examples}"
                               if examples else
                               f"all {stats['total']} batches failed")
                    print(f"  ❌ {ds}: 全部 {stats['total']} batch 失败 → 归入 FAIL")
                    summary["FAIL"].append((ds, err_msg))
                else:
                    summary["OK"].append(ds)
                    # 部分失败警告 (有数据落地但 batch 不完整)
                    if stats.get("failed", 0) > 0:
                        examples = "; ".join(stats.get("fail_examples", []))
                        print(f"  ⚠️ {ds}: 部分 batch 失败 "
                              f"({stats['failed']}/{stats['total']}): {examples}")
                        summary["PARTIAL"].append(
                            (ds, stats["failed"], stats["total"],
                             stats.get("fail_examples", [])))

                # 配额检查
                if check_level() == "STOP":
                    avail = find_available_account()
                    if avail is None:
                        print(f"\n🔴 全部账号达 STOP 阈值, 中断 update_all")
                        summary["QUOTA_STOP"].append("ALL_ACCOUNTS_STOP")
                        return _print_summary(summary, by_tier)
            except Exception as e:
                print(f"  ❌ {ds} 失败: {e}")
                summary["FAIL"].append((ds, str(e)))

    _print_summary(summary, by_tier)


def _print_summary(summary: dict, by_tier: dict):
    print(f"\n{'═' * 60}\n  📊 update_all 汇总\n{'═' * 60}")
    print(f"  ✅ 成功: {len(summary['OK'])} ({summary['OK']})")
    partial = summary.get("PARTIAL", [])
    if partial:
        print(f"  ⚠️ 部分 batch 失败 (但有数据落地): {len(partial)}")
        for item in partial:
            ds, failed, total = item[0], item[1], item[2]
            examples = item[3] if len(item) > 3 else []
            ex_str = f" | 样例: {examples[0]}" if examples else ""
            print(f"     - {ds}: {failed}/{total} batch 失败{ex_str}")
    print(f"  ❌ 失败: {len(summary['FAIL'])}")
    for ds, err in summary["FAIL"]:
        print(f"     - {ds}: {err}")
    print(f"  ⏸️  跳过 (no schema): {len(summary['SKIPPED'])}")
    print(f"  🔴 配额停: {summary['QUOTA_STOP']}")
    print(f"\n  本次涉及:")
    for tier in ["price", "factor", "financial", "by_date_indx_weight",
                 "by_date_indx_weight_agg", "generic_by_symbols",
                 "generic_market_wide", "generic_per_symbol"]:
        items = by_tier.get(tier, [])
        if items:
            print(f"     - {tier}: {len(items)} 个 → {[i['dataset'] for i in items]}")
    skipped = by_tier.get("SKIP", [])
    unsup = by_tier.get("UNSUPPORTED", [])
    if skipped:
        print(f"\n  📋 已跳过 (snapshot/不可增量): {len(skipped)} 个")
        for it in skipped[:10]:
            print(f"     - {it['dataset']}")
        if len(skipped) > 10:
            print(f"     ... 还有 {len(skipped) - 10} 个")
    if unsup:
        print(f"\n  🟡 UNSUPPORTED (本脚本未实现, 后续按需扩展): {len(unsup)} 个")
        for it in unsup[:20]:
            print(f"     - {it['dataset']}")
        if len(unsup) > 20:
            print(f"     ... 还有 {len(unsup) - 20} 个")


def print_plan(window: int = 20, tiers: set[str] | None = None,
               only_datasets: set[str] | None = None):
    """dry-run: 只打印计划。"""
    p = plan(window, tiers, only_datasets)
    print(f"\n📋 update_all 计划 (dry-run)")
    print(f"  窗口: {p['start']} ~ {p['end']} ({window} 自然日)")
    by_tier = p["by_tier"]

    for tier in ["price", "factor", "financial",
                 "by_date_indx_weight", "by_date_indx_weight_agg",
                 "generic_by_symbols", "generic_market_wide",
                 "generic_per_symbol"]:
        items = by_tier.get(tier, [])
        if not items:
            continue
        print(f"\n  ── {tier} ({len(items)} 数据集) ──")
        for it in items:
            ds = it["dataset"]
            meta = it["meta"]
            if meta:
                last = meta["last_date"].strftime("%Y-%m-%d") if meta["last_date"] is not None else "?"
                print(f"     ✓ {ds:<35} 最新文件={meta['latest_file']}, "
                      f"末日={last}, 行={meta['rows']:,}, dedup_keys={meta['dedup_keys']}")
            else:
                print(f"     ⚠ {ds:<35} (无数据)")

    skip = by_tier.get("SKIP", [])
    unsup = by_tier.get("UNSUPPORTED", [])
    print(f"\n  ── SKIP ({len(skip)} snapshot/不可增量) ──")
    for it in skip[:5]:
        print(f"     - {it['dataset']}")
    if len(skip) > 5:
        print(f"     ... 还有 {len(skip) - 5} 个")
    print(f"\n  ── UNSUPPORTED ({len(unsup)} 个本脚本未实现) ──")
    for it in unsup[:30]:
        print(f"     - {it['dataset']}")
    if len(unsup) > 30:
        print(f"     ... 还有 {len(unsup) - 30} 个")


# ─── CLI ─────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="米筐 update_all 编排脚本")
    ap.add_argument("--window", type=int, default=20,
                    help="lookback 窗口 (自然日, 默认 20)")
    ap.add_argument("--tier", type=str, default=None,
                    help="只跑指定 tier (逗号分隔: price,factor,financial,"
                         "by_date_indx_weight,by_date_indx_weight_agg,"
                         "generic_by_symbols,generic_market_wide,generic_per_symbol)")
    ap.add_argument("--datasets", type=str, default=None,
                    help="只跑指定 dataset (逗号分隔)")
    ap.add_argument("--batch-size", type=int, default=200)
    ap.add_argument("--dry-run", action="store_true", help="只打印计划, 不实拉")
    ap.add_argument("--force", action="store_true",
                    help="忽略配额 STOP 阈值强制继续")
    ap.add_argument("--quota", action="store_true",
                    help="只显示当前配额状态")
    args = ap.parse_args()

    if args.quota:
        print_status()
        return

    tiers = set(args.tier.split(",")) if args.tier else None
    only = set(args.datasets.split(",")) if args.datasets else None

    if args.dry_run:
        print_plan(args.window, tiers, only)
    else:
        run_update(args.window, tiers, only, args.batch_size, args.force)


if __name__ == "__main__":
    main()
