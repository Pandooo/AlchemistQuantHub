#!/usr/bin/env python3
"""米筐 RQData 数据字典动态探索工具。

不 hardcode 数据结构，通过 rqdatac API 实时查询可用数据、字段、合约等信息。
用于 agent 在不确定数据结构时动态探索，替代静态文档。

用法:
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py categories
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py apis --category stock
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py instruments --type CS --date 2024-01-02
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py fields --api get_price --symbol 000001.XSHE
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py factors --keyword "pe"
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py industry --source sws_2021 --level 1
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py calendar --start 2024-01-01 --end 2024-03-31
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py quota
    .venv/bin/python3 skills/ricequant/scripts/browse_rqdata.py sample --api get_price --symbol 000001.XSHE --days 5
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

_rq = None


def _init_rq():
    global _rq
    if _rq is not None:
        return _rq
    try:
        import rqdatac

        try:
            import rqdatac_news  # noqa: F401
        except ImportError:
            pass

        license_key = _load_license_key()
        if license_key:
            rqdatac.init("license", license_key)
        else:
            rqdatac.init()
        _rq = rqdatac
        return _rq
    except Exception as e:
        print(f"❌ rqdatac 初始化失败: {e}", file=sys.stderr)
        print("请确认: 1) pip install rqdatac  2) config/settings.yaml 中配置 ricequant.license_key", file=sys.stderr)
        sys.exit(1)


def _load_license_key() -> str:
    """从 config/settings.yaml 或环境变量读取米筐 license key。"""
    key = os.environ.get("AQH__RICEQUANT__LICENSE_KEY", "")
    if key:
        return key

    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "common"))
        from config import get_config
        cfg = get_config()
        return cfg.get("data_sources", "ricequant", "license_key", default="") or ""
    except Exception:
        return ""


# ─── 子命令实现 ───────────────────────────────────────────────────

def cmd_categories(args):
    """列出所有可用的合约类型（资产类别）。"""
    rq = _init_rq()
    types = ["CS", "ETF", "LOF", "INDX", "Future", "Spot", "Option",
             "Convertible", "Repo", "REITs", "FUND"]
    print("\n📂 可用合约类型 (all_instruments type 参数):\n")
    for t in types:
        try:
            df = rq.all_instruments(type=t, date=date.today().isoformat())
            count = len(df) if df is not None else 0
        except Exception:
            count = "?"
        print(f"  {t:<15} {count:>6} 只")

    print("\n📂 特色数据模块:")
    modules = [
        ("fund.*", "公募基金 (需 rqdatac_fund)"),
        ("convertible.*", "可转债"),
        ("futures.*", "期货 (主力连续/基差/展期)"),
        ("options.*", "期权 (Greeks/PCR)"),
        ("consensus.*", "一致预期"),
        ("econ.*", "宏观经济"),
        ("esg.*", "ESG 评价 (需 rqdatac_esg)"),
        ("news.*", "新闻舆情 (需 rqdatac_news)"),
        ("get_factor()", "因子库 (估值/成长/技术等)"),
        ("get_factor_exposure()", "风险因子 (BARRA CNE5/CNLT)"),
        ("get_yield_curve()", "国债收益率曲线"),
        ("get_interbank_offered_rate()", "Shibor 利率"),
    ]
    for name, desc in modules:
        print(f"  {name:<40} {desc}")


def cmd_apis(args):
    """列出某个分类下的可用 API。"""
    catalog = _load_api_catalog()
    category = args.category.lower()

    if category not in catalog:
        print(f"❌ 未知分类: {category}")
        print(f"可用分类: {', '.join(catalog.keys())}")
        return

    apis = catalog[category]
    print(f"\n📋 [{category}] 分类下的 API ({len(apis)} 个):\n")
    for api in apis:
        print(f"  {api['name']:<45} {api['desc']}")


def cmd_instruments(args):
    """列出指定类型的合约信息。"""
    rq = _init_rq()
    kwargs = {"market": args.market}
    if args.type:
        kwargs["type"] = args.type
    if args.date:
        kwargs["date"] = args.date

    df = rq.all_instruments(**kwargs)
    if df is None or df.empty:
        print("未找到合约")
        return

    total = len(df)
    print(f"\n📋 共 {total} 只合约 (显示前 {min(args.limit, total)} 只):\n")

    cols = [c for c in ["order_book_id", "symbol", "type", "listed_date",
                         "de_listed_date", "status", "exchange"] if c in df.columns]
    print(df[cols].head(args.limit).to_string(index=False))

    if args.type and args.type == "CS":
        exchanges = df["exchange"].value_counts() if "exchange" in df.columns else {}
        print("\n交易所分布:")
        for ex, cnt in exchanges.items():
            print(f"  {ex}: {cnt}")


def cmd_fields(args):
    """查看指定 API 返回的字段列表（通过实际调用样本数据推断）。"""
    rq = _init_rq()
    api_name = args.api
    symbol = args.symbol or "000001.XSHE"

    print(f"\n🔍 探测 {api_name} 的返回字段 (样本: {symbol})...\n")

    try:
        result = _call_api_sample(rq, api_name, symbol, days=3)
        if result is None:
            print("API 返回空结果")
            return

        import pandas as pd
        if isinstance(result, pd.DataFrame):
            print(f"返回类型: DataFrame, shape={result.shape}")
            print(f"\n{'字段':<30} {'类型':<15} {'非空数':<10} {'示例值'}")
            print("-" * 80)
            for col in result.columns:
                dtype = str(result[col].dtype)
                non_null = result[col].notna().sum()
                sample = str(result[col].dropna().iloc[0]) if non_null > 0 else "N/A"
                if len(sample) > 30:
                    sample = sample[:27] + "..."
                print(f"{col:<30} {dtype:<15} {non_null:<10} {sample}")

            if result.index.names != [None]:
                print(f"\nIndex: {list(result.index.names)}")
        elif isinstance(result, pd.Series):
            print(f"返回类型: Series, length={len(result)}")
            print(f"dtype: {result.dtype}")
            print(f"\n前 5 行:\n{result.head()}")
        else:
            print(f"返回类型: {type(result).__name__}")
            print(f"内容: {result}")

    except Exception as e:
        print(f"❌ 调用失败: {e}")
        print("提示: 检查 API 名称和参数是否正确")


def cmd_factors(args):
    """搜索可用因子。"""
    rq = _init_rq()
    try:
        all_factors = rq.get_all_factor_names()
    except Exception as e:
        print(f"❌ 获取因子列表失败: {e}")
        return

    keyword = args.keyword.lower() if args.keyword else None

    if keyword:
        matched = [f for f in all_factors if keyword in f.lower()]
        print(f"\n🔍 搜索因子 (关键词: {args.keyword}), 匹配 {len(matched)} 个:\n")
        for f in sorted(matched):
            print(f"  {f}")
    else:
        print(f"\n📋 全部因子 ({len(all_factors)} 个):\n")

        groups = {}
        for f in sorted(all_factors):
            prefix = f.split("_")[0] if "_" in f else f[:4]
            groups.setdefault(prefix, []).append(f)

        for prefix, factors in sorted(groups.items()):
            print(f"\n  [{prefix}] ({len(factors)} 个)")
            for f in factors[:10]:
                print(f"    {f}")
            if len(factors) > 10:
                print(f"    ... 共 {len(factors)} 个")


def cmd_industry(args):
    """查看行业分类体系。"""
    rq = _init_rq()
    source = args.source or "sws_2021"
    level = args.level or 1
    sample_date = args.date or date.today().isoformat()

    print(f"\n🏭 行业分类 (标准: {source}, 级别: {level}, 日期: {sample_date}):\n")

    sample_stocks = ["000001.XSHE", "600000.XSHG", "000858.XSHE",
                     "601318.XSHG", "002415.XSHE"]
    try:
        df = rq.get_instrument_industry(sample_stocks, source=source,
                                         level=level, date=sample_date)
        if df is not None and not df.empty:
            print("样本股票行业归属:")
            print(df.to_string())

        if args.list_all:
            print(f"\n全部 {source} {level} 级行业:")
            try:
                all_stocks = rq.all_instruments(type="CS", date=sample_date)
                if all_stocks is not None:
                    codes = all_stocks["order_book_id"].tolist()[:500]
                    ind_df = rq.get_instrument_industry(codes, source=source,
                                                         level=level, date=sample_date)
                    if ind_df is not None:
                        col = [c for c in ind_df.columns if "industry" in c.lower()
                               or "first" in c.lower()]
                        if col:
                            industries = ind_df[col[0]].dropna().unique()
                            for i, ind in enumerate(sorted(industries), 1):
                                print(f"  {i:>3}. {ind}")
            except Exception as e:
                print(f"  获取全部行业失败: {e}")

    except Exception as e:
        print(f"❌ 查询失败: {e}")


def cmd_calendar(args):
    """查看交易日历。"""
    rq = _init_rq()
    start = args.start or (date.today() - timedelta(days=30)).isoformat()
    end = args.end or date.today().isoformat()

    dates = rq.get_trading_dates(start, end, market=args.market)
    print(f"\n📅 交易日历 ({start} ~ {end}), 共 {len(dates)} 个交易日:\n")

    for i, d in enumerate(dates):
        end_marker = "\n" if (i + 1) % 10 == 0 else "  "
        print(f"{d}", end=end_marker)
    print()


def cmd_quota(args):
    """查看账号配额信息（调用 API）。"""
    rq = _init_rq()
    try:
        quota = rq.user.get_quota()
        print("\n📊 账号配额信息:\n")
        print(json.dumps(quota, ensure_ascii=False, indent=2))

        info = rq.info()
        print(f"\n📌 连接信息:\n{info}")
    except Exception as e:
        print(f"❌ 获取配额失败: {e}")


def cmd_sample(args):
    """获取少量样本数据，用于确认 API 返回格式。"""
    rq = _init_rq()
    api_name = args.api
    symbol = args.symbol or "000001.XSHE"
    days = args.days or 5

    print(f"\n🧪 样本数据 ({api_name}, {symbol}, {days} 天):\n")

    try:
        result = _call_api_sample(rq, api_name, symbol, days=days)
        if result is None:
            print("API 返回空结果")
            return

        import pandas as pd
        if isinstance(result, pd.DataFrame):
            print(f"shape: {result.shape}")
            print(f"columns: {list(result.columns)}")
            print(f"dtypes:\n{result.dtypes}\n")
            print(result.head(20).to_string())
        elif isinstance(result, pd.Series):
            print(f"length: {len(result)}")
            print(result.head(20))
        else:
            print(result)
    except Exception as e:
        print(f"❌ 调用失败: {e}")


# ─── 辅助函数 ────────────────────────────────────────────────────

def _call_api_sample(rq, api_name: str, symbol: str, days: int = 5):
    """调用指定 API 获取少量样本。保持取样极小以节省配额。"""
    end_date = date.today()
    start_date = end_date - timedelta(days=days + 10)

    api_map = {
        "get_price": lambda: rq.get_price(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat(), frequency="1d"),
        "get_price_1m": lambda: rq.get_price(
            symbol, start_date=(end_date - timedelta(days=1)).isoformat(),
            end_date=end_date.isoformat(), frequency="1m"),
        "get_factor": lambda: rq.get_factor(
            symbol, ["pe_ratio_ttm", "pb_ratio_lyr", "market_cap"],
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_pit_financials_ex": lambda: rq.get_pit_financials_ex(
            symbol, ["revenue", "net_profit", "total_assets"],
            start_quarter="2024q1", end_quarter="2024q4"),
        "get_factor_exposure": lambda: rq.get_factor_exposure(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "index_weights": lambda: rq.index_weights(
            "000300.XSHG", date=end_date.isoformat()),
        "index_components": lambda: rq.index_components(
            "000300.XSHG", date=end_date.isoformat()),
        "get_shares": lambda: rq.get_shares(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_dividend": lambda: rq.get_dividend(
            symbol, start_date="2020-01-01"),
        "is_suspended": lambda: rq.is_suspended(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_turnover_rate": lambda: rq.get_turnover_rate(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_instrument_industry": lambda: rq.get_instrument_industry(
            symbol, source="sws_2021", level=0,
            date=end_date.isoformat()),
        "get_securities_margin": lambda: rq.get_securities_margin(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_stock_connect": lambda: rq.get_stock_connect(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_yield_curve": lambda: rq.get_yield_curve(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
        "get_trading_dates": lambda: rq.get_trading_dates(
            start_date.isoformat(), end_date.isoformat()),
        "get_price_change_rate": lambda: rq.get_price_change_rate(
            symbol, start_date=start_date.isoformat(),
            end_date=end_date.isoformat()),
    }

    # 基金模块
    if api_name.startswith("fund."):
        fund_symbol = symbol if not symbol.endswith((".XSHE", ".XSHG")) else "000001.OF"
        fund_apis = {
            "fund.get_nav": lambda: rq.fund.get_nav(
                fund_symbol, start_date=start_date.isoformat(),
                end_date=end_date.isoformat()),
            "fund.get_holdings": lambda: rq.fund.get_holdings(
                fund_symbol, date=end_date.isoformat()),
            "fund.all_instruments": lambda: rq.fund.all_instruments(
                date=end_date.isoformat()),
            "fund.get_asset_allocation": lambda: rq.fund.get_asset_allocation(
                fund_symbol, date=end_date.isoformat()),
        }
        api_map.update(fund_apis)

    # 可转债模块
    if api_name.startswith("convertible."):
        cb_symbol = symbol if symbol not in ("000001.XSHE",) else "113009.XSHG"
        cb_apis = {
            "convertible.all_instruments": lambda: rq.convertible.all_instruments(
                date=end_date.isoformat()),
            "convertible.get_indicators": lambda: rq.convertible.get_indicators(
                cb_symbol, start_date=start_date.isoformat(),
                end_date=end_date.isoformat()),
        }
        api_map.update(cb_apis)

    # 期货模块
    if api_name.startswith("futures."):
        fut_apis = {
            "futures.get_dominant": lambda: rq.futures.get_dominant(
                "IF", start_date=start_date.isoformat(),
                end_date=end_date.isoformat()),
            "futures.get_dominant_price": lambda: rq.futures.get_dominant_price(
                "IF", start_date=start_date.isoformat(),
                end_date=end_date.isoformat()),
        }
        api_map.update(fut_apis)

    # 期权模块
    if api_name.startswith("options."):
        opt_apis = {
            "options.get_contracts": lambda: rq.options.get_contracts(
                "510050.XSHG", trading_date=end_date.isoformat()),
        }
        api_map.update(opt_apis)

    # 一致预期模块
    if api_name.startswith("consensus."):
        cons_apis = {
            "consensus.get_comp_indicators": lambda: rq.consensus.get_comp_indicators(
                symbol, start_date=start_date.isoformat(),
                end_date=end_date.isoformat()),
        }
        api_map.update(cons_apis)

    if api_name not in api_map:
        print(f"❌ 未注册的 API: {api_name}")
        print(f"已注册: {', '.join(sorted(api_map.keys()))}")
        return None

    return api_map[api_name]()


def _load_api_catalog() -> dict:
    """加载 API 分类目录（从 references/api_catalog.md 解析或使用内置目录）。"""
    return {
        "stock": [
            {"name": "get_price(frequency='1d')", "desc": "A股日线行情 OHLCV"},
            {"name": "get_price(frequency='1m/5m/15m/60m')", "desc": "A股分钟线"},
            {"name": "get_price(frequency='tick')", "desc": "A股 Tick 数据"},
            {"name": "get_price(frequency='1w')", "desc": "A股周线"},
            {"name": "get_vwap()", "desc": "成交量加权均价"},
            {"name": "get_price_change_rate()", "desc": "日涨跌幅(后复权)"},
            {"name": "get_pit_financials_ex()", "desc": "PIT 财务三表"},
            {"name": "current_performance()", "desc": "业绩快报"},
            {"name": "performance_forecast()", "desc": "业绩预告"},
            {"name": "get_factor()", "desc": "因子库(估值/技术/成长)"},
            {"name": "get_shares()", "desc": "股本数据"},
            {"name": "get_dividend()", "desc": "分红数据"},
            {"name": "get_ex_factor()", "desc": "复权因子"},
            {"name": "is_suspended()", "desc": "停牌状态"},
            {"name": "is_st_stock()", "desc": "ST/*ST 状态"},
            {"name": "get_turnover_rate()", "desc": "换手率"},
            {"name": "get_securities_margin()", "desc": "融资融券"},
            {"name": "get_stock_connect()", "desc": "沪深港通持股"},
            {"name": "get_instrument_industry()", "desc": "行业分类"},
            {"name": "get_industry()", "desc": "行业成分股"},
        ],
        "index": [
            {"name": "get_price(type='INDX')", "desc": "指数行情"},
            {"name": "index_components()", "desc": "指数成分股列表"},
            {"name": "index_weights()", "desc": "指数成分权重"},
        ],
        "fund": [
            {"name": "fund.all_instruments()", "desc": "全量基金列表"},
            {"name": "fund.get_nav()", "desc": "基金净值(单位/累计/调整)"},
            {"name": "fund.get_holdings()", "desc": "重仓持仓"},
            {"name": "fund.get_etf_components()", "desc": "ETF 申赎清单"},
            {"name": "fund.get_asset_allocation()", "desc": "资产配置"},
            {"name": "fund.get_industry_allocation()", "desc": "行业配置"},
            {"name": "fund.get_manager()", "desc": "基金经理"},
            {"name": "fund.get_indicators()", "desc": "绩效指标"},
            {"name": "fund.get_ratings()", "desc": "基金评级"},
            {"name": "fund.get_fee()", "desc": "费率"},
            {"name": "fund.get_dividend()", "desc": "分红"},
            {"name": "fund.get_holder_structure()", "desc": "持有人结构"},
        ],
        "futures": [
            {"name": "futures.get_dominant()", "desc": "主力合约"},
            {"name": "futures.get_dominant_price()", "desc": "主力连续行情(含复权)"},
            {"name": "futures.get_contracts()", "desc": "可交易合约"},
            {"name": "futures.get_exchange_daily()", "desc": "交易所日行情"},
            {"name": "futures.get_basis()", "desc": "基差"},
            {"name": "futures.get_roll_yield()", "desc": "展期收益率"},
            {"name": "futures.get_trading_parameters()", "desc": "交易参数(保证金/手续费)"},
            {"name": "futures.get_warehouse_stocks()", "desc": "仓单/库存"},
            {"name": "futures.get_member_rank()", "desc": "会员排名"},
        ],
        "options": [
            {"name": "options.get_contracts()", "desc": "期权合约筛选"},
            {"name": "options.get_greeks()", "desc": "Greeks(IV/Delta/Gamma)"},
            {"name": "options.get_indicators()", "desc": "PCR/偏度"},
            {"name": "options.get_contract_property()", "desc": "合约属性"},
            {"name": "options.get_dominant_month()", "desc": "主力月份"},
        ],
        "convertible": [
            {"name": "convertible.all_instruments()", "desc": "全量可转债"},
            {"name": "convertible.get_indicators()", "desc": "衍生指标(40+字段)"},
            {"name": "convertible.get_conversion_price()", "desc": "转股价"},
            {"name": "convertible.get_call_info()", "desc": "强赎事件"},
            {"name": "convertible.get_credit_rating()", "desc": "信用评级"},
            {"name": "convertible.get_close_price()", "desc": "净价/全价"},
        ],
        "risk_factor": [
            {"name": "get_factor_exposure()", "desc": "BARRA 因子暴露"},
            {"name": "get_descriptor_exposure()", "desc": "描述子暴露"},
            {"name": "get_stock_beta()", "desc": "个股 Beta"},
            {"name": "get_factor_return()", "desc": "因子收益率"},
            {"name": "get_specific_return()", "desc": "特异性收益"},
            {"name": "get_factor_covariance()", "desc": "因子协方差矩阵"},
            {"name": "get_specific_risk()", "desc": "特异性风险"},
        ],
        "consensus": [
            {"name": "consensus.get_comp_indicators()", "desc": "综合预期指标"},
            {"name": "consensus.get_indicator()", "desc": "盈利预测"},
            {"name": "consensus.get_price()", "desc": "目标价"},
            {"name": "consensus.get_analyst_momentum()", "desc": "分析师动量"},
            {"name": "consensus.get_factor()", "desc": "一致预期因子"},
        ],
        "macro": [
            {"name": "econ.get_reserve_ratio()", "desc": "存款准备金率"},
            {"name": "econ.get_money_supply()", "desc": "货币供应量(M0/M1/M2)"},
            {"name": "econ.get_factors()", "desc": "宏观因子(CPI/PPI等)"},
            {"name": "get_yield_curve()", "desc": "国债收益率曲线"},
            {"name": "get_interbank_offered_rate()", "desc": "Shibor 利率"},
        ],
        "general": [
            {"name": "all_instruments()", "desc": "全市场合约列表"},
            {"name": "instruments()", "desc": "合约详细信息"},
            {"name": "id_convert()", "desc": "代码转换"},
            {"name": "get_trading_dates()", "desc": "交易日历"},
            {"name": "get_latest_trading_date()", "desc": "最近交易日"},
        ],
    }


# ─── 入口 ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="米筐 RQData 数据字典探索工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("categories", help="列出所有资产类别和数据模块")

    p_apis = sub.add_parser("apis", help="列出某分类下的 API")
    p_apis.add_argument("--category", required=True,
                        choices=["stock", "index", "fund", "futures", "options",
                                 "convertible", "risk_factor", "consensus", "macro",
                                 "general"])

    p_inst = sub.add_parser("instruments", help="列出合约信息")
    p_inst.add_argument("--type", default="CS")
    p_inst.add_argument("--date", default=None)
    p_inst.add_argument("--market", default="cn")
    p_inst.add_argument("--limit", type=int, default=30)

    p_fields = sub.add_parser("fields", help="查看 API 返回字段")
    p_fields.add_argument("--api", required=True)
    p_fields.add_argument("--symbol", default="000001.XSHE")

    p_fac = sub.add_parser("factors", help="搜索可用因子")
    p_fac.add_argument("--keyword", default=None)

    p_ind = sub.add_parser("industry", help="查看行业分类")
    p_ind.add_argument("--source", default="sws_2021")
    p_ind.add_argument("--level", type=int, default=1)
    p_ind.add_argument("--date", default=None)
    p_ind.add_argument("--list-all", action="store_true")

    p_cal = sub.add_parser("calendar", help="查看交易日历")
    p_cal.add_argument("--start", default=None)
    p_cal.add_argument("--end", default=None)
    p_cal.add_argument("--market", default="cn")

    sub.add_parser("quota", help="查看账号配额信息")

    p_sample = sub.add_parser("sample", help="获取少量样本数据")
    p_sample.add_argument("--api", required=True)
    p_sample.add_argument("--symbol", default="000001.XSHE")
    p_sample.add_argument("--days", type=int, default=5)

    args = parser.parse_args()

    cmd_map = {
        "categories": cmd_categories,
        "apis": cmd_apis,
        "instruments": cmd_instruments,
        "fields": cmd_fields,
        "factors": cmd_factors,
        "industry": cmd_industry,
        "calendar": cmd_calendar,
        "quota": cmd_quota,
        "sample": cmd_sample,
    }

    if args.cmd in cmd_map:
        cmd_map[args.cmd](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
