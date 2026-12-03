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
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

try:
    import yaml
except ImportError:  # pragma: no cover - pipeline 环境应安装 PyYAML
    yaml = None

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
PROJECT_ROOT = Path(__file__).resolve().parents[5]
PIPELINE_CONFIG = PROJECT_ROOT / "data/pipeline/sources/ricequant/config.yaml"

from rq_fetcher import (  # noqa: E402
    CACHE_ROOT,
    PROGRESS_DIR,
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

# tier 2: factor (get_factor 类)
# ★ 已退役 (2026-06-10): cn_cs_factor_{valuation,profitability,technical}_1d
#   被 cn_cs_factor_1d 全量因子库替代 (13,482 因子, 从 chunk 重组)
FACTOR_DATASETS = []

# tier 3: financial (get_pit_financials_ex) — fields 从 schema 自动推断
FINANCIAL_DATASETS = [
    "cn_cs_fin_pit",
]

# 已知不可直接增量的 (跳过, 列在 SKIPPED):
SKIP_PATTERNS = [
    "_instrument",        # 快照型
    "trading_calendar",    # 整体 rebuild 类
    "cn_trading_calendar", # legacy: 旧 A 股单市场 calendar
    "cn_cs_basic_info",    # 快照
    "cn_cs_concept",       # 快照
    # cn_cs_st: 2026-12-03 起移入 pipeline_pit (按日 is_st_stock, 可按 date 增量)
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
    # cn_cs_fin: 2026-12-03 起移入 pipeline_pit (cn_cs_fin_pit 已于 2026-05-12 删除, 三表 ALL 是唯一财报源)
    "cn_cs_forecast_date",  # 偏快照
    # 以下 API 签名特殊 (start_quarter / fiscal_year / 无时段参数), 不在
    # generic_by_symbols 通用模板覆盖范围, 后续按需单独实现:
    "cn_cs_audit_opinion",        # get_audit_opinion 用 start_quarter, 不是 start_date
    "cn_cs_consensus_indicator",  # get_consensus_indicator 需 fiscal_year 必填
    "cn_cs_dividend_amount",      # get_dividend_amount 无 start_date 入参 (一次拉全)
    # cn_cs_dividend: 通用模板下 quarter 列类型冲突, 改走 pipeline 全历史合并 (PIPELINE_FULL_MERGE_DATASETS)
    "cn_cs_industry_change",      # get_industry_change(industry, source, ...) 按行业类别, 非时段
    "cn_cs_symbol_change",        # get_symbol_change_info(codes, market) 无时段, snapshot 类
    # cn_cs_forecast / cn_cs_performance: 已切 PIT 模式, 走 pipeline 增量更新 (pit_rolling_backfill)
    # "cn_cs_forecast",
    # "cn_cs_performance",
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

# tier 8: pipeline_pit — 委派给 RqPipeline.update_dataset 增量更新
# (按 config.yaml 的 mode / 日期列, 回看 update.overlap_trading_days 个交易日重拉)
PIPELINE_PIT_DATASETS = [
    "cn_cs_performance",
    "cn_cs_forecast",
    # 2026-12-03 纳入 NAS 托管: 风格月度更新必需 (此前停在 11-18/11-20, 每月要在本机手动补)
    "cn_cs_st",
    "cn_risk_style_1d",
    "cn_cs_fin",
]

# 顶层目录 ≠ pipeline 数据集名的情形: 目录下分若干 pipeline 数据集, 逐个委派
PIPELINE_SUBDATASETS = {
    "cn_cs_fin": ["cn_cs_fin/bs/ALL", "cn_cs_fin/is/ALL", "cn_cs_fin/cf/ALL"],
}

# tier 9: factor_lib — 全量因子库 cn_cs_factor_1d 的指定分类, 委派给 RqPipeline.update_all_factors
# 只托管风格月度更新与标准因子日更依赖的三类; 其余 10 类 (含 balance_sheet 4,836 列等巨宽表) 未纳入。
# 放在所有 tier 之后串行执行: 内部自带子任务进程池, 且三类中 income_statement 一类就占日更大半时长。
FACTOR_LIB_CATEGORIES = {
    "cn_cs_factor_1d": ["eod_indicator", "financial_indicator", "income_statement"],
}
# NAS 仅 7.2 GB 内存，子任务池默认限制为 4; 下载结束、worker 退出后才合并宽表。
# --factor-pool-workers 可调；不要与其他内存密集作业同时扩并发。
FACTOR_LIB_POOL_WORKERS = 4

# 同属 pipeline 委派档, 但不走 pipeline 的增量水位, 而是每次「全历史拉取 + 按注册主键合并写」。
# 适用于日期列带未来值的事件表: 分红的除权日是预告出来的, 最大值常在今天之后,
# 用它做水位会从未来起步、什么都拉不到; 且已公告事件的字段会被供应商事后修订。
# 这类表体量小 (分红全历史 5 万行, 约 3 分钟), 全量合并最稳 —— 既有行按主键覆盖, 不丢不压。
PIPELINE_FULL_MERGE_DATASETS = [
    "cn_cs_dividend",
]


# ─── Schema 推断 ─────────────────────────────────────────────────────

def _latest_parquet(dataset_dir: Path) -> Path | None:
    files = sorted(dataset_dir.glob("*.parquet"))
    return files[-1] if files else None


_REGISTERED_DATASETS: dict | None = None


def _registered_cfg(dataset_name: str) -> dict:
    """pipeline config 里该数据集**显式声明**的配置 (不含 defaults 段的兜底值)。"""
    global _REGISTERED_DATASETS
    if _REGISTERED_DATASETS is None:
        _REGISTERED_DATASETS = {}
        if yaml is not None and PIPELINE_CONFIG.exists():
            with open(PIPELINE_CONFIG, encoding="utf-8") as f:
                _REGISTERED_DATASETS = (yaml.safe_load(f) or {}).get("datasets") or {}
    return _REGISTERED_DATASETS.get(dataset_name) or {}


def _registered_dedup_keys(dataset_name: str) -> list[str]:
    return list(_registered_cfg(dataset_name).get("dedup_keys") or ())


def _infer_meta(dataset_name: str, dataset_dir: Path) -> dict | None:
    """从最新 parquet schema 推断 dataset 元信息。

    返回 {date_col, dedup_keys, columns, last_date} 或 None (空数据集)。
    """
    pf = _latest_parquet(dataset_dir)
    if pf is None:
        return None

    # 只读 parquet 元信息 + 日期单列, 不载入整表。
    # 原实现是 pd.read_parquet(pf) 全量载入: 本池最大单文件 5.2 GB (cn_news_smartag),
    # 解压后内存膨胀数倍 —— 在 7.2 GB 内存的 NAS 上直接被 OOM killer 杀掉 (退出码 137)。
    # 本函数只需要列名/行数/末日期, 三者都能不读数据拿到。
    pqf = pq.ParquetFile(pf)
    cols = list(pqf.schema_arrow.names)
    n_rows = pqf.metadata.num_rows

    date_col = None
    for cand in ["date", "trading_date", "datetime", "trade_date",
                 "info_date", "end_date", "report_quarter", "quarter",
                 "declaration_announcement_date"]:
        if cand in cols:
            date_col = cand
            break
    if date_col is None:
        # 日期列名不在通用候选里的数据集 (tradedate / change_date / ex_dividend_date):
        # 认不出日期列, 增量会落到 data.parquet 且只按标的去重 (每标的剩 1 行), 年文件停更。
        reg_date = _registered_cfg(dataset_name).get("date_col")
        if reg_date in cols:
            date_col = reg_date

    dedup_keys = []
    if "secu_code" in cols:
        dedup_keys.append("secu_code")
    if "index_id" in cols:
        dedup_keys.append("index_id")
    if date_col and date_col not in dedup_keys:
        dedup_keys.append(date_col)

    # 事件型数据集一个 (标的, 日期) 下有多行 (龙虎榜: 异常类型 × 买卖榜 × 排名)。
    # 只按推断出的 (标的, 日期) 去重会把它们压成 1 行 —— 注册表显式声明了主键
    # 且这些列在落地文件里都存在时, 一律以注册表为准 (推断只是没有声明时的兜底)。
    registered = _registered_dedup_keys(dataset_name)
    if registered and all(k in cols for k in registered):
        dedup_keys = registered

    last_date = None
    if date_col:
        try:
            # 只读日期这一列: 即便 5 GB 的文件, 单列也只有几十 MB
            series = pq.read_table(pf, columns=[date_col]).column(date_col).to_pandas()
            last_date = pd.to_datetime(series).max()
        except Exception:
            pass

    return {
        "date_col": date_col,
        "dedup_keys": dedup_keys,
        "columns": cols,
        "last_date": last_date,
        "rows": n_rows,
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

def _configured_excludes() -> set[str]:
    """读取 pipeline config 的 update.exclude, 保持脚本计划与生产配置一致。"""
    if yaml is None or not PIPELINE_CONFIG.exists():
        return set()
    with open(PIPELINE_CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    return set(cfg.get("update", {}).get("exclude") or ())


def _classify(dataset: str) -> str:
    """根据 dataset 名分类到 tier。

    返回: 'price' | 'factor' | 'financial' |
          'generic_by_symbols' |
          'generic_market_wide' | 'generic_per_symbol' |
          'pipeline_pit' |
          'SKIP' | 'UNSUPPORTED'
    """
    # SKIP 优先级最高.
    if dataset in SKIP_PATTERNS:
        return "SKIP"
    for pat in SKIP_PATTERNS:
        if pat.startswith("_") and pat in dataset:
            return "SKIP"
    if dataset in PRICE_DATASETS:
        return "price"
    if dataset in FACTOR_DATASETS:
        return "factor"
    if dataset in FINANCIAL_DATASETS:
        return "financial"
    if dataset in PIPELINE_PIT_DATASETS or dataset in PIPELINE_FULL_MERGE_DATASETS:
        return "pipeline_pit"
    if dataset in GENERIC_BY_SYMBOLS:
        return "generic_by_symbols"
    if dataset in GENERIC_MARKET_WIDE:
        return "generic_market_wide"
    if dataset in GENERIC_PER_SYMBOL:
        return "generic_per_symbol"
    if dataset in FACTOR_LIB_CATEGORIES:
        return "factor_lib"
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


def _rq_pipeline(update_overrides: dict | None = None):
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from data.pipeline.sources.ricequant.pipeline import RqPipeline, _load_config
    if not update_overrides:
        return RqPipeline()
    cfg = _load_config()
    cfg["update"] = {**(cfg.get("update") or {}), **update_overrides}
    return RqPipeline(config=cfg)


def _update_pipeline_pit(dataset: str) -> dict:
    """委派给 pipeline: 增量类走 update_dataset; 全历史合并类走 run_dataset(force)。

    顶层目录下分若干 pipeline 数据集的 (cn_cs_fin → 三表) 逐个委派, 互不阻断。
    """
    from rq_fetcher import _new_stats, _record_fail
    stats = _new_stats()
    print(f"\n────── [pipeline_pit] {dataset} ──────")
    for name in PIPELINE_SUBDATASETS.get(dataset, [dataset]):
        stats["total"] += 1
        try:
            pipeline = _rq_pipeline()
            if dataset in {"cn_cs_st", "cn_risk_style_1d", "cn_cs_fin"}:
                # 新增托管表必须完整取完批次才可报成功; 不把 API 错误当无数据。
                pipeline.fetcher.strict_batches = True
            if name in PIPELINE_FULL_MERGE_DATASETS:
                # merge 写 (不 replace): 历史行保留, 同主键以新值覆盖
                result = pipeline.run_dataset(name, force=True)
            else:
                result = pipeline.update_dataset(name)
            rows = result.get("rows", 0)
            stats["ok"] += 1
            stats["rows_written"] += rows
            print(f"  ✓ {name}: pipeline 增量更新完成, {rows} rows")
        except Exception as e:  # noqa: BLE001
            _record_fail(stats, e)
            print(f"  ❌ {name}: pipeline 增量更新失败: {e}")
    return stats


def _factor_lib_child(dataset: str, categories: list[str], pool_workers: int, queue) -> None:
    try:
        # 合并推迟到子任务池关闭之后, 合并宽表时 worker 进程已退出 (NAS 内存)
        result = _rq_pipeline({"factor_merge_after_pool": True}).update_all_factors(
            dataset_root=dataset, categories=categories, pool_workers=pool_workers,
        )
        queue.put(("ok", result))
    except Exception as e:  # noqa: BLE001
        queue.put(("error", f"{type(e).__name__}: {e}"))


def _run_factor_lib_isolated(dataset: str, categories: list[str], pool_workers: int) -> dict:
    """在全新的 spawn 子进程里跑因子库增量, 返回 update_all_factors 的汇总。

    串行模式下前面几十个数据集都在同一进程里合并过, 内存不还给系统 (NAS 实测因子库开跑前
    父进程已占 1.5 GB); 再叠加 income_statement 宽表合并 (~2 GB) 与子任务池, 7.2 GB 的 NAS
    会落进交换区甚至 OOM。子进程用完即退, 内存随之归还。
    """
    import multiprocessing as mp
    import queue as queue_mod

    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    proc = ctx.Process(target=_factor_lib_child, args=(dataset, categories, pool_workers, q))
    proc.start()
    msg = None
    while True:
        try:
            msg = q.get(timeout=30)
            break
        except queue_mod.Empty:
            if not proc.is_alive():
                try:  # 子进程退出前已把结果冲进管道, 再取一次防竞态
                    msg = q.get(timeout=5)
                except queue_mod.Empty:
                    msg = None
                break
    proc.join()
    q.close()
    q.join_thread()
    if msg is None or proc.exitcode != 0:
        raise RuntimeError(f"因子库子进程异常退出 (exitcode={proc.exitcode}, -9 多为 OOM)")
    status, payload = msg
    if status != "ok":
        raise RuntimeError(payload)
    return payload


def _update_factor_lib(dataset: str) -> dict:
    """委派给 pipeline.update_all_factors: 只刷新 FACTOR_LIB_CATEGORIES 列出的分类 (当前年)。

    增量起点 = 各分类年度宽表末日回看 update.overlap_trading_days 个交易日;
    长缺口按 update.factor_window_trading_days 分窗串行, 单次合并帧有上限 (NAS 内存)。
    """
    from rq_fetcher import _new_stats, _record_fail
    stats = _new_stats()
    categories = FACTOR_LIB_CATEGORIES[dataset]
    print(f"\n────── [factor_lib] {dataset} → {categories} ──────", flush=True)
    stats["total"] = len(categories)
    try:
        result = _run_factor_lib_isolated(dataset, categories, FACTOR_LIB_POOL_WORKERS)
    except Exception as e:  # noqa: BLE001
        _record_fail(stats, e)
        stats["failed"] = len(categories)
        print(f"  ❌ {dataset}: 因子库增量失败: {e}")
        return stats
    for entry in result.get("errors", []):
        _record_fail(stats, RuntimeError(f"{entry.get('dataset')}: {entry.get('error')}"))
    for entry in result.get("completed", []):
        stats["ok"] += 1
        stats["rows_written"] += int(entry.get("rows", 0))
        print(f"  ✓ {entry['dataset']}: 年度宽表 {entry.get('rows', 0):,} 行 (起 {entry.get('start_date')})")
    for entry in result.get("skipped", []):
        stats["ok"] += 1
        stats["empty"] += 1
        print(f"  · {entry['dataset']}: {entry.get('reason', 'up_to_date')}")
    for entry in result.get("empty", []):
        _record_fail(stats, RuntimeError(f"{entry['dataset']}: 因子窗口全空，不能判为成功"))
    unfinished = stats["total"] - stats["ok"] - stats["failed"]
    if unfinished > 0:
        reason = "配额耗尽中断" if result.get("quota_stopped") else "未执行"
        for _ in range(unfinished):
            _record_fail(stats, RuntimeError(f"{dataset}: {reason}"))
        print(f"  🔴 {dataset}: {unfinished} 个分类{reason}")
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
                  "pipeline_pit", "generic_by_symbols",
                  "generic_market_wide", "generic_per_symbol", "factor_lib"}
    by_tier = {t: [] for t in EXEC_TIERS}
    by_tier["SKIP"] = []
    by_tier["UNSUPPORTED"] = []
    configured_excludes = _configured_excludes()

    for ds in list_datasets():
        if only_datasets and ds not in only_datasets:
            continue
        if ds in configured_excludes:
            by_tier["SKIP"].append({"dataset": ds, "meta": None})
            continue
        tier = _classify(ds)
        if tiers and tier not in tiers and tier in EXEC_TIERS:
            continue
        d_dir = CACHE_ROOT / ds
        meta = _infer_meta(ds, d_dir) if tier not in {"SKIP"} else None
        by_tier[tier].append({"dataset": ds, "meta": meta})

    return {"start": start, "end": end, "by_tier": by_tier}


def _execute_dataset(tier: str, ds: str, meta: dict | None,
                     start: str, end: str, force: bool, batch_size: int):
    """执行单个 dataset 的增量更新 (串行与多进程 worker 共用)。

    返回 stats dict / None (无统计) / ("SKIPPED", reason)。
    """
    if tier == "price":
        return _update_price(ds, start, end, force, batch_size)
    if tier == "factor":
        if not meta:
            return ("SKIPPED", "无 schema 可推断 factors")
        return _update_factor(ds, start, end, force, batch_size, meta)
    if tier == "financial":
        if not meta:
            return ("SKIPPED", "无 schema")
        return _update_financial(ds, start, end, force, batch_size, meta)
    if tier == "pipeline_pit":
        return _update_pipeline_pit(ds)
    if tier == "generic_by_symbols":
        return _update_generic_by_symbols(ds, start, end, force, batch_size, meta)
    if tier == "generic_market_wide":
        return _update_generic_market_wide(ds, start, end, force, meta)
    if tier == "generic_per_symbol":
        return _update_generic_per_symbol(ds, force, meta)
    if tier == "factor_lib":
        return _update_factor_lib(ds)
    return ("SKIPPED", f"未知 tier {tier}")


def _classify_result(ds: str, stats, summary: dict) -> None:
    """按统一口径把单 dataset 结果归入 summary (串行/并行共用)。"""
    if isinstance(stats, tuple) and stats and stats[0] == "SKIPPED":
        print(f"  ⚠️ {ds}: {stats[1]}, 跳过")
        summary["SKIPPED"].append(ds)
        return
    if stats is None:
        summary["OK"].append(ds)
        return
    if stats.get("total", 0) > 0 and stats.get("ok", 0) == 0 and stats.get("failed", 0) > 0:
        examples = "; ".join(stats.get("fail_examples", []))
        err_msg = (f"all {stats['total']} batches failed: {examples}"
                   if examples else f"all {stats['total']} batches failed")
        print(f"  ❌ {ds}: 全部 {stats['total']} batch 失败 → 归入 FAIL")
        summary["FAIL"].append((ds, err_msg))
        return
    summary["OK"].append(ds)
    if stats.get("failed", 0) > 0:
        examples = "; ".join(stats.get("fail_examples", []))
        print(f"  ⚠️ {ds}: 部分 batch 失败 "
              f"({stats['failed']}/{stats['total']}): {examples}")
        summary["PARTIAL"].append(
            (ds, stats["failed"], stats["total"], stats.get("fail_examples", [])))


def _run_dataset_task(task: tuple) -> tuple:
    """多进程 worker 入口: task=(tier, ds, meta, start, end, force, batch_size)。

    worker 进程经 rq_parallel.pool_initializer 绑定账号 (env 穿透),
    _update_* 内部的 _init_rq / QuotaManager 自动继承。
    返回 (ds, tier, stats_or_tuple_or_None, error_str_or_None, all_exhausted)。
    """
    tier, ds, meta, start, end, force, batch_size = task
    try:
        stats = _execute_dataset(tier, ds, meta, start, end, force, batch_size)
        exhausted = check_level() == "STOP" and find_available_account() is None
        return (ds, tier, stats, None, exhausted)
    except Exception as e:  # noqa: BLE001
        exhausted = False
        try:
            exhausted = check_level() == "STOP" and find_available_account() is None
        except Exception:  # noqa: BLE001
            pass
        return (ds, tier, None, str(e), exhausted)


def _run_update_parallel(p: dict, *, workers: int, force: bool, batch_size: int):
    """任务池并行执行: 按 tier 优先级排序 submit (无硬屏障, pool 近似 FIFO
    消费 → price 先被领走), worker 绑定账号 round-robin。"""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed

    import rq_parallel

    start, end = p["start"], p["end"]
    by_tier = p["by_tier"]
    # factor_lib 自带子任务进程池, 不进本任务池 (避免进程嵌套), 池结束后在主进程串行跑
    tier_order = ["price", "factor", "financial",
                  "pipeline_pit", "generic_by_symbols",
                  "generic_market_wide", "generic_per_symbol"]
    tasks = []
    for tier in tier_order:
        for it in by_tier.get(tier, []):
            tasks.append((tier, it["dataset"], it["meta"], start, end, force, batch_size))
    serial_tail = [("factor_lib", it["dataset"]) for it in by_tier.get("factor_lib", [])]
    summary = {"OK": [], "PARTIAL": [], "FAIL": [], "QUOTA_STOP": [], "SKIPPED": []}
    if not tasks:
        _run_serial_tail(serial_tail, summary, start, end, force, batch_size)
        return _print_summary(summary, by_tier)

    n_workers = min(workers, len(tasks))
    slots = rq_parallel.build_account_slots(n_workers)
    manager = mp.Manager()
    slot_queue = manager.Queue()
    for ordinal, acct in enumerate(slots):
        slot_queue.put((ordinal, acct))
    print(f"\n🚀 任务池并行: {len(tasks)} 个 dataset × {n_workers} workers, "
          f"账号槽位 {slots}")

    quota_stopped = False
    ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(
        max_workers=n_workers,
        mp_context=ctx,
        initializer=rq_parallel.pool_initializer,
        initargs=(slot_queue,),
    ) as pool:
        futures = {pool.submit(_run_dataset_task, t): t[1] for t in tasks}
        done_count = 0
        for fut in as_completed(futures):
            ds, tier, stats, err, exhausted = fut.result()
            done_count += 1
            print(f"[{done_count}/{len(tasks)}] {tier}/{ds} 完成")
            if err is not None:
                print(f"  ❌ {ds} 失败: {err}")
                summary["FAIL"].append((ds, err))
            else:
                _classify_result(ds, stats, summary)
            if exhausted and not quota_stopped:
                quota_stopped = True
                print("\n🔴 全部账号耗尽 → 停止提交, drain 已提交任务")
                summary["QUOTA_STOP"].append("ALL_ACCOUNTS_STOP")
                for f in futures:
                    f.cancel()
    if not quota_stopped:
        _run_serial_tail(serial_tail, summary, start, end, force, batch_size)
    return _print_summary(summary, by_tier)


def _run_serial_tail(items: list[tuple[str, str]], summary: dict, start: str, end: str,
                     force: bool, batch_size: int) -> None:
    for tier, ds in items:
        try:
            _classify_result(ds, _execute_dataset(tier, ds, None, start, end, force, batch_size), summary)
        except Exception as e:  # noqa: BLE001
            print(f"  ❌ {ds} 失败: {e}")
            summary["FAIL"].append((ds, str(e)))


def run_update(window: int = 20, tiers: set[str] | None = None,
               only_datasets: set[str] | None = None,
               batch_size: int = 200, force: bool = False,
               workers: int = 1):
    """执行批量更新。workers>1 时走多账号任务池并行 (见 _run_update_parallel)。"""
    p = plan(window, tiers, only_datasets)
    start, end = p["start"], p["end"]
    by_tier = p["by_tier"]

    # 配额预检
    n_acct = get_account_count()
    if n_acct == 0:
        print("未配置米筐账号，更新未执行")
        return 1
    total_remain = get_total_remaining_all()
    print(f"\n📊 配额检查: {n_acct} 账号, 剩余 {total_remain // 1024 // 1024} MB / "
          f"{n_acct * 1024} MB 总额度")
    if total_remain < 50 * 1024 * 1024 and not force:
        print("🔴 剩余配额不足 50 MB, 默认拒绝执行 (--force 强制跑)")
        avail = find_available_account()
        if avail is None:
            print("   所有账号已达 STOP 阈值, 等待明日配额重置")
            return 1

    if workers > 1:
        return _run_update_parallel(p, workers=workers, force=force, batch_size=batch_size)

    summary = {"OK": [], "PARTIAL": [], "FAIL": [], "QUOTA_STOP": [], "SKIPPED": []}

    # 按 tier 顺序执行
    tier_order = ["price", "factor", "financial",
                  "pipeline_pit", "generic_by_symbols",
                  "generic_market_wide", "generic_per_symbol", "factor_lib"]
    for tier in tier_order:
        items = by_tier.get(tier, [])
        if not items:
            continue
        print(f"\n{'═' * 60}\n  Tier: {tier} ({len(items)} 数据集)\n{'═' * 60}")
        for it in items:
            ds = it["dataset"]
            meta = it["meta"]
            try:
                stats = _execute_dataset(tier, ds, meta, start, end, force, batch_size)
                _classify_result(ds, stats, summary)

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

    return _print_summary(summary, by_tier)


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
    for tier in ["price", "factor", "financial",
                 "pipeline_pit", "generic_by_symbols",
                 "generic_market_wide", "generic_per_symbol", "factor_lib"]:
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
    return int(any(summary.get(key) for key in ("FAIL", "PARTIAL", "QUOTA_STOP", "SKIPPED")))


def print_plan(window: int = 20, tiers: set[str] | None = None,
               only_datasets: set[str] | None = None):
    """dry-run: 只打印计划。"""
    p = plan(window, tiers, only_datasets)
    print(f"\n📋 update_all 计划 (dry-run)")
    print(f"  窗口: {p['start']} ~ {p['end']} ({window} 自然日)")
    by_tier = p["by_tier"]

    for tier in ["price", "factor", "financial",
                 "pipeline_pit", "generic_by_symbols",
                 "generic_market_wide", "generic_per_symbol", "factor_lib"]:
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
            elif ds in PIPELINE_SUBDATASETS or ds in FACTOR_LIB_CATEGORIES:
                subs = PIPELINE_SUBDATASETS.get(ds) or FACTOR_LIB_CATEGORIES.get(ds)
                print(f"     ✓ {ds:<35} 委派 → {subs}")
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
    global FACTOR_LIB_POOL_WORKERS
    ap = argparse.ArgumentParser(description="米筐 update_all 编排脚本")
    ap.add_argument("--window", type=int, default=20,
                    help="lookback 窗口 (自然日, 默认 20)")
    ap.add_argument("--tier", type=str, default=None,
                    help="只跑指定 tier (逗号分隔: price,factor,financial,pipeline_pit,"
                         "generic_by_symbols,generic_market_wide,generic_per_symbol,factor_lib)")
    ap.add_argument("--datasets", type=str, default=None,
                    help="只跑指定 dataset (逗号分隔)")
    ap.add_argument("--batch-size", type=int, default=200)
    ap.add_argument("--dry-run", action="store_true", help="只打印计划, 不实拉")
    ap.add_argument("--force", action="store_true",
                    help="忽略配额 STOP 阈值强制继续")
    ap.add_argument("--quota", action="store_true",
                    help="只显示当前配额状态")
    ap.add_argument("--workers", type=int, default=1,
                    help="并行 worker 数 (0=settings parallel 段自动, 即账号数×2; "
                         "1=串行旧路径; >1 显式指定)")
    ap.add_argument("--factor-pool-workers", type=int, default=FACTOR_LIB_POOL_WORKERS,
                    help=f"全量因子库子任务池并发 (默认 {FACTOR_LIB_POOL_WORKERS}, NAS 内存约束; 0=账号数×2)")
    ap.add_argument("--account", type=int, default=None,
                    help="调试用: 全程 pin 单账号 idx (等价 env AQH__RICEQUANT__PINNED_ACCOUNT)")
    args = ap.parse_args()

    if args.quota:
        print_status()
        return

    FACTOR_LIB_POOL_WORKERS = args.factor_pool_workers

    if args.account is not None:
        import os

        os.environ["AQH__RICEQUANT__PINNED_ACCOUNT"] = str(args.account)

    workers = args.workers
    if workers == 0:
        import rq_parallel

        workers = rq_parallel.resolve_parallel_config()["max_workers"]

    tiers = set(args.tier.split(",")) if args.tier else None
    only = set(args.datasets.split(",")) if args.datasets else None

    if args.dry_run:
        print_plan(args.window, tiers, only)
    else:
        return run_update(args.window, tiers, only, args.batch_size, args.force,
                          workers=workers)


if __name__ == "__main__":
    sys.exit(main())
