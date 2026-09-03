你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2025-07-30之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2025-07-31月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2025-07-30",
  "factor_count": 186,
  "feature_pack_hash": "2b057f62556d180cdcdd4d697718c37db28bad4d158bacb1817c8a8cd0993ea6",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-07-31.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2025-07-31",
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
  "resource_manifest_hash": "2b2384f44f09f1671e9f90968b01432315ae2443ec07b5577a348c900fd39540",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2025-07-31.json",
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
        "OP_TTM_YOY最新非空为0、20日覆盖率为0，虽有历史IC指标但本期不可作为可交易配置因子。",
        "AOG缺少足够横截面覆盖，style_exposure字段为空。",
        "resource_manifest_path文件内resource_manifest_hash与题面resource_manifest_summary给出的hash不一致，本意见未依赖该hash做因子选择。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-07-30，rebalance_date为2025-07-31；inputs共391项，已检查到的最大可见日期不晚于2025-07-30。",
        "因子池请求186个、可用score为186个、missing_or_failed_score_count为0，其中growth类49个。",
        "CNE5 growth最新横截面均值0.0903，1年分位18.11%，基准加权均值0.1904，显示成长暴露未处高拥挤分位。",
        "市场状态显示PE_TTM为15.04、5年分位78.88%，FED spread为4.93%，10年利率分位9.37%，估值有支撑但指数已明显上涨。",
        "RECON_QUART_NP_YOY近20/60/120日IC均值分别为0.1198、0.0720、0.0693，近20/60日top相对回撤约-0.79%/-1.96%。"
      ],
      "factor_weight_suggestion": {
        "FORECAST_NP_YOY_FY2": 0.05,
        "NP_ADJUST": 0.2,
        "NP_TTM_STDADJ_ACCELERATION": 0.18,
        "NP_TTM_YOY": 0.12,
        "OP_TTM_ACCELERATION": 0.15,
        "RECON_DELTA_ROE": 0.08,
        "RECON_QUART_NP_YOY": 0.22
      },
      "preferred_factors": [
        "RECON_QUART_NP_YOY",
        "NP_ADJUST",
        "NP_TTM_STDADJ_ACCELERATION",
        "OP_TTM_ACCELERATION",
        "NP_TTM_YOY",
        "RECON_DELTA_ROE",
        "FORECAST_NP_YOY_FY2"
      ],
      "researcher": "growth",
      "risk_notes": [
        "成长只建议温和正暴露，原因是中证800近20日收益5.75%、近60日收益9.26%，且换手中位数处于2年89.28%分位，追高风险较高。",
        "部分成长因子近期有效但回撤较深：NP_TTM_YOY近20日top相对回撤约-24.51%，NP_TTM_STDADJ_ACCELERATION约-23.59%，FORECAST_NP_YOY_FY2约-37.64%，不宜集中押注。",
        "一致预期FY2类因子与FORECAST_OP_YOY_FY2及Wind版本存在完全相关关系，建议只保留FORECAST_NP_YOY_FY2代表项。",
        "AOG近20日IC较高但最新非空仅5只、20日覆盖率约0.056%，不适合作为月度中证800增强核心信号。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "温和超配成长。2025-07-30可见信息显示成长暴露本身不拥挤，但市场与换手偏热，成长因子内部优先选择盈利/收入加速度、净利同比和分析师预期修正，避免高拥挤或稀疏事件型信号。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-07-31/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "VALUE_BLEND在本期factor summary中latest_non_null为0、20日coverage为0，不纳入建议。",
        "KLINE_CSP_PROXY在本期factor summary中latest_non_null为0、20日coverage为0，不纳入建议。",
        "CFP_LOG_OLS_RESID本期latest_non_null为511、20日coverage为0.638375，覆盖不足，不纳入建议。",
        "DIV_RATIO2本期latest_non_null为674、20日coverage为0.8435625，覆盖不足，不纳入建议。",
        "部分重构估值因子last_observed_date为2025-06-30，属于可见但滞后的基本面口径。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-07-30，rebalance_date为2025-07-31，因子池可用score数量为186。",
        "FED模型显示权益盈利收益率为0.06649，10年无风险利率为0.01718，fed_spread为0.04931。",
        "CNE5 value_btop截面均值1年分位为0.99588，earnings_yield截面均值1年分位为0.76543。",
        "指数PE_TTM为15.04048，5年分位为0.78878；PB_LF为1.38256，5年分位为0.62211。",
        "中证800近20日、60日、120日收益分别为0.05754、0.09262、0.10181。"
      ],
      "factor_weight_suggestion": {
        "EP_TTM_PCT_1Y": 0.18,
        "RECON_EPTTM": 0.12,
        "RECON_EPTTM_ZSCORE": 0.14,
        "RECON_PB_ROE": 0.24,
        "RECON_QUART_EP": 0.22,
        "RECON_QUART_SP": 0.1
      },
      "preferred_factors": [
        "RECON_PB_ROE",
        "RECON_QUART_EP",
        "EP_TTM_PCT_1Y",
        "RECON_EPTTM_ZSCORE",
        "RECON_EPTTM",
        "RECON_QUART_SP"
      ],
      "researcher": "value",
      "risk_notes": [
        "纯BP、股息率、EP_TTM等传统价值因子近20日IC为负，说明价值内部存在拥挤或短期反转风险。",
        "中证800近20日收益为5.75%，60日收益为9.26%，市场处于上涨后阶段，低估值防御类暴露可能阶段性跑输高弹性风格。",
        "换手中位数2年分位为0.893，交易热度偏高，估值因子配置不宜过度集中。",
        "推荐因子多带负beta和正earnings_yield暴露，若后续风险偏好继续上行，可能拖累相对收益。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "价值风格中等偏多，但不追纯低估值；本期更适合用盈利收益率、PB-ROE和重构估值类因子承接FED估值优势，同时弱化纯BP和高股息暴露。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-07-31/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "资源清单中18个factor_cache的max_observed_date早于2025-07-30；本建议中RECON_QUART_EP、RECON_QUART_NP_YOY、RECON_PB_ROE、RECON_QUART_ROE、RECON_EPTTM最新得分日期均为2025-06-30。",
        "factor_correlation_snapshot仅提供top_abs_corr_pairs，未提供推荐因子篮子之间的完整逐对相关矩阵。",
        "industry状态仅提供行业编码和收益摘要，feature_pack未提供行业名称映射。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-07-30，rebalance_date为2025-07-31，因子池available_score_count为186，missing_or_failed_score_count为0。",
        "CSI800样本数为800，基准权重non_zero为800，权重和为1.0。",
        "CSI800截至2025-07-30的20日收益为0.0575，60日收益为0.0926，120日收益为0.1018。",
        "FED模型中权益盈利收益率为0.0665，10年无风险利率为0.01718，fed_spread为0.0493。",
        "CNE5 size截面均值近一年分位为0.761，benchmark_weighted_mean为0.660。"
      ],
      "factor_weight_suggestion": {
        "NP_ADJUST": 0.08,
        "RECON_EPTTM": 0.12,
        "RECON_PB_ROE": 0.18,
        "RECON_QUART_EP": 0.24,
        "RECON_QUART_NP_YOY": 0.22,
        "RECON_QUART_ROE": 0.16
      },
      "preferred_factors": [
        "RECON_QUART_EP",
        "RECON_QUART_NP_YOY",
        "RECON_PB_ROE",
        "RECON_QUART_ROE",
        "RECON_EPTTM",
        "NP_ADJUST"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "指数估值不便宜，PE_TTM五年分位0.789、PB_LF五年分位0.622，若估值扩张放缓，纯估值扩张收益空间受限。",
        "成交活跃度偏高，CSI800月换手中位数两年分位0.893，追涨型因子容易拥挤。",
        "MKT_CAP和SM_MKT_CAP在feature_pack中的CNE5 size暴露为-0.446，与本期large_cap正size代理方向不一致，因此不作为主配置因子。",
        "RECON类候选因子同源度较高，虽然未出现在top_abs_corr_pairs中，但仍需在组合层控制财务重构类集中度。",
        "NP_ADJUST覆盖761只，不是全800只覆盖，权重保持低配。"
      ],
      "style_tilt_suggestion": 0.2,
      "view": "本期建议大盘轻度超配，方向上偏向正CNE5 size暴露、低beta、估值/盈利质量支撑的重构类因子；不建议直接追高高beta动量或单纯换手扩张。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-07-31/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "MOMENTUM_TURNOVER的IC序列在asof_date前为空，未纳入配置。",
        "COMPOSITE_CSP最新观测日为2025-06-30，20日覆盖率0.902125；若组合要求日频新鲜度，应进一步降权。",
        "AOG、KLINE_CSP_PROXY、VALUE_BLEND、TURNOVER_MA20等因子最新截面样本过少或为0，未作为小盘推荐因子。"
      ],
      "evidence": [
        "feature_pack的asof_date为2025-07-30，factor_count为186，available_score_count为186，missing_or_failed_score_count为0。",
        "style_proxy_definitions中small_cap定义为负CNE5 size暴露；CNE5 size在2025-07-30的benchmark_weighted_mean为0.660，cross_section_mean_percentile_1y为0.761。",
        "SM_MKT_CAP在2025-07-30有799个非空样本，20日覆盖率0.999875，size暴露-0.446，20/60/120日IC均值为0.0856/0.0623/0.0461。",
        "OP_TTM_ACCELERATION在2025-07-30有798个非空样本，size暴露-0.0646、beta暴露-0.0732、earnings_yield暴露0.0683，20/60/120日IC均值为0.0814/0.0920/0.0584。",
        "OVERNIGHT_CORR_COMBINED在2025-07-30有800个非空样本，size暴露-0.1838，20/60日IC均值为0.1931/0.2016。"
      ],
      "factor_weight_suggestion": {
        "COMPOSITE_CSP": 0.15,
        "OP_TTM_ACCELERATION": 0.25,
        "OVERNIGHT_CORR_COMBINED": 0.2,
        "REVERSE_6M": 0.1,
        "SM_MKT_CAP": 0.3
      },
      "preferred_factors": [
        "SM_MKT_CAP",
        "OP_TTM_ACCELERATION",
        "OVERNIGHT_CORR_COMBINED",
        "COMPOSITE_CSP",
        "REVERSE_6M"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "SM_MKT_CAP的CNE5 size暴露为-0.446，20/60/120日IC均值为0.0856/0.0623/0.0461，但beta暴露为0.243、earnings_yield暴露为-0.197，不能单独重仓。",
        "市场20日收益为5.75%，中证800总市值和自由流通市值均处5年99.6%分位，PE_TTM处5年78.9%分位，追涨小盘的回撤风险高于常态。",
        "全市场换手中位数处2年89.3%分位，流动性有利于小盘扩散，但也意味着拥挤交易和风格反转风险。",
        "OVERNIGHT_CORR_COMBINED近期IC强，但beta暴露0.355，权重建议控制在0.20以内。",
        "HOLDER_NUMBER虽然20日IC均值0.0347、IR 1.447，但60日和120日IC均值为负，且历史回撤较深，本期不作为核心配置。"
      ],
      "style_tilt_suggestion": -0.22,
      "view": "本期小盘因子可做中等偏强配置，但不建议极端小盘暴露。2025-07-30可见数据中，SM_MKT_CAP的小盘方向IC在20/60/120窗口均为正，且市场流动性较活跃；但指数估值、市值和换手均处高分位，小盘追涨和高beta拥挤风险上升。因此建议以小市值为核心，叠加收入加速度、隔夜相关性、低beta价值形态和中期反转做风险分散。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-07-31/executed/00_initial_small_cap.json",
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
