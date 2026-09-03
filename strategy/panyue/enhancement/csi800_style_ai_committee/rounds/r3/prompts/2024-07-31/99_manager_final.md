你是 AQH AI 委员会策略流程中的 manager。

会议阶段: manager_final_decision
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

请读取所有研究员初始意见和圆桌发言。若运行器没有自动提供, 将结构化 transcript 摘要粘贴在下面占位符:
{{COMMITTEE_TRANSCRIPT_JSON}}

manager 决策要求:
- factor_weights 只允许包含 feature pack 中存在的标准因子代码。
- factor_weights 建议归一化到绝对值和或多头配置和为 1; 若决定失败, status 写 decision_failed。
- 必须说明 rejected_factors 和 data_gaps; 不得把缺数据当成已验证信号。
- 输出必须能被 committee_run.py 的 raw_response schema 接收。

最终 JSON contract:
{
  "agent_roster": {
    "manager": "manager",
    "researchers": [
      "growth",
      "value",
      "large_cap",
      "small_cap"
    ]
  },
  "asof_date": "YYYY-MM-DD",
  "factor_weights": {
    "FACTOR_CODE": 0.0
  },
  "feature_pack_hash": "sha256 from feature pack",
  "initial_opinions": [
    {
      "evidence": [
        "observable facts from allowed resources"
      ],
      "factor_weight_suggestion": {
        "FACTOR_CODE": 0.0
      },
      "preferred_factors": [
        "FACTOR_CODE"
      ],
      "researcher": "growth|value|large_cap|small_cap",
      "risk_notes": [
        "risk"
      ],
      "view": "short thesis"
    }
  ],
  "manager_decision": {
    "confidence": 0.0,
    "rationale": "manager summary",
    "rejected_factors": [
      {
        "factor": "FACTOR_CODE",
        "reason": "reason"
      }
    ],
    "selected_factors": [
      "FACTOR_CODE"
    ],
    "status": "ok|decision_failed",
    "style_tilts": {
      "growth": 0.0,
      "large_cap": 0.0,
      "small_cap": 0.0,
      "value": 0.0
    }
  },
  "portfolio_constraints": {
    "benchmark": "000906.XSHG",
    "fully_invested": true,
    "long_only": true
  },
  "rebalance_date": "YYYY-MM-DD",
  "risk_budget": {
    "max_drawdown_target": 0.1,
    "target_excess_return_annual": 0.1,
    "tracking_error_target": null
  },
  "rounds": [
    {
      "round": 1,
      "speeches": [
        {
          "argument": "argument",
          "critiques": [
            {
              "point": "critique",
              "target": "other researcher"
            }
          ],
          "defense": "why this style should keep or reduce risk budget",
          "researcher": "growth|value|large_cap|small_cap"
        }
      ]
    }
  ]
}
