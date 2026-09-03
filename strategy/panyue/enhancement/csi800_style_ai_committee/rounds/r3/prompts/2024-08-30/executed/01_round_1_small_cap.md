你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2024-08-29之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-08-30月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-08-29",
  "factor_count": 186,
  "feature_pack_hash": "43138f6c9a2100ad4a93614eceb3b708f7168ac1cc4be5b6300cf393eace4d58",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-08-30.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-08-30",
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
  "resource_manifest_hash": "e021d438faa58b5c5ff8fd0f9517b40a6789f0f893cf6cd2f5efccb5afd481ab",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2024-08-30.json",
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
        "OP_TTM_YOY本期latest_non_null=0且coverage20=0，不可用于本次成长配置。",
        "MOMENTUM_TURNOVER的analysis_status为empty_before_asof，不能作为本期可用证据。",
        "RECON_QUART_NP_YOY、RECON_DELTA_ROE、SINGLE_QTR_ROE_YOY_RATE的factor_cache max_observed_date为2024-07-31，缺少截至2024-08-29的当月刷新值。",
        "feature_pack显示analysis_ic_missing_count=1，未将缺失IC分析的因子纳入建议。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-08-29，rebalance_date为2024-08-30；factor_pool显示available_score_count=186、missing_or_failed_score_count=0。",
        "中证800在截至2024-08-29的20日、60日、120日收益分别为-0.0462、-0.1005、-0.0955，市场处于弱势。",
        "月换手中位数2年分位为0.0988，市场交易热度偏低，不支持高弹性成长追涨。",
        "FED模型中equity_earnings_yield为0.0822、10年无风险利率为0.0217、fed_spread为0.0605；指数PB_LF和PB_TTM的5年分位分别为0.0074和0.0091。",
        "CNE5 growth截面均值1年分位为0.2551，benchmark_weighted_mean为0.1512，成长暴露不是极端低位反转信号。"
      ],
      "factor_weight_suggestion": {
        "NP_TTM_YOY_STB_2Y": 0.18,
        "OP_TTM_YOY_STB_2Y": 0.14,
        "RECON_DELTA_ROE": 0.25,
        "RECON_QUART_NP_YOY": 0.35,
        "SINGLE_QTR_ROE_YOY_RATE": 0.08
      },
      "preferred_factors": [
        "RECON_QUART_NP_YOY",
        "RECON_DELTA_ROE",
        "NP_TTM_YOY_STB_2Y",
        "OP_TTM_YOY_STB_2Y",
        "SINGLE_QTR_ROE_YOY_RATE"
      ],
      "researcher": "growth",
      "risk_notes": [
        "成长风格只给小幅正倾斜，避免把本期配置变成高beta成长暴露；CNE5 beta截面均值1年分位为0.9588，市场风险暴露偏高。",
        "不建议使用FORECAST_NP_YOY_FY1、FORECAST_OP_YOY_FY1等本年度一致预期增速作为核心，20日和60日IC均值为负且长短组合回撤超过0.61。",
        "EPS_ACCELERATION及其TTM/一季报变体高度重复，且20日IC均值为-0.0368、20日top组相对回撤为-0.2434，暂不纳入。",
        "RECON_QUART_NP_YOY和RECON_DELTA_ROE信号最近观测日为2024-07-31，属于可见但滞后的成长质量信号，权重不宜继续上调。",
        "OP_TTM_YOY_STB_2Y短窗IC为负，主要作为增长稳定性和回撤控制补充，不作为进攻核心。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "本期不建议激进追高成长，建议采用防守型质量成长小幅正倾斜。市场处于弱势低换手、估值低位、FED spread较高的状态，纯预期增速和EPS加速类因子近期表现偏弱；成长袖应优先选择回归重构的盈利增长、DeltaROE和增长稳定性因子，控制高beta和高波动成长暴露。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-08-30/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "CFP_LOG_OLS_RESID最新非空572/800、60日覆盖率约0.588，覆盖缺口较大，因此只给中等权重。",
        "VALUE_BLEND最新非空为0，虽在价值类因子池中但本期不可用于配置。",
        "feature_pack的行业状态只提供行业代码、数量和行业收益排序，未提供行业名称映射或行业内价值因子有效性分解。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-08-29，rebalance_date为2024-08-30，因子池可用score数量186、value类30个。",
        "FED模型显示权益盈利收益率0.0822、10年利率0.0217、fed_spread 0.0605，权益相对债券估值有明显缓冲。",
        "中证800 PB_LF 1.133、PB_TTM 1.167，5年分位分别约0.0074和0.0091；PE_TTM 12.172，5年分位约0.0487。",
        "中证800股息率TTM 0.0287，5年分位约0.9992，支持股息/盈利收益价值暴露。",
        "RECON_QUART_EP近20日IC均值0.140、近60日IC均值0.098，60日top组相对回撤-3.40%，覆盖率约0.996。"
      ],
      "factor_weight_suggestion": {
        "BP_LOG_OLS_RESID": 0.05,
        "CFP_LOG_OLS_RESID": 0.15,
        "DIVIDEND_RATE": 0.07,
        "EXPECTED_DIVIDEND_YIELD": 0.11,
        "RECON_EPTTM": 0.2,
        "RECON_PB_ROE": 0.18,
        "RECON_QUART_EP": 0.24
      },
      "preferred_factors": [
        "RECON_QUART_EP",
        "RECON_EPTTM",
        "RECON_PB_ROE",
        "CFP_LOG_OLS_RESID",
        "EXPECTED_DIVIDEND_YIELD",
        "DIVIDEND_RATE",
        "BP_LOG_OLS_RESID"
      ],
      "researcher": "value",
      "risk_notes": [
        "中证800截至2024-08-29近20日收益-4.62%、近60日收益-10.05%，权益下行环境中不宜把价值暴露提高到激进档位。",
        "纯BP类信号中BP_LOG_OLS_RESID近60日IC均值0.116、IR 0.874，但近20日IC均值为-0.020，60日top组相对回撤-25.05%，只能小权重保留。",
        "value_btop与earnings_yield横截面均值1年分位分别约0.058和0.066，说明价值风格本身仍处弱势或低位状态，可能继续钝化。",
        "beta横截面均值1年分位约0.959，市场高beta暴露偏高；所选价值组合需避免被动叠加高beta反弹/回撤风险。",
        "全市场换手中位数2年分位约0.099，流动性偏冷，股息和低估值组合可能出现成交冲击和调仓滞后。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "温和超配价值，但不押注纯BP反转；本期估值/FED/股息环境支持价值暴露，因子层优先选择近期IC仍为正、回撤较浅的盈利收益重构、现金流价值和股息类信号，纯账面市值比仅保留小权重。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-08-30/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "resource_manifest_summary 中给出的 resource_manifest_hash 与实际 manifest 文件内 resource_manifest_hash 不一致。",
        "RECON_QUART_EP、RECON_PB_ROE、RECON_QUART_ROE、RECON_QUART_NP_YOY、RECON_EPTTM_ZSCORE 的 factor_cache max_observed_date 为 2024-07-31，未到 2024-08-29。",
        "factor_pool 显示 analysis_ic_missing_count 为 1，虽不影响本次 preferred_factors，但全池存在一个 IC 分析缺口。"
      ],
      "evidence": [
        "feature_pack asof_date 为 2024-08-29，rebalance_date 为 2024-08-30，factor_pool requested_factor_count 为 186，available_score_count 为 186。",
        "CSI800 benchmark 20日收益 -4.6243%，60日收益 -10.0545%，120日收益 -9.5483%。",
        "市场换手处于低位：CSI800 成分股月换手截面 median 为 0.6651，2年分位为 0.0988。",
        "估值处于低位：pe_ttm 5年分位 0.0487，pb_lf 5年分位 0.0074，dividend_yield_ttm 5年分位 0.9992。",
        "FED model 中 equity_earnings_yield 为 0.0822，10年无风险利率为 0.0217，fed_spread 为 0.0605。"
      ],
      "factor_weight_suggestion": {
        "MAX_TURN5DRANK_OVER20D": 0.14,
        "RECON_EPTTM_ZSCORE": 0.12,
        "RECON_PB_ROE": 0.18,
        "RECON_QUART_EP": 0.22,
        "RECON_QUART_NP_YOY": 0.16,
        "RECON_QUART_ROE": 0.18
      },
      "preferred_factors": [
        "RECON_QUART_EP",
        "RECON_PB_ROE",
        "RECON_QUART_ROE",
        "RECON_QUART_NP_YOY",
        "MAX_TURN5DRANK_OVER20D",
        "RECON_EPTTM_ZSCORE"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "大盘正暴露不宜过高：CSI800 基准权重本身已有 CNE5 size 加权均值 0.5543。",
        "候选因子偏 earnings_yield/value/profit，若市场转向高 beta 或高成长反弹，可能拖累相对收益。",
        "MAX_TURN5DRANK_OVER20D 的 60日和120日 IC 为正，但20日 IC 为 -0.0316，流动性代理只建议中低权重。",
        "多个候选财务重构因子最新 score 截面为 2024-07-31，需要接受使用上一可见财务截面的时点滞后。",
        "factor_correlation_snapshot 显示存在 abs_corr=1.0 的完全重复因子对，组合层需要去重和风格约束。"
      ],
      "style_tilt_suggestion": 0.35,
      "view": "本期建议中度正向大盘暴露。2024-08-29 可见环境是指数下跌、低换手、低估值和股债吸引力偏高，适合用正 CNE5 size 暴露的盈利质量、估值修复和流动性因子表达大盘防御，而不建议直接使用当前快照中 size 暴露为负且中期 IC 偏弱的 MKT_CAP/SM_MKT_CAP。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-08-30/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "MOMENTUM_TURNOVER的ic_series状态为empty_before_asof，未纳入建议。",
        "COMPOSITE_CSP的last_observed_date为2024-07-31，相对2024-08-30调仓偏旧，虽历史窗口表现好但未纳入主配。",
        "feature_pack的行业状态只给行业代码聚合，未给行业名称和小盘因子分行业有效性，不做行业替代判断。",
        "feature_pack只提供相关性摘要和最高相关对列表，未提供候选因子完整两两相关矩阵；去重约束需由经理层处理。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-08-29，rebalance_date=2024-08-30，CSI800样本数800，全标准因子池requested=186、available=186、missing_or_failed=0。",
        "style_proxy_definitions中small_cap定义为negative CNE5 size exposure；2024-08-29 CNE5 size横截面均值-0.07895，1年分位0.13580，基准加权均值0.55430。",
        "CSI800截至2024-08-29的20/60/120日收益分别为-0.04624、-0.10054、-0.09548；成交额状态中位换手2年分位为0.09877。",
        "估值/FED状态：股息率5年分位0.99917，pb_lf 5年分位0.00743，pe_ttm 5年分位0.04868，fed_spread为0.06045。",
        "AMOUNT_MONTHEND截至2024-08-29可见，size暴露-0.48297，20/60/120日IC均值0.04805/0.04572/0.01555，60日top相对回撤-0.14028。"
      ],
      "factor_weight_suggestion": {
        "AMOUNT_1M": 0.15,
        "AMOUNT_MONTHEND": 0.3,
        "MIN_AMOUNT_5D": 0.25,
        "OVERNIGHT_CORR_COMBINED": 0.05,
        "RNN_DAY_UNI": 0.2,
        "SM_MKT_CAP": 0.05
      },
      "preferred_factors": [
        "AMOUNT_MONTHEND",
        "MIN_AMOUNT_5D",
        "RNN_DAY_UNI",
        "AMOUNT_1M",
        "SM_MKT_CAP",
        "OVERNIGHT_CORR_COMBINED"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "负CNE5 size暴露表示小盘方向；本期只建议-0.20的温和主动暴露，不建议重仓纯小市值。",
        "SM_MKT_CAP近20日IC为0.0696，但60日IC为-0.0281、120日IC为-0.1035，60日top相对回撤为-0.3579，因此仅保留5%作为小盘锚点。",
        "AMOUNT_MONTHEND、MIN_AMOUNT_5D、AMOUNT_1M同属成交额流动性族，需在经理合成阶段做相关性和单族权重约束。",
        "OVERNIGHT_CORR_COMBINED近20/60日IC较强，但beta暴露0.7067、60日top相对回撤-0.2945，只能小权重战术使用。",
        "当前成交低迷，低流动性小盘组合可能有冲击成本、涨跌停和换手风险，组合层应控制换手、行业偏离和个股集中度。"
      ],
      "style_tilt_suggestion": -0.2,
      "view": "本期建议中低强度小盘倾斜。低估值、低换手、近20/60/120日下跌后的环境支持小盘修复弹性，但纯小市值因子中期IC和回撤不达目标约束，建议以带负CNE5 size暴露的成交额/流动性小盘代理为主，辅以少量模型和纯小市值锚点。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-08-30/executed/00_initial_small_cap.json",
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
