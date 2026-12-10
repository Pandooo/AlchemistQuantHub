你是 AQH AI 委员会策略流程中的 大盘研究员。

会议阶段: round_1
会议问题: 请基于2024-06-27之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-06-28月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-06-27",
  "factor_count": 186,
  "feature_pack_hash": "b051f5458a1e667fa956752184009703ce4b61451d80d7b3f47d3b96bf6a0c2a",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-06-28.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-06-28",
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
  "resource_manifest_hash": "c406c8844d1e8a09363433df40911e699de93b17d57dd3507d46ac67f7b82711",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2024-06-28.json",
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

你的风格职责: large_cap
当前轮次: 1

请先读取/参考初始意见及上一轮已经完成的发言记录。本轮四位研究员会并行发言, 因此不要假设已经看到同轮其他研究员的新观点。若运行器没有自动提供, 将其粘贴在下面占位符:
[
  {
    "response": {
      "data_gaps": [
        "feature_pack中的行业状态仅提供中信一级行业代码、数量和收益摘要，缺少行业中文映射及行业内growth因子表现分解，因此不做行业级主动偏离建议。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-06-27，factor_count为186，所选因子last_observed_date均不晚于2024-06-27。",
        "CNE5 growth横截面均值为0.0794，1年分位为0.0741；benchmark_weighted_mean为0.1386。",
        "CNE5 beta横截面均值1年分位为0.9506；turnover中位数2年分位为0.3827。",
        "NP_TTM_YOY_STB_2Y：20日IC均值0.1482、IR 4.9900，60日IC均值0.1496、IR 2.7407，120日long_short_drawdown为-0.0861，覆盖率0.9975。",
        "OP_Q_YOY_STB_2Y：20日IC均值0.1805、IR 2.1294，60日IC均值0.1411、IR 1.8339，120日long_short_drawdown为-0.0969，覆盖率0.99625。"
      ],
      "factor_weight_suggestion": {
        "CASH_OF_NP_TTM": 0.14,
        "EPS_ACCELERATION": 0.14,
        "NET_CASH_YTD": 0.1,
        "NP_Q_YOY_STB_2Y": 0.16,
        "NP_TTM_YOY_STB_2Y": 0.26,
        "OP_Q_YOY_STB_2Y": 0.2
      },
      "preferred_factors": [
        "NP_TTM_YOY_STB_2Y",
        "OP_Q_YOY_STB_2Y",
        "NP_Q_YOY_STB_2Y",
        "EPS_ACCELERATION",
        "CASH_OF_NP_TTM",
        "NET_CASH_YTD"
      ],
      "researcher": "growth",
      "risk_notes": [
        "2024-06-27可见市场偏弱：中证800近20日收益为-5.21%，近60日收益为-2.17%，成长暴露不宜过高。",
        "估值和利率状态更偏价值/防御：PB_LF五年分位0.043，股息率TTM五年分位0.985，10年利率五年分位0.0008，Fed spread为0.0560。",
        "NP_Q_YOY_STB_2Y的120日long_short_drawdown为-10.63%，略高于10%回撤目标口径，因此只给中等权重。",
        "EPS_ACCELERATION系列与多个变体相关性为1.0，只保留EPS_ACCELERATION，避免重复下注。",
        "SUE和NP_G_LOG_OLS_RESID近期IC较强，但历史回撤或覆盖压力更高，未作为主权重。"
      ],
      "style_tilt_suggestion": 0.12,
      "view": "温和正向配置成长，但不做高beta纯成长暴露；优先盈利/营收增长稳定性、EPS加速，并用现金流质量约束回撤。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-06-28/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "VALUE_BLEND在2024-06-27截面latest_non_null为0，不能作为本期价值配置依据。",
        "KLINE_CSP_PROXY在2024-06-27截面latest_non_null为0，虽然历史IC可见，但不能用于本期截面打分。",
        "CFP_LOG_OLS_RESID的20日覆盖率仅0.56625，现金流估值信息覆盖不足，未纳入首选权重。"
      ],
      "evidence": [
        "feature_pack的asof_date为2024-06-27，rebalance_date为2024-06-28，因子池可用score数量为186。",
        "中证800 pb_lf最新值为1.1803，5年分位为0.0429；pb_ttm最新值为1.2242，5年分位为0.0611；pe_ttm最新值为12.7998，5年分位为0.1848。",
        "中证800 dividend_yield_ttm最新值为0.0271，5年分位为0.9851；FED模型中equity_earnings_yield为0.0781，rf_latest为0.0221，fed_spread为0.0560。",
        "EP_TTM覆盖率为1.0，IC均值20日/60日/120日分别为0.1135/0.1313/0.1528，earnings_yield风格暴露为0.7464。",
        "BP_LOG_OLS_RESID覆盖率为0.99625，IC均值20日/60日/120日分别为0.1592/0.0697/0.0862，value_btop和earnings_yield暴露分别为0.9402和0.5276。"
      ],
      "factor_weight_suggestion": {
        "BP_LOG_OLS_RESID": 0.2,
        "DIVIDEND_RATE": 0.14,
        "EP_TTM": 0.28,
        "PB_ROE": 0.2,
        "RECON_QUART_EP": 0.18
      },
      "preferred_factors": [
        "EP_TTM",
        "BP_LOG_OLS_RESID",
        "PB_ROE",
        "RECON_QUART_EP",
        "DIVIDEND_RATE"
      ],
      "researcher": "value",
      "risk_notes": [
        "深度账面价值因子近期有效但回撤不低，BP_LOG_OLS_RESID的20日group_top_relative_drawdown为-0.2505，PB_ROE为-0.2162，应避免单一深度价值暴露过高。",
        "PB_ROE与PB_ROE2指标完全重复，本期只选PB_ROE，避免重复计权。",
        "市场状态偏弱，中证800截至2024-06-27的20日收益为-0.0521，价值倾斜应控制在中等偏积极而非满配。",
        "成交活跃度不高，800成分股月换手中位数2年分位为0.3827，调仓需控制换手冲击。",
        "CNE5 value_btop截面均值1年分位为0.1358，earnings_yield截面均值1年分位为0.0082，风格本身仍处于低位状态，短期继续承压的概率不能忽视。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "本期价值赔率偏有利但不建议极端暴露。估值、股息率和FED spread支持增加价值权重，近期市场走弱和部分深度价值因子回撤较大，建议用盈利收益率、账面价值、PB-ROE、重构EP和股息率分散配置。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-06-28/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "MOMENTUM_TURNOVER的analysis.ic_series状态为empty_before_asof，本期不纳入preferred_factors。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-06-27，rebalance_date为2024-06-28，186个标准因子score均可用，analysis_ic_missing_count为1。",
        "中证800截至2024-06-27的20日收益-5.21%、60日收益-2.17%、120日收益0.36%。",
        "指数股息率TTM为2.7076%，5年分位98.51%；PB_LF为1.1803，5年分位4.29%；PE_TTM为12.7998，5年分位18.48%。",
        "FED spread为5.6045%，无风险利率约2.2081%，无风险利率5年分位0.08%。",
        "CNE5 size截面均值为-0.1147，1年分位1.65%；benchmark weighted size均值为0.5488，说明基准权重本身偏大盘。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.08,
        "EP_TTM": 0.18,
        "LONG_MOMENTUM": 0.22,
        "MAX_TURN5DRANK_OVER20D": 0.15,
        "NP_TTM": 0.25,
        "OP_Q": 0.12
      },
      "preferred_factors": [
        "NP_TTM",
        "LONG_MOMENTUM",
        "EP_TTM",
        "MAX_TURN5DRANK_OVER20D",
        "OP_Q",
        "ABCM_V3_SHORT"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "中证800截至2024-06-27的20日收益为-5.21%，市场仍处弱势，正大盘倾斜应控制为温和水平。",
        "CNE5 beta截面均值处于1年95.06%分位，本建议选用负beta的大盘相关因子，避免变成高beta反弹押注。",
        "QFII_MKTCAP虽然size暴露0.499，但60日group_top_relative_drawdown为-30.69%，不建议作为核心权重。",
        "换手中位数2年分位仅38.27%，流动性类因子只给辅助权重，避免在低成交环境中过度依赖交易活跃度。",
        "目标年化相对收益10%、最大回撤10%需要组合层约束配合；本意见只给因子与风格建议，不代表已满足组合优化目标。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "本期建议温和正向大盘倾斜，核心放在大盘质量、低估值收益率和防御型长端动量，不建议用纯市值因子做强暴露。市场短期下跌、换手偏低、估值处于低位，适合用正 size 且负 beta 的因子增强抗回撤，而不是追高 beta 反弹。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-06-28/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack显示analysis_ic_missing_count=1；MOMENTUM_TURNOVER在asof前IC序列为空，未用于建议。",
        "部分因子latest_non_null=0或last_observed_date停在2024-05-31，相关因子未作为核心推荐。"
      ],
      "evidence": [
        "asof_date=2024-06-27，feature_pack_hash=b051f5458a1e667fa956752184009703ce4b61451d80d7b3f47d3b96bf6a0c2a。",
        "中证800近20/60/120日收益分别为-5.2065%/-2.1699%/0.3590%，近20日年化波动为8.61%。",
        "市场换手中位数最新0.78475，2年分位为0.3827，低于中性水平。",
        "CNE5 size截面均值为-0.1147，1年分位为0.0165；基准加权size均值为0.5488，基准仍显著偏大盘。",
        "PB_ROE近20/60/120日IC均值为0.1571/0.0713/0.0922，size暴露=-0.1539。"
      ],
      "factor_weight_suggestion": {
        "BP_LOG_OLS_RESID": 0.18,
        "HOLDER_NUMBER_INCREASE": 0.14,
        "NP_TTM_ACCELERATION": 0.16,
        "NP_TTM_YOY": 0.18,
        "PB_ROE": 0.22,
        "RNN_MULTIFREQ_AVG": 0.12
      },
      "preferred_factors": [
        "PB_ROE",
        "BP_LOG_OLS_RESID",
        "NP_TTM_YOY",
        "NP_TTM_ACCELERATION",
        "HOLDER_NUMBER_INCREASE",
        "RNN_MULTIFREQ_AVG"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "不建议重配纯小市值因子：SM_MKT_CAP近20日IC=-0.2869、60日IC=-0.2057、120日IC=-0.1717，且60日top组相对回撤约-32.65%。",
        "本建议的负size暴露来自多因子组合而非单一小市值押注，仍需在组合层约束beta和行业偏离。",
        "PB_ROE、BP_LOG_OLS_RESID等价值质量因子近期IC强，但单因子top组回撤仍高于10%目标，不能单独放大为组合风险预算。"
      ],
      "style_tilt_suggestion": -0.08,
      "view": "小盘风格本期只建议轻度暴露。2024-06-27可见信息显示中证800近20日收益为-5.21%，月度换手中位数处于2年38.27%分位，风险偏好偏弱；纯小市值SM_MKT_CAP近20/60/120日IC均为负，不适合做强小盘进攻。建议用小幅负size暴露的价值质量和盈利改善因子替代纯小市值暴露。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-06-28/executed/00_initial_small_cap.json",
    "role": "small_cap",
    "round": null,
    "stage": "initial_opinion"
  }
]

请输出 JSON:
{
  "round": 1,
  "researcher": "large_cap",
  "argument": "本轮核心论证",
  "critiques": [
    {"target": "growth|value|large_cap|small_cap", "point": "评价其他观点"}
  ],
  "defense": "为自身风格保留/降低风险预算的理由",
  "factor_weight_revision": {"FACTOR_CODE": 0.0},
  "risk_notes": ["风险"],
  "data_gaps": ["缺口"]
}
