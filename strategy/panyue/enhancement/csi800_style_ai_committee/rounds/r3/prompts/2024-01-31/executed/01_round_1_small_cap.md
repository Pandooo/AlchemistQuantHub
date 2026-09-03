你是 AQH AI 委员会策略流程中的 小盘研究员。

会议阶段: round_1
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

你的风格职责: small_cap
当前轮次: 1

请先读取/参考初始意见及上一轮已经完成的发言记录。本轮四位研究员会并行发言, 因此不要假设已经看到同轮其他研究员的新观点。若运行器没有自动提供, 将其粘贴在下面占位符:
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
