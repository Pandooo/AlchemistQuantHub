你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2024-11-28之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-11-29月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-11-28",
  "factor_count": 186,
  "feature_pack_hash": "363eb94f87d99f050455ec16403cec9920ed59a73c0f57d07b24e8ca231e8296",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-11-29.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-11-29",
  "strategy_boundary": {
    "asset": "stock",
    "author": "panyue",
    "committee": {
      "fallback_policy": "reuse_previous_or_cash",
      "manager": "manager",
      "mode": "-p",
      "provider": "codex",
      "researchers": [
        "growth",
        "value",
        "large_cap",
        "small_cap"
      ],
      "rounds_default": 2,
      "rounds_max": 2
    },
    "decision_recording": {
      "require_committee_report": true,
      "require_decision_ledger": true,
      "require_decision_process_record": true,
      "require_feature_pack": true,
      "require_prompt_bundle": true,
      "require_raw_agent_responses": true,
      "require_resource_manifest": true
    },
    "end_date": "2025-12-31",
    "factor_pool": {
      "allow_third_party_score_only": true,
      "analysis_universe": "000906_xshg",
      "analysis_variant": "raw/rebalance_20d",
      "mode": "all_standard_factor_cache"
    },
    "objective": {
      "max_turnover_monthly": null,
      "target_excess_return_annual": 0.1,
      "target_max_drawdown": 0.1,
      "tracking_error_target": null
    },
    "rebalance": {
      "asof_policy": "previous_trading_day",
      "frequency": "monthly",
      "rebalance_day": "last_trading_day_of_month"
    },
    "region": "cn",
    "start_date": "2024-01-01",
    "strategy_code": "CSI800_STYLE_AI_COMMITTEE_V1",
    "strategy_name": "中证800四风格AI委员会指增",
    "strategy_type": "enhancement",
    "style_model": {
      "source": "barra_cne5",
      "styles": [
        "growth",
        "value_btop",
        "size",
        "beta",
        "earnings_yield"
      ],
      "use_cne6": false
    },
    "universe": {
      "benchmark": "000906.XSHG",
      "benchmark_weight_matrix": "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight",
      "membership_matrix": "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
      "name": "CSI800"
    }
  },
  "style_state_keys": [
    "beta",
    "earnings_yield",
    "growth",
    "size",
    "style_proxy_definitions",
    "value_btop"
  ]
}

resource_manifest_summary:
{
  "resource_count": 391,
  "resource_count_by_type": {
    "factor_cache": 186,
    "factor_standard": 186,
    "matrix": 19
  },
  "resource_manifest_hash": "2a128adb14db69e5b089cb720851c20dabf2e8fa3336d698b42709b78495f727",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2024-11-29.json",
  "sample_resource_names": [
    "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight",
    "mkt_cn_eq_stock_barra_cne5_1d_beta",
    "ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm",
    "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
    "ricequant_cn_eq_index_indicator_1d_free_circulation_market_value",
    "mkt_cn_eq_stock_barra_cne5_1d_growth",
    "ricequant_cn_eq_index_quote_1d_close",
    "gild_cn_eq_stock_industry_zx1_firstindustrycode",
    "wind_cn_eq_stock_market_1d_wanda_return",
    "ricequant_cn_eq_index_indicator_1d_pb_lf",
    "ricequant_cn_eq_index_indicator_1d_pb_ttm",
    "ricequant_cn_eq_index_indicator_1d_pe_ttm",
    "gild_cn_fi_rate_1d_yield_rate",
    "mkt_cn_eq_stock_barra_cne5_1d_size",
    "ricequant_cn_eq_stock_quote_1d_close",
    "ricequant_cn_eq_index_indicator_1d_total_market_value",
    "ricequant_cn_eq_stock_turnover_1d_month",
    "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
    "mkt_cn_eq_stock_barra_cne5_1d_btop",
    "ABCM_V3_LONG"
  ]
}

你的风格职责: small_cap
当前轮次: 1

请先读取/参考初始意见及上一轮已经完成的发言记录。本轮四位研究员会并行发言, 因此不要假设已经看到同轮其他研究员的新观点。若运行器没有自动提供, 将其粘贴在下面占位符:
[
  {
    "response": {
      "data_gaps": [
        "RECON_QUART_NP_YOY和RECON_DELTA_ROE在resource_manifest中的factor_cache max_observed_date为2024-10-31，非2024-11-28当日截面；本建议仅按asof_date之前可见慢变量使用并降低权重。",
        "feature_pack显示全因子池analysis_ic_missing_count为1，但未在本次入选因子中发现IC缺失。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-11-28，rebalance_date为2024-11-29，factor_count为186，available_score_count为186。",
        "CNE5 growth截面均值为0.1184，1年分位为0.3926，benchmark_weighted_mean为0.2001，显示成长暴露未处极端拥挤。",
        "OP_TTM_YOY_STB_2Y截至2024-11-28覆盖797只股票，20日IC均值0.1507、IR 2.3184，120日top相对回撤-5.59%。",
        "NP_Q_YOY_STB_2Y截至2024-11-28覆盖797只股票，20日IC均值0.0647、IR 1.1575，120日top相对回撤-3.72%，且CNE5 growth暴露为0.0748。",
        "RECON_QUART_NP_YOY截至2024-10-31覆盖797只股票，20日/60日/120日IC均值分别为0.0979、0.0674、0.0651，120日top相对回撤-3.59%。"
      ],
      "factor_weight_suggestion": {
        "NP_Q_YOY_STB_2Y": 0.25,
        "OP_TTM_YOY_STB_2Y": 0.4,
        "RECON_DELTA_ROE": 0.15,
        "RECON_QUART_NP_YOY": 0.2
      },
      "preferred_factors": [
        "OP_TTM_YOY_STB_2Y",
        "NP_Q_YOY_STB_2Y",
        "RECON_QUART_NP_YOY",
        "RECON_DELTA_ROE"
      ],
      "researcher": "growth",
      "risk_notes": [
        "成长类因子短期信号强于中期信号，OP_TTM_YOY_STB_2Y的20日IC均值为0.1507但60日IC均值为-0.0304，需控制单一风格暴露。",
        "不建议重配FY2一致预期增速和ROE_TTM_YOY，虽然短期IC为正，但近120日top相对回撤约-48.7%和-41.4%，不匹配最大回撤10%的目标。",
        "因子池存在完全相关簇，EPS_ACCELERATION系列和FORECAST_NP_YOY_FY2/FORECAST_OP_YOY_FY2系列相关性为1.0，应避免重复加权。",
        "市场过去60日反弹较强但20日转弱，中证800截至2024-11-28的60日收益为19.80%、20日收益为-0.99%，成长配置不宜激进。",
        "换手处于高位，CSI800成分股月换手中位数2年分位为0.9299，成长弹性因子可能面临拥挤回撤。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "本期成长风格温和偏多，建议用成长质量和增速稳定性做小幅正向配置，不追高纯弹性成长。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-11-29/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "VALUE_BLEND本期latest_non_null=0且style_exposure为null，虽有历史IC序列但不可作为2024-11-29可执行横截面打分输入。",
        "KLINE_CSP_PROXY本期latest_non_null=0，剔除出本期价值配置。",
        "factor_pool显示analysis_ic_missing_count=1；MOMENTUM_TURNOVER的IC序列状态为empty_before_asof，虽非价值主袖因子但属于全池分析缺口。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-11-28，rebalance_date=2024-11-29，requested_factor_count=186，available_score_count=186，missing_or_failed_score_count=0。",
        "Fed模型显示equity_earnings_yield=0.0723，rf_latest_decimal=0.0203，fed_spread=0.0520，rf_percentile_5y=0.0008。",
        "中证800股息率dividend_yield_ttm最新0.0255，5年分位0.858；pb_lf最新1.2763，5年分位0.257；pb_ttm最新1.3029，5年分位0.245。",
        "中证800近20日收益-0.0099，近60日收益0.1980，近120日收益0.0823；近20日波动率0.2373，近60日波动率0.3649。",
        "CNE5 value_btop横截面均值1年分位0.8099，benchmark_weighted_mean=-0.0831；earnings_yield benchmark_weighted_mean=0.0810。"
      ],
      "factor_weight_suggestion": {
        "BP_LOG_OLS_RESID": 0.24,
        "BP_MRQ": 0.18,
        "DIVIDEND_RATE": 0.16,
        "EP_OLS_TTM": 0.2,
        "PB_ROE": 0.12,
        "RECON_CASH_VAL": 0.1
      },
      "preferred_factors": [
        "BP_LOG_OLS_RESID",
        "BP_MRQ",
        "EP_OLS_TTM",
        "DIVIDEND_RATE",
        "PB_ROE",
        "RECON_CASH_VAL"
      ],
      "researcher": "value",
      "risk_notes": [
        "BP_LOG_OLS_RESID和BP_MRQ的20日IC较强，但20日top组相对回撤分别约-19.41%和-14.95%，单独放大可能冲击10%最大回撤目标。",
        "EP_OLS_TTM近期有效，但60日和120日IC均值仍为负，建议作为战术估值修复信号而非单一主轴。",
        "本期CSI800近60日收益约19.80%，20日收益约-0.99%，市场处于反弹后震荡状态，价值暴露不宜过满。",
        "横截面月换手中位数2年分位约0.93，交易热度高，因子拥挤和短期反转风险上升。",
        "主要价值因子对beta暴露为负，若高beta反弹延续，价值组合可能阶段性落后。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "温和超配价值。估值与利率环境支持价值/分红因子，但市场60日反弹较强、换手处于高位，且BP类因子回撤压力偏大，因此建议正向价值暴露但不做极端倾斜。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-11-29/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack.factor_pool.analysis_ic_missing_count=1；MOMENTUM_TURNOVER 的 ic_series/drawdown 状态为 empty_before_asof，未纳入本期建议。",
        "RECON_DIV_YIELD_TTM 当前latest_non_null=728/800、20/60/120日coverage=0.91，低于全覆盖，使用时需约束缺失暴露。",
        "多项基本面重构因子 last_observed_date=2024-10-31，属于2024-11-28之前可见信息，但不能反映11月末之后的财报或修订。"
      ],
      "evidence": [
        "feature_pack_hash=363eb94f87d99f050455ec16403cec9920ed59a73c0f57d07b24e8ca231e8296，asof_date=2024-11-28，available_score_count=186，missing_or_failed_score_count=0。",
        "CNE5 size: latest_cross_section count=800，benchmark_weighted_mean=0.6333，cross_section_mean_percentile_1y=0.6694。",
        "估值/FED: equity_earnings_yield=7.23%，10年利率=2.03%，fed_spread=5.20%，rf_percentile_5y=0.0008。",
        "指数估值: pb_ttm percentile_5y=0.2453，pb_lf percentile_5y=0.2568，dividend_yield_ttm percentile_5y=0.8580。",
        "市场状态: 中证800 60日收益=19.80%，20日收益=-0.99%，20日年化波动=23.73%，60日年化波动=36.49%。"
      ],
      "factor_weight_suggestion": {
        "RECON_CASH_VAL": 0.13,
        "RECON_DIV_YIELD_TTM": 0.1,
        "RECON_EPTTM_ZSCORE": 0.15,
        "RECON_PB_ROE": 0.14,
        "RECON_QUART_EP": 0.18,
        "RECON_QUART_NP_YOY": 0.14,
        "REVERSE_2M_NONOPENLIMIT": 0.08,
        "VOL_1Y_STD": 0.08
      },
      "preferred_factors": [
        "RECON_QUART_EP",
        "RECON_EPTTM_ZSCORE",
        "RECON_PB_ROE",
        "RECON_QUART_NP_YOY",
        "RECON_CASH_VAL",
        "RECON_DIV_YIELD_TTM",
        "VOL_1Y_STD",
        "REVERSE_2M_NONOPENLIMIT"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "大盘正tilt不宜过高：benchmark_weighted_mean(size)=0.6333，指数本身已显著偏大盘，继续放大会增加头部权重集中风险。",
        "市场换手偏热：median_turnover_percentile_2y=0.9299，且中证800 60日收益为19.80%、20日收益为-0.99%，高位震荡中风格切换风险较高。",
        "剔除纯大盘但中期IC恶化的因子：QFII_MKTCAP、MOMENTUM_12M、WINRATE_12M虽size暴露高，但60/120日IC均值为负，不适合作为本期大盘主仓。",
        "REVERSE_2M_NONOPENLIMIT 20/60日IC较强，但回撤指标高于核心价值质量因子，只建议低权重战术配置。",
        "VOL_1Y_STD 虽有正size暴露和正IC，但长短组合回撤较深，应作为低权重风险对冲型因子，不宜主导组合。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "本期建议温和正向配置大盘风格，但不做极端大盘暴露。核心思路是用正CNE5 size暴露、低beta、盈利收益/现金价值/股息支撑的因子承接大盘防御价值，同时少量加入两个月反转以应对11月高换手后的均值回归。考虑中证800近60日大幅反弹后20日转弱、换手处于高分位，建议大盘tilt为中等偏正而非满配。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-11-29/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack显示全池186个因子均有score，missing_or_failed_score_count=0，但analysis_ic_missing_count=1。",
        "选中因子存在最新截面覆盖缺口：SM_MKT_CAP为798/800，AMOUNT_MONTHEND为799/800，MIN_AMOUNT_5D为799/800，BP_LOG_OLS_RESID为796/800。"
      ],
      "evidence": [
        "feature_pack的asof_date为2024-11-28，rebalance_date为2024-11-29，输入矩阵max_observed_date均不晚于2024-11-28。",
        "style_proxy_definitions定义small_cap为负CNE5 size暴露。",
        "market_state.turnover显示最新800只股票截面换手中位数1.5576，2年分位0.9299。",
        "fed_model显示equity_earnings_yield为0.0723，rf_latest_decimal为0.0203，fed_spread为0.0520。",
        "SM_MKT_CAP的size暴露为-0.4542，IC均值为20日-0.0000、60日0.1620、120日0.0566。"
      ],
      "factor_weight_suggestion": {
        "AMOUNT_1M": 0.2,
        "AMOUNT_MONTHEND": 0.25,
        "BP_LOG_OLS_RESID": 0.1,
        "MIN_AMOUNT_5D": 0.2,
        "REVERSE_1M_NONLIMIT": 0.1,
        "SM_MKT_CAP": 0.15
      },
      "preferred_factors": [
        "AMOUNT_MONTHEND",
        "AMOUNT_1M",
        "MIN_AMOUNT_5D",
        "SM_MKT_CAP",
        "REVERSE_1M_NONLIMIT",
        "BP_LOG_OLS_RESID"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "SM_MKT_CAP的20日IC均值接近0且最新IC为-0.1697，纯小市值不能过度集中。",
        "AMOUNT_MONTHEND、AMOUNT_1M、MIN_AMOUNT_5D均带明显负size暴露，可能同源于低成交额小盘交易，组合层需要约束流动性和个股集中。",
        "CSI800基准权重的CNE5 size均值为0.6333，而截面均值接近0，负size tilt会提高相对基准跟踪误差。",
        "市场换手中位数处于2年92.99%分位，高换手支持小盘交易弹性，但也意味着拥挤降温时回撤可能放大。"
      ],
      "style_tilt_suggestion": -0.3,
      "view": "本期建议中等偏多小盘。小盘纯暴露长期和60日仍有支持，但20日边际已经转弱，因此不建议单押SM_MKT_CAP；用低成交额小盘代理、短期反转和低估值残差做组合，目标是保留负size暴露同时压低beta和拥挤回撤风险。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-11-29/executed/00_initial_small_cap.json",
    "role": "small_cap",
    "round": null,
    "stage": "initial_opinion"
  }
]

请输出 JSON:
{
  "round": 1,
  "researcher": "small_cap",
  "argument": "本轮核心论证",
  "critiques": [
    {"target": "growth|value|large_cap|small_cap", "point": "评价其他观点"}
  ],
  "defense": "为自身风格保留/降低风险预算的理由",
  "factor_weight_revision": {"FACTOR_CODE": 0.0},
  "risk_notes": ["风险"],
  "data_gaps": ["缺口"]
}
