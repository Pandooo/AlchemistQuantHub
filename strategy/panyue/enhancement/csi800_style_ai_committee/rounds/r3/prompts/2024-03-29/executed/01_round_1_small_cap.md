你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2024-03-28之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-03-29月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-03-28",
  "factor_count": 186,
  "feature_pack_hash": "e8bac62312f34161f8ca07a85a246703e62b2a7231486d4aca17087ac8c22248",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-03-29.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-03-29",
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
  "resource_manifest_hash": "2065bde5fced1d3ad606df71d8d31136c4de884505aef1607ea86a69535807d6",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2024-03-29.json",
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
        "OP_TTM_YOY在本期feature pack中latest_non_null=0，虽有历史分析序列但本期截面不可用，未纳入配置。",
        "factor_pool显示analysis_ic_missing_count=1；MOMENTUM_TURNOVER的ic_series状态为empty_before_asof。",
        "行业状态仅提供行业代码、数量和收益摘要，未提供行业名称映射或行业内成长因子IC拆分。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-03-28，rebalance_date=2024-03-29，available_score_count=186，missing_or_failed_score_count=0。",
        "CNE5 growth latest mean=0.153876，cross_section_mean_percentile_1y=0.868313；beta percentile=0.888889，size percentile=0.074074。",
        "估值/FED状态：pe_ttm 5年分位=0.132729，pb_lf 5年分位=0.075845，dividend_yield_ttm 5年分位=0.901896，fed_spread=0.056169。",
        "市场状态：中证800 20日收益=-0.004974，60日收益=0.041384；月换手中位数=0.93815，2年分位=0.650206。",
        "OP_Q_YOY_STB_2Y的20/60/120日IC均值=0.194788/0.129272/0.085887，120日top相对回撤=-0.034935，latest_non_null=795。"
      ],
      "factor_weight_suggestion": {
        "EPS_ACCELERATION": 0.05,
        "NP_G_LOG_OLS_RESID": 0.08,
        "NP_Q_YOY_STB_2Y": 0.22,
        "NP_TTM_YOY_STB_2Y": 0.15,
        "OP_Q_YOY_STB_2Y": 0.24,
        "OP_TTM_YOY_STB_2Y": 0.18,
        "SUE": 0.08
      },
      "preferred_factors": [
        "OP_Q_YOY_STB_2Y",
        "NP_Q_YOY_STB_2Y",
        "OP_TTM_YOY_STB_2Y",
        "NP_TTM_YOY_STB_2Y",
        "NP_G_LOG_OLS_RESID",
        "SUE",
        "EPS_ACCELERATION"
      ],
      "researcher": "growth",
      "risk_notes": [
        "成长风格本身不宜激进超配：CNE5 growth截面均值处于1年86.83%分位，但估值和股息状态同时明显偏价值，容易出现成长与价值风格拉扯。",
        "SUE、EPS_ACCELERATION、NP_G_LOG_OLS_RESID近期IC强，但120日top组相对回撤分别约-25.97%、-23.85%、-18.84%，只能作为卫星权重。",
        "EPS_ACCELERATION与EPS_ACCELERATION2、EPS_ACCELERATION3、EPS_TTM_ACCELERATION等家族因子相关性为1.0，只保留一个代表，避免重复押注。",
        "部分成长稳定性因子的CNE5 growth暴露不高或为负，建议由manager在组合层控制最终CNE5 growth、size、earnings_yield漂移。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "温和正成长：本期成长暴露可小幅上调，但以稳定增速和盈利确认信号为核心，不追高纯高弹性成长。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-03-29/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "VALUE_BLEND本期latest_non_null为0且style_exposure为空，虽然历史IC摘要可见，但不适合作为2024-03-29调仓的可用主因子。",
        "CFP_LOG_OLS_RESID本期latest_non_null为617/800，覆盖不足，未纳入主配置。",
        "feature_pack中的行业状态主要为数值行业代码，缺少行业名称映射；本意见未做行业语义层面的价值偏好替代判断。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-03-28，rebalance_date为2024-03-29，factor_pool请求186个标准因子且available_score_count为186。",
        "中证800 PE_TTM为12.627，近5年分位0.133；PB_LF为1.218，近5年分位0.076；股息率TTM为2.505%，近5年分位0.902。",
        "Fed模型中权益盈利收益率为7.919%，10年无风险利率为2.303%，fed_spread为5.617%。",
        "基准近20日收益为-0.497%，近60日收益为4.138%，近20日波动率为11.651%。",
        "CNE5 value_btop横截面均值近1年分位0.0617，earnings_yield横截面均值近1年分位0.0576，显示价值暴露本身处于低分位。"
      ],
      "factor_weight_suggestion": {
        "DIVIDEND_RATE": 0.3,
        "EP_OLS_TTM": 0.25,
        "EP_TTM": 0.2,
        "RECON_EPTTM": 0.1,
        "SP_LOG_OLS_RESID": 0.15
      },
      "preferred_factors": [
        "DIVIDEND_RATE",
        "EP_OLS_TTM",
        "EP_TTM",
        "SP_LOG_OLS_RESID",
        "RECON_EPTTM"
      ],
      "researcher": "value",
      "risk_notes": [
        "价值因子近期IC较强但部分单因子60日top相对回撤超过10%，不建议集中押注单一BP或EP口径。",
        "当前beta横截面均值处于近1年高分位，而主要价值因子多为负beta暴露，若高beta反弹延续，价值正倾斜可能阶段性跑输。",
        "市场换手中位数处于近2年约65%分位，风格轮动速度不低，价值袖内部应避免过多使用覆盖差或回撤大的高噪声因子。",
        "BP_MRQ和BP_LOG_OLS_RESID具备强B/P暴露，但60日top相对回撤约18%-23%，本期不作为主权重。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "估值赔率偏有利，建议本期给予价值中等偏正倾斜，但不做极端深度价值押注；核心放在盈利收益和股息率，辅以估值残差类因子分散口径。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-03-29/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack显示analysis_ic_missing_count=1，MOMENTUM_TURNOVER在asof前为空，未纳入建议。",
        "部分因子最新有效样本或style_exposure缺失，包括CMC、ICM、ICR、KLINE_CSP_PROXY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND等，未纳入本期大盘侧配置。",
        "行业状态只有行业代码、数量和收益排名摘要，缺少行业名称映射及相对基准行业权重偏离，无法给出行业层大盘约束建议。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-03-28，universe为CSI800，n_symbols=800；benchmark_weights非零799只且权重和为1.0。",
        "fed_model显示equity_earnings_yield=0.0792、rf_latest=0.0230、fed_spread=0.0562。",
        "指数估值处低位：pe_ttm 5年分位0.1327，pb_lf 5年分位0.0758，pb_ttm 5年分位0.0750；dividend_yield_ttm 5年分位0.9019。",
        "指数收益状态：中证800近60日收益0.0414，近20日收益-0.0050，近120日收益-0.0591；换手率中位数2年分位0.6502。",
        "CNE5 size状态：latest_cross_section.mean=-0.0167，cross_section_mean_percentile_1y=0.0741，benchmark_weighted_mean=0.6107。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.15,
        "EP_TTM": 0.14,
        "LONG_MOMENTUM": 0.22,
        "MAX_TURN5DRANK_OVER20D": 0.16,
        "NP_Q": 0.17,
        "STD_2M": 0.16
      },
      "preferred_factors": [
        "LONG_MOMENTUM",
        "STD_2M",
        "MAX_TURN5DRANK_OVER20D",
        "NP_Q",
        "EP_TTM",
        "ABCM_V3_SHORT"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "不建议直接重配MKT_CAP：其20日IC均值为-0.1288、60日IC均值为-0.1338，20日long_short_drawdown为-0.4961。",
        "STD_2M、MAX_TURN5DRANK_OVER20D、LONG_MOMENTUM均带明显负beta暴露，经理汇总时需要防止组合beta过低导致反弹期跟不上基准。",
        "动量和波动率类因子本期IC强，但同类因子相关性和风格拥挤风险较高，建议只保留一个长端动量和一个防御波动率代表。",
        "目标年化相对收益10%、最大回撤10%需要后续经理层做风险预算和组合优化，本意见只给大盘风格侧因子配置判断。"
      ],
      "style_tilt_suggestion": 0.18,
      "view": "温和正大盘暴露，不直接买纯市值。2024-03-28可见信息显示估值处低位、股息率高、权益相对利率仍有明显吸引力，但CNE5 size横截面均值处1年低分位，且纯MKT_CAP近期IC为负；因此本期大盘建议用带正size暴露、低beta、盈利/估值确认和近期有效IC的因子组合表达。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-03-29/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "resource_manifest_path文件内resource_manifest_hash为c50642ef55cb8dcff2263a36bf628fdb6ce6814f27be6e300b4624915be80ac7，与题面摘要2065bde5fced1d3ad606df71d8d31136c4de884505aef1607ea86a69535807d6不一致。",
        "feature_pack仅提供factor_correlation_snapshot的整体统计和top_abs_corr_pairs，未提供候选因子之间的完整两两相关矩阵。",
        "factor_pool显示analysis_ic_missing_count为1；未影响本次所选因子。"
      ],
      "evidence": [
        "feature_pack_hash=e8bac62312f34161f8ca07a85a246703e62b2a7231486d4aca17087ac8c22248，asof_date=2024-03-28，rebalance_date=2024-03-29。",
        "全标准因子池requested_factor_count=186，available_score_count=186，missing_or_failed_score_count=0。",
        "CNE5 size最新截面均值=-0.01666，1年分位=0.07407，基准加权均值=0.61071。",
        "中证800 PE_TTM=12.6271，5年分位=0.1327；PB_LF=1.2175，5年分位=0.0758；股息率TTM 5年分位=0.9019。",
        "FED spread=0.05617，10年无风险利率=0.02303，rf_percentile_5y=0.00721。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.25,
        "AMOUNT_MONTHEND": 0.15,
        "HOLDER_NUMBER_INCREASE_QS": 0.2,
        "REVERSE_1M_NONLIMIT": 0.1,
        "TURNOVER_12M": 0.2,
        "UMR_6M": 0.1
      },
      "preferred_factors": [
        "ABCM_V3_SHORT",
        "TURNOVER_12M",
        "HOLDER_NUMBER_INCREASE_QS",
        "AMOUNT_MONTHEND",
        "UMR_6M",
        "REVERSE_1M_NONLIMIT"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "style_tilt_suggestion按CNE5 size暴露方向给出，负数代表小盘倾斜；建议控制在-0.10附近，不放大到纯小盘暴露。",
        "REVERSE_1M_NONLIMIT负size暴露明显且IC为正，但60/120日top组相对回撤约-26.21%，只能低权重使用。",
        "AMOUNT_MONTHEND的CNE5 size暴露为-0.4317，但60日IC约-0.0014，更多是月末短周期信号，不宜单独放大。",
        "中证800基准加权CNE5 size均值为0.6107，过度负size会显著增加相对基准的风格偏离和流动性风险。",
        "目标最大回撤10%下，本期避免SM_MKT_CAP、MKT_CAP等直接小市值因子，因为其IC为负且回撤深。"
      ],
      "style_tilt_suggestion": -0.1,
      "view": "小盘风格本期只建议轻微参与。2024-03-28可见信息显示估值和FED spread支持权益修复，且CNE5 size截面均值处于1年低分位，但直接小市值/市值因子的近期IC为负、回撤较深，因此不做纯小盘押注，采用负size暴露的小权重战术因子叠加稳健流动性、动量和综合alpha因子。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-03-29/executed/00_initial_small_cap.json",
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
