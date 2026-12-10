你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2025-03-28之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2025-03-31月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2025-03-28",
  "factor_count": 186,
  "feature_pack_hash": "cdc239e2885e1c8d1b80f8ac2e6b4fb577104f6aeaba438a12408064fda0e09c",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-03-31.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2025-03-31",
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
  "resource_manifest_hash": "8c575944b6a12814812216679e4a19868886a5e43856d0e362b8ff73b636aab9",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2025-03-31.json",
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
        "factor_pool显示analysis_ic_missing_count为1，虽available_score_count为186且missing_or_failed_score_count为0。",
        "OP_TTM_YOY在feature pack中latest_non_null为0，虽status为ok，本期不纳入成长建议。",
        "部分成长候选如RECON_QUART_NP_YOY的max_observed_date仅到2025-02-28且validation_status为null，本期不作为主权重。",
        "industry状态仅提供行业数字代码，feature pack未提供代码到行业名称映射，本意见不做行业语义倾斜。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-03-28，rebalance_date为2025-03-31，factor_pool包含186个可用标准因子，其中growth类49个。",
        "fed_model显示equity_earnings_yield为0.0716，rf_latest_decimal为0.0181，fed_spread为0.0535，rf_percentile_5y为0.0472。",
        "指数估值状态：pe_ttm为13.958、5年分位0.570；pb_ttm为1.340、5年分位0.337；dividend_yield_ttm为0.0271、5年分位0.924。",
        "CSI800收益状态：20日收益0.0073，60日收益-0.0098，120日收益0.1754；20日波动0.1210，60日波动0.1558。",
        "CNE5 growth状态：latest_cross_section count为800，mean为0.1131，cross_section_mean_percentile_1y为0.5868，benchmark_weighted_mean为0.1811。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.12,
        "CON_FORECAST_NP_3MCHG": 0.14,
        "NPM_Q": 0.12,
        "NP_Q_STDADJ_PBADJ_ACCELERATION": 0.22,
        "NP_Q_YOY_STB_2Y": 0.18,
        "OP_Q_YOY_STB_2Y": 0.22
      },
      "preferred_factors": [
        "NP_Q_STDADJ_PBADJ_ACCELERATION",
        "OP_Q_YOY_STB_2Y",
        "NP_Q_YOY_STB_2Y",
        "CON_FORECAST_NP_3MCHG",
        "NPM_Q",
        "ABCM_V3_SHORT"
      ],
      "researcher": "growth",
      "risk_notes": [
        "成长因子建议温和超配，不建议激进：CNE5 growth benchmark_weighted_mean为0.181，高于截面均值0.113，指数本身已有成长暴露。",
        "预期类因子存在完全重复相关性：CON_FORECAST_NP_3MCHG与FORECAST_NP_YOY_FY1、FORECAST_OP_YOY_FY1等corr为1.0，应只选一个代表。",
        "NP_Q_STDADJ_PBADJ_ACCELERATION当前IC强，但20/60/120日top组相对回撤分别约-24.4%/-27.7%/-34.2%，权重不宜过高。",
        "换手处于偏高状态，median_turnover_percentile_2y为0.760，成长和预期修正因子可能面临拥挤交易与反转风险。",
        "NPM_Q和ABCM_V3_SHORT不是纯成长分类，作为成长质量和复合alpha补充使用，最终组合应控制非成长风格外溢。"
      ],
      "style_tilt_suggestion": 0.2,
      "view": "温和超配成长。2025-03-28可见信息下，成长风格本身处于中性偏高但未极端，利率低位和股债性价比仍支持权益风险暴露；本期不建议追求高beta成长，而应配置盈利/营收增长稳定性、盈利加速度和预期上修，并用质量成长与复合alpha分散回撤。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-03-31/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "resource_manifest_path文件内resource_manifest_hash为8284e781790cc48e23f0074fdb23238c7e34cb4c804cade5d2405b24c3110c78，与题面resource_manifest_summary.resource_manifest_hash=8c575944b6a12814812216679e4a19868886a5e43856d0e362b8ff73b636aab9不一致。",
        "feature_pack显示analysis_ic_missing_count=1；本建议未使用缺IC分析的因子。",
        "VALUE_BLEND最新非空数为0/800，尽管短窗IC摘要存在，不能作为本期可执行价值分数。",
        "DIV_RATIO2最新覆盖690/800，CFP_LOG_OLS_RESID最新覆盖655/800，存在截面缺失。"
      ],
      "evidence": [
        "feature_pack asof_date=2025-03-28，rebalance_date=2025-03-31，feature_pack_hash=cdc239e2885e1c8d1b80f8ac2e6b4fb577104f6aeaba438a12408064fda0e09c。",
        "全标准因子池requested_factor_count=186，available_score_count=186，missing_or_failed_score_count=0。",
        "资源清单文件显示391项资源：factor_cache 186、factor_standard 186、matrix 19；matrix资源max_observed_date均为2025-03-28。",
        "Fed模型：equity_earnings_yield=7.16%，rf_latest=1.81%，fed_spread=5.35%。",
        "指数估值：dividend_yield_ttm五年分位=0.924，pb_lf五年分位=0.376，pb_ttm五年分位=0.337，pe_ttm五年分位=0.570。"
      ],
      "factor_weight_suggestion": {
        "BP_MRQ": 0.08,
        "CFP_LOG_OLS_RESID": 0.12,
        "DIVIDEND_RATE": 0.2,
        "DIV_RATIO2": 0.15,
        "EP_OLS_TTM": 0.2,
        "EP_TTM": 0.25
      },
      "preferred_factors": [
        "EP_TTM",
        "EP_OLS_TTM",
        "DIVIDEND_RATE",
        "DIV_RATIO2",
        "CFP_LOG_OLS_RESID",
        "BP_MRQ"
      ],
      "researcher": "value",
      "risk_notes": [
        "BP_MRQ的20日top组相对回撤为-13.29%、long-short回撤为-40.13%，纯账面价值风险较高，只建议小权重表达。",
        "EP_TTM、EP_OLS_TTM、DIVIDEND_RATE均带明显负beta暴露，若高换手高弹性行情延续，价值袖口可能相对成长或小盘滞后。",
        "DIV_RATIO2和CFP_LOG_OLS_RESID覆盖不足，组合层需要统一处理缺失分数，不能用临时替代因子补齐。",
        "本建议只是因子配置意见，不包含组合优化、行业中性或风险预算求解。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "价值风格本期建议正倾斜，但表达方式应偏盈利收益率、股息与低回撤分红质量，纯BP只保留小权重。Fed spread和股息率分位支持价值，近期价值因子IC明显转强；但换手分位偏高、市场仍有风险偏好，价值袖口不宜过度防守。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-03-31/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "MOMENTUM_TURNOVER在asof_date前ic_series为空，且CNE5风格暴露为空，本期不纳入配置。",
        "FUND_MKTCAP_CHG、KLINE_CSP_PROXY、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND缺少CNE5 style_exposure字段，不能作为大盘倾斜证据。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-03-28，rebalance_date为2025-03-31。",
        "资源清单包含391项资源：186个factor_cache、186个factor_standard、19个matrix。",
        "因子池requested_factor_count=186，available_score_count=186，missing_or_failed_score_count=0，analysis_ic_missing_count=1。",
        "中证800样本数为800，官方基准权重non_zero=800，权重和约0.99999994。",
        "CNE5 size横截面均值近1年分位为0.7686，benchmark_weighted_mean为0.6404。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_LONG": 0.15,
        "MAX_TURN5DRANK_OVER20D": 0.23,
        "RECON_EPTTM_ZSCORE": 0.2,
        "RECON_QUART_NP_YOY": 0.22,
        "RECON_QUART_ROE": 0.2
      },
      "preferred_factors": [
        "MAX_TURN5DRANK_OVER20D",
        "RECON_QUART_NP_YOY",
        "RECON_QUART_ROE",
        "RECON_EPTTM_ZSCORE",
        "ABCM_V3_LONG"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "MKT_CAP与SM_MKT_CAP近20日IC均值为-0.0518、最新IC为-0.1037，且120日top组相对回撤约-26.35%，本期不建议直接押注裸市值因子。",
        "换手中位数2年分位为0.7603，流动性因子短期有效但可能存在拥挤，MAX_TURN5DRANK_OVER20D权重不宜继续上提。",
        "ABCM_V3_LONG为第三方score-only类因子，虽然PIT指标强，但建议作为辅助alpha，不作为大盘风格核心锚。",
        "中证800总市值5年分位0.9653、自由流通市值5年分位0.8952，指数市值状态偏高，过强大盘倾斜可能增加估值回落风险。"
      ],
      "style_tilt_suggestion": 0.12,
      "view": "本期大盘风格建议温和正倾斜，不建议裸押总市值因子。2025-03-28可见信息显示CNE5 size处于近1年偏高位置，但MKT_CAP近20日IC为负且回撤偏大；更适合用正size暴露、低beta、兼具盈利/价值/流动性属性的因子承接大盘与基准偏离控制。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-03-31/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "MOMENTUM_TURNOVER在asof_date前IC状态为empty_before_asof，未纳入。",
        "KLINE_CSP_PROXY、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND本期latest_non_null为0，未纳入。",
        "COMPOSITE_CSP和EXPECTED_DIVIDEND_YIELD最新因子截面为2025-02-28，非2025-03-28，未作为主配。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-03-28，rebalance_date为2025-03-31。",
        "style_proxy_definitions显示small_cap对应negative CNE5 size exposure proxy。",
        "CNE5 size基准加权均值为0.6404，最新截面均值分位为0.7686。",
        "中证800近20日收益为0.0073，近60日收益为-0.0098；近20日波动为0.1210，近60日波动为0.1558。",
        "全市场中位换手率2年分位为0.7603，最新中位换手为1.0708。"
      ],
      "factor_weight_suggestion": {
        "AMOUNT_1M": 0.23,
        "AMOUNT_MONTHEND": 0.14,
        "DIV_RATIO": 0.09,
        "EP_LOG_OLS_RESID": 0.16,
        "EP_OLS_TTM": 0.12,
        "HOLDER_NUMBER_QOQ": 0.08,
        "MIN_AMOUNT_5D": 0.18
      },
      "preferred_factors": [
        "AMOUNT_1M",
        "MIN_AMOUNT_5D",
        "AMOUNT_MONTHEND",
        "EP_LOG_OLS_RESID",
        "EP_OLS_TTM",
        "DIV_RATIO",
        "HOLDER_NUMBER_QOQ"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "AMOUNT_1M、MIN_AMOUNT_5D、AMOUNT_MONTHEND同属成交额/流动性小盘代理，合计权重建议不超过0.55，避免单一微盘流动性拥挤。",
        "REVERSE_6M和REVERSE_12M虽有正IC，但20至60日group_top_relative_drawdown约为-0.30至-0.53，不适合作为本期小盘主配。",
        "负size暴露在流动性退潮或大盘权重股反弹时可能显著跑输中证800。",
        "本建议只给因子配置方向，不替代组合层行业中性、个股权重、成交冲击和回撤约束。"
      ],
      "style_tilt_suggestion": -0.25,
      "view": "小盘因子本期建议中等偏谨慎超配。CNE5定义中small_cap对应负size暴露；当前基准size加权均值为0.6404，负size主动暴露有空间，但市场换手处于偏高分位，需用盈利收益/分红类因子降低回撤风险。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-03-31/executed/00_initial_small_cap.json",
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
