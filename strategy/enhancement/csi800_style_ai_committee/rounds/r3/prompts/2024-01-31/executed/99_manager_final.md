你是 AQH AI 委员会策略流程中的 manager。

会议阶段: manager_final_decision
会议问题: 请基于2024-01-30之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-01-31月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 允许读取下方 resource_manifest 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-01-30",
  "factor_count": 186,
  "feature_pack_hash": "b833ae15796060111bb26a22564b797a058663c2b95c0212d8b479ef0068182d",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-01-31.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-01-31",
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

resource_manifest:
{
  "asof_date": "2024-01-30",
  "feature_pack_hash": "b833ae15796060111bb26a22564b797a058663c2b95c0212d8b479ef0068182d",
  "feature_pack_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-01-31.json",
  "rebalance_date": "2024-01-31",
  "resource_manifest_hash": "082fa5cdc488d14c9ebe4609da9fdee7f97985600256eff7d3d3436c8811d773",
  "resources": [
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "a5e75b4407b8705814e965c35d9eba50a27b3562cf2270df0526670acada55cb",
      "metadata_md": ".data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.md",
      "name": "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight",
      "role": "benchmark_weight",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "bfd62865e8af7ab2b7f0f5b18ffae6da84f07daa0c0a865be739d05c0c5921be",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_beta.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_beta",
      "role": "beta",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "daec5daedd7fae04198c4cd07c521a8cfb8f062824949637b020441bca919ce2",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm",
      "role": "dividend_yield_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "7088b55a53144d83b90579ed87ac01f8b6097d3af2ea3fe6272b0190f3726634",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_earnyild.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
      "role": "earnings_yield",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "b5bf974b3a2274ee3cf2746e2c51f306aa89faec953301eacd8201eef9f35d36",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_free_circulation_market_value.md",
      "name": "ricequant_cn_eq_index_indicator_1d_free_circulation_market_value",
      "role": "free_circulation_market_value",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "3c5e5f9cd91d43a3737c160b8193b659bdbbfe4578ca6c20a02b165cd85a434f",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_growth",
      "role": "growth",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "afc3010f5c6a45643e8aa5a8c7ab280f00729b888067f0e2e947bc1fbcbdf71d",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_quote_1d_close.md",
      "name": "ricequant_cn_eq_index_quote_1d_close",
      "role": "index_close",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "b3cb7db0bba75fb4163641f34f16581be594b113254cad1838ee4ac711630fa4",
      "metadata_md": ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.md",
      "name": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
      "role": "industry_zx1",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "0da951c988bbf725aae40b5488d261a1a83496ff82b03fd4d511d0221d78e3e1",
      "metadata_md": ".data/matrix/wind_cn_eq_stock_market_1d_wanda_return.md",
      "name": "wind_cn_eq_stock_market_1d_wanda_return",
      "role": "market_wanda_return",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "13c175de3726c8301807cca0338a9326c5631f6474097c184c554f7c0c01561e",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pb_lf.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pb_lf",
      "role": "pb_lf",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "8808d1af39201bbc9e42b1cf060b2cde7cb5359e54f4d6c89352979c652283da",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pb_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pb_ttm",
      "role": "pb_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "7cd67d00b7f78a95b53e9e1f2100c1c855d7806a28479fb626c5bf6850c10f9f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pe_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pe_ttm",
      "role": "pe_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "3b3ff95298adc3d43b887ab8a9f423301c66dd808a712a5655b05b0ad3aa1834",
      "metadata_md": ".data/matrix/gild_cn_fi_rate_1d_yield_rate.md",
      "name": "gild_cn_fi_rate_1d_yield_rate",
      "role": "rf_yield_curve",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "4bc9a382589988c1057ea1e8d97507b335d274f546e9f48a19ab4ec07081eed8",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_size",
      "role": "size",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "81739a1f10704b9a7ca0699b65df62136514f766a5dd95a4770ae25a73d3a63f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md",
      "name": "ricequant_cn_eq_stock_quote_1d_close",
      "role": "stock_close",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "0177cf3eafa3d15b839371ca1a77a42ae97f759ce584f2334ed4af01bd2c3aa8",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_total_market_value.md",
      "name": "ricequant_cn_eq_index_indicator_1d_total_market_value",
      "role": "total_market_value",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "f7139cfdac3ab9d4530026de7d674f598a62d6b3eb98bdb80a21a32e8e8a4b7f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.md",
      "name": "ricequant_cn_eq_stock_turnover_1d_month",
      "role": "turnover_month",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "bb5499ab9edf47621bde0fd12028035cafa3451e0e463fdfd6f14184f5bcb466",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md",
      "name": "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
      "role": "universe",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-01-30",
      "metadata_hash": "88f3ec87976cc430498a8364a7385feb220e75bc366955d44fb38c041cf28f01",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_btop.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_btop",
      "role": "value_btop",
      "source_type": "matrix"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ABCM_V3_LONG",
      "source_path": "factor/standard/other/abcm_v3_long/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/abcm_v3_long/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ABCM_V3_LONG",
      "path": ".data/cache/factor/other/abcm_v3_long/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ABCM_V3_SHORT",
      "source_path": "factor/standard/other/abcm_v3_short/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/abcm_v3_short/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ABCM_V3_SHORT",
      "path": ".data/cache/factor/other/abcm_v3_short/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ADVOOPER",
      "source_path": "factor/standard/profit/advooper/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/advooper/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ADVOOPER",
      "path": ".data/cache/factor/profit/advooper/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "AMOUNT_1M",
      "source_path": "factor/standard/liquidity/amount_1m/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/amount_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "AMOUNT_1M",
      "path": ".data/cache/factor/liquidity/amount_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "AMOUNT_MONTHEND",
      "source_path": "factor/standard/liquidity/amount_monthend/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/amount_monthend/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "AMOUNT_MONTHEND",
      "path": ".data/cache/factor/liquidity/amount_monthend/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "sentiment",
      "lifecycle_state": "registered",
      "name": "AOG",
      "source_path": "factor/standard/sentiment/aog/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/sentiment/aog/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "AOG",
      "path": ".data/cache/factor/sentiment/aog/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ATR_12M",
      "source_path": "factor/standard/other/atr_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/atr_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ATR_12M",
      "path": ".data/cache/factor/other/atr_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ATR_1M",
      "source_path": "factor/standard/other/atr_1m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/atr_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ATR_1M",
      "path": ".data/cache/factor/other/atr_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ATR_2M",
      "source_path": "factor/standard/other/atr_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/atr_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ATR_2M",
      "path": ".data/cache/factor/other/atr_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ATR_3M",
      "source_path": "factor/standard/other/atr_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/atr_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ATR_3M",
      "path": ".data/cache/factor/other/atr_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "ATR_6M",
      "source_path": "factor/standard/other/atr_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/atr_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ATR_6M",
      "path": ".data/cache/factor/other/atr_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "BP_LOG_OLS_RESID",
      "source_path": "factor/standard/value/bp_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/bp_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "BP_LOG_OLS_RESID",
      "path": ".data/cache/factor/value/bp_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "BP_MRQ",
      "source_path": "factor/standard/value/bp_mrq/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/bp_mrq/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "BP_MRQ",
      "path": ".data/cache/factor/value/bp_mrq/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "BP_MRQ_PCT_1Y",
      "source_path": "factor/standard/value/bp_mrq_pct_1y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/bp_mrq_pct_1y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "BP_MRQ_PCT_1Y",
      "path": ".data/cache/factor/value/bp_mrq_pct_1y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "CASH_EQUI",
      "source_path": "factor/standard/profit/cash_equi/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/cash_equi/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "CASH_EQUI",
      "path": ".data/cache/factor/profit/cash_equi/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "CASH_OF_NP_TTM",
      "source_path": "factor/standard/profit/cash_of_np_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/cash_of_np_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "CASH_OF_NP_TTM",
      "path": ".data/cache/factor/profit/cash_of_np_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "CFP_LOG_OLS_RESID",
      "source_path": "factor/standard/value/cfp_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/cfp_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "CFP_LOG_OLS_RESID",
      "path": ".data/cache/factor/value/cfp_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "CMC",
      "source_path": "factor/standard/momentum/cmc/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/cmc/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "CMC",
      "path": ".data/cache/factor/momentum/cmc/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "COMPOSITE_CSP",
      "source_path": "factor/standard/other/composite_csp/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/composite_csp/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "COMPOSITE_CSP",
      "path": ".data/cache/factor/other/composite_csp/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "sentiment",
      "lifecycle_state": "registered",
      "name": "CON_FORECAST_NP_3MCHG",
      "source_path": "factor/standard/sentiment/con_forecast_np_3mchg/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/sentiment/con_forecast_np_3mchg/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "CON_FORECAST_NP_3MCHG",
      "path": ".data/cache/factor/sentiment/con_forecast_np_3mchg/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "DIVIDEND_RATE",
      "source_path": "factor/standard/value/dividend_rate/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/dividend_rate/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "DIVIDEND_RATE",
      "path": ".data/cache/factor/value/dividend_rate/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "DIV_RATIO",
      "source_path": "factor/standard/value/div_ratio/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/div_ratio/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "DIV_RATIO",
      "path": ".data/cache/factor/value/div_ratio/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "DIV_RATIO2",
      "source_path": "factor/standard/value/div_ratio2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/div_ratio2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "DIV_RATIO2",
      "path": ".data/cache/factor/value/div_ratio2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_ACCELERATION",
      "source_path": "factor/standard/growth/eps_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_ACCELERATION",
      "path": ".data/cache/factor/growth/eps_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_ACCELERATION2",
      "source_path": "factor/standard/growth/eps_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_ACCELERATION2",
      "path": ".data/cache/factor/growth/eps_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_ACCELERATION3",
      "source_path": "factor/standard/growth/eps_acceleration3/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_acceleration3/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_ACCELERATION3",
      "path": ".data/cache/factor/growth/eps_acceleration3/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_TTM_ACCELERATION",
      "source_path": "factor/standard/growth/eps_ttm_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_ttm_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_TTM_ACCELERATION",
      "path": ".data/cache/factor/growth/eps_ttm_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_TTM_ACCELERATION2",
      "source_path": "factor/standard/growth/eps_ttm_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_ttm_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_TTM_ACCELERATION2",
      "path": ".data/cache/factor/growth/eps_ttm_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "EPS_TTM_ACCELERATION3",
      "source_path": "factor/standard/growth/eps_ttm_acceleration3/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/eps_ttm_acceleration3/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EPS_TTM_ACCELERATION3",
      "path": ".data/cache/factor/growth/eps_ttm_acceleration3/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "EP_LOG_OLS_RESID",
      "source_path": "factor/standard/value/ep_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/ep_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EP_LOG_OLS_RESID",
      "path": ".data/cache/factor/value/ep_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "EP_OLS_TTM",
      "source_path": "factor/standard/value/ep_ols_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/ep_ols_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EP_OLS_TTM",
      "path": ".data/cache/factor/value/ep_ols_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "EP_TTM",
      "source_path": "factor/standard/value/ep_ttm/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/ep_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EP_TTM",
      "path": ".data/cache/factor/value/ep_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "EP_TTM_PCT_1Y",
      "source_path": "factor/standard/value/ep_ttm_pct_1y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/ep_ttm_pct_1y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "EP_TTM_PCT_1Y",
      "path": ".data/cache/factor/value/ep_ttm_pct_1y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "EXPECTED_DIVIDEND_YIELD",
      "source_path": "factor/standard/value/expected_dividend_yield/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/expected_dividend_yield/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "EXPECTED_DIVIDEND_YIELD",
      "path": ".data/cache/factor/value/expected_dividend_yield/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "FIX_CONST_IN_PROG",
      "source_path": "factor/standard/profit/fix_const_in_prog/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/fix_const_in_prog/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FIX_CONST_IN_PROG",
      "path": ".data/cache/factor/profit/fix_const_in_prog/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_NP_YOY_FY1",
      "source_path": "factor/standard/growth/forecast_np_yoy_fy1/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_np_yoy_fy1/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_NP_YOY_FY1",
      "path": ".data/cache/factor/growth/forecast_np_yoy_fy1/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_NP_YOY_FY1_WIND",
      "source_path": "factor/standard/growth/forecast_np_yoy_fy1_wind/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_np_yoy_fy1_wind/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_NP_YOY_FY1_WIND",
      "path": ".data/cache/factor/growth/forecast_np_yoy_fy1_wind/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_NP_YOY_FY2",
      "source_path": "factor/standard/growth/forecast_np_yoy_fy2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_np_yoy_fy2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_NP_YOY_FY2",
      "path": ".data/cache/factor/growth/forecast_np_yoy_fy2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_NP_YOY_FY2_WIND",
      "source_path": "factor/standard/growth/forecast_np_yoy_fy2_wind/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_np_yoy_fy2_wind/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_NP_YOY_FY2_WIND",
      "path": ".data/cache/factor/growth/forecast_np_yoy_fy2_wind/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_OP_YOY_FY1",
      "source_path": "factor/standard/growth/forecast_op_yoy_fy1/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_op_yoy_fy1/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_OP_YOY_FY1",
      "path": ".data/cache/factor/growth/forecast_op_yoy_fy1/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_OP_YOY_FY1_WIND",
      "source_path": "factor/standard/growth/forecast_op_yoy_fy1_wind/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_op_yoy_fy1_wind/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_OP_YOY_FY1_WIND",
      "path": ".data/cache/factor/growth/forecast_op_yoy_fy1_wind/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_OP_YOY_FY2",
      "source_path": "factor/standard/growth/forecast_op_yoy_fy2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_op_yoy_fy2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_OP_YOY_FY2",
      "path": ".data/cache/factor/growth/forecast_op_yoy_fy2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "FORECAST_OP_YOY_FY2_WIND",
      "source_path": "factor/standard/growth/forecast_op_yoy_fy2_wind/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/forecast_op_yoy_fy2_wind/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FORECAST_OP_YOY_FY2_WIND",
      "path": ".data/cache/factor/growth/forecast_op_yoy_fy2_wind/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "FUND_MKTCAP_CHG",
      "source_path": "factor/standard/momentum/fund_mktcap_chg/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/fund_mktcap_chg/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "FUND_MKTCAP_CHG",
      "path": ".data/cache/factor/momentum/fund_mktcap_chg/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "GPM_Q",
      "source_path": "factor/standard/profit/gpm_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/gpm_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "GPM_Q",
      "path": ".data/cache/factor/profit/gpm_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "GPM_TTM",
      "source_path": "factor/standard/profit/gpm_ttm/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/gpm_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "GPM_TTM",
      "path": ".data/cache/factor/profit/gpm_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "HOLDER_NUMBER",
      "source_path": "factor/standard/size/holder_number/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/holder_number/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "HOLDER_NUMBER",
      "path": ".data/cache/factor/size/holder_number/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "HOLDER_NUMBER_INCREASE",
      "source_path": "factor/standard/size/holder_number_increase/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/holder_number_increase/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "HOLDER_NUMBER_INCREASE",
      "path": ".data/cache/factor/size/holder_number_increase/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "HOLDER_NUMBER_INCREASE_QS",
      "source_path": "factor/standard/size/holder_number_increase_qs/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/holder_number_increase_qs/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "HOLDER_NUMBER_INCREASE_QS",
      "path": ".data/cache/factor/size/holder_number_increase_qs/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "HOLDER_NUMBER_QOQ",
      "source_path": "factor/standard/size/holder_number_qoq/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/holder_number_qoq/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "HOLDER_NUMBER_QOQ",
      "path": ".data/cache/factor/size/holder_number_qoq/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "HOLDER_NUMBER_YOY",
      "source_path": "factor/standard/size/holder_number_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/holder_number_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "HOLDER_NUMBER_YOY",
      "path": ".data/cache/factor/size/holder_number_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "ICM",
      "source_path": "factor/standard/momentum/icm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/icm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ICM",
      "path": ".data/cache/factor/momentum/icm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "ICR",
      "source_path": "factor/standard/momentum/icr/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/icr/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ICR",
      "path": ".data/cache/factor/momentum/icr/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "IDOA",
      "source_path": "factor/standard/profit/idoa/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/idoa/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "IDOA",
      "path": ".data/cache/factor/profit/idoa/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "INV",
      "source_path": "factor/standard/profit/inv/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/inv/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "INV",
      "path": ".data/cache/factor/profit/inv/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "KLINE_CSP_PROXY",
      "source_path": "factor/standard/value/kline_csp_proxy/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/kline_csp_proxy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "KLINE_CSP_PROXY",
      "path": ".data/cache/factor/value/kline_csp_proxy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "KURAMOTO_SYNC_COS",
      "source_path": "factor/standard/other/kuramoto_sync_cos/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/kuramoto_sync_cos/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "KURAMOTO_SYNC_COS",
      "path": ".data/cache/factor/other/kuramoto_sync_cos/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "LONG_MOMENTUM",
      "source_path": "factor/standard/momentum/long_momentum/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/long_momentum/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "LONG_MOMENTUM",
      "path": ".data/cache/factor/momentum/long_momentum/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "MAX_TURN5DRANK_OVER20D",
      "source_path": "factor/standard/liquidity/max_turn5drank_over20d/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/max_turn5drank_over20d/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MAX_TURN5DRANK_OVER20D",
      "path": ".data/cache/factor/liquidity/max_turn5drank_over20d/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "MIN_AMOUNT_5D",
      "source_path": "factor/standard/liquidity/min_amount_5d/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/min_amount_5d/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MIN_AMOUNT_5D",
      "path": ".data/cache/factor/liquidity/min_amount_5d/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "MKT_CAP",
      "source_path": "factor/standard/size/mkt_cap/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/mkt_cap/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MKT_CAP",
      "path": ".data/cache/factor/size/mkt_cap/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_12M",
      "source_path": "factor/standard/momentum/momentum_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/momentum_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_12M",
      "path": ".data/cache/factor/momentum/momentum_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_1M",
      "source_path": "factor/standard/momentum/momentum_1m/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/momentum_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_1M",
      "path": ".data/cache/factor/momentum/momentum_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_2M",
      "source_path": "factor/standard/momentum/momentum_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/momentum_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_2M",
      "path": ".data/cache/factor/momentum/momentum_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_3M",
      "source_path": "factor/standard/momentum/momentum_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/momentum_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_3M",
      "path": ".data/cache/factor/momentum/momentum_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_6M",
      "source_path": "factor/standard/momentum/momentum_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/momentum_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_6M",
      "path": ".data/cache/factor/momentum/momentum_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "MOMENTUM_TURNOVER",
      "source_path": "factor/standard/other/momentum_turnover/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/momentum_turnover/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "MOMENTUM_TURNOVER",
      "path": ".data/cache/factor/other/momentum_turnover/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NET_CASH_Q",
      "source_path": "factor/standard/profit/net_cash_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/net_cash_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NET_CASH_Q",
      "path": ".data/cache/factor/profit/net_cash_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NET_CASH_TTM",
      "source_path": "factor/standard/profit/net_cash_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/net_cash_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NET_CASH_TTM",
      "path": ".data/cache/factor/profit/net_cash_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NET_CASH_YTD",
      "source_path": "factor/standard/profit/net_cash_ytd/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/net_cash_ytd/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NET_CASH_YTD",
      "path": ".data/cache/factor/profit/net_cash_ytd/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP2_Q_YOY",
      "source_path": "factor/standard/growth/np2_q_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np2_q_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP2_Q_YOY",
      "path": ".data/cache/factor/growth/np2_q_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NPM_Q",
      "source_path": "factor/standard/profit/npm_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/npm_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NPM_Q",
      "path": ".data/cache/factor/profit/npm_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NPM_TTM",
      "source_path": "factor/standard/profit/npm_ttm/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/npm_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NPM_TTM",
      "path": ".data/cache/factor/profit/npm_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "sentiment",
      "lifecycle_state": "registered",
      "name": "NP_ADJUST",
      "source_path": "factor/standard/sentiment/np_adjust/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/sentiment/np_adjust/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_ADJUST",
      "path": ".data/cache/factor/sentiment/np_adjust/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_G_LOG_OLS_RESID",
      "source_path": "factor/standard/growth/np_g_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_g_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_G_LOG_OLS_RESID",
      "path": ".data/cache/factor/growth/np_g_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NP_Q",
      "source_path": "factor/standard/profit/np_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/np_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q",
      "path": ".data/cache/factor/profit/np_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_AVGADJ_ACCELERATION",
      "source_path": "factor/standard/growth/np_q_avgadj_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_avgadj_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_AVGADJ_ACCELERATION",
      "path": ".data/cache/factor/growth/np_q_avgadj_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_AVGADJ_ACCELERATION2",
      "source_path": "factor/standard/growth/np_q_avgadj_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_avgadj_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_AVGADJ_ACCELERATION2",
      "path": ".data/cache/factor/growth/np_q_avgadj_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_STDADJ_ACCELERATION",
      "source_path": "factor/standard/growth/np_q_stdadj_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_stdadj_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_STDADJ_ACCELERATION",
      "path": ".data/cache/factor/growth/np_q_stdadj_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_STDADJ_ACCELERATION2",
      "source_path": "factor/standard/growth/np_q_stdadj_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_stdadj_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_STDADJ_ACCELERATION2",
      "path": ".data/cache/factor/growth/np_q_stdadj_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_STDADJ_PBADJ_ACCELERATION",
      "source_path": "factor/standard/growth/np_q_stdadj_pbadj_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_stdadj_pbadj_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_STDADJ_PBADJ_ACCELERATION",
      "path": ".data/cache/factor/growth/np_q_stdadj_pbadj_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_YOY_QOQ2",
      "source_path": "factor/standard/growth/np_q_yoy_qoq2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_yoy_qoq2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_YOY_QOQ2",
      "path": ".data/cache/factor/growth/np_q_yoy_qoq2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_YOY_QOQ3",
      "source_path": "factor/standard/growth/np_q_yoy_qoq3/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_yoy_qoq3/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_YOY_QOQ3",
      "path": ".data/cache/factor/growth/np_q_yoy_qoq3/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_Q_YOY_STB_2Y",
      "source_path": "factor/standard/growth/np_q_yoy_stb_2y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_q_yoy_stb_2y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_Q_YOY_STB_2Y",
      "path": ".data/cache/factor/growth/np_q_yoy_stb_2y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NP_TTM",
      "source_path": "factor/standard/profit/np_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/np_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM",
      "path": ".data/cache/factor/profit/np_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_ACCELERATION",
      "source_path": "factor/standard/growth/np_ttm_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_ACCELERATION",
      "path": ".data/cache/factor/growth/np_ttm_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_ACCELERATION2",
      "source_path": "factor/standard/growth/np_ttm_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_ACCELERATION2",
      "path": ".data/cache/factor/growth/np_ttm_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_ACCELERATION3",
      "source_path": "factor/standard/growth/np_ttm_acceleration3/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_acceleration3/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_ACCELERATION3",
      "path": ".data/cache/factor/growth/np_ttm_acceleration3/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_AVGADJ_ACCELERATION",
      "source_path": "factor/standard/growth/np_ttm_avgadj_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_avgadj_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_AVGADJ_ACCELERATION",
      "path": ".data/cache/factor/growth/np_ttm_avgadj_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_AVGADJ_ACCELERATION2",
      "source_path": "factor/standard/growth/np_ttm_avgadj_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_avgadj_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_AVGADJ_ACCELERATION2",
      "path": ".data/cache/factor/growth/np_ttm_avgadj_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_STDADJ_ACCELERATION",
      "source_path": "factor/standard/growth/np_ttm_stdadj_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_stdadj_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_STDADJ_ACCELERATION",
      "path": ".data/cache/factor/growth/np_ttm_stdadj_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_STDADJ_ACCELERATION2",
      "source_path": "factor/standard/growth/np_ttm_stdadj_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_stdadj_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_STDADJ_ACCELERATION2",
      "path": ".data/cache/factor/growth/np_ttm_stdadj_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_YOY",
      "source_path": "factor/standard/growth/np_ttm_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_YOY",
      "path": ".data/cache/factor/growth/np_ttm_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "NP_TTM_YOY_STB_2Y",
      "source_path": "factor/standard/growth/np_ttm_yoy_stb_2y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/np_ttm_yoy_stb_2y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_TTM_YOY_STB_2Y",
      "path": ".data/cache/factor/growth/np_ttm_yoy_stb_2y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "NP_YTD",
      "source_path": "factor/standard/profit/np_ytd/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/np_ytd/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "NP_YTD",
      "path": ".data/cache/factor/profit/np_ytd/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "OP_Q",
      "source_path": "factor/standard/profit/op_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/op_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_Q",
      "path": ".data/cache/factor/profit/op_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_Q_YOY_STB_2Y",
      "source_path": "factor/standard/growth/op_q_yoy_stb_2y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_q_yoy_stb_2y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_Q_YOY_STB_2Y",
      "path": ".data/cache/factor/growth/op_q_yoy_stb_2y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "OP_TTM",
      "source_path": "factor/standard/profit/op_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/op_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM",
      "path": ".data/cache/factor/profit/op_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_TTM_ACCELERATION",
      "source_path": "factor/standard/growth/op_ttm_acceleration/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_ttm_acceleration/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM_ACCELERATION",
      "path": ".data/cache/factor/growth/op_ttm_acceleration/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_TTM_ACCELERATION2",
      "source_path": "factor/standard/growth/op_ttm_acceleration2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_ttm_acceleration2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM_ACCELERATION2",
      "path": ".data/cache/factor/growth/op_ttm_acceleration2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_TTM_ACCELERATION3",
      "source_path": "factor/standard/growth/op_ttm_acceleration3/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_ttm_acceleration3/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM_ACCELERATION3",
      "path": ".data/cache/factor/growth/op_ttm_acceleration3/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_TTM_YOY",
      "source_path": "factor/standard/growth/op_ttm_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_ttm_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM_YOY",
      "path": ".data/cache/factor/growth/op_ttm_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "OP_TTM_YOY_STB_2Y",
      "source_path": "factor/standard/growth/op_ttm_yoy_stb_2y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/op_ttm_yoy_stb_2y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_TTM_YOY_STB_2Y",
      "path": ".data/cache/factor/growth/op_ttm_yoy_stb_2y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "OP_YTD",
      "source_path": "factor/standard/profit/op_ytd/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/op_ytd/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OP_YTD",
      "path": ".data/cache/factor/profit/op_ytd/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "OVERNIGHT_CORR_COMBINED",
      "source_path": "factor/standard/value/overnight_corr_combined/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/overnight_corr_combined/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "OVERNIGHT_CORR_COMBINED",
      "path": ".data/cache/factor/value/overnight_corr_combined/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "PB_MRQ",
      "source_path": "factor/standard/value/pb_mrq/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/pb_mrq/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "PB_MRQ",
      "path": ".data/cache/factor/value/pb_mrq/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "PB_ROE",
      "source_path": "factor/standard/value/pb_roe/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/pb_roe/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "PB_ROE",
      "path": ".data/cache/factor/value/pb_roe/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "PB_ROE2",
      "source_path": "factor/standard/value/pb_roe2/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/pb_roe2/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "PB_ROE2",
      "path": ".data/cache/factor/value/pb_roe2/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "QFII_MKTCAP",
      "source_path": "factor/standard/momentum/qfii_mktcap/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/qfii_mktcap/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "QFII_MKTCAP",
      "path": ".data/cache/factor/momentum/qfii_mktcap/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "QUALITY_SCORE",
      "source_path": "factor/standard/profit/quality_score/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/profit/quality_score/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "QUALITY_SCORE",
      "path": ".data/cache/factor/profit/quality_score/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "QUALITY_VALUE_BLEND",
      "source_path": "factor/standard/value/quality_value_blend/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/quality_value_blend/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "QUALITY_VALUE_BLEND",
      "path": ".data/cache/factor/value/quality_value_blend/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "REAL_INVENTOR",
      "source_path": "factor/standard/profit/real_inventor/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/real_inventor/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REAL_INVENTOR",
      "path": ".data/cache/factor/profit/real_inventor/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "REAL_INVENTOR_TTM",
      "source_path": "factor/standard/profit/real_inventor_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/real_inventor_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REAL_INVENTOR_TTM",
      "path": ".data/cache/factor/profit/real_inventor_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_BP",
      "source_path": "factor/standard/value/recon_bp/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_bp/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_BP",
      "path": ".data/cache/factor/value/recon_bp/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_CASH_VAL",
      "source_path": "factor/standard/value/recon_cash_val/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_cash_val/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_CASH_VAL",
      "path": ".data/cache/factor/value/recon_cash_val/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_CON_EP",
      "source_path": "factor/standard/value/recon_con_ep/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_con_ep/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-31",
      "name": "RECON_CON_EP",
      "path": ".data/cache/factor/value/recon_con_ep/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "RECON_DELTA_ROE",
      "source_path": "factor/standard/growth/recon_delta_roe/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/recon_delta_roe/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_DELTA_ROE",
      "path": ".data/cache/factor/growth/recon_delta_roe/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_DIV_YIELD_TTM",
      "source_path": "factor/standard/value/recon_div_yield_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_div_yield_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_DIV_YIELD_TTM",
      "path": ".data/cache/factor/value/recon_div_yield_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_EPTTM",
      "source_path": "factor/standard/value/recon_epttm/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_epttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_EPTTM",
      "path": ".data/cache/factor/value/recon_epttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_EPTTM_ZSCORE",
      "source_path": "factor/standard/value/recon_epttm_zscore/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_epttm_zscore/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-31",
      "name": "RECON_EPTTM_ZSCORE",
      "path": ".data/cache/factor/value/recon_epttm_zscore/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_PB_ROE",
      "source_path": "factor/standard/value/recon_pb_roe/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_pb_roe/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-31",
      "name": "RECON_PB_ROE",
      "path": ".data/cache/factor/value/recon_pb_roe/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_QUART_CFP",
      "source_path": "factor/standard/value/recon_quart_cfp/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_quart_cfp/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_QUART_CFP",
      "path": ".data/cache/factor/value/recon_quart_cfp/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_QUART_EP",
      "source_path": "factor/standard/value/recon_quart_ep/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_quart_ep/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_QUART_EP",
      "path": ".data/cache/factor/value/recon_quart_ep/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "RECON_QUART_NP_YOY",
      "source_path": "factor/standard/growth/recon_quart_np_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/recon_quart_np_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_QUART_NP_YOY",
      "path": ".data/cache/factor/growth/recon_quart_np_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "RECON_QUART_ROE",
      "source_path": "factor/standard/profit/recon_quart_roe/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/profit/recon_quart_roe/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_QUART_ROE",
      "path": ".data/cache/factor/profit/recon_quart_roe/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "RECON_QUART_SP",
      "source_path": "factor/standard/value/recon_quart_sp/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/recon_quart_sp/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "RECON_QUART_SP",
      "path": ".data/cache/factor/value/recon_quart_sp/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_12M",
      "source_path": "factor/standard/momentum/reverse_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_12M",
      "path": ".data/cache/factor/momentum/reverse_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_12M_NONLIMIT",
      "source_path": "factor/standard/momentum/reverse_12m_nonlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_12m_nonlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_12M_NONLIMIT",
      "path": ".data/cache/factor/momentum/reverse_12m_nonlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_1M",
      "source_path": "factor/standard/momentum/reverse_1m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_1M",
      "path": ".data/cache/factor/momentum/reverse_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_1M_NONLIMIT",
      "source_path": "factor/standard/momentum/reverse_1m_nonlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_1m_nonlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_1M_NONLIMIT",
      "path": ".data/cache/factor/momentum/reverse_1m_nonlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_2M",
      "source_path": "factor/standard/momentum/reverse_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_2M",
      "path": ".data/cache/factor/momentum/reverse_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_2M_NONLIMIT",
      "source_path": "factor/standard/momentum/reverse_2m_nonlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_2m_nonlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_2M_NONLIMIT",
      "path": ".data/cache/factor/momentum/reverse_2m_nonlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_2M_NONOPENLIMIT",
      "source_path": "factor/standard/momentum/reverse_2m_nonopenlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_2m_nonopenlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_2M_NONOPENLIMIT",
      "path": ".data/cache/factor/momentum/reverse_2m_nonopenlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_3M",
      "source_path": "factor/standard/momentum/reverse_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_3M",
      "path": ".data/cache/factor/momentum/reverse_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_3M_NONLIMIT",
      "source_path": "factor/standard/momentum/reverse_3m_nonlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_3m_nonlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_3M_NONLIMIT",
      "path": ".data/cache/factor/momentum/reverse_3m_nonlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_6M",
      "source_path": "factor/standard/momentum/reverse_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_6M",
      "path": ".data/cache/factor/momentum/reverse_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "REVERSE_6M_NONLIMIT",
      "source_path": "factor/standard/momentum/reverse_6m_nonlimit/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/reverse_6m_nonlimit/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "REVERSE_6M_NONLIMIT",
      "path": ".data/cache/factor/momentum/reverse_6m_nonlimit/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "RNN_DAY_MULTI",
      "source_path": "factor/standard/other/rnn_day_multi/v4",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/rnn_day_multi/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "RNN_DAY_MULTI",
      "path": ".data/cache/factor/other/rnn_day_multi/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "RNN_DAY_UNI",
      "source_path": "factor/standard/other/rnn_day_uni/v4",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/rnn_day_uni/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "RNN_DAY_UNI",
      "path": ".data/cache/factor/other/rnn_day_uni/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "RNN_MS_MULTI",
      "source_path": "factor/standard/other/rnn_ms_multi/v3",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/rnn_ms_multi/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "RNN_MS_MULTI",
      "path": ".data/cache/factor/other/rnn_ms_multi/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "RNN_MS_UNI",
      "source_path": "factor/standard/other/rnn_ms_uni/v3",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/rnn_ms_uni/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "RNN_MS_UNI",
      "path": ".data/cache/factor/other/rnn_ms_uni/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "RNN_MULTIFREQ_AVG",
      "source_path": "factor/standard/other/rnn_multifreq_avg/v3",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/other/rnn_multifreq_avg/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "RNN_MULTIFREQ_AVG",
      "path": ".data/cache/factor/other/rnn_multifreq_avg/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROA_Q",
      "source_path": "factor/standard/profit/roa_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roa_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROA_Q",
      "path": ".data/cache/factor/profit/roa_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROA_TTM",
      "source_path": "factor/standard/profit/roa_ttm/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roa_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROA_TTM",
      "path": ".data/cache/factor/profit/roa_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "ROE_DELTA_LOG_OLS_RESID",
      "source_path": "factor/standard/growth/roe_delta_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/roe_delta_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_DELTA_LOG_OLS_RESID",
      "path": ".data/cache/factor/growth/roe_delta_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROE_LOG_OLS_RESID",
      "source_path": "factor/standard/profit/roe_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roe_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_LOG_OLS_RESID",
      "path": ".data/cache/factor/profit/roe_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "ROE_PROTECTOR",
      "source_path": "factor/standard/growth/roe_protector/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/roe_protector/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_PROTECTOR",
      "path": ".data/cache/factor/growth/roe_protector/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROE_Q",
      "source_path": "factor/standard/profit/roe_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roe_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_Q",
      "path": ".data/cache/factor/profit/roe_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROE_RANK_STB_3Y",
      "source_path": "factor/standard/profit/roe_rank_stb_3y/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roe_rank_stb_3y/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_RANK_STB_3Y",
      "path": ".data/cache/factor/profit/roe_rank_stb_3y/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROE_TTM",
      "source_path": "factor/standard/profit/roe_ttm/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roe_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_TTM",
      "path": ".data/cache/factor/profit/roe_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "ROE_TTM_YOY",
      "source_path": "factor/standard/growth/roe_ttm_yoy/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/roe_ttm_yoy/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROE_TTM_YOY",
      "path": ".data/cache/factor/growth/roe_ttm_yoy/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROIC_Q",
      "source_path": "factor/standard/profit/roic_q/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roic_q/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROIC_Q",
      "path": ".data/cache/factor/profit/roic_q/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "ROIC_TTM",
      "source_path": "factor/standard/profit/roic_ttm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/roic_ttm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "ROIC_TTM",
      "path": ".data/cache/factor/profit/roic_ttm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "SINGLE_QTR_ROE_YOY_RATE",
      "source_path": "factor/standard/growth/single_qtr_roe_yoy_rate/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/growth/single_qtr_roe_yoy_rate/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "SINGLE_QTR_ROE_YOY_RATE",
      "path": ".data/cache/factor/growth/single_qtr_roe_yoy_rate/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "size",
      "lifecycle_state": "registered",
      "name": "SM_MKT_CAP",
      "source_path": "factor/standard/size/sm_mkt_cap/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/size/sm_mkt_cap/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "SM_MKT_CAP",
      "path": ".data/cache/factor/size/sm_mkt_cap/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "SP_LOG_OLS_RESID",
      "source_path": "factor/standard/value/sp_log_ols_resid/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/value/sp_log_ols_resid/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "SP_LOG_OLS_RESID",
      "path": ".data/cache/factor/value/sp_log_ols_resid/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "STD_12M",
      "source_path": "factor/standard/other/std_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/std_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "STD_12M",
      "path": ".data/cache/factor/other/std_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "STD_1M",
      "source_path": "factor/standard/other/std_1m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/std_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "STD_1M",
      "path": ".data/cache/factor/other/std_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "STD_2M",
      "source_path": "factor/standard/other/std_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/std_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "STD_2M",
      "path": ".data/cache/factor/other/std_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "STD_3M",
      "source_path": "factor/standard/other/std_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/std_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "STD_3M",
      "path": ".data/cache/factor/other/std_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "other",
      "lifecycle_state": "registered",
      "name": "STD_6M",
      "source_path": "factor/standard/other/std_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/other/std_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "STD_6M",
      "path": ".data/cache/factor/other/std_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "SUE",
      "source_path": "factor/standard/growth/sue/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/sue/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "SUE",
      "path": ".data/cache/factor/growth/sue/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "SUE_2ND",
      "source_path": "factor/standard/growth/sue_2nd/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/sue_2nd/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "SUE_2ND",
      "path": ".data/cache/factor/growth/sue_2nd/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "SUR",
      "source_path": "factor/standard/growth/sur/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/sur/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "SUR",
      "path": ".data/cache/factor/growth/sur/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "profit",
      "lifecycle_state": "registered",
      "name": "TAKEUP",
      "source_path": "factor/standard/profit/takeup/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/profit/takeup/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TAKEUP",
      "path": ".data/cache/factor/profit/takeup/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "TURNOVER_12M",
      "source_path": "factor/standard/liquidity/turnover_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_12M",
      "path": ".data/cache/factor/liquidity/turnover_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "TURNOVER_1M",
      "source_path": "factor/standard/liquidity/turnover_1m/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_1M",
      "path": ".data/cache/factor/liquidity/turnover_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "TURNOVER_2M",
      "source_path": "factor/standard/liquidity/turnover_2m/v2",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_2M",
      "path": ".data/cache/factor/liquidity/turnover_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "TURNOVER_3M",
      "source_path": "factor/standard/liquidity/turnover_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_3M",
      "path": ".data/cache/factor/liquidity/turnover_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "registered",
      "name": "TURNOVER_6M",
      "source_path": "factor/standard/liquidity/turnover_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_6M",
      "path": ".data/cache/factor/liquidity/turnover_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "liquidity",
      "lifecycle_state": "ready",
      "name": "TURNOVER_MA20",
      "source_path": "factor/standard/liquidity/turnover_ma20/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/liquidity/turnover_ma20/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "TURNOVER_MA20",
      "path": ".data/cache/factor/liquidity/turnover_ma20/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "growth",
      "lifecycle_state": "registered",
      "name": "UEPERC",
      "source_path": "factor/standard/growth/ueperc/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/growth/ueperc/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UEPERC",
      "path": ".data/cache/factor/growth/ueperc/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "UMR_12M",
      "source_path": "factor/standard/momentum/umr_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/umr_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UMR_12M",
      "path": ".data/cache/factor/momentum/umr_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "UMR_1M",
      "source_path": "factor/standard/momentum/umr_1m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/umr_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UMR_1M",
      "path": ".data/cache/factor/momentum/umr_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "UMR_2M",
      "source_path": "factor/standard/momentum/umr_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/umr_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UMR_2M",
      "path": ".data/cache/factor/momentum/umr_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "UMR_3M",
      "source_path": "factor/standard/momentum/umr_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/umr_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UMR_3M",
      "path": ".data/cache/factor/momentum/umr_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "UMR_6M",
      "source_path": "factor/standard/momentum/umr_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/umr_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "UMR_6M",
      "path": ".data/cache/factor/momentum/umr_6m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "value",
      "lifecycle_state": "registered",
      "name": "VALUE_BLEND",
      "source_path": "factor/standard/value/value_blend/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/value/value_blend/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "VALUE_BLEND",
      "path": ".data/cache/factor/value/value_blend/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "VICM",
      "source_path": "factor/standard/momentum/vicm/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/vicm/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "VICM",
      "path": ".data/cache/factor/momentum/vicm/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "VICR",
      "source_path": "factor/standard/momentum/vicr/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/vicr/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "VICR",
      "path": ".data/cache/factor/momentum/vicr/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "volatility",
      "lifecycle_state": "registered",
      "name": "VOL_1Y_STD",
      "source_path": "factor/standard/volatility/vol_1y_std/v1",
      "source_type": "factor_standard",
      "validation_status": null
    },
    {
      "analysis_dir": ".data/cache/factor/volatility/vol_1y_std/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2023-12-29",
      "name": "VOL_1Y_STD",
      "path": ".data/cache/factor/volatility/vol_1y_std/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "WINRATE_12M",
      "source_path": "factor/standard/momentum/winrate_12m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/winrate_12m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "WINRATE_12M",
      "path": ".data/cache/factor/momentum/winrate_12m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "WINRATE_1M",
      "source_path": "factor/standard/momentum/winrate_1m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/winrate_1m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "WINRATE_1M",
      "path": ".data/cache/factor/momentum/winrate_1m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "WINRATE_2M",
      "source_path": "factor/standard/momentum/winrate_2m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/winrate_2m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "WINRATE_2M",
      "path": ".data/cache/factor/momentum/winrate_2m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "WINRATE_3M",
      "source_path": "factor/standard/momentum/winrate_3m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/winrate_3m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "WINRATE_3M",
      "path": ".data/cache/factor/momentum/winrate_3m/score.parquet",
      "source_type": "factor_cache"
    },
    {
      "category": "momentum",
      "lifecycle_state": "registered",
      "name": "WINRATE_6M",
      "source_path": "factor/standard/momentum/winrate_6m/v1",
      "source_type": "factor_standard",
      "validation_status": "accepted_with_residual"
    },
    {
      "analysis_dir": ".data/cache/factor/momentum/winrate_6m/analysis/000906_xshg/raw/rebalance_20d",
      "max_observed_date": "2024-01-30",
      "name": "WINRATE_6M",
      "path": ".data/cache/factor/momentum/winrate_6m/score.parquet",
      "source_type": "factor_cache"
    }
  ],
  "schema_version": "ai_committee_resource_manifest.v1"
}

请读取所有研究员初始意见和圆桌发言。若运行器没有自动提供, 将完整 transcript 粘贴在下面占位符:
[
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "resource未提供所选成长因子的完整两两相关矩阵，只提供top_abs_corr_pairs摘要。",
        "行业状态仅给中信一级行业代码、数量和收益排序，未提供行业名称映射及行业内成长因子IC拆分。",
        "未提供组合层面优化、跟踪误差、行业偏离和风格暴露约束结果，本意见只给因子与风格配置建议。",
        "ABCM_V3_SHORT为第三方score-only因子，resource未提供可复算的底层计算逻辑。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-01-30，factor_count为186，全部score可用数为186。",
        "中证800估值状态：pe_ttm为11.7621，5年分位约0.0091；pb_lf为1.1402，5年分位约0.0058；dividend_yield_ttm为0.0274，5年分位约0.9926。",
        "FED模型：equity_earnings_yield约0.0850，10年利率约0.0246，fed_spread约0.0605。",
        "市场状态：benchmark近20日收益约-0.0602、近60日约-0.1158；20日波动约0.1874。",
        "风格状态：CNE5 growth截面均值为0.1760，1年分位1.0；beta截面均值为0.2485，1年分位约0.992；value_btop与earnings_yield截面均值1年分位均约0.004。",
        "OP_Q_YOY_STB_2Y近20/60/120日IC均值约0.1965/0.1387/0.0972，近60日group_top_relative_drawdown约-0.0209。",
        "NP_Q_YOY_STB_2Y近20/60/120日IC均值约0.1925/0.1337/0.0811，覆盖796只。",
        "NP_TTM_YOY_STB_2Y近20/60/120日IC均值约0.1875/0.1325/0.0681，近60日group_top_relative_drawdown约-0.0478。",
        "NP_G_LOG_OLS_RESID近20/60日IC均值约0.2418/0.2043，是成长池内近60日IC最高的一组之一。",
        "NP_ADJUST近20/60/120日IC均值约0.1968/0.1561/0.0657。",
        "ABCM_V3_SHORT近20/60/120日IC均值约0.2214/0.1915/0.1201，style_exposure.growth约0.2340，近60日group_top_relative_drawdown约-0.0332。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.14,
        "NP_ADJUST": 0.14,
        "NP_G_LOG_OLS_RESID": 0.16,
        "NP_Q_YOY_STB_2Y": 0.18,
        "NP_TTM_YOY_STB_2Y": 0.16,
        "OP_Q_YOY_STB_2Y": 0.22
      },
      "preferred_factors": [
        "OP_Q_YOY_STB_2Y",
        "NP_Q_YOY_STB_2Y",
        "NP_TTM_YOY_STB_2Y",
        "NP_G_LOG_OLS_RESID",
        "NP_ADJUST",
        "ABCM_V3_SHORT"
      ],
      "researcher": "growth",
      "risk_notes": [
        "CNE5 growth截面均值1年分位为1.0，beta截面均值1年分位约0.992，成长正暴露需要控制beta和行业偏离。",
        "中证800近20日收益约-6.02%、近60日约-11.58%，20日波动约18.74%，高波动下不建议把成长tilt打满。",
        "NP_G_LOG_OLS_RESID近60日IC强，但覆盖720只且近60日long-short drawdown约-28.76%，只能作卫星因子。",
        "因子相关快照显示多个基本面/预测类因子存在1.0相关对，配置中应避免把同源重复因子叠加为有效分散。",
        "ABCM_V3_SHORT为other类第三方score因子，虽有正成长暴露和较好IC，但解释性弱，应限制权重。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "成长风格本期给正向但不激进的配置。2024-01-30可见信息显示中证800估值极低、股息率高、FED spread为正，市场处于下跌和高波动环境；成长类因子近20/60日IC表现明显转强，但CNE5 growth与beta暴露均处高分位，建议用稳定盈利增长和业绩预期修正做主仓，避免纯高beta成长暴露。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "CNE5矩阵元数据说明仅有rsk暴露，dret风格收益在2001年后不可用；本判断不能使用官方CNE5风格收益验证。",
        "VALUE_BLEND在feature pack中latest_non_null为0，尽管历史IC摘要为正，本期不纳入可执行首选因子。",
        "KLINE_CSP_PROXY在feature pack中latest_non_null为0，本期不作为价值配置依据。",
        "部分RECON价值因子最新分数停在2023-12-29或2023-12-31，距离2024-01-30 asof截面存在滞后，本期不作为主配置。",
        "全因子池有1个因子MOMENTUM_TURNOVER的asof前IC分析为空；虽非价值主因子，但说明池内并非所有分析字段完整。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-01-30，rebalance_date为2024-01-31，factor_count为186，可用score数量为186，missing_or_failed_score_count为0。",
        "中证800 PE_TTM为11.7621，5年分位约0.0091；PB_LF为1.1402，5年分位约0.0058；股息率TTM为2.7401%，5年分位约0.9926。",
        "FED模型中股权盈利收益率为8.5019%，10年期国债收益率为2.4557%，fed_spread约6.0462个百分点，10年期国债收益率5年分位约0.0008。",
        "中证800近20/60/120日收益分别约-0.0602、-0.1158、-0.1986，近20日波动约0.1874。",
        "换手状态显示2024-01-30中证800截面月换手中位数约0.7497，2年分位约0.3169，流动性不处于高热状态。",
        "行业状态可见30个中信一级行业，最大等权行业占比约9.0%，行业分散度足以支持价值因子在行业内表达。",
        "DIVIDEND_RATE最新覆盖800/800，IC20约0.2520、IR20约1.4297、IC60约0.2838、IR60约1.8327，近20日组内相对回撤约-1.25%。",
        "DIV_RATIO最新覆盖731/800，IC20约0.1880、IR20约3.3189、IC60约0.1327、IR60约2.0420，近20日多空回撤约-1.43%。",
        "EP_OLS_TTM最新覆盖798/800，IC60约0.2008、IR60约1.4032，value_btop暴露约0.3153、earnings_yield暴露约0.6979。",
        "BP_MRQ最新覆盖799/800，value_btop暴露约0.8695、earnings_yield暴露约0.5430，但近20日组内相对回撤约-18.23%，因此仅给低权重。"
      ],
      "factor_weight_suggestion": {
        "BP_MRQ": 0.08,
        "DIVIDEND_RATE": 0.34,
        "DIV_RATIO": 0.22,
        "EP_OLS_TTM": 0.18,
        "EP_TTM": 0.12,
        "SP_LOG_OLS_RESID": 0.06
      },
      "preferred_factors": [
        "DIVIDEND_RATE",
        "DIV_RATIO",
        "EP_OLS_TTM",
        "EP_TTM",
        "BP_MRQ",
        "SP_LOG_OLS_RESID"
      ],
      "researcher": "value",
      "risk_notes": [
        "2024-01-30可见的中证800近20/60/120日收益均为负，分别约-6.02%、-11.58%、-19.86%，价值暴露应由组合层控制beta和行业偏离。",
        "纯BP类因子虽有较强value_btop暴露，但BP_MRQ近20日组内相对回撤约-18.23%、多空回撤约-30.71%，不适合作为本期价值袖口主权重。",
        "EP_TTM近20/60日IC较强，但近20日多空回撤约-16.17%，建议用EP_OLS_TTM分担规模暴露而非单押EP_TTM。",
        "DIV_RATIO覆盖731/800只，低于DIVIDEND_RATE与EP_TTM的800/800覆盖，权重不应超过高股息主因子。",
        "当前CNE5 growth截面均值1年分位为1.0、beta截面均值1年分位约0.992，而value_btop和earnings_yield截面均值1年分位均约0.004，价值修复赔率高但存在短期风格继续拥挤在成长/高beta的风险。"
      ],
      "style_tilt_suggestion": 0.35,
      "view": "本期建议中等偏强正向价值倾斜，核心押注低估值修复与高股息保护，但不做极端纯BP暴露；价值袖口以股息率、分红比率、盈利收益率和规模中性估值残差为主。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "factor_pool.analysis_ic_missing_count为1，未对缺失IC的因子做临时替代或推断。",
        "部分因子最新观测停在2023-12-29或2023-12-31，且部分validation_status为null，本建议未依赖这些滞后因子。",
        "feature_pack只提供总体相关快照和top_abs_corr_pairs，未提供所选因子的完整两两相关矩阵；权重是研究员配置建议，不是组合优化结果。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-01-30，rebalance_date为2024-01-31，因子池可用score数量186，CSI800成分数800。",
        "中证800截至2024-01-30的20/60/120日收益分别为-6.02%、-11.58%、-19.86%，20日波动率为18.74%。",
        "中证800 PE_TTM为11.762，5年分位0.009；PB_LF为1.140，5年分位0.006；股息率TTM为2.740%，5年分位0.993。",
        "FED模型中权益盈利收益率为8.502%，10年利率为2.456%，fed_spread为6.046%。",
        "CNE5 size截至2024-01-30截面均值0.0437、1年分位0.181，基准加权均值0.615；CNE5 beta截面均值1年分位0.992。",
        "NP_YTD: size暴露0.312，beta暴露-0.288，20日/60日IC均值0.316/0.301，20日group_top_relative_drawdown为-0.041。",
        "STD_3M: size暴露0.242，beta暴露-0.644，20日/60日IC均值0.272/0.297，20日group_top_relative_drawdown为-0.012。",
        "DIVIDEND_RATE: size暴露0.143，beta暴露-0.343，20日/60日IC均值0.252/0.284，20日group_top_relative_drawdown为-0.013。",
        "TURNOVER_1M: size暴露0.161，beta暴露-0.393，20日/60日IC均值0.234/0.253，20日group_top_relative_drawdown为-0.0067。",
        "LONG_MOMENTUM: size暴露0.243，beta暴露-0.597，20日/60日IC均值0.267/0.255。",
        "EP_TTM: size暴露0.239，beta暴露-0.315，20日/60日IC均值0.231/0.288。"
      ],
      "factor_weight_suggestion": {
        "DIVIDEND_RATE": 0.2,
        "EP_TTM": 0.1,
        "LONG_MOMENTUM": 0.1,
        "NP_YTD": 0.25,
        "STD_3M": 0.2,
        "TURNOVER_1M": 0.15
      },
      "preferred_factors": [
        "NP_YTD",
        "STD_3M",
        "DIVIDEND_RATE",
        "TURNOVER_1M",
        "LONG_MOMENTUM",
        "EP_TTM"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "不建议直接使用MKT_CAP或SM_MKT_CAP表达大盘，因为二者在特征包中的CNE5 size暴露为-0.424，且20日/60日IC均值为-0.274/-0.164，方向与大盘职责不一致。",
        "LONG_MOMENTUM虽有正size和负beta暴露，但动量类在急跌环境下可能放大拥挤反转风险，因此只给10%权重。",
        "EP_TTM的20日group_top_relative_drawdown为-0.136，超过10%回撤目标口径，保留但降低权重。",
        "CSI800基准CNE5 size加权均值0.615，高于截面均值0.044，继续大幅加大盘可能牺牲相对收益弹性。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "本期建议温和正大盘暴露，而不是直接押注纯市值因子。2024-01-30前可见信息显示中证800估值处于极低分位、股息率处于极高分位、近20/60/120日收益均为负且beta截面均值处于高位，适合用大盘低beta、质量盈利、股息价值、低波和低换手组合承担防守型增强；CSI800基准本身CNE5 size加权均值已显著高于等权截面，因此大盘tilt不宜过重。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "factor_pool显示analysis_ic_missing_count=1，但feature_pack摘要未展开缺失因子名称。",
        "AOG、KLINE_CSP_PROXY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND等因子在asof截面latest_non_null为0，未纳入推荐。",
        "feature_pack只提供行业代码聚合状态，未提供行业名称映射和行业内小盘容量约束。"
      ],
      "evidence": [
        "asof_date=2024-01-30，rebalance_date=2024-01-31，feature_pack_hash=b833ae15796060111bb26a22564b797a058663c2b95c0212d8b479ef0068182d。",
        "CSI800 universe n_symbols=800；factor_pool requested_factor_count=186、available_score_count=186、missing_or_failed_score_count=0。",
        "CNE5 size状态：cross_section_mean_percentile_1y=0.1807，latest mean=0.0437，median=-0.1090，benchmark_weighted_mean=0.6150。",
        "估值状态偏低：pe_ttm percentile_5y=0.0091，pb_lf percentile_5y=0.0058，dividend_yield_ttm percentile_5y=0.9926，fed_spread=0.0605。",
        "ABCM_V3_SHORT：size=-0.1584，近20日IC均值0.2214，近60日IC均值0.1915，近20日long_short_drawdown=-0.0508。",
        "UMR_2M：size=-0.0943，近20日IC均值0.1360，近60日IC均值0.1597，近20日long_short_drawdown=-0.0380。",
        "UMR_3M：size=-0.0558，近20日IC均值0.2019，近60日IC均值0.1893，近20日long_short_drawdown=-0.0694。",
        "HOLDER_NUMBER_INCREASE：size=-0.0211，近20日IC均值0.1953，近60日IC均值0.1847，近20日long_short_drawdown=-0.0173。",
        "EP_OLS_TTM：size=-0.0617，earnings_yield暴露0.6979，value_btop暴露0.3153，近60日IC均值0.2008，近20日long_short_drawdown=-0.0532。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_LONG": 0.1,
        "ABCM_V3_SHORT": 0.25,
        "EP_OLS_TTM": 0.1,
        "HOLDER_NUMBER_INCREASE": 0.2,
        "UMR_2M": 0.2,
        "UMR_3M": 0.15
      },
      "preferred_factors": [
        "ABCM_V3_SHORT",
        "UMR_2M",
        "UMR_3M",
        "HOLDER_NUMBER_INCREASE",
        "EP_OLS_TTM",
        "ABCM_V3_LONG"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "纯小市值因子当前不适合承担主风险预算：SM_MKT_CAP 近20日IC均值-0.2740、近60日IC均值-0.1635、long_short_drawdown为-0.4410。",
        "2024-01-30可见的市场处在下跌和波动抬升状态：中证800近20日收益-0.0602、近60日收益-0.1158、近20日波动0.1874，小盘裸暴露容易放大回撤。",
        "ABCM_V3_LONG 的 size 暴露较强为-0.5071，但 beta 暴露0.6582，建议仅作小权重弹性因子。",
        "ABCM_V3_LONG/SHORT 属于第三方score类因子且validation_status为accepted_with_residual，合计权重建议受控。",
        "因子池存在高度重复信号，factor_correlation_snapshot的max_abs_corr为1.0，HOLDER_NUMBER_INCREASE与HOLDER_NUMBER_YOY摘要相同，建议只取其一。"
      ],
      "style_tilt_suggestion": -0.12,
      "view": "本期不建议裸多小市值；建议小幅负 size 暴露，主要通过有正向 asof IC、回撤较可控的小盘相关信号获得弹性，并用估值/动量/股东户数改善约束回撤。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/00_initial_small_cap.json",
    "role": "small_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "我维持成长风格正向配置，但从初始0.25下调为温和正向。2024-01-30可见信息显示市场估值和FED spread支持风险资产赔率，中证800 PE/PB处于5年极低分位、股息率极高分位；同时近20/60日收益为负、20日波动偏高，CNE5 growth与beta截面均值均在1年高分位附近，说明成长暴露有效但容易与高beta共振。成长袖口应以稳定盈利增长和业绩调整为核心，保留OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y、NP_TTM_YOY_STB_2Y作为主因子，NP_G_LOG_OLS_RESID和NP_ADJUST作为增强，ABCM_V3_SHORT仅作低权重卫星，不把第三方score-only信号当作主风险来源。",
      "critiques": [
        {
          "point": "价值观点对低估值、高股息和FED spread的判断有说服力，DIVIDEND_RATE与EP类因子的近期IC和回撤更适合作为组合防守底仓；但若价值袖口过度集中在股息和BP，可能牺牲2024年1月底成长盈利改善信号已经显现的弹性。",
          "target": "value"
        },
        {
          "point": "大盘观点对低beta、低波和质量盈利的约束是必要的，尤其当前beta分位很高；但CSI800基准本身size加权均值已经高于截面，若继续强化大盘低波，可能把增强组合推向过度防守，降低目标10%年化相对收益的实现概率。",
          "target": "large_cap"
        },
        {
          "point": "小盘观点回避裸小市值是正确的，SM_MKT_CAP近期IC和回撤都不支持纯小盘押注；但ABCM_V3_SHORT和UMR类信号带有一定弹性价值，可以作为低权重补充，前提是组合层严格控制beta、行业和第三方score-only集中度。",
          "target": "small_cap"
        },
        {
          "point": "初始成长意见中主仓选择合理，但ABCM_V3_SHORT权重偏高，NP_G_LOG_OLS_RESID虽近60日IC强但覆盖较低且long-short回撤偏大，应把权重更多放在稳定增长类因子而非高弹性残差信号。",
          "target": "growth"
        }
      ],
      "data_gaps": [
        "未提供本轮所选成长因子的完整两两相关矩阵，只能根据top_abs_corr_pairs和因子属性控制重复暴露。",
        "未提供行业内成长因子IC和行业名称映射，无法判断成长信号是否集中在少数行业。",
        "未提供组合优化后的beta、行业、风格暴露、跟踪误差和最大回撤预测，本意见只给成长袖口配置建议。",
        "ABCM_V3_SHORT为第三方score-only因子，缺少可复算底层逻辑和因子构成解释。"
      ],
      "defense": "成长风格不应退出，因为OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y、NP_TTM_YOY_STB_2Y、NP_G_LOG_OLS_RESID和NP_ADJUST在asof前20/60日IC均较强，且部分因子覆盖接近全市场；但成长风险预算应低于价值，核心理由是growth和beta暴露已处高分位，市场仍在下跌高波动环境。本轮建议成长袖口保留正向但不激进的风险预算，组合层用价值、高股息、低波和大盘质量对冲成长beta。",
      "factor_weight_revision": {
        "ABCM_V3_SHORT": 0.08,
        "NP_ADJUST": 0.16,
        "NP_G_LOG_OLS_RESID": 0.14,
        "NP_Q_YOY_STB_2Y": 0.2,
        "NP_TTM_YOY_STB_2Y": 0.18,
        "OP_Q_YOY_STB_2Y": 0.24
      },
      "researcher": "growth",
      "risk_notes": [
        "建议成长风格tilt由初始0.25下调到0.18至0.22区间，避免与高beta状态叠加。",
        "ABCM_V3_SHORT为第三方score-only因子，且解释性弱，本轮降至8%。",
        "NP_G_LOG_OLS_RESID近60日IC强，但覆盖720只且历史回撤压力较高，不宜作为主仓。",
        "成长与小盘弹性信号可能在市场继续下跌时共同放大回撤，需要组合层约束beta、行业偏离和单因子集中度。",
        "多个基本面/预测类因子存在高相关或同源风险，稳定增长因子之间也不应被视为完全分散。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/01_round_1_growth.json",
    "role": "growth",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "我维持价值风格正向配置，但将价值预算从初始的中等偏强下调为更偏防守的高股息+盈利收益率组合。2024-01-30可见信息显示中证800 PE/PB处于5年极低分位、股息率处于极高分位、FED spread约6.05个百分点，价值赔率明确；同时近20/60/120日指数收益均为负、beta暴露处于高分位，纯BP修复仍可能继续承受回撤。因此本轮价值袖口应以DIVIDEND_RATE、DIV_RATIO、EP_OLS_TTM为核心，降低BP_MRQ和EP_TTM单一估值弹性，加入QUALITY_VALUE_BLEND作为少量质量约束型价值信号，但不依赖latest_non_null异常或滞后RECON类因子。",
      "critiques": [
        {
          "point": "成长组选择的稳定盈利增长因子短期IC强，适合作为全组合进攻腿；但growth与beta均处高分位，若与ABCM_V3_SHORT叠加过高，会把本期低估值修复环境中的防守优势稀释。建议成长预算保留但不得压过价值和低beta质量预算。",
          "target": "growth"
        },
        {
          "point": "大盘组用NP_YTD、STD_3M、DIVIDEND_RATE、TURNOVER_1M表达防守型大盘，而不是直接押MKT_CAP，这一点合理；但其中DIVIDEND_RATE与价值袖口高度重合，组合层应避免重复计权导致高股息单因子过度集中。",
          "target": "large_cap"
        },
        {
          "point": "小盘组明确不建议裸多小市值是正确的；但ABCM_V3_LONG/SHORT合计权重偏高，且属于第三方score-only并带accepted_with_residual，应防止解释性不足的弹性信号侵占价值低回撤预算。",
          "target": "small_cap"
        },
        {
          "point": "我方初始方案对BP_MRQ和EP_TTM仍偏乐观。BP_MRQ虽然value_btop暴露强，但近20日组内相对回撤和多空回撤过大；EP_TTM弹性强但短期回撤也偏高，需要向EP_OLS_TTM、DIVIDEND_RATE和DIV_RATIO迁移。",
          "target": "value"
        }
      ],
      "data_gaps": [
        "未提供所选价值因子的完整两两相关矩阵，只能根据摘要和因子定义控制同源重复。",
        "未提供组合层行业偏离、风格暴露、跟踪误差和最大回撤约束结果，本意见不是组合优化结果。",
        "CNE5矩阵仅支持暴露判断，未提供2024-01-30前可用的官方风格收益序列用于验证价值风格收益。",
        "部分RECON价值因子最新分数停在2023-12-29或2023-12-31，本轮不作为主配置依据。"
      ],
      "defense": "价值风格本期应保留核心风险预算，因为估值、股息率和FED spread同时给出罕见的正向赔率，且价值中的高股息和盈利收益率因子具备较好的近期IC与防守属性。但为了满足最大回撤10%的目标，价值预算不应通过纯BP或单一EP暴露实现，而应以高股息、分红质量、盈利收益率残差和质量价值混合为主，并控制对高beta、低流动性和滞后RECON因子的依赖。",
      "factor_weight_revision": {
        "BP_MRQ": 0.06,
        "DIVIDEND_RATE": 0.32,
        "DIV_RATIO": 0.2,
        "EP_OLS_TTM": 0.2,
        "EP_TTM": 0.1,
        "QUALITY_VALUE_BLEND": 0.07,
        "SP_LOG_OLS_RESID": 0.05
      },
      "researcher": "value",
      "risk_notes": [
        "BP_MRQ的value_btop暴露强，但近20日回撤压力较大，只能作为低权重估值弹性因子。",
        "DIVIDEND_RATE与large_cap建议存在重合，组合层需要统一去重，避免高股息暴露被重复放大。",
        "EP_TTM短期IC较强但多空回撤偏高，需由EP_OLS_TTM分担并降低单因子权重。",
        "价值修复赔率高，但市场处于下跌和高波动状态，价值预算应配合低beta、行业中性和换手约束。",
        "QUALITY_VALUE_BLEND的validation_status为null，虽可作为少量质量价值约束，但不应替代已验证的核心价值因子。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/01_round_1_value.json",
    "role": "value",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-01-30可见信息显示，中证800处于估值极低、股息率极高、FED spread较厚但近20/60/120日持续下跌且20日波动抬升的状态；同时CNE5 beta截面均值1年分位约0.992，size基准加权均值约0.615，已经显著高于截面均值约0.044。因此大盘袖口应维持温和正暴露，不用MKT_CAP/SM_MKT_CAP直接表达，而用正size、负beta、正IC且组内回撤较低的低波、盈利、股息和低换手因子承担防守型增强。相对初始意见，我降低EP_TTM和LONG_MOMENTUM，增加STD_3M与NP_YTD的权重，使大盘袖口更贴近10%最大回撤目标。",
      "critiques": [
        {
          "point": "成长初始意见抓住了近20/60日IC转强，但style_tilt_suggestion=0.25在CNE5 growth分位为1.0且beta分位约0.992的环境下偏进攻；NP_G_LOG_OLS_RESID覆盖720只且long-short回撤较深，ABCM_V3_SHORT又是第三方score-only，不宜让成长袖口成为主要风险来源。",
          "target": "growth"
        },
        {
          "point": "价值正倾斜方向合理，尤其DIVIDEND_RATE和盈利收益率因子能与大盘防守组合协同；但style_tilt_suggestion=0.35偏高，BP_MRQ与EP_TTM近期回撤压力较大，建议价值更多通过高股息和稳健EP表达，而不是扩大纯BP风险。",
          "target": "value"
        },
        {
          "point": "小盘观点没有裸多小市值是正确的，但负size袖口中ABCM_V3_LONG的beta暴露约0.658且size暴露约-0.507，和当前高波动、最大回撤10%的目标冲突；UMR与股东户数类因子可作弹性补充，不应抵消大盘防守预算。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "feature_pack只提供factor_correlation_snapshot的top_abs_corr_pairs，未提供本次所选因子的完整两两相关矩阵。",
        "未提供组合层面的跟踪误差、行业偏离、风格暴露和最大回撤约束求解结果。",
        "行业状态仅有中信一级行业代码、数量和收益排序，缺少行业名称映射及行业内大盘因子有效性拆分。",
        "CNE5资源仅用于截至2024-01-30可见的暴露状态，未使用官方风格收益序列验证本期风格收益。",
        "factor_pool.analysis_ic_missing_count为1，且部分latest_non_null为0的因子未做临时替代。"
      ],
      "defense": "大盘风格本期应保留但不扩大，建议组合层将large_cap style tilt控制在约0.15。理由是CSI800自身已有较高size基准暴露，继续加大纯size会降低相对收益弹性；但当前市场下跌、高beta拥挤、估值便宜且股息率高，正size叠加负beta、低波、低换手和盈利质量的组合更符合年化相对收益10%、最大回撤10%的约束。",
      "factor_weight_revision": {
        "DIVIDEND_RATE": 0.2,
        "EP_TTM": 0.06,
        "LONG_MOMENTUM": 0.08,
        "NP_YTD": 0.26,
        "STD_3M": 0.24,
        "TURNOVER_1M": 0.16
      },
      "researcher": "large_cap",
      "risk_notes": [
        "不使用MKT_CAP或SM_MKT_CAP直接表达大盘，因为二者在feature pack中的CNE5 size暴露为-0.424，且近20/60日IC均值为-0.274/-0.164。",
        "EP_TTM虽然有正size和高earnings_yield暴露，但近20日group_top_relative_drawdown约-13.6%，权重降至6%。",
        "STD_3M、TURNOVER_1M、LONG_MOMENTUM均带明显负beta，若2024-01-31后出现高beta急反弹，防守型大盘袖口可能短期落后。",
        "NP_YTD近20/60日IC较强且size暴露约0.312，但long-short回撤较深，实际组合应由行业、个股集中度和换手约束控制。",
        "本建议只是因子配置判断，不包含组合优化、跟踪误差、行业偏离或风格暴露约束结果。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/01_round_1_large_cap.json",
    "role": "large_cap",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "小盘袖口本轮应保留小幅负size暴露，但不能把风险预算押给纯小市值。2024-01-30可见状态显示CSI800估值处于极低分位、股息率处于高分位、fed_spread为正，但市场近20/60日仍显著下跌且beta暴露处于高分位；这对小盘弹性有利有弊。我的判断是：小盘配置只做卫星增强，用UMR_2M、UMR_3M和HOLDER_NUMBER_INCREASE表达小盘/中小盘反弹中的资金与筹码改善，用EP_OLS_TTM补估值保护，用ABCM_V3_SHORT保留强IC但压低第三方score-only集中度，ABCM_V3_LONG只保留低权重弹性。纯SM_MKT_CAP在asof IC和回撤上均不支持作为主因子。",
      "critiques": [
        {
          "point": "成长观点使用OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y等稳定盈利成长信号是合理的，但growth和beta均处高分位，若成长袖口权重过高，会和小盘弹性共同放大高beta风险；ABCM_V3_SHORT同时被成长和小盘引用，需要在管理人层面限总暴露。",
          "target": "growth"
        },
        {
          "point": "价值观点的DIVIDEND_RATE、DIV_RATIO、EP_OLS_TTM适合当前低估值和高股息环境，可作为小盘袖口的风险缓冲；但BP_MRQ近20日回撤较深，不宜和小盘反弹因子一起形成高波动逆势押注。",
          "target": "value"
        },
        {
          "point": "大盘观点强调低beta、低波和股息防守有助于控制组合回撤，但如果大盘袖口过强，会削弱小盘袖口在市场修复阶段的弹性来源；建议大盘只承担防守锚，小盘保留有限负size敞口。",
          "target": "large_cap"
        },
        {
          "point": "上一版小盘配置中ABCM_V3_LONG/SHORT合计35%偏高，且ABCM_V3_LONG beta暴露较高；本轮应降低第三方score-only和高beta弹性权重，把更多预算放在UMR与股东户数改善这类回撤相对可控信号。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "feature_pack只提供相关性摘要和top_abs_corr_pairs，未提供本轮所选小盘因子的完整两两相关矩阵。",
        "resource未提供行业名称映射、行业内小盘容量约束和行业内IC拆分。",
        "resource未提供组合层优化后的跟踪误差、行业偏离、风格暴露和最大回撤估计，本意见只给因子配置建议。",
        "ABCM_V3_LONG和ABCM_V3_SHORT为第三方score-only因子，resource未提供可复算底层逻辑。"
      ],
      "defense": "小盘风险预算建议保留但降低到温和负size。理由是CSI800基准本身偏大盘，完全放弃小盘会损失估值极低后的修复弹性；但2024-01-30前市场仍处急跌、高波动和高beta环境，裸小盘和纯市值因子不符合最大回撤10%的目标。因此小盘袖口应以小盘相关但有IC支撑、回撤较可控的动量/筹码/估值信号表达，目标是贡献弹性而不是成为主风险源。",
      "factor_weight_revision": {
        "ABCM_V3_LONG": 0.06,
        "ABCM_V3_SHORT": 0.2,
        "EP_OLS_TTM": 0.12,
        "HOLDER_NUMBER_INCREASE": 0.22,
        "UMR_2M": 0.22,
        "UMR_3M": 0.18
      },
      "researcher": "small_cap",
      "risk_notes": [
        "不使用SM_MKT_CAP作为主因子，因为其近20/60日IC为负且long_short_drawdown较大。",
        "ABCM_V3_SHORT和ABCM_V3_LONG为第三方score-only因子，解释性和可复算性弱，合计权重从35%下调至26%。",
        "ABCM_V3_LONG具有较强负size但beta暴露偏高，在当前beta高分位和市场下跌环境下只能保留小权重。",
        "UMR_2M与UMR_3M同属动量/反转相关信号，存在相关性和拥挤风险，管理人层面应检查与其他袖口动量因子的叠加。",
        "小盘袖口建议配合价值和大盘防守袖口使用，避免组合层出现高beta、低流动性和行业偏离的共振。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/01_round_1_small_cap.json",
    "role": "small_cap",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "本轮我维持成长袖口温和正向配置，但不主张成长成为组合主风险源。2024-01-30之前可见信息显示，OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y、NP_TTM_YOY_STB_2Y、NP_ADJUST等成长/业绩修正因子近20日和近60日IC仍然较强，说明盈利增长线索有配置价值；但市场近20/60日仍显著下跌，20日波动偏高，CNE5 growth和beta截面状态处于高分位，成长暴露天然容易叠加高beta。因此本轮成长配置从进攻型成长进一步收敛为稳健盈利增长+业绩修正，降低高弹性残差和第三方score-only权重，并接受价值、高股息、低波和大盘质量作为组合主防守锚。",
      "critiques": [
        {
          "point": "上一轮成长已把ABCM_V3_SHORT和NP_G_LOG_OLS_RESID降权，方向正确；但在价值、大盘和小盘均提示高beta风险后，成长袖口还应进一步突出稳定增长因子，把第三方score-only和高回撤残差信号压到卫星位置。",
          "target": "growth"
        },
        {
          "point": "价值组强调高股息、分红比率和盈利收益率残差，符合当前低估值、高股息率和FED spread较厚的状态；但价值若过度防守，可能低估了成长因子在2024-01-30前已出现的20/60日IC改善，应保留一部分稳定成长预算补足目标10%年化相对收益。",
          "target": "value"
        },
        {
          "point": "大盘组以NP_YTD、STD_3M、TURNOVER_1M和DIVIDEND_RATE表达低beta防守，而不是直接押市值因子，这对最大回撤10%的目标是必要约束；但大盘防守不宜完全挤出成长预算，否则组合可能过度依赖股息和低波，修复弹性不足。",
          "target": "large_cap"
        },
        {
          "point": "小盘组继续回避SM_MKT_CAP并降低ABCM_V3_LONG/SHORT合计权重是合理的；但ABCM_V3_SHORT同时被成长和小盘引用，管理人层面必须做总暴露限额，避免第三方score-only信号在两个袖口重复放大。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "未提供本轮所选成长因子的完整两两相关矩阵，只能根据相关摘要、因子属性和同源关系控制重复暴露。",
        "未提供行业内成长因子IC、行业名称映射和行业容量约束，无法判断成长信号是否集中于少数行业。",
        "未提供组合优化后的beta、行业偏离、风格暴露、跟踪误差和最大回撤预测，本意见只给因子配置建议。",
        "ABCM_V3_SHORT为第三方score-only因子，resource未提供可复算底层逻辑。"
      ],
      "defense": "成长风格应保留温和风险预算，理由是多只稳定成长与业绩修正因子在asof前短中期IC持续占优，能够提供价值和低波之外的收益弹性；但成长预算应低于价值和防守质量预算，因为growth与beta状态偏拥挤、市场仍处下跌和高波动环境。我的最终建议是成长袖口以OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y、NP_TTM_YOY_STB_2Y为核心，NP_ADJUST辅助，NP_G_LOG_OLS_RESID和ABCM_V3_SHORT只作为卫星增强。",
      "factor_weight_revision": {
        "ABCM_V3_SHORT": 0.05,
        "NP_ADJUST": 0.17,
        "NP_G_LOG_OLS_RESID": 0.1,
        "NP_Q_YOY_STB_2Y": 0.22,
        "NP_TTM_YOY_STB_2Y": 0.2,
        "OP_Q_YOY_STB_2Y": 0.26
      },
      "researcher": "growth",
      "risk_notes": [
        "建议成长风格整体tilt控制在温和正向区间，不应高于价值和大盘防守袖口。",
        "CNE5 growth与beta状态处于高分位，成长因子必须由组合层控制beta、行业偏离和单因子集中度。",
        "NP_G_LOG_OLS_RESID近60日IC强，但覆盖较低且回撤压力更高，本轮进一步降为10%。",
        "ABCM_V3_SHORT为第三方score-only因子，并被小盘袖口同时引用，本轮成长内仅保留5%。",
        "稳定增长因子之间存在同源和高相关风险，OP、NP、TTM增长信号不能被视为完全独立分散。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/02_round_2_growth.json",
    "role": "growth",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "本轮我维持价值风格为全组合核心正向预算，但比初始意见更强调防守型价值，而不是纯低PB反转。2024-01-30之前可见信息显示，中证800 PE_TTM与PB_LF处于5年极低分位，股息率处于5年极高分位，FED spread约6.05个百分点，价值赔率明确；同时指数近20/60/120日收益均为负、20日波动偏高、CNE5 beta处于高分位，说明低估值修复不能以高回撤的纯BP或单一EP暴露实现。价值袖口建议以DIVIDEND_RATE、DIV_RATIO、EP_OLS_TTM为主，EP_TTM和BP_MRQ仅保留弹性仓位，SP_LOG_OLS_RESID作为估值残差补充，QUALITY_VALUE_BLEND只做小权重质量约束信号。",
      "critiques": [
        {
          "point": "成长组在OP_Q_YOY_STB_2Y、NP_Q_YOY_STB_2Y、NP_TTM_YOY_STB_2Y上的配置有短期IC支持，适合作为进攻腿；但growth与beta暴露均处高分位，ABCM_V3_SHORT又被成长和小盘同时引用，成长预算不应压过高股息和盈利收益率这类低回撤价值预算。",
          "target": "growth"
        },
        {
          "point": "大盘组用NP_YTD、STD_3M、TURNOVER_1M和DIVIDEND_RATE表达低beta防守较合理；但DIVIDEND_RATE与价值袖口高度重合，管理人层面应统一去重，避免把高股息单因子重复计权成过度集中风险。",
          "target": "large_cap"
        },
        {
          "point": "小盘组降低裸小市值和ABCM_V3_LONG权重是必要的；但ABCM_V3_SHORT、UMR_2M、UMR_3M仍带有弹性和动量/反转拥挤风险，建议只作为卫星，不应抵消价值与大盘防守袖口对最大回撤10%目标的约束。",
          "target": "small_cap"
        },
        {
          "point": "上一轮价值方案方向正确，但QUALITY_VALUE_BLEND的validation_status为null，且BP_MRQ与EP_TTM短期回撤压力仍高；本轮应把主权重进一步集中在DIVIDEND_RATE、DIV_RATIO、EP_OLS_TTM，降低未验证混合因子和纯估值弹性因子的解释风险。",
          "target": "value"
        }
      ],
      "data_gaps": [
        "未提供所选价值因子的完整两两相关矩阵，只能根据因子定义和相关摘要控制同源重复。",
        "未提供组合优化后的行业偏离、beta暴露、跟踪误差、换手和最大回撤预测，本意见只给价值袖口配置建议。",
        "CNE5资源仅支持暴露状态判断，未提供截至2024-01-30可用的官方风格收益序列验证价值风格收益。",
        "部分RECON价值因子最新分数停在2023-12-29或2023-12-31，本轮未作为主配置依据。",
        "QUALITY_VALUE_BLEND的validation_status为null，缺少已验收状态支持。"
      ],
      "defense": "价值风格应保留较高但不极端的风险预算。低PE、低PB、高股息和较厚FED spread共同支持价值赔率，而DIVIDEND_RATE、DIV_RATIO和EP_OLS_TTM在asof前IC、覆盖和防守属性上优于纯BP。为了匹配年化相对收益10%与最大回撤10%的目标，价值袖口应承担组合防守底仓和估值修复收益来源，但需要通过因子去重、行业中性、beta约束和单因子上限避免高股息或低PB单边拥挤。",
      "factor_weight_revision": {
        "BP_MRQ": 0.05,
        "DIVIDEND_RATE": 0.34,
        "DIV_RATIO": 0.21,
        "EP_OLS_TTM": 0.22,
        "EP_TTM": 0.08,
        "QUALITY_VALUE_BLEND": 0.05,
        "SP_LOG_OLS_RESID": 0.05
      },
      "researcher": "value",
      "risk_notes": [
        "DIVIDEND_RATE与large_cap袖口重复出现，组合层应按全局单因子权重上限处理。",
        "BP_MRQ的value_btop暴露强，但近20日组内相对回撤和多空回撤压力较大，只能保留低权重。",
        "EP_TTM短期IC较强但回撤偏高，主要由EP_OLS_TTM承担盈利收益率暴露。",
        "QUALITY_VALUE_BLEND的validation_status为null，权重限制在5%，只作为质量价值约束补充。",
        "市场截至2024-01-30仍处下跌和高波动状态，价值修复可能延迟，需要组合层控制beta、行业偏离、个股集中度和换手。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/02_round_2_value.json",
    "role": "value",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "我维持大盘袖口温和正暴露，且比第一轮更明确地把它定位为组合防守锚，而不是收益主引擎。截至2024-01-30可见信息显示，中证800估值极低、股息率极高、FED spread约6.05个百分点，权益赔率有吸引力；但近20/60/120日收益仍为负，20日波动约18.74%，CNE5 beta截面均值处于1年高分位附近。CSI800基准本身size加权均值约0.615，已经显著高于截面均值约0.044，所以不应继续用纯市值因子加大盘，而应通过NP_YTD、STD_3M、TURNOVER_1M、DIVIDEND_RATE、LONG_MOMENTUM和少量EP_TTM构建正size、负beta、低波、低换手、盈利和股息共同约束的防守型增强。",
      "critiques": [
        {
          "point": "成长组第二轮将ABCM_V3_SHORT降权、强调稳定盈利增长是合理的；但growth和beta暴露均处高分位，成长袖口仍应低于价值与大盘防守预算，避免在市场继续下跌时放大回撤。",
          "target": "growth"
        },
        {
          "point": "价值组转向高股息、分红质量和EP_OLS_TTM，降低BP_MRQ与EP_TTM，是当前低估值高波动环境下更稳健的表达；但DIVIDEND_RATE与大盘袖口重合明显，管理人层面需要去重，不能把高股息当成两份独立风险预算。",
          "target": "value"
        },
        {
          "point": "小盘组降低ABCM_V3_LONG/SHORT合计权重并回避SM_MKT_CAP是必要的；但UMR_2M、UMR_3M与ABCM类弹性信号仍可能在高beta反弹或下跌延续中带来较大风格波动，不能抵消大盘袖口的防守预算。",
          "target": "small_cap"
        },
        {
          "point": "我方第一轮继续保留EP_TTM和LONG_MOMENTUM有一定收益弹性，但EP_TTM短期回撤压力偏高、LONG_MOMENTUM在急跌后有拥挤反转风险，本轮进一步压低二者，把预算转向STD_3M、TURNOVER_1M和NP_YTD。",
          "target": "large_cap"
        }
      ],
      "data_gaps": [
        "未提供本轮所选大盘因子的完整两两相关矩阵，只能根据top_abs_corr_pairs和因子属性控制重复暴露。",
        "未提供组合优化后的跟踪误差、行业偏离、风格暴露和最大回撤估计，本意见只给因子配置建议。",
        "行业状态缺少行业名称映射和行业内大盘因子有效性拆分，无法判断防守因子是否集中在少数行业。",
        "CNE5资源仅用于暴露状态判断，未提供截至2024-01-30可用的官方风格收益序列用于验证大盘风格收益。",
        "factor_pool存在analysis_ic_missing_count=1，且部分validation_status为null或latest_non_null异常的因子未被临时替代。"
      ],
      "defense": "大盘风格本期应保留约0.15的温和正风险预算。理由不是押注大盘相对小盘单边占优，而是用大盘相关的低beta、低波、低换手、股息和盈利质量信号降低组合回撤，使成长和小盘弹性袖口有风险预算空间。纯MKT_CAP/SM_MKT_CAP在asof前IC方向和回撤表现均不支持直接使用；当前更适合用正size但负beta的防守型因子组合表达大盘职责。",
      "factor_weight_revision": {
        "DIVIDEND_RATE": 0.19,
        "EP_TTM": 0.05,
        "LONG_MOMENTUM": 0.06,
        "NP_YTD": 0.27,
        "STD_3M": 0.26,
        "TURNOVER_1M": 0.17
      },
      "researcher": "large_cap",
      "risk_notes": [
        "不建议使用MKT_CAP或SM_MKT_CAP直接表达大盘，因为其asof前近20/60日IC为负，且与本期防守增强目标不一致。",
        "DIVIDEND_RATE与价值袖口高度重合，组合层需要统一计量，避免高股息暴露重复放大。",
        "STD_3M、TURNOVER_1M和LONG_MOMENTUM均有较强负beta属性，若2024-01-31后高beta急反弹，大盘防守袖口可能短期落后。",
        "NP_YTD近20/60日IC强且有正size暴露，但long-short回撤不低，实际落地应控制行业、个股集中度和换手。",
        "EP_TTM保留为低权重收益率补充，因其近20日group_top_relative_drawdown超过10%目标口径，不适合作为大盘袖口主仓。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/02_round_2_large_cap.json",
    "role": "large_cap",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "我在第二轮继续建议保留小幅负size暴露，但进一步压低小盘袖口的进攻性。四组意见已经形成较清晰共识：2024-01-30前可见的低估值、高股息和较厚FED spread支持权益修复赔率，但近20/60日市场仍下跌、20日波动较高且CNE5 beta处于高分位，不能把2024-01-31调仓押成高beta小盘反弹。小盘袖口应作为卫星弹性来源，而不是主风险预算；因子上保留UMR_2M、UMR_3M和HOLDER_NUMBER_INCREASE作为小盘相关的动量/筹码改善信号，用EP_OLS_TTM和少量DIVIDEND_RATE提供估值与股息缓冲，ABCM_V3_SHORT保留但继续降权，ABCM_V3_LONG只作为极低权重弹性因子。",
      "critiques": [
        {
          "point": "成长组第二轮降低ABCM_V3_SHORT和NP_G_LOG_OLS_RESID权重是必要的；稳定盈利成长信号可保留进攻腿，但growth和beta高分位意味着成长与小盘弹性不能同时放大。",
          "target": "growth"
        },
        {
          "point": "价值组强调DIVIDEND_RATE、DIV_RATIO和EP_OLS_TTM更符合当前低估值和回撤约束，我赞同；但QUALITY_VALUE_BLEND validation_status为null，应维持低权重，不能替代已验证的股息和EP类因子。",
          "target": "value"
        },
        {
          "point": "大盘组用STD_3M、NP_YTD、TURNOVER_1M表达正size负beta防守是本期组合的必要锚；但若大盘袖口过重，会削弱小盘卫星在估值修复阶段的弹性贡献。",
          "target": "large_cap"
        },
        {
          "point": "上一轮小盘方案方向正确，但ABCM_V3_SHORT仍有20%且ABCM_V3_LONG仍带高beta风险；第二轮应继续压低第三方score-only合计权重，并把部分预算迁移到EP_OLS_TTM、DIVIDEND_RATE等防守信号。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "feature_pack只提供相关性摘要和top_abs_corr_pairs，未提供本轮所选小盘因子的完整两两相关矩阵。",
        "resource未提供行业名称映射、行业内小盘容量约束和行业内IC拆分。",
        "resource未提供组合层优化后的跟踪误差、行业偏离、风格暴露和最大回撤估计，本意见只给因子配置建议。",
        "ABCM_V3_LONG和ABCM_V3_SHORT为第三方score-only因子，resource未提供可复算底层逻辑。",
        "部分因子validation_status为null或latest_non_null异常，本轮未把这些因子作为小盘主配置。"
      ],
      "defense": "小盘风险预算不应取消，因为CSI800基准本身偏大盘，完全放弃负size会损失低估值修复后的弹性；但当前纯SM_MKT_CAP的asof IC和回撤均不支持裸小盘。因此我建议小盘袖口只保留轻度负size和有限弹性，核心目标是补充收益来源，而不是对抗价值、高股息和低beta防守主线。",
      "factor_weight_revision": {
        "ABCM_V3_LONG": 0.04,
        "ABCM_V3_SHORT": 0.12,
        "DIVIDEND_RATE": 0.1,
        "EP_OLS_TTM": 0.16,
        "HOLDER_NUMBER_INCREASE": 0.22,
        "UMR_2M": 0.2,
        "UMR_3M": 0.16
      },
      "researcher": "small_cap",
      "risk_notes": [
        "不使用SM_MKT_CAP作为主因子，因为其近20/60日IC为负且long_short_drawdown较大。",
        "ABCM_V3_LONG和ABCM_V3_SHORT为第三方score-only因子，合计权重降至16%，避免解释性弱信号成为主风险源。",
        "UMR_2M与UMR_3M同属动量/反转相关信号，存在同源和拥挤风险，组合层需要检查与其他袖口动量因子的叠加。",
        "DIVIDEND_RATE同时被价值和大盘袖口引用，管理人层面应统一去重，避免高股息单因子被重复放大。",
        "小盘袖口应配合beta、行业偏离、低流动性和个股集中度约束使用，否则不满足最大回撤10%的目标。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-01-31/executed/02_round_2_small_cap.json",
    "role": "small_cap",
    "round": 2,
    "stage": "round"
  }
]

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
