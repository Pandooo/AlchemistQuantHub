"""
Third-party score-only standard factor: ABCM_V3_SHORT.

This package intentionally has no calculation formula. The score cache is the
licensed vendor delivery and is maintained by the third_party_score standard
branch.
"""
import pandas as pd
from quant_core.factor import BaseFactor

class Factor(BaseFactor):
    factor_code = 'ABCM_V3_SHORT'
    factor_name = '华源ABCM V3空头原版因子'
    author = 'panyue'
    version = '1.0.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '华源证券 ABCM V3 空头第三方原版 score-only 因子; 全A训练; 复现版与原版存在差异, 本资产保留购买到的第三方原版结果'
    origin = 'third_party_score'
    style = 'other'
    dependencies = ()
    masks = ()
    post_processing = ()
    matrix_inputs = []
    upstream_factor_codes = []
    audit_status = 'vendor_score_ingested'
    validation_status = 'accepted_with_residual'
    validation_scope = 'third-party original score ingested; no reproducible calc code available'
    residual_explanation = 'ABCM research replication differs from the purchased Huayuan original score; preserve as score-only standard asset.'
    incremental_ready = False
    score_only = True
    training_universe = 'CN all A'
    external_score_policy = {'kind': 'score_only', 'score_cache': '.data/cache/factor/other/abcm_v3_short/score.parquet', 'recompute': 'disabled', 'refresh': 'replace score seed from licensed third-party delivery', 'source_summary': {'csv_count': 2238, 'first_file': '20170103.csv', 'last_file': '20260325.csv', 'first_date': '2017-01-03', 'last_date': '2026-03-25', 'shape': [2238, 5347], 'min_assets_per_day': 2753, 'max_assets_per_day': 4945, 'non_null_count': 8820023}}

    def calc(self, data, *, data_meta=None) -> pd.Series:
        raise RuntimeError(f'{self.factor_code} is a third_party_score factor. Use .data/cache/factor/other/abcm_v3_short/score.parquet; there is no reproducible calc path.')
    origin = 'third_party_score'
    category = 'other'
    style = 'other'
    source_path = 'third_party_csv_dir:/Users/panyue/Downloads/ABCM_SHORT'
    audit_status = 'vendor_score_ingested'
    validation_status = 'accepted_with_residual'
    validation_scope = 'third-party original score ingested; no reproducible calc code available'
    residual_explanation = 'ABCM research replication differs from the purchased Huayuan original score; preserve as score-only standard asset.'
    matrix_inputs = []
    upstream_factor_codes = []
    standardized_by = 'panyue'
