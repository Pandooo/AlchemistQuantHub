你是 AQH AI 委员会策略流程中的 大盘研究员。

会议阶段: round_1
会议问题: 请基于2025-08-28之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2025-08-29月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2025-08-28",
  "factor_count": 186,
  "feature_pack_hash": "e6fb1556db7d7d810b40d2548487467048aa6bbe2a67e50830bcee6db0b27211",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-08-29.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2025-08-29",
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
  "resource_manifest_hash": "afa9124c876a2529c537711c68ae4daba9d26af15e20fd629f735d36644f51c9",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2025-08-29.json",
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
        "OP_TTM_YOY本期latest_non_null为0，当前截面不可用，未纳入建议。",
        "feature_pack提供行业代码但未提供行业中文映射，行业状态只作为拥挤度和动量背景，不做行业语义判断。",
        "factor_pool显示analysis_ic_missing_count为1；本建议未使用IC缺失或当前截面缺失的因子。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-08-28，rebalance_date为2025-08-29，factor_pool可用score数量为186，missing_or_failed_score_count为0。",
        "成长风格CNE5截面均值1年分位为0.0165，benchmark_weighted_mean为0.1714，成长暴露整体处于低分位但指数权重端仍有正成长暴露。",
        "NP_TTM_YOY近20/60/120日IC均值分别为0.1011、0.0772、0.0922，IR分别为2.0029、1.0636、1.2956。",
        "NP_TTM_STDADJ_ACCELERATION近20/60/120日IC均值分别为0.0393、0.0622、0.0707，IR分别为1.0494、1.5034、1.2132。",
        "NP2_Q_YOY近20/60/120日IC均值分别为0.0802、0.0666、0.0624，IR分别为2.0380、1.0248、1.0603。"
      ],
      "factor_weight_suggestion": {
        "NP2_Q_YOY": 0.2,
        "NP_Q_STDADJ_ACCELERATION": 0.15,
        "NP_TTM_STDADJ_ACCELERATION": 0.2,
        "NP_TTM_YOY": 0.25,
        "SUE_2ND": 0.1,
        "SUR": 0.1
      },
      "preferred_factors": [
        "NP_TTM_YOY",
        "NP_TTM_STDADJ_ACCELERATION",
        "NP2_Q_YOY",
        "NP_Q_STDADJ_ACCELERATION",
        "SUE_2ND",
        "SUR"
      ],
      "researcher": "growth",
      "risk_notes": [
        "中证800近20日收益为10.34%，近60日收益为16.77%，短期上涨后继续追高成长弹性需控制仓位。",
        "换手率中位数2年分位为0.9216，交易拥挤度偏高，成长/超预期因子容易放大回撤。",
        "指数PE_TTM为15.99，5年分位0.8680；PB_LF和PB_TTM也处于约0.69分位，估值扩张后的安全垫有限。",
        "SUR虽然20日IC均值0.1646、IR 9.0370，但20日头部相对回撤为-0.3314，且value_btop暴露-0.3192、beta暴露0.1331，只给低权重。",
        "FORECAST_NP_YOY_FY1近20/60/120日IC均值均为负或偏弱，暂不建议作为本期成长主因子。"
      ],
      "style_tilt_suggestion": 0.2,
      "view": "本期成长风格建议小幅超配，重点放在已兑现盈利增长和盈利加速度，少量配置营收/盈利超预期弹性；不追本年度一致预期FY1增长，回避当前截面缺失的成长因子。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-08-29/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "KLINE_CSP_PROXY在2025-08-28最新截面latest_non_null=0且20/60/120窗口coverage=0，不纳入。",
        "VALUE_BLEND在2025-08-28最新截面latest_non_null=0且20/60/120窗口coverage=0，不纳入。",
        "RECON_PB_ROE、RECON_QUART_EP、RECON_EPTTM、RECON_CASH_VAL、RECON_QUART_SP的factor_standard validation_status在resource_manifest中为null。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-08-28，因子池requested_factor_count=186，available_score_count=186，missing_or_failed_score_count=0，value类因子30个。",
        "FED模型中equity_earnings_yield=0.06255，rf_latest=0.01848，fed_spread=0.04407，rf_percentile_5y=0.13931。",
        "中证800指数pe_ttm percentile_5y=0.86799，pb_lf percentile_5y=0.69637，dividend_yield_ttm percentile_5y=0.42987。",
        "中证800benchmark 20日收益=0.10337，60日收益=0.16772；月换手中位数percentile_2y=0.92165。",
        "CNE5 value_btop cross_section_mean_percentile_1y=1.0，earnings_yield cross_section_mean_percentile_1y=1.0；growth为0.01646，beta为0.00412。"
      ],
      "factor_weight_suggestion": {
        "RECON_CASH_VAL": 0.15,
        "RECON_EPTTM": 0.2,
        "RECON_PB_ROE": 0.3,
        "RECON_QUART_EP": 0.25,
        "RECON_QUART_SP": 0.1
      },
      "preferred_factors": [
        "RECON_PB_ROE",
        "RECON_QUART_EP",
        "RECON_EPTTM",
        "RECON_CASH_VAL",
        "RECON_QUART_SP"
      ],
      "researcher": "value",
      "risk_notes": [
        "传统账面价值、盈利收益率和股息率因子近20日IC显著为负，深度价值暴露可能继续拖累组合相对收益。",
        "中证800近20日和60日涨幅较高且换手处于高分位，短期市场更偏风险偏好和动量，价值反转时点不确定。",
        "所选回归重构价值因子多数最新因子截面为2025-07-31，信号可见但滞后，配置强度应低于常态。",
        "PB_MRQ和QUALITY_VALUE_BLEND近期IC较强，但value_btop和earnings_yield暴露为负，不符合价值研究员的低估值暴露目标。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "估值安全垫仍有支撑，但高换手、强上涨和传统深度价值近期负IC显示价值风格不宜重仓。建议只做小幅正价值倾斜，优先使用回归重构类价值因子，规避方向疑似偏贵或覆盖异常的价值因子。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-08-29/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "resource_manifest显示18个factor_cache的max_observed_date为2025-07-31，所选RECON_*因子均未更新到2025-08-28。",
        "factor_pool.analysis_ic_missing_count为1，feature_pack未列出缺失IC的具体因子，本建议未做临时替代。",
        "feature_pack只提供总体相关摘要和top_abs_corr_pairs，未提供所选因子的完整两两相关矩阵。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-08-28，rebalance_date为2025-08-29，CSI800成分数800，可用标准因子score数量186。",
        "中证800截至2025-08-28的20/60/120日收益为10.34%/16.77%/13.65%，20/60/120日波动为14.01%/11.58%/15.87%。",
        "PE_TTM为15.99、五年分位86.80%；PB_LF为1.467、五年分位69.64%；总市值五年分位99.83%。",
        "FED模型权益盈利收益率6.25%，10年利率1.85%，fed_spread为4.41%，利率五年分位13.93%。",
        "CSI800成分月换手中位数为1.473，处于2年92.16%分位。"
      ],
      "factor_weight_suggestion": {
        "HOLDER_NUMBER_QOQ": 0.1,
        "RECON_DELTA_ROE": 0.1,
        "RECON_EPTTM_ZSCORE": 0.14,
        "RECON_PB_ROE": 0.12,
        "RECON_QUART_EP": 0.18,
        "RECON_QUART_NP_YOY": 0.2,
        "RECON_QUART_ROE": 0.16
      },
      "preferred_factors": [
        "RECON_QUART_NP_YOY",
        "RECON_QUART_EP",
        "RECON_QUART_ROE",
        "RECON_EPTTM_ZSCORE",
        "RECON_PB_ROE",
        "RECON_DELTA_ROE",
        "HOLDER_NUMBER_QOQ"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "CSI800基准本身CNE5 size加权均值为0.652，已经显著偏大盘，继续大幅提高size暴露会降低相对收益弹性。",
        "近20日指数收益10.34%、近60日收益16.77%，同时PE_TTM五年分位86.80%、PB_LF五年分位69.64%，大盘质量因子应控制为防守增强而非追涨。",
        "MKT_CAP和SM_MKT_CAP在feature_pack中的CNE5 size暴露均为-0.466，且标准factor.py为source_sign=-1.0，不能直接作为正大盘表达。",
        "所选RECON类因子同源度较高，组合层需要限制单一重构基本面簇的集中度。"
      ],
      "style_tilt_suggestion": 0.12,
      "view": "本期建议轻度正大盘暴露，但不做纯市值押注。2025-08-28前可见信息显示中证800近20/60日上涨较快、PE/PB处于5年较高分位、成交活跃度处于2年高位，追逐高beta或纯动量的回撤风险上升；大盘袖口应通过正CNE5 size、负beta、盈利质量和重构估值因子表达防守型增强。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-08-29/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "factor_pool.analysis_ic_missing_count=1；MOMENTUM_TURNOVER的IC状态为empty_before_asof，未纳入建议。",
        "resource_manifest中有18个因子缓存max_observed_date为2025-07-31，含COMPOSITE_CSP、RECON_*、VOL_1Y_STD等，本期核心建议不依赖这些滞后因子。",
        "feature_pack仅提供全池top_abs_corr_pairs，未提供候选因子之间完整两两相关矩阵，因此权重只是研究员配置建议，不是组合优化结果。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-08-28，rebalance_date为2025-08-29，输入资源max_observed_date不晚于2025-08-28。",
        "CSI800样本数为800，benchmark_weights非零成分为800且权重和为1.0。",
        "CSI800基准20日、60日、120日收益分别为10.34%、16.77%、13.65%，20日年化波动窗口为14.01%。",
        "月换手最新横截面中位数为1.4727，2年分位为0.9216。",
        "Fed模型中股债收益差为4.4071%，无风险10Y为1.8478%，权益盈利收益率为6.2549%。"
      ],
      "factor_weight_suggestion": {
        "ADVOOPER": 0.15,
        "IDOA": 0.2,
        "NP_ADJUST": 0.25,
        "OVERNIGHT_CORR_COMBINED": 0.1,
        "SM_MKT_CAP": 0.3
      },
      "preferred_factors": [
        "SM_MKT_CAP",
        "NP_ADJUST",
        "IDOA",
        "ADVOOPER",
        "OVERNIGHT_CORR_COMBINED"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "SM_MKT_CAP的20日IC均值为-0.0349、IR为-0.8404，纯小盘短期不能加得太满。",
        "CSI800的PE_TTM处5年86.8%分位，总市值和自由流通市值接近5年高位，追高小盘存在估值回撤风险。",
        "全市场月换手中位数处2年92.2%分位，流动性活跃有利扩散，但也提高拥挤交易和反转风险。",
        "IDOA最新非空589/800、覆盖率约73.5%，作为质量约束使用时需要接受覆盖不足。",
        "ADVOOPER和OVERNIGHT_CORR_COMBINED的60日组顶相对回撤分别约-14.3%和-15.1%，只给低权重。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "小盘本期建议轻度超配，不建议激进追小盘。若落到CNE5 size轴，应是小幅负向size暴露；行情和成交活跃支持扩散，但估值与换手已偏热，纯小盘因子短窗信号转弱，需要用盈利修正和质量因子约束回撤。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-08-29/executed/00_initial_small_cap.json",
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
