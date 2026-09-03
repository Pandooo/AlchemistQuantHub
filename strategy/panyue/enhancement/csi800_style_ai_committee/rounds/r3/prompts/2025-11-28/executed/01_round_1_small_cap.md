你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
会议问题: 请基于2025-11-27之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2025-11-28月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2025-11-27",
  "factor_count": 186,
  "feature_pack_hash": "f67a6ca17126cb94f006620dc648a3a3c969696f14c312e3e0f7a44fe06979bf",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-11-28.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2025-11-28",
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
  "resource_manifest_hash": "e5698c4e28e170e35f1c920d30ac3bf30f50e8d4b725a00f8bf4321bd688ba1d",
  "resource_manifest_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2025-11-28.json",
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
        "factor_pool中analysis_ic_missing_count为2。",
        "OP_TTM_YOY在feature_pack中latest_non_null为0，虽然IC序列可见，但本期不用于配置。",
        "RECON_QUART_NP_YOY和RECON_DELTA_ROE的last_observed_date为2025-10-31，低于asof_date 2025-11-27，作为可见但偏滞后的季频信息处理。",
        "feature_pack只提供factor_correlation_snapshot摘要和top_abs_corr_pairs，未提供全量候选因子两两相关矩阵。"
      ],
      "evidence": [
        "feature_pack asof_date为2025-11-27，rebalance_date为2025-11-28，可用标准因子得分为186/186。",
        "成长类因子共49个，factor_pool missing_or_failed_score_count为0。",
        "fed_model显示equity_earnings_yield为0.0637，10年无风险利率为0.0185，fed_spread为0.0452。",
        "turnover中位数两年分位为0.6887，最新CSI800截面月换手中位数为1.1809。",
        "NP_G_LOG_OLS_RESID的20日/60日/120日IC均值为0.1143/0.0586/0.0288，20日/60日group_top_relative_drawdown均为-0.0940。"
      ],
      "factor_weight_suggestion": {
        "NP_G_LOG_OLS_RESID": 0.2,
        "NP_Q_STDADJ_ACCELERATION": 0.15,
        "NP_TTM_YOY": 0.13,
        "RECON_DELTA_ROE": 0.05,
        "RECON_QUART_NP_YOY": 0.18,
        "ROE_TTM_YOY": 0.1,
        "SUE": 0.07,
        "UEPERC": 0.12
      },
      "preferred_factors": [
        "NP_G_LOG_OLS_RESID",
        "RECON_QUART_NP_YOY",
        "NP_Q_STDADJ_ACCELERATION",
        "NP_TTM_YOY",
        "UEPERC",
        "ROE_TTM_YOY",
        "SUE",
        "RECON_DELTA_ROE"
      ],
      "researcher": "growth",
      "risk_notes": [
        "中证800近20日收益为-4.6001%，而120日收益为17.8526%，成长因子不宜用高追涨权重表达。",
        "pe_ttm五年分位为0.8556，总市值五年分位为0.9761，估值和市值水位偏高，成长暴露需要由盈利兑现类因子约束。",
        "CNE5 growth截面均值一年分位仅0.1639，但基准加权growth均值0.2315高于截面均值0.0523，指数本身已有成长倾斜，建议只小幅加码。",
        "SUE和UEPERC近20日IC较强，但SUE的60日和120日均值较弱，且相对回撤达到-0.2753/-0.3187，需限制单因子权重。",
        "ROE_PROTECTOR近20日IC均值0.2185很强，但group_top_relative_drawdown在20日和60日窗口均为-0.5393，不纳入主推荐权重。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "成长风格建议小幅正倾斜，优先使用盈利增长残差、净利润同比、盈利加速和预期外盈利类因子；不追高纯高 beta 成长暴露，避免把本期回撤目标押在单一成长风格上。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-11-28/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "factor_pool显示analysis_ic_missing_count=2。",
        "VALUE_BLEND latest_non_null=0且style_exposure为空，不能作为本期价值综合因子使用。",
        "KLINE_CSP_PROXY latest_non_null=0且style_exposure为空，不能作为本期价值辅助因子使用。",
        "RECON_DIV_YIELD_TTM缺少analysis IC和drawdown窗口指标，本期不临时替代为股息率增强信号。"
      ],
      "evidence": [
        "feature_pack asof_date=2025-11-27，rebalance_date=2025-11-28，available_score_count=186，missing_or_failed_score_count=0。",
        "CNE5 value_btop横截面均值1年分位为0.8770，earnings_yield横截面均值1年分位为0.8238，growth为0.1639，size为0.0533。",
        "FED model显示equity_earnings_yield=0.0637，rf_latest=0.0185，fed_spread=0.0452，rf_percentile_5y=0.1761。",
        "指数PE_TTM=15.6989，5年分位0.8556；PB_LF 5年分位0.6964；股息率TTM=0.02236，5年分位0.4835。",
        "中证800基准20日收益=-0.0460，60日收益=0.0250，120日收益=0.1785；20日波动率=0.1545。"
      ],
      "factor_weight_suggestion": {
        "DIVIDEND_RATE": 0.12,
        "RECON_EPTTM_ZSCORE": 0.18,
        "RECON_PB_ROE": 0.24,
        "RECON_QUART_EP": 0.16,
        "RECON_QUART_SP": 0.12,
        "SP_LOG_OLS_RESID": 0.18
      },
      "preferred_factors": [
        "RECON_PB_ROE",
        "SP_LOG_OLS_RESID",
        "RECON_EPTTM_ZSCORE",
        "RECON_QUART_EP",
        "RECON_QUART_SP",
        "DIVIDEND_RATE"
      ],
      "researcher": "value",
      "risk_notes": [
        "纯BP类因子近期20日IC为负且回撤偏大，BP_MRQ、BP_LOG_OLS_RESID、PB_ROE不建议作为主仓位。",
        "EP_TTM和EP_OLS_TTM近期IC强，但20日至60日top相对回撤超过10%，与最大回撤10%目标冲突，建议用重构EP替代。",
        "价值组合整体带明显负beta暴露，若12月市场重新转向高beta成长，可能相对跑输。",
        "中证800近20日收益为-4.60%，换手中位数2年分位为68.87%，高交易活跃环境下估值反转可能放大短期波动。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "本期价值风格中等偏多。FED spread为正且无风险利率处于5年低分位，价值/盈利收益率风格暴露处在1年高分位，但指数PE处于5年高分位、近20日基准回撤且换手偏高，因此建议用低beta、盈利收益率、重构估值和股息防守组合，不追纯BP或高回撤EP。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-11-28/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "RECON_EPTTM_ZSCORE、RECON_QUART_NP_YOY、RECON_PB_ROE、RECON_QUART_ROE 的 factor_cache max_observed_date 为2025-10-31，晚于此日期的信息未在本期资源中出现。",
        "factor_pool.analysis_ic_missing_count=2；MOMENTUM_TURNOVER 为 empty_before_asof，RECON_DIV_YIELD_TTM 为 missing，均未纳入建议。",
        "resource_manifest_summary 中给出的 resource_manifest_hash 与文件内 resource_manifest_hash/文件SHA256口径不一致，需在决策记录中保留该一致性缺口。"
      ],
      "evidence": [
        "feature_pack asof_date=2025-11-27，rebalance_date=2025-11-28；resource_manifest 包含 factor_cache=186、factor_standard=186、matrix=19。",
        "CNE5 size proxy 定义为 positive CNE5 size exposure；本期 size 基准加权均值为0.6448，横截面均值为0.0118，1年分位为0.0533。",
        "FED model: equity_earnings_yield=0.0637，10年无风险利率=0.0185，fed_spread=0.0452，无风险利率5年分位=0.1761。",
        "市场换手: CSI800 成分股月换手率中位数为1.1809，2年分位为0.6887。",
        "OP_Q: size=0.3460，beta=-0.1990，IC20=0.0280，IC60=0.1096，20日/60日top相对回撤=-0.0653/-0.0894。"
      ],
      "factor_weight_suggestion": {
        "OP_Q": 0.22,
        "RECON_EPTTM_ZSCORE": 0.18,
        "RECON_PB_ROE": 0.14,
        "RECON_QUART_NP_YOY": 0.16,
        "RECON_QUART_ROE": 0.12,
        "RNN_MS_UNI": 0.18
      },
      "preferred_factors": [
        "OP_Q",
        "RNN_MS_UNI",
        "RECON_EPTTM_ZSCORE",
        "RECON_QUART_NP_YOY",
        "RECON_PB_ROE",
        "RECON_QUART_ROE"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "基准近20日收益为-4.60%，近20日年化波动为15.45%，不宜用高 beta 或短期强动量激进放大风险。",
        "中证800 PE_TTM 5年分位为0.856，PB_LF 5年分位为0.696，估值不低，大盘暴露应配合盈利和估值保护。",
        "ROE_TTM、LONG_MOMENTUM、EP_TTM 等高IC候选近20/60日组合回撤超过10%，本期未作为大盘主推。"
      ],
      "style_tilt_suggestion": 0.18,
      "view": "本期建议温和偏大盘，采用正向 CNE5 size 暴露，但不做纯市值或高 beta 押注；以大盘盈利规模、低 beta、盈利质量和估值保护组合承担目标年化相对收益10%/最大回撤10%的约束。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-11-28/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "response": {
      "data_gaps": [
        "analysis_ic_missing_count=2：MOMENTUM_TURNOVER 为 empty_before_asof，RECON_DIV_YIELD_TTM 为 missing，本建议未使用。",
        "resource_manifest 中有18个 factor_cache 最新观测停在 2025-10-31，包括部分 RECON_*、EXPECTED_DIVIDEND_YIELD、VOL_1Y_STD、COMPOSITE_CSP；本建议未选用这些滞后一月候选。"
      ],
      "evidence": [
        "feature_pack asof_date=2025-11-27，factor_summaries 数量为186，factor_pool available_score_count=186，missing_or_failed_score_count=0。",
        "CNE5 size 最新横截面均值为0.0118，一年分位为0.0533，benchmark_weighted_mean 为0.6448。",
        "中证800截至2025-11-27的20/60/120日收益分别为 -4.60%、2.50%、17.85%，20日波动率为15.45%。",
        "换手率中位数最新为1.1809，两年分位为0.6887，低于20日均值1.2883和60日均值1.4500。",
        "FED模型中 earnings_yield=0.0637，10年无风险利率=0.0185，fed_spread=0.0452，无风险利率5年分位=0.1761。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.04,
        "AMOUNT_MONTHEND": 0.12,
        "EP_LOG_OLS_RESID": 0.12,
        "REVERSE_1M_NONLIMIT": 0.16,
        "REVERSE_2M_NONOPENLIMIT": 0.18,
        "SM_MKT_CAP": 0.18,
        "SP_LOG_OLS_RESID": 0.06,
        "UMR_6M": 0.14
      },
      "preferred_factors": [
        "SM_MKT_CAP",
        "REVERSE_2M_NONOPENLIMIT",
        "REVERSE_1M_NONLIMIT",
        "UMR_6M",
        "AMOUNT_MONTHEND",
        "EP_LOG_OLS_RESID",
        "SP_LOG_OLS_RESID",
        "ABCM_V3_SHORT"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "style_tilt_suggestion 为 CNE5 size 暴露方向，负值表示小盘倾斜；本期只建议轻度负向暴露。",
        "SM_MKT_CAP 近20日 IC 为 -0.0618，直接小盘因子短期逆风，不宜单因子高配。",
        "HOLDER_NUMBER 近20日 IC 为 0.0816，但20日和60日 group_top_relative_drawdown 均为 -35.0%，不纳入本期小盘配置。",
        "EP_LOG_OLS_RESID 覆盖 713/800，60日 group_top_relative_drawdown 为 -11.16%，权重需受控。",
        "REVERSE_1M_NONLIMIT 的 beta 暴露为 0.4390，若组合层需要压低 beta，应优先削减该因子权重。"
      ],
      "style_tilt_suggestion": -0.18,
      "view": "本期建议小盘轻度超配，CNE5 size 暴露建议取负但不要激进。直接小市值因子短期 IC 走弱，适合用反转、风险调整动量和估值残差做小盘 sleeve 的收益来源与回撤缓冲。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-11-28/executed/00_initial_small_cap.json",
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
