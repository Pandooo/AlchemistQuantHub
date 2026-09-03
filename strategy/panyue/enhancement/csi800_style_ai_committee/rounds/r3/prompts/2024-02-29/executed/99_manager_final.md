你是 AQH AI 委员会策略流程中的 manager。

会议阶段: manager_final_decision
会议问题: 请基于2024-02-28之前可见的中证800(800只)、全标准因子池(186个)、CNE5风格暴露、估值/FED/换手/行业状态，为2024-02-29月末调仓给出指数增强因子配置建议，目标年化相对收益10%、最大回撤10%。

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 允许读取下方 resource_manifest 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 你只做判断和配置建议; 不做组合优化、不跑回测、不写文件。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{
  "asof_date": "2024-02-28",
  "factor_count": 186,
  "feature_pack_hash": "b219b1fad7f9de416e50cd076f3895680834a22289a3834e9de52156b8b8e0e8",
  "feature_pack_path": "/Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-02-29.json",
  "market_state_keys": [
    "fed_model",
    "index_indicators",
    "industry",
    "returns",
    "turnover"
  ],
  "rebalance_date": "2024-02-29",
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
  "asof_date": "2024-02-28",
  "feature_pack_hash": "b219b1fad7f9de416e50cd076f3895680834a22289a3834e9de52156b8b8e0e8",
  "feature_pack_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2024-02-29.json",
  "rebalance_date": "2024-02-29",
  "resource_manifest_hash": "3ba65511aa375dcaddb5089c7aa95c6dc144eef12ff0e4aee66c6efb1bd31c9a",
  "resources": [
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "a5e75b4407b8705814e965c35d9eba50a27b3562cf2270df0526670acada55cb",
      "metadata_md": ".data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.md",
      "name": "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight",
      "role": "benchmark_weight",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "bfd62865e8af7ab2b7f0f5b18ffae6da84f07daa0c0a865be739d05c0c5921be",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_beta.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_beta",
      "role": "beta",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "daec5daedd7fae04198c4cd07c521a8cfb8f062824949637b020441bca919ce2",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm",
      "role": "dividend_yield_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "7088b55a53144d83b90579ed87ac01f8b6097d3af2ea3fe6272b0190f3726634",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_earnyild.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
      "role": "earnings_yield",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "b5bf974b3a2274ee3cf2746e2c51f306aa89faec953301eacd8201eef9f35d36",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_free_circulation_market_value.md",
      "name": "ricequant_cn_eq_index_indicator_1d_free_circulation_market_value",
      "role": "free_circulation_market_value",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "3c5e5f9cd91d43a3737c160b8193b659bdbbfe4578ca6c20a02b165cd85a434f",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_growth",
      "role": "growth",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "afc3010f5c6a45643e8aa5a8c7ab280f00729b888067f0e2e947bc1fbcbdf71d",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_quote_1d_close.md",
      "name": "ricequant_cn_eq_index_quote_1d_close",
      "role": "index_close",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "b3cb7db0bba75fb4163641f34f16581be594b113254cad1838ee4ac711630fa4",
      "metadata_md": ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.md",
      "name": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
      "role": "industry_zx1",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "0da951c988bbf725aae40b5488d261a1a83496ff82b03fd4d511d0221d78e3e1",
      "metadata_md": ".data/matrix/wind_cn_eq_stock_market_1d_wanda_return.md",
      "name": "wind_cn_eq_stock_market_1d_wanda_return",
      "role": "market_wanda_return",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "13c175de3726c8301807cca0338a9326c5631f6474097c184c554f7c0c01561e",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pb_lf.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pb_lf",
      "role": "pb_lf",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "8808d1af39201bbc9e42b1cf060b2cde7cb5359e54f4d6c89352979c652283da",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pb_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pb_ttm",
      "role": "pb_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "7cd67d00b7f78a95b53e9e1f2100c1c855d7806a28479fb626c5bf6850c10f9f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_pe_ttm.md",
      "name": "ricequant_cn_eq_index_indicator_1d_pe_ttm",
      "role": "pe_ttm",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "3b3ff95298adc3d43b887ab8a9f423301c66dd808a712a5655b05b0ad3aa1834",
      "metadata_md": ".data/matrix/gild_cn_fi_rate_1d_yield_rate.md",
      "name": "gild_cn_fi_rate_1d_yield_rate",
      "role": "rf_yield_curve",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "4bc9a382589988c1057ea1e8d97507b335d274f546e9f48a19ab4ec07081eed8",
      "metadata_md": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.md",
      "name": "mkt_cn_eq_stock_barra_cne5_1d_size",
      "role": "size",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "81739a1f10704b9a7ca0699b65df62136514f766a5dd95a4770ae25a73d3a63f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md",
      "name": "ricequant_cn_eq_stock_quote_1d_close",
      "role": "stock_close",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "0177cf3eafa3d15b839371ca1a77a42ae97f759ce584f2334ed4af01bd2c3aa8",
      "metadata_md": ".data/matrix/ricequant_cn_eq_index_indicator_1d_total_market_value.md",
      "name": "ricequant_cn_eq_index_indicator_1d_total_market_value",
      "role": "total_market_value",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "f7139cfdac3ab9d4530026de7d674f598a62d6b3eb98bdb80a21a32e8e8a4b7f",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.md",
      "name": "ricequant_cn_eq_stock_turnover_1d_month",
      "role": "turnover_month",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
      "metadata_hash": "bb5499ab9edf47621bde0fd12028035cafa3451e0e463fdfd6f14184f5bcb466",
      "metadata_md": ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md",
      "name": "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
      "role": "universe",
      "source_type": "matrix"
    },
    {
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-01-31",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
      "max_observed_date": "2024-02-28",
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
        "OP_TTM_YOY在2024-02-28截面latest_non_null为0，虽然历史IC字段存在，但当前截面不可用于本次配置。",
        "RECON_DELTA_ROE、RECON_QUART_NP_YOY、SINGLE_QTR_ROE_YOY_RATE的可观察因子缓存或截面信息滞后到2024-01-31，未纳入主推。",
        "全池analysis_ic_missing_count为1，MOMENTUM_TURNOVER在asof前IC为空；该缺口非成长主信号但应在组合层记录。",
        "NP_TTM_YOY的validation_status为空，本建议因其PIT历史IC较强而低权重使用，需组合层复核。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-02-28，rebalance_date=2024-02-29，CSI800样本数800，标准因子可用分数186/186。",
        "FED模型显示权益收益率0.08018，10年国债收益率0.02338，FED spread为0.05681，利率5年分位为0.00080。",
        "指数估值处于低位：PE_TTM=12.47124且5年分位0.09151，PB_TTM=1.23826且5年分位0.07007，股息率TTM=0.02565且5年分位0.92745。",
        "CNE5 growth截面均值为0.15060，1年分位0.81481；earnings_yield截面均值1年分位0.06173；size截面均值1年分位0.03704。",
        "SUE在asof前IC最新值0.21701，20日IC均值0.15061，60日IC均值0.15220，20日覆盖率0.9975。",
        "NP_TTM_YOY在asof前IC最新值0.21814，20日IC均值0.11299，60日IC均值0.14601，20日覆盖率0.9275。",
        "FORECAST_NP_YOY_FY2在asof前20日IC均值0.12274、20日IR为3.24576，60日IC均值0.10136。",
        "NP2_Q_YOY在asof前20日IC均值0.07455、60日IC均值0.09621，20日覆盖率0.99381。",
        "ROE_PROTECTOR对CNE5 growth暴露为0.33484，对earnings_yield暴露为0.35718，beta暴露为-0.15454。",
        "NP_G_LOG_OLS_RESID在asof前IC最新值0.24058，60日IC均值0.19231，20日long-short drawdown约-0.22711。"
      ],
      "factor_weight_suggestion": {
        "FORECAST_NP_YOY_FY2": 0.16,
        "NP2_Q_YOY": 0.14,
        "NP_G_LOG_OLS_RESID": 0.12,
        "NP_TTM_YOY": 0.18,
        "ROE_PROTECTOR": 0.12,
        "SUE": 0.2,
        "SUR": 0.08
      },
      "preferred_factors": [
        "SUE",
        "NP_TTM_YOY",
        "FORECAST_NP_YOY_FY2",
        "NP2_Q_YOY",
        "ROE_PROTECTOR",
        "NP_G_LOG_OLS_RESID",
        "SUR"
      ],
      "researcher": "growth",
      "risk_notes": [
        "2024-02-28中证800近20日收益为0.06699，20日波动为0.24487，且换手中位数2年分位为0.95267，成长信号存在短期拥挤和反转风险。",
        "CNE5 beta截面均值1年分位为0.92593，本期不建议把成长暴露与高beta暴露叠加放大。",
        "FORECAST_NP_YOY_FY2和ROE_PROTECTOR的20日long-short drawdown分别约为-0.48367和-0.56448，单因子权重需要受控。",
        "FY2预测类、Wind/OP变体、EPS_ACCELERATION族、NP2_Q_YOY与UEPERC存在完全重复或近似重复信号，本建议只取每组一个代表因子。"
      ],
      "style_tilt_suggestion": 0.25,
      "view": "低利率与低估值环境支持温和成长进攻，但市场已出现20日快速反弹、换手处于高分位、CNE5 beta状态偏高，因此本期成长配置应偏盈利兑现、预期改善和低beta成长，避免高beta纯弹性成长。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/00_initial_growth.json",
    "role": "growth",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "VALUE_BLEND与KLINE_CSP_PROXY在2024-02-28 latest_non_null=0，不能用于本次价值配置。",
        "EXPECTED_DIVIDEND_YIELD及多项RECON_*价值因子最新观测停在2024-01-31，未更新到asof_date=2024-02-28，因此不作为主推荐。",
        "CNE5矩阵元数据说明2001年后dret风格收益不可用，本次只能依据CNE5暴露水平、估值状态和因子历史IC，不能直接使用近期value风格收益序列。",
        "factor_pool显示analysis_ic_missing_count=1，存在一个因子的IC分析缺失。"
      ],
      "evidence": [
        "feature_pack asof_date=2024-02-28，rebalance_date=2024-02-29，factor_count=186，available_score_count=186。",
        "CSI800 PE_TTM=12.4712，5年分位0.0915；PB_LF=1.2088，5年分位0.0709；股息率TTM=2.5653%，5年分位0.9275。",
        "FED模型显示权益盈利收益率8.0185%，10年国债收益率2.3376%，fed_spread=5.6809%，无风险利率5年分位0.0008。",
        "CNE5 value_btop截面均值1年分位0.1852，earnings_yield截面均值1年分位0.0617，价值暴露本身不处于高拥挤分位。",
        "DIVIDEND_RATE覆盖800/800，60日IC均值0.2115、IR 0.8333，120日IC均值0.1192；近20日top组相对回撤-1.31%、long-short回撤-7.37%。",
        "EP_TTM覆盖800/800，60日IC均值0.2401、IR 0.9250，120日IC均值0.1097；对earnings_yield暴露0.7764。",
        "EP_TTM_PCT_1Y近20日IC均值0.1776、IR 1.4974，60日IC均值0.1211、IR 1.1202，用于补充相对历史估值修复信号。",
        "SP_LOG_OLS_RESID近60日IC均值0.1406、IR 0.7891，最新IC 0.1341；近20日long-short回撤-9.85%，接近10%风险约束所以权重控制在0.15。",
        "BP_MRQ对value_btop暴露0.8945、对earnings_yield暴露0.5118，是纯价值锚，但近20日IC均值-0.2646，因此仅保留0.10权重。"
      ],
      "factor_weight_suggestion": {
        "BP_MRQ": 0.1,
        "DIVIDEND_RATE": 0.3,
        "EP_TTM": 0.25,
        "EP_TTM_PCT_1Y": 0.2,
        "SP_LOG_OLS_RESID": 0.15
      },
      "preferred_factors": [
        "DIVIDEND_RATE",
        "EP_TTM",
        "EP_TTM_PCT_1Y",
        "SP_LOG_OLS_RESID",
        "BP_MRQ"
      ],
      "researcher": "value",
      "risk_notes": [
        "传统价值短期承压：BP_MRQ近20日IC均值-0.2646，EP_TTM近20日IC均值-0.0891，DIVIDEND_RATE近20日IC均值-0.1151。",
        "换手环境偏热：CSI800成分股月换手率中位数2年分位为0.9527，月末调仓交易冲击和拥挤反转风险较高。",
        "指数近20日反弹6.6990%且20日波动率24.49%，高beta反弹延续时，低beta价值组合可能阶段性落后。",
        "因子池相关性快照存在多组abs_corr=1.0，价值内部不宜堆叠同源重复信号；BP_MRQ只给低权重。"
      ],
      "style_tilt_suggestion": 0.35,
      "view": "2024-02-28可见信息显示CSI800整体估值处在5年低分位、FED spread很高，价值配置有中期胜率依据；但近20日市场快速反弹、换手升至高分位，传统BP/EP/股息类价值因子短期IC转弱，因此建议正向但不激进的价值暴露，优先用股息率和盈利收益率承接估值修复，控制纯BP暴露。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/00_initial_value.json",
    "role": "value",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "AOG、KLINE_CSP_PROXY、MOMENTUM_TURNOVER、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28的latest_non_null为0。",
        "MOMENTUM_TURNOVER的ic_series状态为empty_before_asof。",
        "MKT_CAP与SM_MKT_CAP在本期feature pack中的score、IC和style_exposure完全一致，无法区分大盘/小盘方向。"
      ],
      "evidence": [
        "feature pack asof_date为2024-02-28，rebalance_date为2024-02-29，CSI800样本数为800，全标准因子池可用score数量为186。",
        "中证800估值处于低位：PE_TTM为12.4712、5年分位9.15%；PB_TTM为1.2383、5年分位7.01%；股息率TTM为2.5653%、5年分位92.75%。",
        "FED模型中权益盈利收益率为8.0185%，10年期利率为2.3376%，fed_spread为5.6809%，10年期利率5年分位0.08%。",
        "CNE5 size暴露：CSI800截面均值为-0.0272、1年分位3.70%，基准权重加权均值为0.6048。",
        "NP_TTM的style_size为0.3290，60日IC均值0.2474，120日IC均值0.0913。",
        "EP_TTM的style_size为0.2362，60日IC均值0.2401，120日IC均值0.1097。",
        "STD_1M的style_size为0.5327，beta暴露为-0.8319，60日IC均值0.1890，120日IC均值0.1294。",
        "ABCM_V3_SHORT的style_size为0.3108，60日IC均值0.1605，120日IC均值0.1105，20日组内相对回撤为-2.19%。",
        "OP_TTM的style_size为0.3346，60日IC均值0.2077，20日组内相对回撤为-3.59%。",
        "QFII_MKTCAP的style_size为0.5134，20日IC均值0.1649，60日IC均值0.1043。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_SHORT": 0.18,
        "EP_TTM": 0.2,
        "NP_TTM": 0.22,
        "OP_TTM": 0.12,
        "QFII_MKTCAP": 0.1,
        "STD_1M": 0.18
      },
      "preferred_factors": [
        "NP_TTM",
        "EP_TTM",
        "STD_1M",
        "ABCM_V3_SHORT",
        "OP_TTM",
        "QFII_MKTCAP"
      ],
      "researcher": "large_cap",
      "risk_notes": [
        "中证800近20日已反弹6.70%，但20日波动率24.49%高于60日18.88%和120日15.94%，追高beta或纯动量容易放大回撤。",
        "全市场换手中位数2年分位为95.27%，拥挤度偏高，应控制高换手和短期交易型因子的权重。",
        "MKT_CAP和SM_MKT_CAP在feature pack中表现完全相同，且style_size为-0.4507，不适合作为本期明确的大盘正向信号。",
        "QFII_MKTCAP的20日和60日IC较强，但20日组内相对回撤为-33.89%，仅建议作为卫星权重。"
      ],
      "style_tilt_suggestion": 0.15,
      "view": "本期建议温和正向大盘倾斜，避免直接用纯市值因子追大盘；更适合用盈利规模、估值收益率、低波/低beta和机构持仓金额来获得接近大盘风格的防守型超额。估值与股债性价比支持加风险预算，但换手拥挤和短期反弹后波动较高，不建议把大盘倾斜推到激进水平。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/00_initial_large_cap.json",
    "role": "large_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "data_gaps": [
        "factor_pool.analysis_ic_missing_count为1；MOMENTUM_TURNOVER的ic_series状态为empty_before_asof且latest_non_null为0，本期不使用。",
        "AOG、KLINE_CSP_PROXY、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在feature pack中latest_non_null为0，本期不临时替代。",
        "COMPOSITE_CSP、EXPECTED_DIVIDEND_YIELD、KURAMOTO_SYNC_COS、RECON系列、SINGLE_QTR_ROE_YOY_RATE、VOL_1Y_STD的IC last_observed_date为2024-01-31，低于asof_date 2024-02-28，未纳入主配置。"
      ],
      "evidence": [
        "feature_pack asof_date为2024-02-28，rebalance_date为2024-02-29，feature_pack_hash为b219b1fad7f9de416e50cd076f3895680834a22289a3834e9de52156b8b8e0e8。",
        "中证800样本数为800；官方基准权重non_zero为799，权重和为1.0。",
        "估值/FED状态偏支持权益：pe_ttm五年分位0.0915，pb_lf五年分位0.0709，dividend_yield_ttm五年分位0.9275，fed_spread为0.0568，10年利率五年分位0.0008。",
        "市场近期反弹但波动抬升：中证800 20日收益0.06699，60日收益-0.03138，120日收益-0.07031；20日波动0.24487高于60日0.18880。",
        "换手拥挤：截面月换手中位数1.15555，高于120日均值0.70458；median_turnover_percentile_2y为0.95267。",
        "ABCM_V3_LONG：size暴露-0.4991，20/60/120日IC均值分别为0.2682、0.2135、0.1101，20日IR为1.1435，20日long_short_drawdown为-0.1067。",
        "VICR：size暴露-0.2099，20/60/120日IC均值分别为0.1801、0.1211、0.1422，20日IR为1.3107，20日long_short_drawdown为-0.0935。",
        "ICR：size暴露-0.2183，20/60/120日IC均值分别为0.2822、0.0904、0.0875，20日IR为1.4455。",
        "REVERSE_3M_NONLIMIT：size暴露-0.4366，20/60/120日IC均值分别为0.1923、0.0625、0.0234，20日IR为0.6734。",
        "HOLDER_NUMBER_INCREASE：20日IC均值-0.0965，但60/120日IC均值为0.0949和0.0906，20日long_short_drawdown为-0.0639。"
      ],
      "factor_weight_suggestion": {
        "ABCM_V3_LONG": 0.35,
        "HOLDER_NUMBER_INCREASE": 0.1,
        "ICR": 0.15,
        "REVERSE_3M_NONLIMIT": 0.15,
        "SM_MKT_CAP": 0.05,
        "VICR": 0.2
      },
      "preferred_factors": [
        "ABCM_V3_LONG",
        "VICR",
        "ICR",
        "REVERSE_3M_NONLIMIT",
        "HOLDER_NUMBER_INCREASE",
        "SM_MKT_CAP"
      ],
      "researcher": "small_cap",
      "risk_notes": [
        "小盘主动暴露不宜过高：CNE5 size的中证800截面均值为-0.0272，但基准权重均值为0.6048，负size倾斜会带来明显基准偏离。",
        "市场换手处在高拥挤区间：median_turnover_percentile_2y为0.9527，避免把高换手或成交额因子作为正向主仓。",
        "SM_MKT_CAP仅保留低权重：其20日IC均值为0.0401，但60日和120日IC均值分别为-0.1492和-0.0224，20日long_short_drawdown为-0.5243。",
        "反转类因子当前对小盘表达较强，但latest IC多为负，需用行业约束和单因子权重上限控制回撤。",
        "ABCM_V3_LONG小盘暴露强且近期IC较好，但属于other/第三方分数因子，建议限制单因子权重并要求manager做相关性去重。"
      ],
      "style_tilt_suggestion": -0.15,
      "view": "本期小盘建议轻度超配，对应CNE5 size负倾斜；但因换手拥挤和纯小市值因子中期IC偏弱，应用反转/行业反转/低频综合因子表达小盘暴露，而不是单押SM_MKT_CAP。"
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/00_initial_small_cap.json",
    "role": "small_cap",
    "round": null,
    "stage": "initial_opinion"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28，可见信息支持保留成长正暴露，但不能做高beta成长进攻。宏观与估值端对权益友好，FED spread较高、CSI800估值处于低分位；但市场近20日已快速反弹、换手处于高分位、CNE5 beta状态偏高，成长配置应从“弹性成长”转为“盈利兑现+预期改善+低beta成长”。本轮建议继续以SUE、FORECAST_NP_YOY_FY2、NP_TTM_YOY、ROE_PROTECTOR为主，降低NP_G_LOG_OLS_RESID这类回撤压力较大的纯成长残差权重，并避免与高换手、短周期动量和高beta风格叠加。",
      "critiques": [
        {
          "point": "价值观点的中期依据充分，低PE/PB、高股息和高FED spread确实支持价值底仓；但BP_MRQ、EP_TTM、DIVIDEND_RATE近20日IC偏弱，说明短期风格切换尚未完全确认。成长侧不应被价值完全替代，更适合保留盈利上修和业绩兑现信号作为进攻腿。",
          "target": "value"
        },
        {
          "point": "大盘观点强调低波、低beta和盈利规模，符合当前高波动反弹后的防守需求；但NP_TTM、EP_TTM、OP_TTM更偏质量/盈利存量，不能替代成长侧对未来盈利改善的捕捉。建议组合层把大盘防守作为风险控制，而不是压缩全部成长预算。",
          "target": "large_cap"
        },
        {
          "point": "小盘观点选用ABCM、VICR、ICR和反转类信号来表达轻度负size，近期IC有依据；但换手拥挤、负size相对基准偏离和第三方分数因子权重较高，会放大回撤与解释风险。成长侧不建议跟随提高小盘弹性，而应保持质量成长和低beta成长表达。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "OP_TTM_YOY在2024-02-28截面latest_non_null为0，不纳入成长配置。",
        "RECON_DELTA_ROE、RECON_QUART_NP_YOY、SINGLE_QTR_ROE_YOY_RATE的可观察缓存或截面信息滞后到2024-01-31，不用于本次主推。",
        "MOMENTUM_TURNOVER在asof前IC为空，虽非成长主信号，但应由组合层记录为全池IC缺口。",
        "NP_TTM_YOY的validation_status为空，本轮仅低中权重使用并要求组合层复核。"
      ],
      "defense": "成长预算建议从原先偏进攻的0.25维持为温和正向，但内部结构降风险：提高SUE、FORECAST_NP_YOY_FY2和ROE_PROTECTOR，降低NP_G_LOG_OLS_RESID，保留少量SUR。这样既利用近期成长类IC较强的证据，也减少高beta、拥挤换手和单因子回撤对10%最大回撤目标的冲击。",
      "factor_weight_revision": {
        "FORECAST_NP_YOY_FY2": 0.18,
        "NP2_Q_YOY": 0.12,
        "NP_G_LOG_OLS_RESID": 0.08,
        "NP_TTM_YOY": 0.16,
        "ROE_PROTECTOR": 0.16,
        "SUE": 0.22,
        "SUR": 0.08
      },
      "researcher": "growth",
      "risk_notes": [
        "CNE5 growth截面均值处于1年较高分位，叠加beta分位偏高，成长暴露不宜继续放大。",
        "市场近20日反弹较快且换手中位数处于2年高分位，短期成长、动量和交易型信号存在拥挤反转风险。",
        "NP_G_LOG_OLS_RESID历史IC强，但20日long-short回撤较深，本轮仅保留低权重。",
        "NP_TTM_YOY validation_status为空，虽然PIT历史IC较强，但组合层应复核后再使用。",
        "FY2预测类、EPS加速度族、NP2_Q_YOY和UEPERC存在近似重复信号，成长内部需要去重，避免同源盈利预期过度集中。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/01_round_1_growth.json",
    "role": "growth",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28可见信息显示，中证800估值、股债性价比和股息率分位共同支持价值因子保留正向风险预算，但短期市场已快速反弹、换手拥挤、传统BP/EP近20日IC转弱，价值不宜作为单一进攻主线。本轮建议将价值暴露维持为中高但降温的0.30，主线从纯BP扩展为高股息、盈利收益率、相对估值修复和质量价值，优先保留DIVIDEND_RATE、EP_TTM、EP_TTM_PCT_1Y、SP_LOG_OLS_RESID，降低BP_MRQ，新增QUALITY_VALUE_BLEND作为质量约束下的价值表达。组合层应避免把价值与低beta、大盘、低波因子简单重复堆叠。",
      "critiques": [
        {
          "point": "成长观点对SUE、NP_TTM_YOY和预测净利增速的选择有短期IC依据，但在beta分位偏高、换手拥挤和20日反弹后，成长权重不宜继续扩张；建议manager将成长因子与价值盈利收益率做相关性和beta暴露约束。",
          "target": "growth"
        },
        {
          "point": "大盘观点用NP_TTM、EP_TTM、STD_1M表达防守型大盘较合理，但与价值的EP_TTM和低波防守暴露存在重叠；若manager采纳大盘低波配置，价值侧EP_TTM权重应避免被重复放大。",
          "target": "large_cap"
        },
        {
          "point": "小盘观点承认只做轻度负size倾斜是合理的，但ABCM_V3_LONG与反转类因子在高换手环境下可能增加交易拥挤和短期回撤；不建议用小盘反转去抵消价值低估修复主线。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "VALUE_BLEND与KLINE_CSP_PROXY在2024-02-28 latest_non_null=0，不纳入本轮主配置。",
        "EXPECTED_DIVIDEND_YIELD及多项RECON_*价值因子最新观测停在2024-01-31，未更新到asof_date=2024-02-28。",
        "CNE5矩阵元数据提示2001年后dret风格收益不可用，本轮不能使用近期value风格收益序列。",
        "factor_pool.analysis_ic_missing_count=1，MOMENTUM_TURNOVER在asof前IC为空。"
      ],
      "defense": "价值预算应保留但从0.35降至0.30。保留理由是CSI800 PE/PB处于5年低分位、股息率处于高分位、FED spread较高，给价值修复提供中期安全边际；降低理由是BP_MRQ、EP_TTM、DIVIDEND_RATE近20日IC均转弱，且换手率分位过高，月末追入传统价值可能承受短期反转。",
      "factor_weight_revision": {
        "BP_MRQ": 0.06,
        "DIVIDEND_RATE": 0.28,
        "EP_TTM": 0.22,
        "EP_TTM_PCT_1Y": 0.2,
        "QUALITY_VALUE_BLEND": 0.1,
        "SP_LOG_OLS_RESID": 0.14
      },
      "researcher": "value",
      "risk_notes": [
        "BP_MRQ近20日IC为负且纯value_btop暴露高，只保留锚定低权重。",
        "DIVIDEND_RATE与EP_TTM均可能带来低beta和防守暴露，需与large_cap/low_vol建议去重。",
        "SP_LOG_OLS_RESID近20日long-short回撤接近10%约束，权重不应超过0.15。",
        "若市场延续高beta反弹，价值组合可能短期跑输成长和小盘反转。",
        "QUALITY_VALUE_BLEND验证状态为空，虽可作为质量约束价值表达，但需要manager在组合层复核可用性与相关性。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/01_round_1_value.json",
    "role": "value",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28，估值与FED spread支持承担权益风险，但中证800近20日反弹6.70%、20日波动率24.49%、月换手中位数2年分位95.27%、CNE5 beta均值1年分位92.59%，本轮大盘预算应作为低beta盈利规模与盈利收益率的防守型超额，而不是追高纯市值或高beta。CNE5 size基准加权均值0.6048，而截面均值1年分位仅3.70%，相对基准过度负size会偏离指数增强目标；但MKT_CAP/SM_MKT_CAP在feature pack中完全相同且style_size=-0.4507，不能作为大盘正向锚。建议保留温和正size暴露，核心用STD_1M、ABCM_V3_SHORT、NP_Q、EP_TTM，卫星用DIVIDEND_RATE、OP_Q、QFII_MKTCAP，形成正size、负beta、正earnings_yield的防守型大盘配置。",
      "critiques": [
        {
          "point": "成长观点的SUE、NP_TTM_YOY、FORECAST_NP_YOY_FY2短期IC强，但当前growth截面均值1年分位81.48%、beta状态偏高，若不由低beta大盘盈利因子对冲，容易把成长进攻转化为高beta追涨风险。",
          "target": "growth"
        },
        {
          "point": "价值观点对低估值和高FED spread的判断成立，但BP_MRQ近20日IC为负且纯BP短期承压，价值预算应更多落在EP_TTM、DIVIDEND_RATE等盈利收益率与股息防守信号，减少纯账面价值暴露。",
          "target": "value"
        },
        {
          "point": "小盘观点中的ABCM_V3_LONG、VICR、ICR有近期IC支持，但负size暴露与CSI800基准加权size=0.6048冲突；在换手拥挤和波动抬升环境下，小盘倾斜应保持轻度卫星，不能主导本期风险预算。",
          "target": "small_cap"
        },
        {
          "point": "初始大盘方案方向正确，但OP_TTM和QFII_MKTCAP的20日long-short drawdown过大，且NP_TTM近20日IC为负；本轮将盈利规模信号切到NP_Q并降低OP/QFII权重。",
          "target": "large_cap"
        }
      ],
      "data_gaps": [
        "AOG、KLINE_CSP_PROXY、MOMENTUM_TURNOVER、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28截面latest_non_null为0，未纳入配置。",
        "MOMENTUM_TURNOVER的ic_series为empty_before_asof，且factor_pool.analysis_ic_missing_count=1。",
        "COMPOSITE_CSP、EXPECTED_DIVIDEND_YIELD、KURAMOTO_SYNC_COS、RECON系列、SINGLE_QTR_ROE_YOY_RATE、VOL_1Y_STD的IC观测滞后到2024-01-31，未作为主信号。",
        "MKT_CAP与SM_MKT_CAP在feature pack中的score、IC和style_exposure完全一致且style_size=-0.4507，不能区分或代表大盘正向暴露。",
        "CNE5本轮仅使用截至asof_date的暴露状态与代理关系，不使用rebalance_date之后收益或回测结果。"
      ],
      "defense": "大盘风格本轮应保留但不激进。理由是基准本身偏正size，过度小盘会扩大跟踪误差；同时市场反弹后波动和换手都偏高，低beta、正盈利收益率、正size的组合更符合目标最大回撤10%的约束。纯市值因子不可用，因此大盘暴露要通过盈利规模、低波和机构持仓金额间接表达，并对高回撤卫星因子设低权重。",
      "factor_weight_revision": {
        "ABCM_V3_SHORT": 0.2,
        "DIVIDEND_RATE": 0.1,
        "EP_TTM": 0.17,
        "MKT_CAP": 0.0,
        "NP_Q": 0.18,
        "NP_TTM": 0.0,
        "OP_Q": 0.08,
        "OP_TTM": 0.0,
        "QFII_MKTCAP": 0.05,
        "SM_MKT_CAP": 0.0,
        "STD_1M": 0.22
      },
      "researcher": "large_cap",
      "risk_notes": [
        "STD_1M虽有正size和强负beta，但近20日IC均值为负，权重不应继续上调。",
        "QFII_MKTCAP的size暴露强且20日IC较好，但20日组内相对回撤约-33.89%，只能作为5%卫星。",
        "NP_Q、NP_TTM、NP_YTD、OP_Q、OP_TTM同属盈利规模链条，manager层需要做相关性去重。",
        "高换手环境下不建议叠加TURNOVER类正向因子，交易冲击和拥挤反转风险偏高。",
        "本建议只是风格研究员配置意见，不包含组合优化、行业中性或回测验证。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/01_round_1_large_cap.json",
    "role": "large_cap",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "维持轻度小盘负size倾斜，但不把本期小盘观点升级为高风险预算。2024-02-28可见状态显示估值/FED对权益友好，市场20日反弹后换手拥挤处于高分位，小盘弹性有修复空间，但纯小市值SM_MKT_CAP的60/120日IC偏弱且回撤较大。因此本轮建议用ABCM_V3_LONG、VICR、ICR、REVERSE_3M_NONLIMIT表达小盘与反转修复，同时降低纯SM_MKT_CAP和股东户数变化权重，把小盘暴露控制在组合卫星层，避免与成长高beta和价值低beta防守观点发生过度冲突。",
      "critiques": [
        {
          "point": "成长观点选择SUE、NP_TTM_YOY和预测净利增速有较强IC证据，但当前beta分位偏高、换手拥挤，若成长预算过高会与小盘反转共同放大短期波动，应优先保留低beta成长和盈利兑现类信号。",
          "target": "growth"
        },
        {
          "point": "价值观点的中期估值/FED依据充分，DIVIDEND_RATE和EP_TTM可作为组合底仓稳定器；但BP_MRQ短期IC显著为负，纯BP不宜抵消过多小盘反转修复预算。",
          "target": "value"
        },
        {
          "point": "大盘观点强调防守和低波是必要的，但MKT_CAP与SM_MKT_CAP在feature pack中无法区分方向，且不宜用盈利规模类信号完全替代风格size判断；建议大盘预算用于控制回撤，而不是压制所有负size暴露。",
          "target": "large_cap"
        },
        {
          "point": "初始小盘建议的方向仍成立，但ABCM_V3_LONG单因子0.35偏集中，SM_MKT_CAP虽然风格纯度高但中期IC与回撤不支持加仓，本轮应降低单因子集中度并提高行业反转/反转组合的分散性。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "MOMENTUM_TURNOVER的ic_series状态为empty_before_asof且latest_non_null为0，本轮不使用。",
        "AOG、KLINE_CSP_PROXY、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28截面latest_non_null为0，不做临时替代。",
        "COMPOSITE_CSP、EXPECTED_DIVIDEND_YIELD、KURAMOTO_SYNC_COS、RECON系列、SINGLE_QTR_ROE_YOY_RATE、VOL_1Y_STD的可用IC或截面信息滞后到2024-01-31，未纳入小盘主配置。",
        "MKT_CAP与SM_MKT_CAP在feature pack中的score、IC和style_exposure完全一致，无法可靠区分大盘/小盘方向。"
      ],
      "defense": "为小盘保留轻度风险预算的理由是：指数估值低位、FED spread较高、利率低分位支持权益修复，且ABCM_V3_LONG、VICR、ICR在asof前20/60日IC仍有明确正贡献；但降低预算的理由同样明确：基准权重size暴露较高，负size主动偏离会增加跟踪风险，换手拥挤和20日反弹后反转信号可能快速失效。因此小盘风格建议保持负size轻度倾斜，使用多因子表达，不建议单押纯小市值。",
      "factor_weight_revision": {
        "ABCM_V3_LONG": 0.28,
        "HOLDER_NUMBER_INCREASE": 0.08,
        "ICR": 0.18,
        "REVERSE_2M_NONOPENLIMIT": 0.04,
        "REVERSE_3M_NONLIMIT": 0.17,
        "SM_MKT_CAP": 0.03,
        "VICR": 0.22
      },
      "researcher": "small_cap",
      "risk_notes": [
        "ABCM_V3_LONG属于other/第三方分数因子，虽然近期IC强，但需manager做相关性去重和单因子上限控制。",
        "当前median_turnover_percentile_2y为0.9527，交易拥挤高，小盘与反转因子若叠加高换手股票会放大冲击成本。",
        "SM_MKT_CAP的60日和120日IC偏弱且20日long_short_drawdown较大，只能保留极低权重作为风格锚。",
        "反转类因子近期IC强弱分化，latest IC多有转负风险，应避免把REVERSE系列作为唯一小盘表达。",
        "负size倾斜会带来相对中证800基准的显著主动偏离，建议组合层设置行业与个股权重约束。"
      ],
      "round": 1
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/01_round_1_small_cap.json",
    "role": "small_cap",
    "round": 1,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28，成长风格仍应保留温和正向预算，但应明确从高beta弹性成长降级为盈利兑现、预期改善和低beta成长。价值、大盘、小盘三方在第1轮都共同指出估值低位、FED spread较高支持权益风险预算，同时也一致提示20日快速反弹、换手高分位、beta状态偏高带来的回撤风险。因此成长侧本轮不再争取更高风格权重，而是保留约0.22至0.25的成长预算，内部继续以SUE、FORECAST_NP_YOY_FY2、ROE_PROTECTOR、NP_TTM_YOY为核心，削减NP_G_LOG_OLS_RESID和SUR这类可能放大波动或同源重复的权重，并要求manager层对成长、价值盈利收益率和大盘盈利规模做相关性去重。",
      "critiques": [
        {
          "point": "价值第1轮将预算从0.35降到0.30是合理的，DIVIDEND_RATE、EP_TTM、EP_TTM_PCT_1Y能提供底仓安全边际；但BP_MRQ和传统EP近20日IC转弱，说明短期市场还不是纯价值切换，不能以价值完全替代成长中的盈利上修和业绩兑现信号。QUALITY_VALUE_BLEND验证状态为空，若采用需低权重并复核。",
          "target": "value"
        },
        {
          "point": "大盘第1轮强调低beta、正earnings_yield、盈利规模来控制回撤，符合10%最大回撤目标；但STD_1M近20日IC转弱，QFII_MKTCAP回撤压力大，NP_Q与成长/盈利类因子同源度较高。大盘防守应作为组合风险约束，不宜过度挤压成长预算。",
          "target": "large_cap"
        },
        {
          "point": "小盘第1轮降低ABCM_V3_LONG集中度并维持轻度负size倾斜，比初始意见更稳健；但ABCM、ICR、VICR和反转类信号在高换手环境下仍可能放大交易拥挤和解释风险。成长侧不建议叠加小盘弹性成长，应坚持低beta成长与盈利兑现。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "OP_TTM_YOY在2024-02-28截面latest_non_null为0，不纳入成长配置。",
        "RECON_DELTA_ROE、RECON_QUART_NP_YOY、SINGLE_QTR_ROE_YOY_RATE可观察缓存或截面信息滞后到2024-01-31，不用于本次主推。",
        "MOMENTUM_TURNOVER在asof前IC为空，作为全池IC缺口记录，不做临时替代。",
        "NP_TTM_YOY的validation_status为空，本轮仅低中权重使用并要求组合层复核。",
        "AOG、KLINE_CSP_PROXY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28 latest_non_null为0，不作为成长替代信号。"
      ],
      "defense": "成长预算建议维持温和正向而不扩张。保留理由是SUE、FORECAST_NP_YOY_FY2、NP_TTM_YOY、NP2_Q_YOY等成长盈利类因子在asof前20日和60日IC仍有较强证据，能补足价值和大盘防守无法覆盖的盈利改善弹性；降低进攻性的理由是CNE5 growth分位较高、beta分位偏高、近20日市场反弹和换手拥挤同时存在，若继续押高beta成长会违背最大回撤10%的目标。",
      "factor_weight_revision": {
        "FORECAST_NP_YOY_FY2": 0.2,
        "NP2_Q_YOY": 0.11,
        "NP_G_LOG_OLS_RESID": 0.06,
        "NP_TTM_YOY": 0.15,
        "ROE_PROTECTOR": 0.18,
        "SUE": 0.24,
        "SUR": 0.06
      },
      "researcher": "growth",
      "risk_notes": [
        "成长风格本期不应与高beta、小盘反转和短周期动量同时放大，避免在高换手环境下形成拥挤组合。",
        "NP_G_LOG_OLS_RESID历史IC强但20日long-short回撤压力较大，本轮仅保留低权重。",
        "NP_TTM_YOY validation_status为空，虽然PIT历史IC较强，但需manager复核后使用。",
        "SUE、FORECAST_NP_YOY_FY2、NP2_Q_YOY、UEPERC和EPS加速度族存在盈利预期或业绩惊喜同源性，组合层应做相关性去重。",
        "ROE_PROTECTOR兼具growth、earnings_yield和负beta属性，适合作为成长内部降波动锚，但可能与价值/大盘防守因子重叠。",
        "若3月市场继续高beta反弹，低beta成长配置可能短期落后；若市场反弹失败，则保守成长结构有助于控制回撤。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/02_round_2_growth.json",
    "role": "growth",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28可见信息仍支持价值风格作为本期指数增强的防守型主线之一：中证800 PE/PB处于5年低分位，股息率处于高分位，FED spread较高，权益相对债券具备估值安全边际。但上一轮各方意见共同指向同一约束：市场近20日反弹较快、波动和换手拥挤抬升，传统BP/EP/股息因子近20日IC转弱，因此价值不能升级为单一进攻主线。本轮建议保留中等偏正价值预算，进一步弱化纯BP，突出股息、盈利收益率、相对估值修复和质量价值，并要求manager层与大盘低波、盈利规模因子去重。",
      "critiques": [
        {
          "point": "成长侧保留SUE、FORECAST_NP_YOY_FY2和ROE_PROTECTOR是合理的，但当前beta和换手状态偏热，成长预算应与价值/低波防守形成互补，避免把盈利改善信号放大成高beta追涨。",
          "target": "growth"
        },
        {
          "point": "大盘侧用STD_1M、ABCM_V3_SHORT、EP_TTM表达防守型正size有现实意义，但与价值侧EP_TTM、DIVIDEND_RATE存在收益率和低beta暴露重叠，manager层不应简单相加。",
          "target": "large_cap"
        },
        {
          "point": "小盘侧轻度负size和反转修复可以作为卫星，但ABCM_V3_LONG和REVERSE系列在高换手环境下会增加交易拥挤风险，不能替代价值底仓的回撤缓冲作用。",
          "target": "small_cap"
        },
        {
          "point": "上一轮价值从0.35降至0.30方向正确，但QUALITY_VALUE_BLEND验证状态为空，且大盘侧已引入多个质量/盈利防守信号，本轮应降低其权重并把主权重回收到可观测更稳定的DIVIDEND_RATE、EP_TTM和EP_TTM_PCT_1Y。",
          "target": "value"
        }
      ],
      "data_gaps": [
        "VALUE_BLEND与KLINE_CSP_PROXY在2024-02-28 latest_non_null=0，不纳入本轮价值配置。",
        "EXPECTED_DIVIDEND_YIELD及多项RECON_*价值因子最新观测停在2024-01-31，未更新到asof_date=2024-02-28。",
        "CNE5矩阵元数据提示2001年后dret风格收益不可用，本轮不能使用近期value风格收益序列。",
        "factor_pool.analysis_ic_missing_count=1，MOMENTUM_TURNOVER在asof前IC为空。",
        "QUALITY_VALUE_BLEND validation_status为空，虽然2024-02-28截面可用，但只能低权重使用并交由manager复核。"
      ],
      "defense": "价值预算建议维持中等偏正但不激进。保留理由是低估值、高股息和高FED spread提供中期胜率与回撤缓冲；降低纯价值进攻的理由是BP_MRQ、EP_TTM、DIVIDEND_RATE近20日IC均偏弱，且换手拥挤提高月末调仓冲击。最终价值内部采用股息和盈利收益率作核心，EP_TTM_PCT_1Y捕捉相对历史估值修复，SP_LOG_OLS_RESID作分散，BP_MRQ仅保留风格锚。",
      "factor_weight_revision": {
        "BP_MRQ": 0.05,
        "DIVIDEND_RATE": 0.3,
        "EP_TTM": 0.24,
        "EP_TTM_PCT_1Y": 0.22,
        "QUALITY_VALUE_BLEND": 0.07,
        "SP_LOG_OLS_RESID": 0.12
      },
      "researcher": "value",
      "risk_notes": [
        "BP_MRQ近20日IC显著为负，纯账面价值暴露只能保留低权重。",
        "DIVIDEND_RATE和EP_TTM与large_cap低波、盈利规模建议存在低beta和earnings_yield重叠，需要组合层去重。",
        "SP_LOG_OLS_RESID近20日long-short回撤接近10%目标约束，不建议超过中低权重。",
        "若高beta反弹延续，价值底仓可能阶段性落后成长和小盘反转。",
        "QUALITY_VALUE_BLEND验证状态为空，本轮仅保留低权重，需manager复核可用性和相关性。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/02_round_2_value.json",
    "role": "value",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "截至2024-02-28，可见信息仍支持把大盘风格作为本期组合的防守核心，而不是进攻主线。低估值、较高FED spread和低利率分位支持权益风险预算，但20日反弹6.70%、20日波动率24.49%、月换手中位数2年分位95.27%、CNE5 beta分位偏高，说明月末调仓不宜追高beta或高换手弹性。大盘侧应提供三类约束：第一，用STD_1M和ABCM_V3_SHORT降低beta与波动；第二，用EP_TTM、DIVIDEND_RATE承接低估值和盈利收益率；第三，用NP_Q、OP_Q、QFII_MKTCAP表达盈利规模和机构偏好，但控制同源盈利链条与高回撤卫星权重。纯MKT_CAP/SM_MKT_CAP在本期feature pack中方向不可辨，不应用作大盘锚。",
      "critiques": [
        {
          "point": "成长组第二轮仍应保留SUE、FORECAST_NP_YOY_FY2和ROE_PROTECTOR，但成长暴露需要被低beta和盈利收益率约束；在growth与beta分位均偏高的状态下，不能让成长信号成为高beta追涨的主要来源。",
          "target": "growth"
        },
        {
          "point": "价值组将预算从0.35降到0.30是合理的；DIVIDEND_RATE和EP_TTM可与大盘防守共振，但EP_TTM、DIVIDEND_RATE若在价值和大盘两侧重复加权，manager层需要合并暴露，避免把低beta价值防守过度集中。",
          "target": "value"
        },
        {
          "point": "小盘组保留轻度负size卫星可以接受，ABCM_V3_LONG、VICR、ICR有近期IC依据；但在CSI800基准权重size暴露较高、换手拥挤和反转信号可能快速衰减的环境下，小盘预算不宜扩大，也不宜用第三方分数因子主导组合。",
          "target": "small_cap"
        },
        {
          "point": "相对第一轮，本轮大盘配置继续放弃纯市值因子，并进一步强调与价值侧去重：EP_TTM和DIVIDEND_RATE保留为宏观估值锚，但主权重集中在STD_1M、ABCM_V3_SHORT、NP_Q，避免大盘观点退化为价值观点的重复。",
          "target": "large_cap"
        }
      ],
      "data_gaps": [
        "AOG、KLINE_CSP_PROXY、MOMENTUM_TURNOVER、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28截面latest_non_null为0，未纳入本轮配置。",
        "MOMENTUM_TURNOVER的ic_series为empty_before_asof，且factor_pool.analysis_ic_missing_count=1。",
        "COMPOSITE_CSP、EXPECTED_DIVIDEND_YIELD、KURAMOTO_SYNC_COS、RECON系列、SINGLE_QTR_ROE_YOY_RATE、VOL_1Y_STD的可用IC或截面信息滞后到2024-01-31，未作为本轮大盘主信号。",
        "MKT_CAP与SM_MKT_CAP在feature pack中的score、IC和style_exposure完全一致且style_size为负，不能可靠代表大盘正向暴露。",
        "CNE5矩阵本轮仅用于截至asof_date的暴露状态和代理关系，不使用rebalance_date之后收益、持仓、净值或回测结果。"
      ],
      "defense": "大盘风格建议维持温和正预算，风格倾斜约0.15至0.18，不上调到激进水平。保留理由是：中证800指数增强目标下，过度负size会放大相对基准偏离；当前高波动、高换手、高beta状态下，大盘低波和盈利规模能帮助守住最大回撤10%的目标。不上调理由是：纯市值因子不可用且部分防守因子近20日IC并不稳定，若过度押注低波/大盘，可能在权益修复行情延续时牺牲年化10%超额目标。",
      "factor_weight_revision": {
        "ABCM_V3_SHORT": 0.19,
        "DIVIDEND_RATE": 0.1,
        "EP_TTM": 0.15,
        "MKT_CAP": 0.0,
        "NP_Q": 0.17,
        "NP_TTM": 0.0,
        "OP_Q": 0.07,
        "OP_TTM": 0.0,
        "QFII_MKTCAP": 0.04,
        "ROE_RANK_STB_3Y": 0.05,
        "SM_MKT_CAP": 0.0,
        "STD_1M": 0.23
      },
      "researcher": "large_cap",
      "risk_notes": [
        "STD_1M提供正size和强负beta防守，但近20日IC偏弱，权重不宜超过约0.25。",
        "ABCM_V3_SHORT属于第三方分数因子，虽有正size与较好60/120日IC，但需要manager层做相关性去重和单因子上限控制。",
        "EP_TTM、DIVIDEND_RATE与价值组主推因子重叠，组合层应按总暴露合并，而不是简单累加。",
        "NP_Q、OP_Q、NP_TTM、OP_TTM同属盈利规模链条，本轮保留NP_Q和低权重OP_Q，放弃NP_TTM与OP_TTM以减少同源集中。",
        "QFII_MKTCAP有正size和近期IC，但20日组内相对回撤较大，只适合作为低权重卫星。",
        "高换手拥挤环境下不建议使用TURNOVER类正向因子，也不建议把大盘防守与短周期动量叠加。",
        "本建议不包含组合优化、行业中性、个股权重约束或回测验证，只是截至2024-02-28可见信息下的大盘风格配置意见。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/02_round_2_large_cap.json",
    "role": "large_cap",
    "round": 2,
    "stage": "round"
  },
  {
    "parse_status": "json",
    "response": {
      "argument": "本轮维持轻度小盘负size卫星配置，但进一步压低纯小市值和高拥挤反转的集中度。2024-02-28可见状态同时给出两组信号：一是低估值、高FED spread、低利率分位支持权益修复，小盘和反转类因子仍有参与修复行情的价值；二是CSI800近20日已反弹、20日波动抬升、月换手中位数处于2年高分位，且基准权重size暴露偏正，过强负size会显著扩大跟踪误差和回撤。小盘配置应以ABCM_V3_LONG、VICR、ICR为核心，配少量REVERSE_3M_NONLIMIT和REVERSE_2M_NONOPENLIMIT做修复弹性，SM_MKT_CAP仅作风格锚，不作为收益主因子。",
      "critiques": [
        {
          "point": "成长侧第二轮降NP_G_LOG_OLS_RESID、提高ROE_PROTECTOR是合理的；但SUE、NP_TTM_YOY和FY2预测增速仍可能与小盘反转共同暴露于高beta或高换手弹性，manager层应限制成长与小盘卫星的合计进攻预算。",
          "target": "growth"
        },
        {
          "point": "价值侧降BP_MRQ、保留DIVIDEND_RATE和EP_TTM有助于给组合提供低估值和股息底仓；但QUALITY_VALUE_BLEND验证状态为空，且价值/大盘/低波之间存在防守暴露重叠，组合层不应因防守信号重复而完全压缩小盘修复预算。",
          "target": "value"
        },
        {
          "point": "大盘侧强调低beta、盈利规模和正size对控制回撤必要；但MKT_CAP/SM_MKT_CAP无法可靠区分方向，且纯盈利规模不能替代size风格判断。建议大盘配置作为约束和风险缓冲，而不是把负size主动暴露压到零。",
          "target": "large_cap"
        },
        {
          "point": "上一轮小盘方案方向正确，但ABCM_V3_LONG、VICR、ICR加反转组合仍偏集中于修复交易。本轮进一步降低ABCM单因子权重，压低HOLDER_NUMBER_INCREASE和SM_MKT_CAP，把小盘表达从单一负size转为多源、低集中度卫星。",
          "target": "small_cap"
        }
      ],
      "data_gaps": [
        "MOMENTUM_TURNOVER的ic_series状态为empty_before_asof且latest_non_null为0，本轮不使用。",
        "AOG、KLINE_CSP_PROXY、OP_TTM_YOY、QUALITY_SCORE、TURNOVER_MA20、VALUE_BLEND在2024-02-28截面latest_non_null为0，不做临时替代。",
        "COMPOSITE_CSP、EXPECTED_DIVIDEND_YIELD、KURAMOTO_SYNC_COS、RECON系列、SINGLE_QTR_ROE_YOY_RATE、VOL_1Y_STD的可用IC或截面信息滞后到2024-01-31，未纳入小盘主配置。",
        "MKT_CAP与SM_MKT_CAP在feature pack中的score、IC和style_exposure完全一致，无法可靠区分大盘/小盘方向。",
        "本轮仅使用2024-02-28及之前可见的feature pack和前序发言信息，不读取2024-02-29及之后收益、持仓、净值或回测结果。"
      ],
      "defense": "小盘风险预算应保留但只能轻度。保留理由是ABCM_V3_LONG、VICR、ICR在asof前20/60日IC均有正证据，低估值和高FED spread环境也支持风险偏好修复；降低理由是换手拥挤、20日反弹后波动抬升、纯SM_MKT_CAP中期IC偏弱且回撤大，并且中证800基准本身权重size暴露偏正，过度负size会增加跟踪误差和最大回撤风险。",
      "factor_weight_revision": {
        "ABCM_V3_LONG": 0.24,
        "ABCM_V3_SHORT": -0.03,
        "HOLDER_NUMBER_INCREASE": 0.07,
        "ICR": 0.19,
        "REVERSE_2M_NONOPENLIMIT": 0.06,
        "REVERSE_3M_NONLIMIT": 0.16,
        "SM_MKT_CAP": 0.02,
        "VICR": 0.23
      },
      "researcher": "small_cap",
      "risk_notes": [
        "median_turnover_percentile_2y约0.9527，交易拥挤高，小盘反转和行业反转若叠加高换手股票会放大冲击成本。",
        "ABCM_V3_LONG属于other/第三方分数因子，近期IC强但解释性和相关性风险较高，建议manager设置单因子上限并与RNN/ABCM同源信号去重。",
        "REVERSE系列近期有修复证据，但latest IC存在转负风险，不能作为唯一小盘表达。",
        "SM_MKT_CAP的60日和120日IC偏弱且20日long_short_drawdown较大，仅保留极低权重作负size锚。",
        "负size主动暴露与CSI800基准权重size暴露偏正存在冲突，组合层应配合行业、个股和跟踪误差约束。",
        "小盘卫星不应与成长高beta、短周期动量或高换手流动性因子同时放大，否则难以满足最大回撤10%的目标。"
      ],
      "round": 2
    },
    "response_path": "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2024-02-29/executed/02_round_2_small_cap.json",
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
