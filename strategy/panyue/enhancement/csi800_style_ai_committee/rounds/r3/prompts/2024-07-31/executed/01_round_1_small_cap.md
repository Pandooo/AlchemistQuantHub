你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2024-07-30之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-07-31月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-07-30",
  "factor_count": 186,
  "feature_pack_hash": "86e66e6b4e898a9f078c2ba25593caf192b36adf27c56f31276365f33a2ef576",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-07-31.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-07-31",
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
  "resource_manifest_hash": "84d30b2be72ed67dbb0ef85a916e4a4a5103e0328e06fbb515450a16c6a033ac",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2024-07-31.json",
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
        "factor_pool.analysis_ic_missing_count=1，但feature_pack未给出缺失因子名称；本意见未使用该缺失项。",
        "industry状态只提供行业代码编号，未提供行业名称映射；本意见不做成长行业语义偏离建议。",
        "factor_correlation_snapshot只提供全池最高相关对，未提供候选因子完整两两相关矩阵；同源重复因子按可见高相关信息保守去重。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-07-30，rebalance_date为2024-07-31，CSI800样本数800。",
        "全标准因子池186个，available_score_count为186，missing_or_failed_score_count为0，其中growth类49个。",
        "市场估值处于低位：pb_lf五年分位2.15%，pb_ttm五年分位3.05%，pe_ttm五年分位10.07%，dividend_yield_ttm五年分位99.50%。",
        "FED模型显示equity_earnings_yield为8.01%，10年利率为2.15%，fed_spread为5.86%。",
        "成交活跃度偏低：中证800成分月换手中位数0.7339，2年分位25.57%。"
      ],
      "factor_weight_suggestion": {
        "NP_Q_YOY_STB_2Y": 0.1,
        "NP_TTM_YOY_STB_2Y": 0.35,
        "OP_Q_YOY_STB_2Y": 0.1,
        "OP_TTM_YOY_STB_2Y": 0.25,
        "RECON_QUART_NP_YOY": 0.2
      },
      "preferred_factors": [
        "NP_TTM_YOY_STB_2Y",
        "OP_TTM_YOY_STB_2Y",
        "RECON_QUART_NP_YOY",
        "NP_Q_YOY_STB_2Y",
        "OP_Q_YOY_STB_2Y"
      ],
      "researcher": "growth",
      "risk_notes": [
        "中证800近20日收益-3.48%、近60日收益-9.74%，低换手环境下不宜把成长暴露放大到进攻档。",
        "CNE5 growth截面均值1年分位仅19.34%，成长风格本身不强；推荐因子更多是稳定成长而非高弹性成长。",
        "候选中RECON_QUART_NP_YOY的最新IC仅0.0063，建议作为辅助而非核心权重。",
        "SUE、预测FY1/FY2和加速度类成长因子近20日IC或回撤表现较弱，且部分同族因子高度重复，暂不建议堆叠。"
      ],
      "style_tilt_suggestion": 0.05,
      "view": "弱正向稳定成长，不建议激进押注CNE5成长暴露；本期更适合用盈利和营收增速稳定性表达防御型成长。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-07-31/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack.factor_summaries为空，未提供截至2024-07-30的单因子IC、分组收益或近期有效性摘要。",
        "resource_manifest中EXPECTED_DIVIDEND_YIELD、RECON_BP、RECON_CASH_VAL、RECON_DIV_YIELD_TTM、RECON_EPTTM等价值因子max_observed_date早于2024-07-30，未纳入主推荐。",
        "VALUE_BLEND在resource_manifest中的validation_status为空，建议经理层若执行硬门控则把其权重按比例转给EP_LOG_OLS_RESID、BP_LOG_OLS_RESID和DIVIDEND_RATE。",
        "行业状态只给出中信一级行业代码，缺行业中文映射，无法在本意见中细化价值暴露的行业归因。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-07-30，rebalance_date为2024-07-31，factor_count为186。",
        "factor_pool显示requested_factor_count=186、available_score_count=186、missing_or_failed_score_count=0，其中value类因子30个。",
        "CSI800 PB_LF为1.1525，5年分位2.15%；PB_TTM为1.1949，5年分位3.05%；PE_TTM为12.4920，5年分位10.07%。",
        "CSI800股息率TTM为2.7667%，5年分位99.50%；PE倒数为8.0051%。",
        "10年无风险利率为2.1480%，5年分位0.08%；Fed spread为5.8571%。"
      ],
      "factor_weight_suggestion": {
        "BP_LOG_OLS_RESID": 0.16,
        "BP_MRQ_PCT_1Y": 0.1,
        "CFP_LOG_OLS_RESID": 0.1,
        "DIVIDEND_RATE": 0.18,
        "EP_LOG_OLS_RESID": 0.16,
        "EP_TTM_PCT_1Y": 0.1,
        "VALUE_BLEND": 0.2
      },
      "preferred_factors": [
        "VALUE_BLEND",
        "DIVIDEND_RATE",
        "EP_LOG_OLS_RESID",
        "BP_LOG_OLS_RESID",
        "CFP_LOG_OLS_RESID",
        "EP_TTM_PCT_1Y",
        "BP_MRQ_PCT_1Y"
      ],
      "researcher": "value",
      "risk_notes": [
        "CSI800截至2024-07-30的20日收益-3.48%、60日收益-9.74%，低估值可能继续承压。",
        "换手中位数2年分位25.57%，市场风险偏好偏弱，价值仓位不宜过度集中。",
        "CNE5 beta截面均值1年分位94.24%，组合层面需要约束高beta暴露以控制回撤。",
        "全池最高相关因子对存在1.0相关，价值内部应避免DIV_RATIO/DIV_RATIO2等重复因子堆叠。"
      ],
      "style_tilt_suggestion": 0.35,
      "view": "本期估值安全边际很强，低利率与高股息分位支持价值正倾斜；但市场20日和60日收益为负、换手低，建议采用中等偏正价值暴露，优先盈利收益率、账面市值比、股息率和现金流估值，避免单一PB/PE重复押注。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-07-31/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "feature_pack显示analysis_ic_missing_count=1，MOMENTUM_TURNOVER的analysis.ic_series状态为empty_before_asof，本建议未使用该因子。",
        "feature_pack仅提供整体相关性摘要和top_abs_corr_pairs，未提供候选因子之间完整pairwise相关矩阵；同簇相关性需执行层再约束。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-07-30，rebalance_date=2024-07-31，available_score_count=186，missing_or_failed_score_count=0。",
        "中证800近20日收益为-3.4762%，近60日收益为-9.7420%；近20日波动率为12.8959%，近60日波动率为11.1013%。",
        "估值状态：pb_lf=1.1525，5年分位2.15%；pe_ttm=12.4920，5年分位10.07%；dividend_yield_ttm=2.7667%，5年分位99.50%。",
        "FED模型：equity_earnings_yield=8.0051%，rf_latest=2.1480%，fed_spread=5.8571%，rf_percentile_5y=0.0801%。",
        "换手状态：CSI800最新横截面月换手中位数0.7339，2年分位25.57%，处低活跃环境。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.06,
        "EP_TTM": 0.1,
        "MAX_TURN5DRANK_OVER20D": 0.18,
        "RECON_QUART_EP": 0.17,
        "STD_12M": 0.12,
        "STD_2M": 0.22,
        "TURNOVER_1M": 0.15
      },
      "preferred_factors": [
        "STD_2M",
        "MAX_TURN5DRANK_OVER20D",
        "TURNOVER_1M",
        "RECON_QUART_EP",
        "STD_12M",
        "EP_TTM",
        "ABCM_V3_SHORT"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "该配置叠加低波、低beta、低换手和价值/盈利收益率暴露，若8月风险偏好快速修复或小盘反弹，large_cap相对收益可能短期回撤。",
        "STD_2M与STD_12M同属波动率簇，TURNOVER_1M与MAX_TURN5DRANK_OVER20D同属流动性簇，执行层应约束同簇总权重，避免单一风格过度集中。",
        "RECON_QUART_EP使用的最新因子观测日为2024-06-28，属于财务/重构类滞后信息，不应视作2024年7月新增财报信息。",
        "ABCM_V3_SHORT为第三方score-only标准因子，仅给小权重；执行层需保留来源约束和漂移监控。",
        "目标最大回撤10%下，不建议把size暴露推到极端；本建议为中等正向size tilt，而非单边大盘满配。"
      ],
      "style_tilt_suggestion": 0.3,
      "view": "本期建议对大盘风格保持中等偏多。2024-07-30可见信息显示中证800近20日和60日仍处下跌，换手低位，估值和股息率处历史极端便宜区间，10年无风险利率处5年低分位；大盘配置应以正向CNE5 size、低beta、低波动、低换手和盈利收益率为主，不建议追小盘高弹性。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-07-31/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "CFP_LOG_OLS_RESID最新截面latest_non_null为463/800，覆盖率不足，缺失股票不应临时替代。",
        "SM_MKT_CAP、AMOUNT_1M、TURNOVER_2M、NP_TTM_YOY_STB_2Y最新截面分别为797/800、799/800、799/800、797/800，组合层需处理少量缺失。",
        "feature_pack仅提供行业代码和行业收益摘要，未提供行业内小盘分组收益或行业中文映射，本意见不做行业内小盘替代判断。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-07-30，resource_manifest中所选因子cache的max_observed_date均为2024-07-30。",
        "CNE5 size截面均值为-0.0789，处于1年10.70%分位；benchmark_weighted_mean为0.5604，基准仍偏大盘。",
        "估值状态偏低：pb_lf处于5年2.15%分位，pb_ttm处于5年3.05%分位，pe_ttm处于5年10.07%分位；dividend_yield_ttm处于5年99.50%分位。",
        "fed_model显示equity_earnings_yield为0.0801，rf_latest_decimal为0.0215，fed_spread为0.0586。",
        "MAX_TURN5DRANK_OVER20D近20/60/120日IC均值为0.2226/0.1626/0.1236，group_top_relative_drawdown为-0.0045/-0.0159/-0.0480。"
      ],
      "factor_weight_suggestion": {
        "AMOUNT_1M": 0.22,
        "CFP_LOG_OLS_RESID": 0.17,
        "MAX_TURN5DRANK_OVER20D": 0.22,
        "NP_TTM_YOY_STB_2Y": 0.2,
        "SM_MKT_CAP": 0.05,
        "TURNOVER_2M": 0.14
      },
      "preferred_factors": [
        "MAX_TURN5DRANK_OVER20D",
        "TURNOVER_2M",
        "AMOUNT_1M",
        "CFP_LOG_OLS_RESID",
        "NP_TTM_YOY_STB_2Y",
        "SM_MKT_CAP"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "纯小市值因子SM_MKT_CAP近60日IC均值为-0.1665、近120日IC均值为-0.1052，group_top_relative_drawdown为-0.3579，不支持重仓暴露。",
        "AMOUNT_1M提供较强小盘方向暴露，CNE5 size相关为-0.5352，但近60日和120日IC均值为负，只适合战术权重。",
        "换手类因子近期有效且回撤较小，但CNE5 size相关为正，不能被视为纯小盘暴露，需要与AMOUNT_1M和SM_MKT_CAP配平。",
        "中证800近20日收益-3.4762%、近60日收益-9.7420%，且成交中位数处于2年25.57%分位，小盘暴露应控制在温和负值。"
      ],
      "style_tilt_suggestion": -0.08,
      "view": "本期小盘不宜激进加仓，建议做温和小盘倾斜：用低成交额/现金流估值因子提供负CNE5 size暴露，用换手强势与盈利稳定性过滤流动性和质量风险；style_tilt_suggestion为CNE5 size暴露目标，负值代表偏小盘。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-07-31/executed/00_initial_small_cap.json",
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
