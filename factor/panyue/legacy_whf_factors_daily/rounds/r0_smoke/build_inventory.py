"""Build the WHF legacy factor inventory and placeholder AQH factor classes.

The script is intentionally read-only against the legacy tree. It extracts:
- local zipline FactorDumper outputs from 20240722_update_factor.pkl
- smoke-test factor directories from ~/Downloads/trans
- public/remote factor clues from naming and update scripts
F2 is reconstructed only from its own code, update metadata, and smoke outputs.

Generated outputs stay inside this research project.
"""

from __future__ import annotations

import ast
import csv
import json
import pickle
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[5]
PROJECT = PROJECT_ROOT / "factor/research/panyue/legacy_whf_factors_daily"
F2_ROOT = PROJECT_ROOT / "tmp/to_whf"
TRANS_ROOT = Path.home() / "Downloads/trans"
UPDATE_FACTOR_PKL = F2_ROOT / "WorkSpace/Scripts/20240722_update_factor.pkl"
PIPELINE_FACTOR_DIR = F2_ROOT / "WorkSpace/BKT/BKT/pipeline/factors"


SMOKE_GATE_DEFAULT = 0.90
SMOKE_GATE_VALUE = 0.80
SMOKE_GATE_FUND = 0.70
FUNDAMENTAL_STYLES = {"fund"}
VTA_EFFECTIVE_WINDOWS = {
    60: 40,
    120: 60,
    180: 95,
}
SMOKE_AUDIT_DATE = "2015-06-26"
SMOKE_AUDIT_SCOPE = "n_raw"
SMOKE_AUDIT_RESULT = {
    "tested": 235,
    "pass": 215,
    "fail": 5,
    "missing_legacy": 13,
    "too_few_valid": 2,
    "comparable": 220,
    "threshold_counts": {SMOKE_GATE_FUND: 0, SMOKE_GATE_VALUE: 0, SMOKE_GATE_DEFAULT: 235},
    "pass_by_threshold": {SMOKE_GATE_FUND: 0, SMOKE_GATE_VALUE: 0, SMOKE_GATE_DEFAULT: 215},
    "fail_by_threshold": {SMOKE_GATE_FUND: 0, SMOKE_GATE_VALUE: 0, SMOKE_GATE_DEFAULT: 5},
    "missing_by_threshold": {SMOKE_GATE_FUND: 0, SMOKE_GATE_VALUE: 0, SMOKE_GATE_DEFAULT: 13},
    "too_few_by_threshold": {SMOKE_GATE_FUND: 0, SMOKE_GATE_VALUE: 0, SMOKE_GATE_DEFAULT: 2},
    "corr_ge_099": 148,
    "corr_ge_095": 204,
    "mae_le_1e_3": 102,
    "median_mae": 0.0027110603201546003,
}
GROWTH_PROFIT_NEW_GATE_FAILED = {
    "NP_EX_TTM_ACCL": (
        "RQ PIT 扣非累计字段与 adjusted_net_profit 候选 20 日均为 10/20 通过，"
        "最低/中位相关性 0.785802/0.860138；"
        "RQ 归母净利减非经常损益候选 7/20 通过，最低/中位 0.797414/0.863394；"
        "RQ 供应商归母 TTM 减非经常损益重建 TTM 候选 10/20 通过，"
        "最低/中位 0.820763/0.879185。Gild raw 有扣非 TTM 衍生字段但尚无 matrix，"
        "不得绕过数据层直接消费 raw"
    ),
    "NP_Q_G_YOY_FAST": "20 日最低相关性 0.733252，20150626 corr=0.864354",
    "NP_TTM_G_ZSCORE_FAST": "20 日最低相关性 0.709232，20150626 corr=0.718835",
}
EXECUTE_DRY_RUN_RESULT = {
    "tested": 230,
    "fail": 0,
    "ids": 30,
    "start": "2015-06-26",
    "end": "2015-07-02",
    "bars": 5,
    "dependency_fields_loaded": 44,
    "all_nan": 9,
}
FACTOR_RUNNER_SMOKE_RESULT = {
    "tested": 10,
    "fail": 0,
    "ids": 30,
    "bars": 5,
    "factors": (
        "MOM_20_SLHTZB",
        "ADJ_TURNOVER_SLHTZB",
        "IVOL_180_SLHTZB",
        "EBITDA_SLHTZB",
        "ROE_Q_FAST_SLHTZB",
        "PNP_SLHTZB",
        "PEPS_UP_RATIO_3M_SLHTZB",
        "JOR_SLHTZB",
        "HOLDPER_SLHTZB",
        "DHOLDPER_SLHTZB",
    ),
    "post_steps": ("raw", "n_raw", "n_close_nn", "market_neutralized", "n_close", "pct_nn", "pct", "final"),
}
SMOKE_AUDIT_TOOL_RESULT = {
    "script": "exploration/smoke_audit.py",
    "scope": "n_raw",
    "date": "2015-06-26",
    "selection": "all",
    "tested": 235,
    "pass": 215,
    "fail": 5,
    "missing_legacy": 13,
    "too_few_valid": 2,
    "note": "基于既有 CSV 逐项相关性按用户更新后的 growth/profit 普通 0.90 门槛重算；原 JSON 可能仍保留旧门槛摘要。",
    "csv": "exploration/smoke_audit_n_raw_20150626_all.csv",
    "json": "exploration/smoke_audit_n_raw_20150626_all.json",
    "examples": (
        "ADJ_TURNOVER_SLHTZB pass corr=0.956793",
        "BP_SLHTZB pass corr=0.999992",
        "CFOP_SLHTZB pass corr=0.999268",
        "CFO_NP_DIFF_SLHTZB pass corr=0.999999",
        "EP_Q_SLHTZB pass corr=0.999987",
        "SP_Q_SLHTZB pass corr=0.999995",
        "SP_SLHTZB pass corr=0.998498",
        "OPP_SLHTZB pass corr=0.997108",
        "ASSETTURNOVER_SLHTZB pass corr=0.974023",
        "APB_MA_5_250_SLHTZB pass corr=0.992378",
        "RVOL_180_SLHTZB pass corr=0.963708",
        "VTA_120_SLHTZB pass corr=0.956712",
        "DP_TTM_SLHTZB pass corr=0.946234",
        "VWAP_CLOSE_EP_60_SLHTZB pass corr=0.971618",
    ),
}


STYLE_PREFIXES = {
    "value": ("BP", "BTOP", "CFOP", "DP", "EARNYILD", "EBEV", "EBITEV", "EP", "EXP", "OPP", "PE", "PB", "PS", "SP", "VALUE"),
    "growth": ("CFO_G", "CON_", "EPS", "FORECAST", "GROWTH", "NP", "OP", "PEGP", "PNP", "ROE_PROTECTOR", "SALE", "SUE", "SUR", "UEPERC"),
    "profit": ("ASSET", "CASH", "EBIT", "EBITDA", "EV", "GPM", "INVRATIO", "LEVRATIO", "NI", "NPM", "ROA", "ROE", "ROIC", "SALES"),
    "liquidity": ("ADJ_TURNOVER", "AMOUNT", "ILLIQ", "LIQUIDTY", "TAMNT", "TO_RET", "TURNOVER", "VTA"),
    "volatility": ("ATR", "BETA", "IVOL", "RVOL", "STD"),
    "momentum": ("APB", "CHIPS", "DIF_VOLUME", "HOLD", "ICM", "ICR", "JOR", "MOM", "NORTH", "SPREAD", "VOLUME_MOMENTUM", "VWAP"),
    "size": ("CVALUE", "EQUITY", "LG_CVALUE", "LG_TVALUE", "MKT_CAP", "SIZE", "SIZENL", "TVALUE"),
    "sentiment": ("ORGAN_NUM", "RELATIVE_REPORT_NUM", "PBP", "PPEG", "PROE"),
}

BARRA_RSK_FIELDS = {
    "BETA",
    "MOMENTUM",
    "SIZE",
    "EARNYILD",
    "RESVOL",
    "GROWTH",
    "BTOP",
    "LEVERAGE",
    "LIQUIDTY",
    "SIZENL",
}

EXTERNAL_LOCAL_MODEL_FACTORS = {
    "DEEP_GRU_SLHTZB": (
        "外部本地模型分数：未在 tmp/to_whf zipline pipeline 或 20240722_update_factor.pkl 中找到公式/模型源码；"
        "仅在 tmp/code/SINGLE_FACTORS_DAILY.py 的 SLHTZB_FACTOR.update_factor 注释入口出现，"
        "该包装器从 /data1/Factor/<factor>/data/*.csv 读取既有 factor_value 后做五口径落地，当前按空壳注册等待模型 API/cache 接入"
    ),
}

HF_TEMP_MATRIX_BY_BASE = {
    "HF_AMIHUD_MEAN_5": "temp_manual_cn_eq_stock_hf_1d_amihud_mean_5",
    "HF_AMIHUD_STD_5": "temp_manual_cn_eq_stock_hf_1d_amihud_std_5",
    "HF_VOL_SPIKE_MOMENT_MEAN_5": "temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_mean_5",
    "HF_VOL_SPIKE_MOMENT_STD_5": "temp_manual_cn_eq_stock_hf_1d_vol_spike_moment_std_5",
    "HF_PRICE_SPIKE_MOMENT_MEAN_5": "temp_manual_cn_eq_stock_hf_1d_price_spike_moment_mean_5",
    "HF_TURNOVER_SPIKE_MOMENT_MEAN_5": "temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_mean_5",
    "HF_TURNOVER_SPIKE_MOMENT_STD_5": "temp_manual_cn_eq_stock_hf_1d_turnover_spike_moment_std_5",
}

HF_TEMP_SMOKE_SUMMARY = {
    "HF_AMIHUD_MEAN_5": (0.972737, 0.987093),
    "HF_AMIHUD_STD_5": (0.918489, 0.966718),
    "HF_VOL_SPIKE_MOMENT_MEAN_5": (0.972196, 0.994417),
    "HF_VOL_SPIKE_MOMENT_STD_5": (0.930496, 0.978126),
    "HF_PRICE_SPIKE_MOMENT_MEAN_5": (0.970506, 0.996861),
    "HF_TURNOVER_SPIKE_MOMENT_MEAN_5": (0.970583, 0.994215),
    "HF_TURNOVER_SPIKE_MOMENT_STD_5": (0.939706, 0.977577),
}

HF_TEMP_FAILED_SUMMARY = {
    "HF_PRICE_SPIKE_MOMENT_STD_5": (0.892656, 0.985222),
    "HF_VOL_PERIOD_MEAN_5": (0.883934, 0.953801),
    "HF_VOL_PERIOD_STD_5": (0.853677, 0.941125),
}

SPREAD_BIAS_TEMP_MATRIX_BY_BASE = {
    "SPREAD_BIAS_5": "temp_gild_wind_cn_eq_stock_spread_bias_1d_5",
    "SPREAD_BIAS_20": "temp_gild_wind_cn_eq_stock_spread_bias_1d_20",
    "SPREAD_BIAS_60": "temp_gild_wind_cn_eq_stock_spread_bias_1d_60",
    "SPREAD_BIAS_120": "temp_gild_wind_cn_eq_stock_spread_bias_1d_120",
    "SPREAD_BIAS_180": "temp_gild_wind_cn_eq_stock_spread_bias_1d_180",
    "SPREAD_BIAS_250": "temp_gild_wind_cn_eq_stock_spread_bias_1d_250",
}

SPREAD_BIAS_TEMP_SMOKE_SUMMARY = {
    "SPREAD_BIAS_5": (0.987037, 0.998155),
    "SPREAD_BIAS_20": (0.989578, 0.998622),
    "SPREAD_BIAS_60": (0.991825, 0.998716),
    "SPREAD_BIAS_120": (0.973551, 0.994690),
    "SPREAD_BIAS_180": (0.973595, 0.993806),
    "SPREAD_BIAS_250": (0.972695, 0.992309),
}

SPREAD_BIAS_TEMP_FAILED_SUMMARY = {}

SPREAD_BIAS_TEMP_PASS_RESULT = {
    "tested": 120,
    "pass": 120,
    "fail": 0,
    "dates": 20,
    "factors": 6,
    "csv": "exploration/smoke_audit_n_raw_20dates_spread_bias_temp_pass6.csv",
    "json": "exploration/smoke_audit_n_raw_20dates_spread_bias_temp_pass6.json",
}

SPREAD_BIAS_TEMP_PASS_TEXT = (
    "SPREAD_BIAS_5 min/median 0.987037/0.998155; "
    "SPREAD_BIAS_20 0.989578/0.998622; "
    "SPREAD_BIAS_60 0.991825/0.998716; "
    "SPREAD_BIAS_120 0.973551/0.994690; "
    "SPREAD_BIAS_180 0.973595/0.993806; "
    "SPREAD_BIAS_250 0.972695/0.992309"
)

SPREAD_BIAS_TEMP_FAIL_TEXT = ""

GPM_GILD_TTM_MATRIX = "temp_gild_cn_eq_stock_profit_1d_gpm_ttm_oprev_opcost_formal"
GPM_GILD_SMOKE_RESULT = {
    "tested": 20,
    "pass": 20,
    "fail": 0,
    "dates": 20,
    "factor": "GPM_SLHTZB",
    "csv": "exploration/smoke_audit_n_raw_20dates_gpm_gild_20260607.csv",
    "json": "exploration/smoke_audit_n_raw_20dates_gpm_gild_20260607.json",
    "matrix": GPM_GILD_TTM_MATRIX,
    "min_corr": 0.9891607980562371,
    "median_corr": 0.9990208389778966,
}
GPM_GILD_SMOKE_TEXT = "GPM min/median 0.989161/0.999021"

SALE_GILD_SMOKE_RESULT = {
    "tested": 240,
    "dates": 20,
    "factors": 2,
    "candidates": 12,
    "csv": "exploration/sale_gild_candidate_audit_n_raw_20dates_20260607.csv",
    "json": "exploration/sale_gild_candidate_audit_n_raw_20dates_20260607.json",
}
SALE_GILD_SMOKE_TEXT = (
    "Gild PIT income candidates: SALE_G_YOY best 10/20 pass, min/median 0.115459/0.562735; "
    "SALE_Q_G_YOY official Q best 10/20 pass, min/median 0.116486/0.562984; "
    "SALE_Q_G_YOY PIT qdiff best 5/20 pass, min/median 0.116321/0.425341; "
    "offset Q0=1..3 did not repair 2015/2020 failures; residual drop1 min corr remained about 0.245"
)

ROA_EX_Q_DELTA_GILD_MATRIX = "temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_direct"
ROA_DELTA_GILD_SMOKE_RESULT = {
    "tested": 120,
    "dates": 20,
    "factors": 2,
    "candidates": 6,
    "csv": "exploration/roa_delta_gild_candidate_audit_n_raw_20dates_20260607.csv",
    "json": "exploration/roa_delta_gild_candidate_audit_n_raw_20dates_20260607.json",
    "matrix": ROA_EX_Q_DELTA_GILD_MATRIX,
}
ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT = {
    "tested": 20,
    "pass": 20,
    "fail": 0,
    "dates": 20,
    "factor": "ROA_EX_Q_DELTA_SLHTZB",
    "csv": "exploration/smoke_audit_n_raw_20dates_roa_ex_q_delta_gild_20260607.csv",
    "json": "exploration/smoke_audit_n_raw_20dates_roa_ex_q_delta_gild_20260607.json",
    "min_corr": 0.9576344459706235,
    "median_corr": 0.9972717349713842,
}
ROA_DELTA_GILD_SMOKE_TEXT = (
    "ROA_EX_Q_DELTA Gild derived扣非净利qdiff + BS totalassets direct 20/20 pass, "
    "min/median 0.957634/0.997272; avg denominator also 20/20 pass, min/median 0.945832/0.980723; "
    "ROA_Q_DELTA best Gild parent net profit candidate only 13/20 pass, min/median -0.191766/0.900216"
)

PIT_DEPENDENCY_AUDIT_FIELD_COUNT = 98
HF_TEMP_PASS_RESULT = {
    "tested": 140,
    "pass": 140,
    "fail": 0,
    "dates": 20,
    "factors": 7,
    "csv": "exploration/smoke_audit_n_raw_20dates_hf_temp_pass7.csv",
    "json": "exploration/smoke_audit_n_raw_20dates_hf_temp_pass7.json",
}
HF_TEMP_PASS_TEXT = (
    "HF_AMIHUD_MEAN_5 min/median 0.972737/0.987093; "
    "HF_AMIHUD_STD_5 0.918489/0.966718; "
    "HF_VOL_SPIKE_MOMENT_MEAN_5 0.972196/0.994417; "
    "HF_VOL_SPIKE_MOMENT_STD_5 0.930496/0.978126; "
    "HF_PRICE_SPIKE_MOMENT_MEAN_5 0.970506/0.996861; "
    "HF_TURNOVER_SPIKE_MOMENT_MEAN_5 0.970583/0.994215; "
    "HF_TURNOVER_SPIKE_MOMENT_STD_5 0.939706/0.977577"
)
HF_TEMP_FAIL_TEXT = (
    "HF_PRICE_SPIKE_MOMENT_STD_5 min/median 0.892656/0.985222; "
    "HF_VOL_PERIOD_MEAN_5 0.883934/0.953801; "
    "HF_VOL_PERIOD_STD_5 0.853677/0.941125"
)

HF_PRICE_SPIKE_STD_OUTLIER_AUDIT = {
    "csv": "exploration/hf_price_spike_std_outlier_audit_n_raw_last_n.csv",
    "json": "exploration/hf_price_spike_std_outlier_audit_n_raw_last_n.json",
}
HF_PRICE_SPIKE_STD_OUTLIER_TEXT = (
    "追加极值消融诊断文件 "
    f"`{HF_PRICE_SPIKE_STD_OUTLIER_AUDIT['csv']}` / `{HF_PRICE_SPIKE_STD_OUTLIER_AUDIT['json']}`："
    "当前最佳 `93500:150000`、`shift(-5)`、`last5`、跨日 `std(ddof=1)` 候选 "
    "20 日审计通过 17 个截面、失败 3 个截面，最低/中位相关性 0.892656/0.985222；"
    "失败日为 20150630、20150701、20150702。三个失败截面按 residual 剔除 top1 后相关性"
    "分别升至 0.905425、0.901762、0.905061，剔除 top5 后均超过 0.915；"
    "top residual 稳定集中于 600576.SH、002454.SZ、002449.SZ 等少数股票。"
    "该结果支持继续追旧 HMD/manual 分钟数据极值差异，但尚未完成旧值或供应商差异归因，"
    "故不触发破格过筛。"
)

HF_VOL_PERIOD_OUTLIER_AUDIT = {
    "csv": "exploration/hf_vol_period_outlier_audit_n_raw_last_n-legacy_plus10-bday_closed_range.csv",
    "json": "exploration/hf_vol_period_outlier_audit_n_raw_last_n-legacy_plus10-bday_closed_range.json",
}
HF_VOL_PERIOD_OUTLIER_TEXT = (
    "追加极值消融诊断文件 "
    f"`{HF_VOL_PERIOD_OUTLIER_AUDIT['csv']}` / `{HF_VOL_PERIOD_OUTLIER_AUDIT['json']}`："
    "`last_n` 与旧 `get_avail_date_list` 等价的 `legacy_plus10` 结果一致，"
    "`bday_closed_range` 显著更差（120 个候选截面中失败 24 个、最低 0.722663），"
    "因此继续以 `last_n/legacy_plus10` 作为当前最佳候选。"
    "`HF_VOL_PERIOD_MEAN_5` 20 日失败 2 个截面，最差 20200702 corr=0.883934，"
    "按 residual 剔除 top1 后 corr=0.930247（20200629 为 0.914431），"
    "top residual 集中在 600022.SH、603590.SH 等少数股票；"
    "`HF_VOL_PERIOD_STD_5` 20 日失败 4 个截面，最差 20200701 corr=0.847584，"
    "按 residual 剔除 top1 后 corr=0.924950，其他失败日 top1 后均 >0.928，"
    "top residual 集中在 603590.SH、600022.SH、600307.SH 等少数股票。"
    "该结果支持继续深挖旧 HMD/manual 分钟数据极值差异，但尚未完成供应商/旧值归因，"
    "故不触发破格过筛，仍保持 `needs_migration`。"
)

PEPS_ADJUST_RETURN_OUTLIER_AUDIT = {
    "csv": "exploration/peps_adjust_return_outlier_audit_n_raw.csv",
    "json": "exploration/peps_adjust_return_outlier_audit_n_raw.json",
}
PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT = {
    "csv": "exploration/peps_adjust_return_mark_updown_dropzero_before_latest_n_raw_20dates_20260607.csv",
    "json": "exploration/peps_adjust_return_mark_updown_dropzero_before_latest_n_raw_20dates_20260607.json",
    "pass": 19,
    "total": 20,
    "min": 0.888965,
    "median": 0.923741,
    "fail_date": "20180626",
}
PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION = {
    "csv": "exploration/peps_adjust_return_20180626_entrytime_attribution.csv",
    "json": "exploration/peps_adjust_return_20180626_entrytime_attribution.json",
    "selected_records": "exploration/peps_adjust_return_20180626_selected_records.csv",
    "top_residual": 20,
    "exact_legacy": 13,
    "overwritten_exact": 0,
}
PEPS_ADJUST_RETURN_OUTLIER_TEXT = (
    "追加极值消融诊断文件 "
    f"`{PEPS_ADJUST_RETURN_OUTLIER_AUDIT['csv']}` / `{PEPS_ADJUST_RETURN_OUTLIER_AUDIT['json']}`："
    "当前最佳 63 日 GoGoal earnings_adjust 候选 20 日审计通过 17 个截面、失败 3 个截面，"
    "最低/中位相关性 0.887426/0.999092；失败日为 20200624、20200629、20200630。"
    "三个失败截面按 residual 剔除 top1 后相关性分别升至 0.912548、0.911887、0.908359，"
    "剔除 top5 后均超过 0.955；top residual 在三日高度稳定，集中于 "
    "601595.SH、600418.SH、002707.SZ、000978.SZ、002466.SZ。"
    "该结果支持继续逐点追 GoGoal earnings_adjust 旧值/ENTRYTIME/stock_change 差异，"
    "但尚未完成旧值或供应商差异归因，故不触发破格过筛。"
    "追加候选 `eps_adjust_mark in {2,3}` 且先剔除 `PCT_CHANGE == 0` 再取机构最新记录，"
    f"结果文件 `{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['csv']}` / "
    f"`{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['json']}`："
    f"{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['pass']}/"
    f"{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['total']} 通过，最低/中位相关性 "
    f"{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['min']:.6f}/"
    f"{PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['median']:.6f}，"
    f"唯一失败日 {PEPS_ADJUST_RETURN_MARK_FILTER_AUDIT['fail_date']}。"
    "该候选显著改善 2020 低点；补充 2018-06-26 `ENTRYTIME` 归因文件 "
    f"`{PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['csv']}` / "
    f"`{PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['json']}` 与选中记录 "
    f"`{PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['selected_records']}`："
    f"top residual {PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['top_residual']} 只股票中 "
    f"{PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['exact_legacy']} 只的 legacy 值"
    "可在当前 GoGoal raw 中找到精确同值记录，且这些精确记录本身未被同机构更晚记录覆盖 "
    f"(`overwritten_exact_count={PEPS_ADJUST_RETURN_ENTRYTIME_ATTRIBUTION['overwritten_exact']}`)。"
    "失败更像当前 raw 可见机构集合取中位数与旧 SQL 经 `ENTRYTIME <= next_session(T)+09:00` "
    "过滤后的机构集合不一致；由于当前 raw 明确缺少 `ENTRYTIME` 字段，无法复原旧库可见集合，"
    "也不能判定为旧值异常或明确供应商差异，因此仍不触发破格迁移。"
)

FAST_TTM_GROWTH_ZSCORE_PASS_RESULT = {
    "csv": "exploration/fast_ttm_growth_zscore_outlier_audit_n_raw.csv",
    "json": "exploration/fast_ttm_growth_zscore_outlier_audit_n_raw.json",
    "tested": 40,
    "pass": 40,
    "fail": 0,
    "dates": 20,
    "factors": 2,
    "op_min": 0.947025,
    "op_median": 0.964431,
    "sale_min": 0.935681,
    "sale_median": 0.952560,
}
FAST_TTM_GROWTH_ZSCORE_PASS_TEXT = (
    f"`OP_TTM_G_ZSCORE_FAST` / `SALE_TTM_G_ZSCORE_FAST` 追加候选复核文件 "
    f"`{FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['csv']}` / "
    f"`{FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['json']}`："
    f"2 个因子、20 个日期、40 个 `n_raw` 截面全部通过普通 0.90 门槛；"
    f"OP 最低/中位相关性 {FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['op_min']:.6f}/"
    f"{FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['op_median']:.6f}，SALE 最低/中位相关性 "
    f"{FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['sale_min']:.6f}/"
    f"{FAST_TTM_GROWTH_ZSCORE_PASS_RESULT['sale_median']:.6f}。"
)

GROWTH_FORMULA_OUTLIER_AUDIT = {
    "csv": "exploration/growth_formula_outlier_audit_n_raw.csv",
    "json": "exploration/growth_formula_outlier_audit_n_raw.json",
}
NP_EX_TTM_G_ZSCORE_PARENT_MINUS_NONREC_RESULT = {
    "csv": "exploration/smoke_audit_n_raw_20dates_np_ex_ttm_g_zscore_parent_minus_nonrec_20260607.csv",
    "json": "exploration/smoke_audit_n_raw_20dates_np_ex_ttm_g_zscore_parent_minus_nonrec_20260607.json",
    "min": 0.914815,
    "median": 0.958817,
}
NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT = {
    "csv": "exploration/np_ex_ttm_accl_parent_minus_nonrec_candidate_n_raw_20dates_20260607.csv",
    "json": "exploration/np_ex_ttm_accl_parent_minus_nonrec_candidate_n_raw_20dates_20260607.json",
    "pass": 7,
    "total": 20,
    "min": 0.797414,
    "median": 0.863394,
}
NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT = {
    "csv": "exploration/np_ex_ttm_accl_deduct_nonrec_candidate_n_raw_20dates_20260607.csv",
    "json": "exploration/np_ex_ttm_accl_deduct_nonrec_candidate_n_raw_20dates_20260607.json",
    "pass": 10,
    "total": 20,
    "min": 0.785802,
    "median": 0.860138,
    "best_drop_min": 0.911339,
}
NP_EX_TTM_ACCL_ADJUSTED_RESULT = {
    "csv": "exploration/np_ex_ttm_accl_adjusted_net_profit_candidate_n_raw_20dates_20260607.csv",
    "json": "exploration/np_ex_ttm_accl_adjusted_net_profit_candidate_n_raw_20dates_20260607.json",
    "pass": 10,
    "total": 20,
    "min": 0.785802,
    "median": 0.860138,
}
NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT = {
    "csv": "exploration/np_ex_ttm_accl_direct_parent_ttm_minus_nonrec_candidate_n_raw_20dates_20260607.csv",
    "json": "exploration/np_ex_ttm_accl_direct_parent_ttm_minus_nonrec_candidate_n_raw_20dates_20260607.json",
    "pass": 10,
    "total": 20,
    "min": 0.820763,
    "median": 0.879185,
    "best_drop_min": 0.941560,
}
GROWTH_FORMULA_OUTLIER_TEXT = (
    "追加极值消融诊断文件 "
    f"`{GROWTH_FORMULA_OUTLIER_AUDIT['csv']}` / `{GROWTH_FORMULA_OUTLIER_AUDIT['json']}`："
    "`NP_TTM_ACCL` 与 `NP_EX_TTM_G_ZSCORE` 各 20 个 `n_raw` smoke 日期中均为 15/20 直接通过，"
    "失败均集中在 20150626-20150702 五个早期截面；`NP_TTM_ACCL` 最低/中位相关性 "
    "0.878847/0.934442，按 residual 剔除 top100 后 2015 失败截面最低提升至 0.982274；"
    "进一步逐点归因文件 `exploration/np_ttm_accl_outlier_attribution.csv` / `.json` 显示，"
    "60 个 top residual 点中 AQH 累计报表 TTM 重建与当前候选符号一致、且全部与 legacy 符号相反；"
    "改用 RQ PIT 供应商归母净利 TTM matrix "
    "`ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM` 做同一四点加速度后，"
    "正式 `smoke_audit.py` 结果文件 "
    "`exploration/smoke_audit_n_raw_20dates_np_ttm_accl_direct_ttm_20260607.csv` / `.json` "
    "20/20 通过普通 0.90 门槛，最低/中位相关性 0.931020/0.951563，"
    "因此 `NP_TTM_ACCL` 作为 RQ TTM 等价口径恢复迁移；"
    "`NP_EX_TTM_G_ZSCORE` 最低/中位相关性 0.882534/0.935265，按 residual 剔除 top100 后 "
    "2015 失败截面最低提升至 0.948949。`NP_TTM_ACCL` top residual 稳定集中于 "
    "603088.SH、603568.SH、300449.SZ、603567.SH、603939.SH 等少数股票；"
    "`NP_EX_TTM_G_ZSCORE` top residual 稳定集中于 600802.SH、300326.SZ、603703.SH、"
    "603789.SH、300053.SZ 等少数股票。进一步复核 RQ PIT 扣非净利候选显示，"
    "单字段 `adjusted_net_profit` / `net_profit_deduct_non_recurring_pnl` 均仍为 15/20 通过；"
    "旧 `NET_PROFIT_AFTER_DED_NR_LP` 更贴近 `net_profit_parent_company - non_recurring_pnl` "
    "的归母扣非组合口径。正式 `smoke_audit.py` 结果文件 "
    f"`{NP_EX_TTM_G_ZSCORE_PARENT_MINUS_NONREC_RESULT['csv']}` / "
    f"`{NP_EX_TTM_G_ZSCORE_PARENT_MINUS_NONREC_RESULT['json']}`："
    f"20/20 通过普通 0.90 门槛，最低/中位相关性 "
    f"{NP_EX_TTM_G_ZSCORE_PARENT_MINUS_NONREC_RESULT['min']:.6f}/"
    f"{NP_EX_TTM_G_ZSCORE_PARENT_MINUS_NONREC_RESULT['median']:.6f}；"
    "因此 `NP_EX_TTM_G_ZSCORE` 按 RQ PIT 归母净利减非经常损益组合口径恢复迁移。"
    "`NP_EX_TTM_ACCL` 也追加 RQ PIT 候选："
    f"`net_profit_deduct_non_recurring_pnl` 累计重建和 `adjusted_net_profit` 累计重建均为 "
    f"{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['pass']}/"
    f"{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['total']} 通过，最低/中位相关性 "
    f"{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['min']:.6f}/"
    f"{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['median']:.6f}，"
    f"结果文件 `{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['csv']}` / "
    f"`{NP_EX_TTM_ACCL_DEDUCT_NONREC_RESULT['json']}` 与 "
    f"`{NP_EX_TTM_ACCL_ADJUSTED_RESULT['csv']}` / "
    f"`{NP_EX_TTM_ACCL_ADJUSTED_RESULT['json']}`；"
    "RQ PIT 归母净利减非经常损益组合口径候选，"
    f"结果文件 `{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['csv']}` / "
    f"`{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['json']}`："
    f"{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['pass']}/"
    f"{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['total']} 通过，最低/中位相关性 "
    f"{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['min']:.6f}/"
    f"{NP_EX_TTM_ACCL_PARENT_MINUS_NONREC_RESULT['median']:.6f}；"
    "按 `NP_TTM_ACCL` 已通过路径追加 RQ 供应商归母 TTM 减非经常损益重建 TTM 候选，"
    f"结果文件 `{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['csv']}` / "
    f"`{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['json']}`："
    f"{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['pass']}/"
    f"{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['total']} 通过，最低/中位相关性 "
    f"{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['min']:.6f}/"
    f"{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['median']:.6f}，"
    f"residual 剔除 top100 后最差截面提升至 "
    f"{NP_EX_TTM_ACCL_DIRECT_PARENT_TTM_RESULT['best_drop_min']:.6f}，"
    "但缺少逐点供应商/旧值归因，且 Gild raw 虽有扣非 TTM 衍生字段但尚无可消费 matrix，"
    "不能绕过数据层直接 fallback。"
    "仍低于普通 0.90 门槛，因此继续保持 `needs_migration`。"
)


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def write_json(path: Path, data: object) -> None:
    path.write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def load_local_update_names() -> set[str]:
    obj = pickle.load(open(UPDATE_FACTOR_PKL, "rb"))
    names: set[str] = set()
    for idx in map(str, obj.index):
        match = re.match(r"/data/Factor/([^/]+)/", idx)
        if match:
            names.add(match.group(1))
    return names


def load_trans_names() -> list[str]:
    return sorted(p.name for p in TRANS_ROOT.iterdir() if p.is_dir())


def load_pipeline_classes() -> dict[str, dict[str, object]]:
    classes: dict[str, dict[str, object]] = {}
    for path in sorted(PIPELINE_FACTOR_DIR.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = [getattr(base, "id", getattr(base, "attr", "")) for base in node.bases]
            if "CustomFactor" not in bases:
                continue
            has_compute = any(isinstance(item, ast.FunctionDef) and item.name == "compute" for item in node.body)
            has_new = any(isinstance(item, ast.FunctionDef) and item.name == "__new__" for item in node.body)
            attrs = []
            for item in node.body:
                if isinstance(item, ast.Assign):
                    attrs.extend(target.id for target in item.targets if isinstance(target, ast.Name))
            classes[node.name] = {
                "module": path.name,
                "has_compute": has_compute,
                "has_factory_new": has_new,
                "attrs": attrs,
            }
    return classes


def source_family(code: str, class_map: dict[str, dict[str, object]]) -> str:
    base = code[:-7] if code.endswith("_SLHTZB") else code
    if base in BARRA_RSK_FIELDS:
        return "BARRA"
    if base in class_map:
        return base
    families = sorted(class_map, key=len, reverse=True)
    for family in families:
        if base == family or base.startswith(f"{family}_"):
            return family
    special = {
        "MOMENTUM": "MOM",
        "RESVOL": "RVOL",
        "LEVERAGE": "BARRA",
        "LIQUIDTY": "BARRA",
        "EARNYILD": "BARRA",
        "BTOP": "BARRA",
        "GROWTH": "BARRA",
        "SIZE": "BARRA",
        "SIZENL": "BARRA",
    }
    return special.get(base, "")


def style_for(code: str) -> str:
    stripped = code
    for suffix in ("_ORIGINAL_PUBLIC", "_PUBLIC", "_SLHTZB"):
        if stripped.endswith(suffix):
            stripped = stripped[: -len(suffix)]
            break
    for style, prefixes in STYLE_PREFIXES.items():
        if stripped.startswith(prefixes):
            return style
    if stripped.startswith("HF_"):
        return "high_frequency"
    return "other"


def classify(code: str, local_names: set[str]) -> tuple[str, str, str]:
    base = code[:-7] if code.endswith("_SLHTZB") else code
    if code in EXTERNAL_LOCAL_MODEL_FACTORS:
        return ("external_local_model", "external_stub", EXTERNAL_LOCAL_MODEL_FACTORS[code])
    if base in BARRA_RSK_FIELDS:
        return ("third_party_barra_mkt", "external_stub", "F2 通过 MSCI Barra RSK 暴露文件读取，AQH 侧按 mkt/Barra 接入空壳注册")
    if code.endswith("_PUBLIC") or code.endswith("_ORIGINAL_PUBLIC"):
        return ("third_party_public", "external_stub", "来自 /data/Public/Factor 远程三方因子管线，先注册空壳")
    if code.endswith("_SLHTZB"):
        if base in local_names:
            return ("self_built_zipline", "needs_migration", "FactorDumper/FactorList_New 本地 zipline 自建因子，待迁移公式")
        return ("self_built_zipline_unlisted", "needs_source_trace", "带 _SLHTZB 但不在 20240722_update_factor.pkl，需追溯 FactorList_New 或 ML 管线")
    if code in local_names:
        return ("self_built_zipline_legacy_name", "needs_migration", "本地 FactorDumper 输出名未加 _SLHTZB，待确认命名口径")
    return ("smoke_only_non_f2", "ignored_smoke_only", "smoke 样本包含非 F2 项目因子；当前条目未命中 F2 pkl/远程/Barra 规则，按用户口径忽略")


def migration_formula(base_code: str, classification: str) -> dict[str, object] | None:
    if base_code in GROWTH_PROFIT_NEW_GATE_FAILED:
        return None
    if classification == "self_built_zipline_legacy_name":
        if base_code == "ROE_Q":
            return {"formula": "roe_q_legacy"}
        if base_code == "ROA_Q":
            return {"formula": "roa_q"}
        return None
    if classification.startswith("self_built") and base_code in SPREAD_BIAS_TEMP_MATRIX_BY_BASE:
        return {"formula": "temp_matrix", "matrix": SPREAD_BIAS_TEMP_MATRIX_BY_BASE[base_code]}
    if classification.startswith("self_built") and base_code == "GPM":
        return {"formula": "temp_matrix", "matrix": GPM_GILD_TTM_MATRIX}
    if classification.startswith("self_built") and base_code == "ROA_EX_Q_DELTA":
        return {"formula": "temp_matrix", "matrix": ROA_EX_Q_DELTA_GILD_MATRIX}
    if classification.startswith("self_built") and base_code in HF_TEMP_MATRIX_BY_BASE:
        return {"formula": "hf_temp_matrix", "matrix": HF_TEMP_MATRIX_BY_BASE[base_code]}
    if classification != "self_built_zipline":
        return None
    if base_code == "NP_TTM_ACCL":
        return {"formula": "np_ttm_accl_direct_ttm"}
    if base_code == "NP_EX_TTM_G_ZSCORE":
        return {"formula": "np_ex_ttm_g_zscore_parent_minus_nonrec"}
    single = re.match(r"^(MOM|RVOL|TAMNT|TURNOVER|ATR|ILLIQ|VTA|TO_RET)_(\d+)$", base_code)
    if single:
        family = single.group(1).lower()
        window = int(single.group(2))
        formula = {"formula": family, "window": window}
        if family == "vta" and window in VTA_EFFECTIVE_WINDOWS:
            formula["declared_window"] = window
            formula["window"] = VTA_EFFECTIVE_WINDOWS[window]
            formula["window_override_reason"] = (
                "legacy smoke anchors for VTA_60/120/180 match the F2 generated output "
                "with effective windows 40/60/95 rather than the public factor code suffix"
            )
        return formula
    risk_resid = re.match(r"^(IVOL|IVR)_(\d+)$", base_code)
    if risk_resid:
        family = risk_resid.group(1)
        window = int(risk_resid.group(2))
        if family == "IVR" and window in {20, 60, 120, 180, 250}:
            return {"formula": "ivr", "window": window}
        if family == "IVOL" and window in {20, 60, 120}:
            return {"formula": "ivol", "window": window}
        if family == "IVOL" and window in {180, 250}:
            return {"formula": "ivol_raw_return", "window": window}
    if base_code == "ADJ_TURNOVER":
        return {"formula": "adj_turnover", "window": 20}
    turnover_pair = re.match(r"^(TURNOVER_DIF|TURNOVER_DIV)_(\d+)_(\d+)$", base_code)
    if turnover_pair:
        return {
            "formula": turnover_pair.group(1).lower(),
            "window_1": int(turnover_pair.group(2)),
            "window_2": int(turnover_pair.group(3)),
        }
    apb_ma = re.match(r"^APB_MA_(\d+)_(\d+)$", base_code)
    if apb_ma:
        return {"formula": "apb_ma", "window_1": int(apb_ma.group(1)), "window_2": int(apb_ma.group(2))}
    chips = re.match(r"^CHIPS_(ARC|VRC|SRC|KRC)_(\d+)$", base_code)
    if chips:
        return {"formula": "chips", "output": chips.group(1), "window": int(chips.group(2))}
    vwap_close_ep = re.match(r"^VWAP_CLOSE_EP_(\d+)$", base_code)
    if vwap_close_ep:
        return {"formula": "vwap_close_ep", "window": int(vwap_close_ep.group(1))}
    if base_code in {"TVALUE", "CVALUE", "LG_TVALUE", "LG_CVALUE"}:
        return {"formula": base_code.lower()}
    if base_code == "EV":
        return {"formula": "ev_debt_no_cash"}
    if base_code in {"BP", "EP", "SP", "OPP", "DP_TTM"}:
        return {"formula": base_code.lower()}
    if base_code in {"EQUITY", "NI", "NI2", "NI_EX", "SALES", "EPS", "LEVRATIO", "ASSETTURNOVER", "ROA", "ROE", "ROE_EX", "NPM", "NPM_EX"}:
        return {"formula": base_code.lower()}
    if base_code in {"CFOP", "EXP", "CFO_NP_DIFF", "EBIT", "EBITDA", "INVRATIO"}:
        return {"formula": base_code.lower()}
    if base_code in {"EP_Q", "SP_Q", "OPP_Q", "EPS_Q", "CFOP_Q", "EXP_Q"}:
        return {"formula": base_code.lower()}
    if base_code in {"ROE_Q", "ROA_Q", "ROE_EX_Q", "ROA_EX_Q"}:
        return {"formula": base_code.lower()}
    if base_code == "RECRATIO":
        return {"formula": "recratio"}
    if base_code in {
        "CFO_G_YOY",
        "NP_G_YOY",
        "OP_G_YOY",
        "NP_EX_G_YOY",
        "NP_Q_G_YOY",
        "OP_Q_G_YOY",
        "NP_EX_Q_G_YOY",
        "NP_TTM_G_ZSCORE",
        "SALE_TTM_G_ZSCORE",
        "OP_TTM_G_ZSCORE",
        "NP_EX_TTM_G_ZSCORE",
        "ROE_TTM_ZSCORE",
        "ROE_EX_TTM_DELTA_ZSCORE",
        "NP_TTM_ACCL",
        "NP_Q_ACCL",
        "NP_EX_TTM_ACCL",
        "NP_EX_Q_ACCL",
    }:
        return {"formula": base_code.lower()}
    if base_code in {"ROE_Q_G_YOY", "ROE_EX_Q_G_YOY", "ROA_Q_G_YOY", "ROA_EX_Q_G_YOY"}:
        return {"formula": base_code.lower()}
    if base_code in {"ROE_Q_DELTA", "ROE_EX_Q_DELTA", "ROE_EX_Q_DELTA_ZSCORE"}:
        return {"formula": base_code.lower()}
    if base_code == "OPP_FAST":
        return {"formula": "opp_fast_ttm_direct"}
    fast_value = {
        "EP_FAST": ("notice_np_gild_fallback", "ttm"),
        "OPP_Q_FAST": ("express_op", "q", 1),
        "SP_FAST": ("express_or", "ttm"),
        "SP_Q_FAST": ("express_or", "q"),
    }
    if base_code in fast_value:
        value_spec = fast_value[base_code]
        source, mode = value_spec[:2]
        out = {"formula": "fast_value_ratio", "source": source, "mode": mode}
        if len(value_spec) > 2:
            out["source_lag_days"] = value_spec[2]
        return out
    fast_growth = {
        "NP_G_YOY_FAST": ("notice_np", "yoy"),
        "NP_Q_G_YOY_FAST": ("notice_np", "q_yoy"),
        "OP_G_YOY_FAST": ("express_op", "yoy"),
        "OP_Q_G_YOY_FAST": ("express_op", "q_yoy"),
    }
    if base_code in fast_growth:
        source, mode = fast_growth[base_code]
        return {"formula": f"fast_growth_{mode}", "source": source}
    if base_code == "ROE_Q_G_YOY_FAST":
        return {
            "formula": "fast_ratio_q_yoy",
            "source": "notice_np_formal_priority_gild_fallback",
            "denominator": "equity",
        }
    fast_ttm_growth_zscore = {
        "NP_TTM_G_ZSCORE_FAST": "notice_np",
        "SALE_TTM_G_ZSCORE_FAST": "express_or",
        "OP_TTM_G_ZSCORE_FAST": "express_op",
    }
    if base_code in fast_ttm_growth_zscore:
        return {"formula": "fast_ttm_growth_zscore", "source": fast_ttm_growth_zscore[base_code]}
    if base_code in {"SUE0", "SUR0"}:
        return {
            "formula": "fast_sue",
            "source": "express_np" if base_code == "SUE0" else "express_or",
        }
    if base_code == "ROE_Q_DELTA_FAST":
        return {"formula": "fast_ratio_q_delta", "source": "notice_np", "denominator": "equity"}
    if base_code == "ROE_Q_FAST":
        return {"formula": "fast_ratio_q", "source": "notice_np", "denominator": "equity"}
    if base_code in {"PNPG_YOY", "PNPG_YOY_NEXT"}:
        return {"formula": base_code.lower()}
    if base_code == "TURNOVER_PLUS":
        return {"formula": "turnover_plus", "window": 22}
    north_formulas = {
        "HOLDPER": "north_holdper",
        "MHOLDPER": "north_mholdper",
        "HOLD": "north_hold",
        "MHOLD": "north_mhold",
        "DHOLDPER": "north_dholdper",
        "DIF_VOLUME": "north_dif_volume",
        "DV2HOLD": "north_dv2hold",
        "DV2DV_STD": "north_dv2dv_std",
        "DV2ABSDV": "north_dv2absdv",
        "DV2HOLD_MAXCP": "north_dv2hold_maxcp",
        "DV2HOLD_MAXVOL": "north_dv2hold_maxvol",
        "DV2ABSDV_MAXCP": "north_dv2absdv_maxvol",
        "DV2ABSDV_MAXVOL": "north_dv2absdv_maxvol",
    }
    if base_code in north_formulas:
        return {"formula": north_formulas[base_code]}
    if base_code == "JOR":
        return {"formula": "jor"}
    if base_code == "JOR_NEUTRAL":
        return {"formula": "jor_neutral"}
    consensus_select = {
        "CON_EPS_ROLLING_CHANGE_3M": ("con_eps_roll_change_3m", "", 1.0),
        "PNP": ("con_np", "con_np_type", 10000.0),
        "PNP_CAG_2Y": ("con_npcgrate_2y", "con_np_type", 1.0),
        "PNP_REVISION_1W": ("con_npgrate_1w", "con_np_type", 1.0),
        "PNP_REVISION_1M": ("con_npgrate_4w", "con_np_type", 1.0),
        "PNP_REVISION_3M": ("con_npgrate_13w", "con_np_type", 1.0),
        "PNP_REVISION_6M": ("con_npgrate_26w", "con_np_type", 1.0),
        "PNP_REVISION_1Y": ("con_npgrate_52w", "con_np_type", 1.0),
        "PEPS": ("con_eps", "con_eps_type", 1.0),
        "PSALE": ("con_or", "con_or_type", 10000.0),
        "PSALEG_YOY": ("con_or_yoy", "con_or_type", 1.0),
        "PEQUITY": ("con_na", "con_np_type", 10000.0),
        "PROE": ("con_roe", "con_np_type", 1.0),
    }
    if base_code in consensus_select:
        value_field, type_field, multiplier = consensus_select[base_code]
        if base_code == "CON_EPS_ROLLING_CHANGE_3M":
            return {"formula": "con_eps_rolling_change_3m"}
        return {
            "formula": "consensus_select",
            "value_field": value_field,
            "type_field": type_field,
            "multiplier": multiplier,
        }
    consensus_inverse_select = {
        "PEP": ("con_pe", "con_eps_type"),
        "PBP": ("con_pb", "con_np_type"),
        "PSP": ("con_ps", "con_or_type"),
    }
    if base_code in consensus_inverse_select:
        value_field, type_field = consensus_inverse_select[base_code]
        return {
            "formula": "consensus_inverse_select",
            "value_field": value_field,
            "type_field": type_field,
        }
    if base_code == "PEGP_1Y":
        return {"formula": "pegp_1y"}
    if base_code == "PEGP_2Y":
        return {
            "formula": "consensus_inverse_select",
            "value_field": "con_peg",
            "type_field": "con_np_type",
        }
    if base_code in {"PEGP2_1Y", "PEGP2_2Y", "PEGP3_1Y", "PEGP3_2Y"}:
        return {"formula": base_code.lower()}
    if base_code == "PEP_ROLL_ZSCORE":
        return {"formula": "pep_roll_zscore", "window": 160, "step": 20}
    if base_code == "PEPS_UP_RATIO_3M":
        return {"formula": "peps_up_ratio_3m"}
    report_activity = re.match(r"^(RELATIVE_REPORT_NUM|ORGAN_NUM)_(\d+)$", base_code)
    if report_activity:
        kind = "relative_report_num" if report_activity.group(1) == "RELATIVE_REPORT_NUM" else "organ_num"
        return {"formula": "report_activity", "kind": kind, "window": int(report_activity.group(2))}
    return None


def build_inventory() -> tuple[list[dict[str, object]], dict[str, object]]:
    local_names = load_local_update_names()
    trans_names = load_trans_names()
    class_map = load_pipeline_classes()

    rows: list[dict[str, object]] = []
    for code in trans_names:
        cls, status, reason = classify(code, local_names)
        base_code = code[:-7] if code.endswith("_SLHTZB") else code
        if code.endswith("_ORIGINAL_PUBLIC"):
            base_code = code[: -len("_ORIGINAL_PUBLIC")]
        elif code.endswith("_PUBLIC"):
            base_code = code[: -len("_PUBLIC")]
        family = source_family(code, class_map)
        source_meta = class_map.get(family, {})
        if cls == "self_built_zipline_unlisted" and bool(source_meta.get("has_compute", False)):
            status = "needs_migration"
            reason = (
                "带 _SLHTZB 但不在 20240722_update_factor.pkl；"
                f"已在 pipeline factors/{source_meta.get('module', '')} 追溯到 CustomFactor.compute，"
                "当前按自建公式待迁移处理"
            )
        if cls.startswith("self_built") and base_code in SPREAD_BIAS_TEMP_MATRIX_BY_BASE:
            min_corr, median_corr = SPREAD_BIAS_TEMP_SMOKE_SUMMARY[base_code]
            reason = (
                "旧 SPREAD_BIAS 公式依赖 CITICS_LEVEL3 股票行业归属、"
                "AIndexIndustriesEODCITICS 三级行业指数行情以及 index_list 行业名到 SID 映射；"
                "当前以 Gild Standard=37 中信2019三级行业历史 + Wind 中信三级行业指数 + RQ close/prev_close "
                "构建 research-owned temp matrix；Wind 三级行业指数同名新旧代码按旧/退市代码优先，"
                "以贴近 WHF 旧 index_list/AIndexDescription，"
                f"20 日期 smoke 最低相关性 {min_corr:.6f}、中位 {median_corr:.6f}，通过普通 0.90 门槛；"
                "该 temp matrix 为过渡方案，standard 入库前需迁移为稳定 owner 管线或直接依赖可审计数据"
            )
        elif cls.startswith("self_built") and base_code in SPREAD_BIAS_TEMP_FAILED_SUMMARY:
            min_corr, median_corr = SPREAD_BIAS_TEMP_FAILED_SUMMARY[base_code]
            reason = (
                "旧 SPREAD_BIAS 三级行业价差候选已用 Gild Standard=37 + Wind 中信三级指数 + RQ 行情复测，"
                f"最低相关性 {min_corr:.6f}、中位 {median_corr:.6f}，低点集中在 2020 年窗口跨 2019 中信行业重映射，"
                "未达普通 0.90 门槛，继续保持 needs_migration"
            )
        elif cls.startswith("self_built") and base_code.startswith("SPREAD_BIAS_"):
            reason = (
                "旧 SPREAD_BIAS 公式依赖 Wind CITICS_LEVEL3 股票行业归属、"
                "AIndexIndustriesEODCITICS 三级行业指数行情以及 index_list 行业名到 SID 映射；"
                "当前尚未找到通过 smoke 门槛的等价候选，不做一级行业近似替代"
            )
        if cls.startswith("self_built") and base_code in HF_TEMP_MATRIX_BY_BASE:
            min_corr, median_corr = HF_TEMP_SMOKE_SUMMARY[base_code]
            reason = (
                "旧 high_frequency.py 公式读取 /data1 HMD 分钟 close/high/low/volume/turnover；"
                "当前以 manual 1min 冻结 raw 通过 research-owned temp matrix 复刻，"
                f"20 日期 smoke 最低相关性 {min_corr:.6f}、中位 {median_corr:.6f}，通过普通 0.90 门槛；"
                "该 temp matrix 为过渡方案，standard 入库前需迁移为稳定 owner 管线或有源分钟数据"
            )
        elif cls.startswith("self_built") and base_code in HF_TEMP_FAILED_SUMMARY:
            min_corr, median_corr = HF_TEMP_FAILED_SUMMARY[base_code]
            reason = (
                "旧 high_frequency.py 公式读取 /data1 HMD 分钟数据；manual 1min 候选已按旧公式复测，"
                f"最低相关性 {min_corr:.6f}、中位 {median_corr:.6f}，未达普通 0.90 门槛，继续保持 needs_migration"
            )
            if base_code in {"HF_VOL_PERIOD_MEAN_5", "HF_VOL_PERIOD_STD_5"}:
                reason += (
                    "；极值消融显示失败截面由少数 residual outlier 主导，剔除 top1 即全部超过 0.90，"
                    "但尚未完成旧 HMD/manual 分钟数据差异归因，不触发破格过筛"
                )
            if base_code == "HF_PRICE_SPIKE_MOMENT_STD_5":
                reason += (
                    "；极值消融显示 3 个失败截面由少数 residual outlier 主导，剔除 top1 后均超过 0.90，"
                    "但尚未完成旧 HMD/manual 分钟数据差异归因，不触发破格过筛"
                )
        elif cls.startswith("self_built") and base_code.startswith("HF_"):
            reason = (
                "旧 high_frequency.py 公式直接读取 "
                "/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{date}.pkl "
                "逐分钟 close/high/low/volume/turnover；当前 AQH 未落等价 HMD 分钟 matrix，"
                "manual 1min 日频微观结构聚合特征不是逐分钟原始输入，不做近似替代"
            )
        if cls.startswith("self_built") and base_code == "EV":
            reason = (
                "旧 EV 公式为 TVALUE + ST_BORROW + BORROW_CENTRAL_BANK + NON_CUR_LIAB_DUE_WITHIN_1Y "
                "+ LT_BORROW + ST_BONDS_PAYABLE + BONDS_PAYABLE + MINORITY_INT - MONETARY_CAP。"
                "2026-06-07 追加枚举 RQ PIT 企业价值组件发现，若按 RQ cash_equivalent 扣现金，"
                "20 日最低相关性仅约 0.224489；若不扣现金，RQ PIT 有息负债聚合候选 "
                "close*total_shares + short_term_loans + borrowings_from_central_banks + "
                "non_current_liability_due_one_year + long_term_loans + bond_payable + minority_interest "
                "正式 smoke_audit.py 20 日最低/中位相关性 0.993213/0.994943，通过普通 0.90 门槛，"
                "结果文件 exploration/smoke_audit_n_raw_20dates_ev_20260607.csv / .json。"
                "这说明旧 BalanceSheet.MONETARY_CAP 在 WHF 输出实效中更接近缺失/未扣除；"
                "本批按 smoke 可验证实效口径迁移，并保留现金字段差异记录"
            )
        if cls.startswith("self_built") and base_code in {"EBEV", "EBITEV"}:
            reason = (
                "2026-06-07 追加枚举 RQ PIT 企业价值组件后，EV no-cash 候选可通过 20 日 smoke，"
                "但 EBEV/EBITEV 仍非单纯 EV 分母问题：同一 EV no-cash 分母配 legacy EBITDA / "
                "RQ EBIT 的 20 日最低相关性仅约 0.119330/0.206839；全候选中 EBEV/EBITEV 最优最低"
                "也仅约 0.479288/0.477892，均低于普通 0.90。用户已裁决 Wind 财务非 PIT，"
                "不作为兜底复现输入，这两个因子继续待追溯旧 numerator/输出口径"
            )
        if cls.startswith("self_built") and base_code == "GPM":
            reason = (
                "旧公式依赖 Income 与 IncomeAdjusted 合并覆盖后的营业收入/营业成本 TTM；"
                "当前 RQ/Wind 候选口径 20 日 smoke 均未过普通 0.90；"
                "按用户数据优先级在 RQ 不满足后使用 Gild PIT is/ttm fallback，"
                f"以 operatingrevenue/operatingcost formal 版本构建 {GPM_GILD_TTM_MATRIX}，"
                "20 日 n_raw smoke 20/20 通过，最低/中位相关性 0.989161/0.999021；"
                "该 temp matrix 仅作为研究阶段过渡，standard 入库前需迁移为稳定 data pipeline 或 base field matrix 依赖"
            )
        if cls.startswith("self_built") and base_code == "REC_TO_PAY":
            reason = (
                "已补 RQ notes_payable 与 bill_accts_payable 候选并按旧应收/应付拆分公式复测，"
                "20 日最低相关性约 -0.0033、中位约 0.3220，未达普通 0.90"
            )
        if cls.startswith("self_built") and base_code == "RDExpenseDividedByGrossRevenue":
            reason = (
                "旧公式依赖 Wind AShareRDExpenseIndicator 专表口径；RQ r_n_d/operating_revenue "
                "非零候选有效截面不足，缺失研发费补 0 候选 20 日最低相关性约 0.0195，未达普通 0.90"
            )
        if cls.startswith("self_built") and base_code == "ROA_EX_Q_DELTA":
            reason = (
                "按旧 Growth_Ratio_Q_DELTA 公式，RQ PIT 财务候选 20 日最低相关性约 0.4259，"
                "未过普通 0.90；按用户数据优先级追加 Gild PIT fallback，"
                f"使用 derived/pit npdeductnonrecurringpl 累计差分单季净利与 bs/pit totalassets "
                f"direct 分母构建 {ROA_EX_Q_DELTA_GILD_MATRIX}，20 日 n_raw smoke 20/20 通过，"
                "最低/中位相关性 0.957634/0.997272；"
                f"正式 smoke_audit 结果文件 {ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT['csv']} / "
                f"{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT['json']}；候选枚举文件 "
                f"{ROA_DELTA_GILD_SMOKE_RESULT['csv']} / {ROA_DELTA_GILD_SMOKE_RESULT['json']}。"
                "该 temp matrix 为研究阶段过渡，standard 入库前需迁移稳定 data pipeline 或 base field matrix 依赖"
            )
        if cls.startswith("self_built") and base_code == "ROA_Q_DELTA":
            reason = (
                "按旧 Growth_Ratio_Q_DELTA 公式用 RQ PIT 财务复测未过普通 0.90；"
                "追加 Gild PIT is/q 官方单季归母净利、is/pit 累计差分归母净利、netprofit 与 BS totalassets "
                f"direct/avg 分母候选，结果文件 {ROA_DELTA_GILD_SMOKE_RESULT['csv']} / "
                f"{ROA_DELTA_GILD_SMOKE_RESULT['json']}；最佳 Gild parent net profit direct 候选仅 13/20 通过，"
                "最低/中位相关性 -0.191766/0.900216，2015 段为负相关且 20180629 约 0.5095；"
                "无后缀 ROA_Q_DELTA 也不能复用 _SLHTZB 输出，继续保持 needs_migration"
            )
        if cls.startswith("self_built") and base_code == "ROE_Q_DELTA":
            reason = (
                "无后缀 legacy 输出不能复用 _SLHTZB 公式；ROE_Q_DELTA vs ROE_Q_DELTA_SLHTZB "
                "20 日最低相关性约 0.0405。2026-06-07 追加追溯 20240722_update_factor.pkl，"
                "仅含 /data/Factor/ROE_Q_DELTA/data/20240719.csv 与 run/date 路径时间戳，"
                "不含 FactorList_New 表达式；无后缀 n_raw 与 _SLHTZB 的 n_close/n_close_nn/pct/pct_nn "
                "任一输出 20 日最低相关性均约 0.01-0.02，不能按后处理别名合并，需继续追旧 FactorList 表达式"
            )
        if cls.startswith("self_built") and base_code in {"SALE_G_YOY", "SALE_Q_G_YOY"}:
            reason = (
                "使用 RQ operating_revenue 与 RQ revenue 按旧增长公式复测均未过普通 0.90；"
                "revenue 20 日最低相关性 SALE_G_YOY/SALE_Q_G_YOY 约 0.5085/0.2495。"
                "追加 Gild PIT is/pit 累计、is/q 官方单季与 is/pit 累计差分单季候选，"
                f"结果文件 {SALE_GILD_SMOKE_RESULT['csv']} / {SALE_GILD_SMOKE_RESULT['json']}；"
                f"{SALE_GILD_SMOKE_TEXT}。因此不能按 Gild fallback 或极值破格迁移"
            )
        if cls.startswith("self_built") and base_code in {
            "EP_Q_FAST",
            "ROA_Q_FAST",
            "ROA_Q_G_YOY_FAST",
            "ROA_Q_DELTA_FAST",
            "SALE_G_YOY_FAST",
            "SALE_Q_G_YOY_FAST",
        }:
            reason = (
                "FAST/业绩快报候选已按 RQ 优先并用 Gild fallback 交叉复测，仍低于对应 smoke 门槛；"
                "不因近似口径推进迁移"
            )
        if cls.startswith("self_built") and base_code == "SUE0_NP_MIN":
            reason = (
                "旧公式为 9 个季度 Delta_Q_YOY(NoticeNPMin) 的标准化意外净利。"
                "2026-06-07 追加复核 RQ/PIT 源顺序、Gild 预告 fallback 与公告滞后："
                "最佳语义候选为正式财报+RQ快报、ann_date 滞后 3/5 天，20 日最低/中位相关性 "
                "0.608638/0.775666；Gild fallback 最好仅 0.330693，均低于普通 0.90，不迁移"
            )
        if cls.startswith("self_built") and base_code == "ROE_Q_G_YOY_FAST":
            reason = (
                "旧公式为 Growth_Ratio_Q_YOY(NoticeNPMin / TOT_SHRHLDR_EQY_EXCL_MIN_INT)。"
                "2026-06-07 追加复核发现旧 NoticeNPMin 更贴近正式财报优先覆盖语义："
                "按 Gild 预告、RQ 快报、RQ 正式财报的 concat 顺序构造 PIT 可见报告期，"
                "让正式财报覆盖同报告期早期披露；分子用旧单季差分，分母使用同报告期 "
                "RQ equity_parent_company。20 日期 n_raw smoke 最低/中位相关性 0.996262/0.999853，"
                "最差 20180626，有效样本最少 1644，通过普通 0.90 门槛"
            )
        if cls.startswith("self_built") and base_code == "OPP_FAST":
            reason = (
                "旧公式为 TTM(ExpressOP.OPER_PROFIT)/TVALUE，旧 ExpressOP dumper 会合并快报与正式 Income。"
                "2026-06-07 复核中，RQ PIT operating_profitTTM / (close*total_shares) "
                "正式 smoke_audit 20 日最低/中位相关性 0.981006/0.999927，通过普通 0.90；"
                "按累计报表重建的 RQ/Gild 快报混合源最低约 0.840113/0.844101，"
                "未过普通门槛，因此采用 RQ TTM 等价口径并记录口径差异"
            )
        if cls.startswith("self_built") and base_code == "ROA_Q_FAST":
            reason = (
                "旧公式为 Data_Q(NoticeNPMin)/nanmean(TOT_ASSETS Q0,Q1)。"
                "2026-06-07 PIT 长表复核中，语义对齐的 RQ 混合源/正式+快报/Gild fallback "
                "20 日最低相关性分别约 0.633315/0.635315/0.564956，低于普通 0.90；"
                "forecast-only 诊断虽过线但不符合旧 NoticeNPMin 混合源语义且早期有效截面不足，不迁移"
            )
        if cls.startswith("self_built") and base_code in GROWTH_PROFIT_NEW_GATE_FAILED:
            reason = (
                "用户更新 smoke gate：growth/profit 不再走 0.70，必须按普通 0.90 门槛。"
                f"该因子已知候选未达新门槛（{GROWTH_PROFIT_NEW_GATE_FAILED[base_code]}），"
                "退回 needs_migration，待按新门槛重做公式或极值/供应商差异归因"
            )
        if cls.startswith("self_built") and base_code == "PEPS_ADJUST_RETURN_3M":
            reason = (
                "旧 get_peps_adjust_return_3m 使用 GoGoal earnings_adjust 明细 63 交易日窗口、report_id/year/organ 去重；"
                "2026-06-07 扩展枚举窗口/是否含 T 日/报告期过滤/预测年度选择/聚合方式等 265 个候选，"
                "最优为保留所有预测年度后取 EPS 调整率中位数，20 日最低/中位相关性 0.887426/0.999092，"
                "低点集中在 20200624-20200702；2026-06-07 补充 T±5 交易日偏移检查，最佳仍为 T 日、"
                "最低 0.887426，说明不是简单可见日边界问题。严格旧 most_active 年度口径最低约 0.870491，"
                "np_adjust_rate temp 直接值最低约 0.130839。追加 2020 低点邻近搜索 720 个候选，"
                "覆盖 current_create_date 是否排除 T 日/包含 T+1、窗口 58-84、eps_adjust_rate 字段替代、"
                "预测年度选择、零值过滤与 mean/median 聚合，最佳仍为 63 日窗口 pct_abs 中位数，"
                "2020 五低点最低/中位 0.887424/0.891875。追加 raw 字段筛选复核：过滤 report_type "
                "为个股报告可把 2020 五低点提高到最低/中位 0.942993/0.948606，但全 20 日最差转为 "
                "20250627、最低仅 0.879683；窗口 58-84 + report_type + 预测年度选择的全 20 日最佳仍为 "
                "原 63 日全 report_type/all_years 口径，0.887426/0.999092。"
                "2026-06-07 追加旧 stock_change 代码合并与 ENTRYTIME 缺失边界复核：stock_change 映射仅把 "
                "all_years 口径最低相关性从 0.887424 提至 0.887432；排除 T 日记录的最佳全 20 日最低/中位 "
                "0.889633/0.998773，仍未达普通 0.90；"
                "进一步测试 eps_adjust_mark in {2,3} 且先剔除 0 调整再取机构最新，"
                "20 日最低/中位 0.888965/0.923741，19/20 通过但仍未达全量门槛；"
                f"{PEPS_ADJUST_RETURN_OUTLIER_TEXT}"
            )
        if cls.startswith("self_built") and base_code == "UEPERC":
            reason = (
                "旧 UEPERC 自定义 pickle 混用 Wind 正式财报/快报/预告实际值与 GoGoal rpt_forecast_stk ENTRYTIME 过滤；"
                "现有 GoGoal+RQ PIT surprise temp 直接值未过普通 0.90，且 _SLHTZB 与无后缀输出不能互作别名"
            )
        if cls.startswith("self_built") and base_code == "VOLUME_MOMENTUM":
            reason = (
                "2026-06-07 重新复核旧日内/隔夜价量分组公式。合法日期对齐后，"
                "RQ `turnover_1d_today` + 旧 `ValidPricePool` 正式 20 日期 n_raw smoke 20/20 未过，"
                "最低/中位相关性 0.422799/0.591514，结果文件 "
                "`exploration/volume_momentum_aligned_candidate_fail_n_raw_20dates_20260607.csv` / `.json`；"
                "严格按旧 `TURNOVER` 代码重建 `volume / FLOAT_A_SHR_TODAY` 候选最低/中位约 0.576927/0.602990。"
                "此前出现的 0.973538/0.992028 高相关来自跨 matrix 按行号位置切片造成的 turnover/价格日期错位，"
                "不具备 PIT 合法性，不能作为迁移证据"
            )
        if cls.startswith("self_built") and base_code.startswith("VWAP_CLOSE_EP_"):
            reason = (
                "旧 VWAP_CLOSE_EP 使用日频 S_DQ_AVGPRICE/S_DQ_CLOSE 与 EP 截面 rank 相加；"
                "RQ vwap 口径长窗口未过普通 0.90，改用 Gild 成交额/成交量重建日均偏离后已过 20 日 smoke"
            )
        formula = migration_formula(base_code, cls)
        if formula:
            status = "formula_migrated_pending_align"
            reason = f"{reason}；已迁移批次公式待 F2 smoke 扩展对齐"
        rows.append({
            "factor_code": code,
            "base_code": base_code,
            "classification": cls,
            "replication_status": status,
            "reason": reason,
            "style": style_for(code),
            "legacy_version": (
                "WorkSpace/BKT"
                if cls.startswith("self_built")
                else ("remote_public" if cls == "third_party_public" else ("mkt_barra" if cls == "third_party_barra_mkt" else "F2_unresolved"))
            ),
            "source_family": family,
            "source_module": source_meta.get("module", ""),
            "has_compute": bool(source_meta.get("has_compute", False)),
            "has_factory_new": bool(source_meta.get("has_factory_new", False)),
            "migration_formula": formula or {},
            "smoke_scopes": sorted(p.name for p in (TRANS_ROOT / code).iterdir() if p.is_dir()),
            "smoke_sample_dates": sorted(p.name for p in (TRANS_ROOT / code / "n_raw").glob("*.csv"))[:5] if (TRANS_ROOT / code / "n_raw").is_dir() else [],
        })

    summary = {
        "generated_at": date.today().isoformat(),
        "source_root": str(F2_ROOT.relative_to(PROJECT_ROOT)),
        "trans_root": str(TRANS_ROOT),
        "local_update_factor_count": len(local_names),
        "smoke_factor_count": len(trans_names),
        "pipeline_custom_factor_class_count": len(class_map),
        "classification_counts": dict(Counter(row["classification"] for row in rows)),
        "status_counts": dict(Counter(row["replication_status"] for row in rows)),
        "style_counts": dict(Counter(row["style"] for row in rows)),
        "module_counts": dict(Counter(row["source_module"] for row in rows if row["source_module"])),
        "f2_factor_count": sum(1 for row in rows if row["replication_status"] != "ignored_smoke_only"),
        "ignored_smoke_only_count": sum(1 for row in rows if row["replication_status"] == "ignored_smoke_only"),
        "migrated_formula_count": sum(1 for row in rows if row.get("migration_formula")),
        "pipeline_modules": {
            module: count
            for module, count in sorted(Counter(meta["module"] for meta in class_map.values()).items())
        },
    }
    return rows, summary


def render_manifest(summary: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": "research_manifest.v1",
        "domain": "factor",
        "author": "panyue",
        "name": "legacy_whf_factors_daily",
        "factor_code": "LEGACY_WHF_FACTORS_DAILY",
        "factor_name": "WHF旧版基础因子池",
        "path": "factor/research/panyue/legacy_whf_factors_daily",
        "spec_path": "factor/research/panyue/legacy_whf_factors_daily/SPEC.md",
        "source_path": "factor/research/panyue/legacy_whf_factors_daily",
        "pipeline_method": {
            "plugin": "auto-factor-replicate",
            "method": "legacy_whf_factors_daily_reconstruction",
            "workflow_kind": "replication",
            "entry_command": "@auto-factor-replicate tmp/to_whf",
            "skills": ["spec", "construct", "backtest", "align", "standard"],
        },
        "legacy_source": "tmp/to_whf",
        "legacy_smoke_root": str(TRANS_ROOT),
        "legacy_output_factor_count": summary["smoke_factor_count"],
        "f2_factor_count": summary["f2_factor_count"],
        "ignored_smoke_only_count": summary["ignored_smoke_only_count"],
        "legacy_local_update_factor_count": summary["local_update_factor_count"],
        "classification_counts": summary["classification_counts"],
        "migrated_formula_count": summary["migrated_formula_count"],
        "origin": "research_replication",
        "status": "inventory_ready",
    }


def render_spec(summary: dict[str, object]) -> str:
    counts = summary["classification_counts"]
    status = summary["status_counts"]
    return f"""# legacy_whf_factors_daily 因子池 SPEC

## SPEC.1 范围与状态

- 项目: `factor/research/panyue/legacy_whf_factors_daily`
- 来源: `tmp/to_whf`
- 冒烟锚点: `/Users/panyue/Downloads/trans`
- 目标: 将 WHF 旧版基础因子集迁移为 AQH `BaseFactor` / `Dependency` / `FactorRunner` 格式；筛选研究员自建因子优先施工；三方远程因子先注册空壳，等待后续 AQH 三方 API 接入。
- 当前状态: inventory ready。smoke 样本共 `{summary["smoke_factor_count"]}` 个目录，其中 F2 覆盖范围 `{summary["f2_factor_count"]}` 个；`factor.py` 仅注册 F2 范围内因子，已迁移 `{summary["migrated_formula_count"]}` 个批次公式，其余 F2 因子仍为空壳或待追溯。

## SPEC.2 强制对齐原则

1. F2 的代码事实源是 `tmp/to_whf/WorkSpace/BKT/BKT/pipeline/factors` 与 `tmp/to_whf/WorkSpace/Dataman/Dataman/dumper/dumper_pipeline.py`；冒烟锚点只使用 `/Users/panyue/Downloads/trans`。
2. 研究员自建因子优先落地：`self_built_zipline` 与 `self_built_zipline_legacy_name` 后续按 zipline `CustomFactor.compute()` 迁移到 AQH `BaseFactor.calc()`。
3. 三方远程因子不做近似复刻：`third_party_public` 只注册空壳，`replication_status = "external_stub"`，等待后续三方 API 或标准数据源接入后再改为可计算。
4. 用户确认 smoke 样本是多项目混合；未命中 F2 pkl、远程三方、Barra 规则的 smoke-only 条目统一标记为 `smoke_only_non_f2` / `ignored_smoke_only`，不复现、不进入 F2 `factor.py`。
5. 数据依赖沿用用户裁决：RQ 市场和财务数据为主，gild 作为交叉验证，wind 用于公式/代码检查；Wind 财务 raw/matrix 不具备严格 PIT，不作为因子计算兜底输入，RQ 财务口径未达 smoke 门槛时因子继续保持 `needs_migration`。GoGoal/Wind 一致预期按原始来源对齐；Barra 使用 mkt。
6. 所有 raw 依赖必须先经 data skill / matrix skill 落 `.data/matrix`，不得在 F2 factor.py 中直接读 raw、旧 CSV 或远程路径。

## SPEC.3 输出口径

F2 smoke 每个因子通常提供五个目录: `n_raw`, `n_close_nn`, `n_close`, `pct_nn`, `pct`。当前 AQH 空壳按这些 F2 输出口径保留后处理占位：

| AQH public scope | 语义 |
|---|---|
| `n_raw` | 原始公式输出 |
| `n_close_nn` | 非中性截面处理 |
| `n_close` | 市值/行业中性化截面处理 |
| `pct_nn` | 非中性分位值 |
| `pct` | 中性分位值 |

## SPEC.4 F2 分类索引

| 分类 | 数量 | 当前处理 |
|---|---:|---|
| self_built_zipline | {counts.get("self_built_zipline", 0)} | 本地 FactorDumper 输出，待公式迁移 |
| self_built_zipline_legacy_name | {counts.get("self_built_zipline_legacy_name", 0)} | 本地输出未加 `_SLHTZB`，待命名确认 |
| self_built_zipline_unlisted | {counts.get("self_built_zipline_unlisted", 0)} | 带 `_SLHTZB` 但未命中 update pkl，需追溯 FactorList/ML 管线 |
| external_local_model | {counts.get("external_local_model", 0)} | 通过旧本地 `/data1/Factor/<factor>/data` 分数导入包装器落地；无公式/权重源码，先注册空壳 |
| third_party_public | {counts.get("third_party_public", 0)} | 三方远程因子空壳 |
| third_party_barra_mkt | {counts.get("third_party_barra_mkt", 0)} | F2 通过 Barra RSK 暴露文件读取，AQH 侧按 mkt/Barra 接入空壳 |
| smoke_only_non_f2 | {counts.get("smoke_only_non_f2", 0)} | smoke 样本混入的非 F2 覆盖范围，忽略 |

## SPEC.5 数据合约

当前阶段已补 GoGoal 一致预期 by-year matrix；后续按分类分批施工：

- `self_built_zipline`: 从旧 `CustomFactor.inputs` 和 `get_*_data()` 调用抽取字段，优先映射 RQ matrix；字段缺口走 `/auto-data:ricequant`、`/auto-data:matrix`，gild/wind 仅按用户给定替补顺序使用。
- FAST/业绩快报类因子遵循 RQ 优先：正式财报、快报与预告默认使用 RQ 股票级 PIT 事件 matrix；仅 `EP_FAST` 因 RQ `forecast_np_floor` 20 日 smoke 最低相关性 0.899127、未达普通 0.90 门槛，单独保留 Gild `forecastobject=10 eprofitfloor` fallback。用户已更新 smoke gate：`growth` / `profit` 不再走 0.70，必须按普通 0.90 门槛；仅 `fund` style 或 `FUND_` 前缀走 0.70。按新规则，`NP_G_YOY_FAST` / `ROE_Q_FAST` / `ROE_Q_DELTA_FAST` 的 RQ-only 20 日最低相关性分别为 0.915559 / 0.960012 / 0.992508，仍超过普通 0.90；`ROE_Q_G_YOY_FAST` 使用 Gild 预告 + RQ 快报 + RQ 正式财报、正式财报优先覆盖同报告期早期披露，正式 smoke_audit 20 日最低相关性 0.996262，结果文件 `exploration/smoke_audit_n_raw_20dates_roe_q_g_yoy_fast.csv` / `.json`，仍超过普通 0.90；`OP_TTM_G_ZSCORE_FAST` / `SALE_TTM_G_ZSCORE_FAST` 已按 RQ 快报/正式财报候选追加 20 日审计，最低相关性分别为 0.947025 / 0.935681，恢复为已迁移公式；`NP_Q_G_YOY_FAST` / `NP_TTM_G_ZSCORE_FAST` 已知最低相关性分别为 0.733252 / 0.709232，低于普通 0.90，退回 `needs_migration`；`OPP_FAST` 使用 RQ PIT `operating_profitTTM / (close*total_shares)` 正式 smoke_audit 20 日最低相关性 0.981006，超过普通 0.90；`SUE0_NP_MIN` 追加复核 RQ/PIT 源顺序、Gild fallback 与公告滞后，最佳正式财报+RQ快报候选 20 日最低/中位相关性 0.608638/0.775666，仍低于普通 0.90，继续保持 `needs_migration`。
- 当前已迁移公式依赖 PIT 预审计：{summary["migrated_formula_count"]} 个 `formula_migrated_pending_align` 因子涉及 {PIT_DEPENDENCY_AUDIT_FIELD_COUNT} 个唯一 `Dependency.field`；未发现 Wind 财务或 Wind 股票估值计算依赖，Wind 计算依赖仅用于 000905 指数行情与 SPREAD_BIAS 中信三级行业指数行情。RQ/Gild/GoGoal 财务、公告事件和一致预期矩阵为 `ann_date/biz_date` PIT 结构或文档声明；`NP_TTM_ACCL` 改用 RQ PIT 供应商归母净利 TTM matrix `ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM` 做四点加速度，正式 20 日 `n_raw` smoke 最低/中位相关性 0.931020/0.951563；`NP_EX_TTM_G_ZSCORE` 使用 RQ PIT `net_profit_parent_company - non_recurring_pnl` 组合口径重建旧归母扣非 TTM 增速 z-score，20 日最低/中位相关性 0.914815/0.958817；`GPM` 在 RQ/Wind 候选未过门槛后使用 Gild PIT is/ttm `operatingrevenue/operatingcost` formal fallback，20 日 `n_raw` smoke 最低/中位相关性 0.989161/0.999021；`ROA_EX_Q_DELTA` 在 RQ 候选未过门槛后使用 Gild PIT derived/pit 扣非净利 qdiff + bs/pit totalassets direct fallback，20 日最低/中位相关性 0.957634/0.997272；GoGoal 研报活动度与 EPS 调整 `temp_*` 为按 `event_date <= T` 或 `current_create_date <= T` 滚动得到的 `biz_date` 日频派生矩阵；{HF_TEMP_PASS_RESULT["factors"]} 个高频 `temp_manual_cn_eq_stock_hf_*` owner temp matrix 由 `exploration/build_hf_temp_matrices.py` 通过 `MatrixBuilder.build_temp_frame` 从 manual 1min raw 构建；{SPREAD_BIAS_TEMP_PASS_RESULT["factors"]} 个 `temp_gild_wind_cn_eq_stock_spread_bias_*` owner temp matrix 由 `exploration/build_spread_bias_temp_matrices.py` 通过 `MatrixBuilder.build_temp_frame` 使用 Gild 中信2019三级行业历史、Wind 中信三级行业指数旧代码优先映射与 RQ 行情构建，`factor.py` 仅消费日频 temp matrix 当前截面，不直接消费 raw。`VWAP_CLOSE_EP_*` 因 RQ vwap 长窗口未达普通 0.90，按用户数据优先级使用 Gild 日频成交额/成交量重建旧 `S_DQ_AVGPRICE` 口径。后续新增迁移批次必须增量复审。
- `third_party_public`: 暂无公式数据合约；未来三方 API 接入后，每个空壳因子应声明外部 API/cache/matrix 映射。
- `self_built_zipline_unlisted`: 暂不复现公式；先追溯 F2 `WorkSpace` / `NFQuant` / 缺失配置，再决定自建迁移或三方空壳。
- `smoke_only_non_f2`: 非 F2 覆盖范围，不建立数据合约。
- Barra: 映射到 mkt；GoGoal/Wind 一致预期按原始来源对齐。

## SPEC.6 因子集声明

本项目是多因子池项目。全量盘点见 `exploration/factor_inventory.csv`；F2 因子类注册见 `exploration/factor.py`，不包含 `ignored_smoke_only` 条目。

状态汇总:

| status | count |
|---|---:|
""" + "\n".join(f"| {k} | {v} |" for k, v in status.items()) + f"""

## SPEC.7 Backtest 参数表

首轮 construct 已完成静态加载、已迁移公式短窗口 dry-run 与代表因子 `FactorRunner` 内存 score smoke；不跑完整回测。后续公式迁移批次先使用 F2 smoke 短区间做样本锚点，再扩大到标准 score backtest。

## SPEC.8 Backtest 预期

- `formula_migrated_pending_align` 可进行短区间 smoke 差异审计，但未完成全量对齐前不进入 standard。
- `external_stub` / `needs_migration` 当前预期均为全 NaN 或未计算，不作为有效 IC。
- 早前 `{EXECUTE_DRY_RUN_RESULT["tested"]}` 个公式通过 `execute_factor` 级 `{EXECUTE_DRY_RUN_RESULT["bars"]}`-bar dry-run：区间 `{EXECUTE_DRY_RUN_RESULT["start"]}` 至 `{EXECUTE_DRY_RUN_RESULT["end"]}`，30 只股票样本，运行失败 `{EXECUTE_DRY_RUN_RESULT["fail"]}` 个；新增 `VWAP_CLOSE_EP_*` 与 {HF_TEMP_PASS_RESULT["factors"]} 个高频 owner temp matrix 因子已通过 20 日期 smoke。该验证只证明 BaseFactor 依赖加载与 calc 可执行，不替代全量 FactorRunner score/backtest。
- 代表公式族 `FactorRunner` 内存 score smoke 已覆盖 `{FACTOR_RUNNER_SMOKE_RESULT["tested"]}` 个因子、`{FACTOR_RUNNER_SMOKE_RESULT["ids"]}` 只股票样本与 `{FACTOR_RUNNER_SMOKE_RESULT["bars"]}` 个交易日窗口，运行失败 `{FACTOR_RUNNER_SMOKE_RESULT["fail"]}` 个；收集 public 后处理步骤 `{", ".join(FACTOR_RUNNER_SMOKE_RESULT["post_steps"])}` 均可产出。该验证不落 `rounds/` score 产物，不替代正式 backtest。
- 已新增可重复锚点审计脚本 `{SMOKE_AUDIT_TOOL_RESULT["script"]}`；已完成 `{SMOKE_AUDIT_TOOL_RESULT["date"]}` `{SMOKE_AUDIT_TOOL_RESULT["scope"]}` 全量 `{SMOKE_AUDIT_TOOL_RESULT["tested"]}` 个已迁移公式审计，并基于既有 CSV 逐项相关性按用户更新后的 growth/profit 普通 0.90 门槛重算，结果为通过 `{SMOKE_AUDIT_TOOL_RESULT["pass"]}`、未通过 `{SMOKE_AUDIT_TOOL_RESULT["fail"]}`、缺少 legacy 锚点 `{SMOKE_AUDIT_TOOL_RESULT["missing_legacy"]}`、有效样本不足 `{SMOKE_AUDIT_TOOL_RESULT["too_few_valid"]}`。结果文件: `{SMOKE_AUDIT_TOOL_RESULT["csv"]}` / `{SMOKE_AUDIT_TOOL_RESULT["json"]}`。示例: `{'; '.join(SMOKE_AUDIT_TOOL_RESULT["examples"])}`。
- `{SMOKE_AUDIT_TOOL_RESULT["script"]}` 支持极值消融诊断：默认按 residual / legacy_abs / aqh_abs 三种排序剔除 1/5/10/20 个极值，输出剔除后相关性、最佳提升方案与 top residual outlier 清单，用于破格过筛前的必要证据链。
- 高频 owner temp matrix 批次已完成 `{HF_TEMP_PASS_RESULT["dates"]}` 个日期、`{HF_TEMP_PASS_RESULT["factors"]}` 个因子的 `{SMOKE_AUDIT_SCOPE}` smoke，`{HF_TEMP_PASS_RESULT["tested"]}` 个截面全部通过普通 0.90 门槛；结果文件: `{HF_TEMP_PASS_RESULT["csv"]}` / `{HF_TEMP_PASS_RESULT["json"]}`；最低/中位相关性: {HF_TEMP_PASS_TEXT}。
- 未过门槛的 `HF_PRICE_SPIKE_MOMENT_STD_5` 已完成候选极值消融诊断。{HF_PRICE_SPIKE_STD_OUTLIER_TEXT}
- 未过门槛的 `HF_VOL_PERIOD_MEAN_5` / `HF_VOL_PERIOD_STD_5` 已完成候选极值消融诊断。{HF_VOL_PERIOD_OUTLIER_TEXT}
- SPREAD_BIAS owner temp matrix 批次已完成 `{SPREAD_BIAS_TEMP_PASS_RESULT["dates"]}` 个日期、`{SPREAD_BIAS_TEMP_PASS_RESULT["factors"]}` 个因子的 `{SMOKE_AUDIT_SCOPE}` smoke，`{SPREAD_BIAS_TEMP_PASS_RESULT["tested"]}` 个截面全部通过普通 0.90 门槛；结果文件: `{SPREAD_BIAS_TEMP_PASS_RESULT["csv"]}` / `{SPREAD_BIAS_TEMP_PASS_RESULT["json"]}`；最低/中位相关性: {SPREAD_BIAS_TEMP_PASS_TEXT}。关键修正为 Wind 中信三级行业指数同名新旧代码按旧/退市代码优先，贴近 WHF 旧 index_list/AIndexDescription。
- GPM Gild fallback 批次已完成 `{GPM_GILD_SMOKE_RESULT["dates"]}` 个日期、`{GPM_GILD_SMOKE_RESULT["factor"]}` 的 `{SMOKE_AUDIT_SCOPE}` smoke，`{GPM_GILD_SMOKE_RESULT["tested"]}` 个截面全部通过普通 0.90 门槛；结果文件: `{GPM_GILD_SMOKE_RESULT["csv"]}` / `{GPM_GILD_SMOKE_RESULT["json"]}`；最低/中位相关性: {GPM_GILD_SMOKE_TEXT}。该矩阵当前只覆盖 smoke 日期，standard 入库前需迁移稳定 pipeline 或拆为 base field matrix 依赖。
- ROA delta Gild fallback 批次已完成 `{ROA_DELTA_GILD_SMOKE_RESULT["dates"]}` 个日期、`{ROA_DELTA_GILD_SMOKE_RESULT["factors"]}` 个因子的 `{SMOKE_AUDIT_SCOPE}` smoke 候选审计；候选枚举文件: `{ROA_DELTA_GILD_SMOKE_RESULT["csv"]}` / `{ROA_DELTA_GILD_SMOKE_RESULT["json"]}`；正式迁移 smoke 文件: `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["csv"]}` / `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["json"]}`；摘要: {ROA_DELTA_GILD_SMOKE_TEXT}。其中 `ROA_EX_Q_DELTA` 迁移为 `{ROA_EX_Q_DELTA_GILD_MATRIX}`，`ROA_Q_DELTA` 继续保持 `needs_migration`。
- 每个迁移批次必须至少对 `/Users/panyue/Downloads/trans/<factor>/n_raw/<date>.csv` 做样本锚点差异审计。
- smoke 通过门槛按用户口径执行: 普通因子截面相关性 `> {SMOKE_GATE_DEFAULT:.2f}`；仅原始公式调用 `mkt.cn_eq_stock_val*` 远端数据的估值类因子截面相关性 `> {SMOKE_GATE_VALUE:.2f}`；fund 类截面相关性 `> {SMOKE_GATE_FUND:.2f}`。
- 当前分类规则: 仅 `style == 'fund'` 或因子名 `FUND_` 前缀走 fund 门槛；`growth` / `profit` 明确按普通 0.90 门槛；仅显式标记为 `mkt.cn_eq_stock_val*` 远端估值来源的公式走估值类门槛；其余因子包括普通 RQ/财务/行情推导的 value 风格因子均走普通门槛。
- 破格过筛机制: 若迁移因子未达对应 smoke 门槛，但极值消融显示相关性主要由少数极值点拖低，且逐点对比 RQ/Wind/Gild 同标的、同报告期、同指标 PIT 证据后，可明确归因为原始旧因子异常或供应商间显著数据差异，则可标记为破格过筛迁移；破格记录必须写入 `reason` / `ALIGN_REPORT.md`，包含最差日期、剔除规则、剔除前后相关性、极值股票清单、供应商对比结论与是否允许进入后续 standard 审计。
- 未达到对应 smoke 门槛且不能满足破格证据链的公式不得进入 standard，继续保持 `needs_migration` 或 `formula_migrated_pending_align` 的未通过状态，并做数据口径或旧公式审计。

## SPEC.9 前视偏差清单

- 旧 zipline `compute(today, assets, out, ...)` 迁移时必须保持逐 bar 语义，只读 `data` 字典。
- 旧代码中的 `/data1`, `/data`, `/data3`, `/data/Public/Factor` 均不能进入 AQH factor.py。
- 高频分钟因子中的旧日内未来窗口只能作为收盘后日频截面中间产物复刻；`factor.py` 不得直接读取分钟 raw，也不得把 BaseFactor 改为 panel 级批量输出。若需要把日内未来窗口改成盘中可交易信号，必须单独停下做 SPEC 偏差审计，不自动改参数或方向。
"""


def render_data_inventory(rows: list[dict[str, object]], summary: dict[str, object]) -> str:
    counts = summary["classification_counts"]
    module_counts = summary["module_counts"]
    examples: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if len(examples[row["classification"]]) < 12:
            examples[row["classification"]].append(row["factor_code"])
    lines = [
        "# legacy_whf_factors_daily 数据与因子盘点",
        "",
        "## 结论先行",
        "",
        f"- smoke 因子目录: `{summary['smoke_factor_count']}`；其中 F2 覆盖范围 `{summary['f2_factor_count']}`，smoke-only 非 F2 条目 `{summary['ignored_smoke_only_count']}`。",
        f"- 本地 FactorDumper 输出: `{summary['local_update_factor_count']}`，全部可在 smoke 中找到 `_SLHTZB` 或原名对应。",
        f"- zipline pipeline CustomFactor 类: `{summary['pipeline_custom_factor_class_count']}`。",
        f"- 已迁移批次公式 `{summary['migrated_formula_count']}` 个，其余 F2 因子为空壳或待 F2 源头追溯；完整数据 matrix 构建、批量锚点审计尚未完成。",
        "",
        "## 分类统计",
        "",
        "| 分类 | 数量 | 示例 |",
        "|---|---:|---|",
    ]
    for key, value in counts.items():
        lines.append(f"| {key} | {value} | {', '.join(examples[key])} |")
    lines.extend([
        "",
        "## 旧代码结构",
        "",
        "| 代码树 | 作用 | 迁移处理 |",
        "|---|---|---|",
        "| `tmp/to_whf/WorkSpace/BKT/BKT/pipeline/factors` | zipline `CustomFactor` 公式定义 | 自建因子公式迁移事实源 |",
        "| `tmp/to_whf/WorkSpace/Dataman/Dataman/dumper/dumper_pipeline.py` | `FactorDumper` 读取 `FactorList_New` 并执行 `eval(factor)` | 本地输出清单/公式表达式入口，当前缺 `FactorList_New.csv` 实物 |",
        "| `tmp/to_whf/WorkSpace/Dataman/Dataman/dumper/dumper_remote_factor.py` | 从 `/data/Public/Factor` 远程下载三方因子 | `_PUBLIC`/`_ORIGINAL_PUBLIC` 空壳来源 |",
        "| `tmp/to_whf/NFQuant` | 新版数据同步、回测与 Dataman 代码 | 作为第二版本数据/更新逻辑参考，不直接运行 |",
        "",
        "## 源模块命中",
        "",
        "| module | factors |",
        "|---|---:|",
    ])
    for module, count in sorted(module_counts.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"| {module} | {count} |")
    lines.extend([
        "",
        "## 待办裁决",
        "",
        "1. 找到或重建旧 `FactorList_New.csv`：当前 pkl 能证明 279 个输出存在，但不能恢复全部 `eval(factor)` 表达式。",
        "2. `_SLHTZB` 未命中 pkl 的因子中，`HF_PRICE_SPIKE_MOMENT_MEAN_5_SLHTZB` / `HF_PRICE_SPIKE_MOMENT_STD_5_SLHTZB` 已追溯到 `high_frequency.py`；`DEEP_GRU_SLHTZB` 已追溯为 `SLHTZB_FACTOR` 从 `/data1/Factor/DEEP_GRU/data` 导入的外部本地模型分数，无公式/权重源码，先注册空壳。",
        "3. 对 143 个 `third_party_public` 保持空壳，等待三方 API 接入，不做公式近似。",
        f"4. 对 {counts.get('third_party_barra_mkt', 0)} 个 `third_party_barra_mkt` 保持 mkt/Barra 空壳，等待 AQH mkt 数据接入或映射确认。",
        f"5. 对 {counts.get('external_local_model', 0)} 个 `external_local_model` 保持空壳，等待后续模型分数 API/cache 或 checkpoint registry 接入；对 {summary['ignored_smoke_only_count']} 个 `smoke_only_non_f2` 不做追溯，不进入 F2 `factor.py`。",
        "6. GoGoal by-year matrix 已补：`con_np`, `con_eps`, `con_or`, `con_na`, `con_pe`, `con_pb`, `con_ps`, `con_roe`, `con_peg`, `con_npcgrate_2y`, `con_npgrate_{1w,4w,13w,26w,52w}` 以及 `con_or_type` / `con_eps_type`；本轮新增迁移 22 个 `consensus_forecast.py` 公式，连同前序 `PNPG_*` 累计 24 个 consensus 公式已迁移。",
        "7. RQ `prev_close` raw_direct matrix 已补为 `ricequant_cn_eq_stock_quote_1d_prev_close`；`VOLUME_MOMENTUM` 重新复核旧日内/隔夜价量分组公式后仍未过门槛。合法日期对齐下，RQ `turnover_1d_today` + 旧 `ValidPricePool` 正式 20 日期 n_raw smoke 20/20 未过，最低/中位相关性 0.422799/0.591514，结果文件 `exploration/volume_momentum_aligned_candidate_fail_n_raw_20dates_20260607.csv` / `.json`；严格按旧 `volume / FLOAT_A_SHR_TODAY` 候选最低/中位约 0.576927/0.602990。一次高相关候选已确认来自跨 matrix 行号位置切片导致的日期错位，不能作为迁移证据。",
        f"8. `GPM` 旧公式依赖 `TTM(Income, OPER_REV)` 与 `TTM(Income, LESS_OPER_COST)`，且旧 `financial_statement.get_data()` 会合并普通表与 `IncomeAdjusted`。RQ/Wind 候选未通过普通 0.90 门槛后，按用户数据优先级使用 Gild PIT is/ttm fallback；`{GPM_GILD_TTM_MATRIX}` 以 formal `operatingrevenue/operatingcost` 计算 `(sales-cost)/sales`，20 日期 `{SMOKE_AUDIT_SCOPE}` smoke 20/20 通过，最低/中位相关性 0.989161/0.999021。该 temp matrix 当前只覆盖 smoke 日期，standard 前需迁移稳定 data pipeline 或拆为 base field matrix 依赖。",
        "9. `EBITDA` 已按旧 `EBIT + DEPR_FA_COGA_DPBA + AMORT_INTANG_ASSETS + AMORT_LT_DEFERRED_EXP` 公式迁移：EBIT 使用 RQ `total_profitTTM + financial_expenseTTM`，三项折旧摊销使用 RQ CF 累计字段重建 TTM，20 日最低相关性 0.9838，通过普通 0.90 门槛。`EV` 追加 RQ PIT 企业价值组件枚举后按 no-cash 实效口径迁移：`close*total_shares + short_term_loans + borrowings_from_central_banks + non_current_liability_due_one_year + long_term_loans + bond_payable + minority_interest`，正式 smoke_audit.py 20 日最低/中位相关性 0.993213/0.994943，结果文件 `exploration/smoke_audit_n_raw_20dates_ev_20260607.csv` / `.json`；旧代码虽写 `-MONETARY_CAP`，但 RQ cash_equivalent 扣现金候选最低仅约 0.224489，说明 WHF smoke 实效更接近旧现金字段缺失/未扣除。`EBEV` / `EBITEV` 继续待追溯，全 RQ PIT 候选最低仍仅约 0.479288/0.477892；按用户裁决 Wind 财务非 PIT，不作为兜底复现输入。",
        f"10. 已补 RQ 股票级业绩快报/预告 matrix，并按用户给定优先级重测 FAST 源：正式财报、快报与预告默认切 RQ；仅 `EP_FAST` 的 RQ `forecast_np_floor` 20 日最低相关性 0.899127、低于普通 0.90 门槛，单独保留 Gild `NoticeNPMin` fallback。用户更新 smoke gate 后，`growth` / `profit` 明确按普通 0.90 门槛；因此 `NP_G_YOY_FAST`、`OP_G_YOY_FAST`、`OP_Q_G_YOY_FAST`、`OPP_Q_FAST`、`ROE_Q_FAST`、`ROE_Q_DELTA_FAST`、`ROE_Q_G_YOY_FAST`、`SUE0`、`SUR0` 等仍待或已按普通门槛审计，`NP_Q_G_YOY_FAST`、`NP_TTM_G_ZSCORE_FAST` 因已知最低相关性低于 0.90 退回 `needs_migration`。{FAST_TTM_GROWTH_ZSCORE_PASS_TEXT}",
        "10a. `ROE_Q_DELTA_FAST` 已按旧 `Growth_Ratio_Q_DELTA(NoticeNPMin / TOT_SHRHLDR_EQY_EXCL_MIN_INT)` 迁移，预告层使用 RQ `forecast_np_floor`，20 日 smoke 最低相关性 0.992508，通过普通 0.90 门槛；`ROE_Q_G_YOY_FAST` 追加复核后按旧 `Growth_Ratio_Q_YOY(NoticeNPMin / TOT_SHRHLDR_EQY_EXCL_MIN_INT)` 迁移：NoticeNPMin 采用 Gild 预告、RQ 快报、RQ 正式财报的 PIT concat 顺序，让正式财报覆盖同报告期早期披露，分母使用同报告期 RQ equity_parent_company；正式 `smoke_audit.py` 20 日期 `n_raw` 审计 20/20 通过，最低/中位相关性 0.996262/0.999853，最差 20180626，有效样本最少 1644，结果文件 `exploration/smoke_audit_n_raw_20dates_roe_q_g_yoy_fast.csv` / `.json`，通过普通 0.90 门槛。`ROA_Q_G_YOY_FAST` / `ROA_Q_DELTA_FAST` 20 日最低相关性分别为 0.682673 / 0.533364，低于普通门槛。2026-06-07 复核 `ROA_Q_G_YOY_FAST`：用 PIT 长表重算 `Growth_Ratio_Q_YOY(NoticeNPMin / BalanceSheet)`，枚举 RQ-only 与 Gild 预告 fallback、`source_lag_days=0..3`、分母是否正值过滤，最好为 Gild fallback + lag0，最低/中位相关性 0.682673/0.891575，继续保持 `needs_migration`。",
        "10b. 2026-06-07 复核 `ROA_Q_FAST`：按旧 `Data_Q(NoticeNPMin) / nanmean(TOT_ASSETS Q0,Q1)` 用 PIT 长表枚举 RQ 混合源、正式+快报、Gild 预告 fallback、`source_lag_days=0..3`、分母 Q0/Q1/均值与正值过滤；语义对齐候选仍未过普通 0.90，`notice_np_rq` 最佳为 lag0 + avg(Q0,Q1) + 正资产，最低/中位相关性 0.633315/0.931267；`formal_express` 最佳 0.635315/0.930045；`notice_np_gild_fallback` 最佳 0.564956/0.880023。`forecast_rq_only` 诊断源最低/中位 0.763353/0.959592，但只覆盖 15 个有效日期、早期每日期仅 1 个交集，且不符合旧 `NoticeNPMin` 正式财报+快报+预告混合语义，因此不迁移，继续保持 `needs_migration`。",
        "10c. 2026-06-07 复核 `OPP_FAST`：旧公式为 `TTM(ExpressOP.OPER_PROFIT) / TVALUE`，旧 ExpressOP dumper 会合并快报与正式 Income。按旧累计表重建的 RQ-only / RQ+Gild 快报混合源 20 日最低相关性约 0.840113 / 0.844101，未达普通 0.90；RQ PIT 供应商 TTM 矩阵 `ricequant_cn_eq_stock_fin_is_all_operating_profitTTM / (close*total_shares)` 经正式 `smoke_audit.py` 20 日期 `n_raw` 审计 20/20 通过，最低/中位相关性 0.981006/0.999927，结果文件 `exploration/smoke_audit_n_raw_20dates_opp_fast_20260607.csv` / `.json`，因此迁移为 RQ TTM 等价口径并记录与旧 ExpressOP 混合源的口径差异。",
        f"10d. 2026-06-07 新增 RQ `ricequant_cn_eq_stock_fin_is_all_revenue` 营业总收入 PIT matrix，用于复核旧 `OPER_REV` 是否对应总收入而非营业收入。按旧 `Growth_YOY` / `Growth_Q_YOY` 公式测试 `SALE_G_YOY` / `SALE_Q_G_YOY` 与 FAST 同名输出，20 日最低相关性分别约 0.508546 / 0.249500，FAST 输出对应最低约 0.508475 / 0.249457，仍低于普通 0.90 门槛；追加 Gild PIT 收入口径候选审计 `{SALE_GILD_SMOKE_RESULT['csv']}` / `{SALE_GILD_SMOKE_RESULT['json']}`，覆盖 is/pit 累计、is/q 官方单季与 is/pit 累计差分单季：{SALE_GILD_SMOKE_TEXT}。因此 SALE 族继续保持 `needs_migration`，问题不由 RQ `operating_revenue` / `revenue` 字段差异或 Gild PIT fallback 解释。",
        "10e. 2026-06-07 复核 `SUE0_NP_MIN`：旧公式为 9 个季度 `Delta_Q_YOY(NoticeNPMin)` 的标准化意外净利，历史有效季度少于 4 个置空。按 `ann_date <= T` PIT 过滤后枚举 RQ 正式财报、RQ 快报、RQ/Gild 预告顺序与公告滞后，最佳候选为正式财报+RQ快报且滞后 3/5 天，20 日最低/中位相关性 0.608638/0.775666；Gild 预告 fallback 最好 0.330693，均低于普通 0.90，继续保持 `needs_migration`。",
        "11. 已补 GoGoal `report_event` 研报活动度 temp matrix，并按旧 RptForecastSTK 窗口去重规则迁移 `ORGAN_NUM_{10,20,25,60,75}` 与 `RELATIVE_REPORT_NUM_{10,20,25,60,75}`；20 日 smoke 最低相关性 0.9648，通过普通 0.90 门槛。",
        "12. `JOR` / `JOR_NEUTRAL` 旧 pickle 已追溯到 `custom_dumpers/dumpers_jor.py`；按 RQ 正式财报/快报/预告公告事件 + RQ 股票 low/prev_close + Wind 000905 指数 low/preclose 迁移，20 日 smoke 最低相关性分别为 0.9421 / 0.9394，通过普通 0.90 门槛。",
        f"13. `north.py` 13 个自建因子已全部迁移并通过 smoke gate；高频分钟因子已追溯到旧 `high_frequency.py`，原始输入是 `/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{{date}}.pkl` 中逐分钟 close/high/low/volume/turnover。本轮用 manual 1min raw 经 `MatrixBuilder.build_temp_frame` 构建 F2 owner temp matrix，迁移 `HF_AMIHUD_MEAN_5`、`HF_AMIHUD_STD_5`、`HF_VOL_SPIKE_MOMENT_MEAN_5`、`HF_VOL_SPIKE_MOMENT_STD_5`、`HF_PRICE_SPIKE_MOMENT_MEAN_5`、`HF_TURNOVER_SPIKE_MOMENT_MEAN_5`、`HF_TURNOVER_SPIKE_MOMENT_STD_5` {HF_TEMP_PASS_RESULT['factors']} 个公式；20 日 `{SMOKE_AUDIT_SCOPE}` smoke `{HF_TEMP_PASS_RESULT['tested']}` 个截面全部通过普通 0.90 门槛，最低/中位相关性: {HF_TEMP_PASS_TEXT}。`HF_PRICE_SPIKE_MOMENT_STD_5`、`HF_VOL_PERIOD_MEAN_5`、`HF_VOL_PERIOD_STD_5` 候选未过门槛，最低/中位相关性: {HF_TEMP_FAIL_TEXT}，继续保持 `needs_migration`。2026-06-07 对 `HF_PRICE_SPIKE_MOMENT_STD_5` 追加低点复核：固定旧 spike 公式主体，枚举 2015 低点日的日内窗口边界、future volatility shift、`last_n`/旧 `get_avail_date_list` 选日和跨日 `std(ddof=0/1)`；最优为 `93500:150000`、`shift(-5)`、`last5`、跨日 `std(ddof=1)`，20 日最低/中位 0.892656/0.985222，20150701 最低，仍未达普通 0.90。{HF_PRICE_SPIKE_STD_OUTLIER_TEXT}`HF_VOL_PERIOD_MEAN_5` / `HF_VOL_PERIOD_STD_5` 复核有限候选：枚举日内窗口边界、`std(ddof=0/1)`、高低价分位条件是否含等号、quantile interpolation、`last_n` / `BDay` 闭区间 / 旧 `BDay(lookback+5)` 选日与聚合 std ddof；最佳仍为当前 `94000 < time < 144000`、严格高/低分位条件、单日 std ddof=1、last_n/legacy_plus10 选日，MEAN 最低/中位 0.883934/0.953801，STD 最低/中位 0.853677/0.941125，未过普通 0.90。{HF_VOL_PERIOD_OUTLIER_TEXT}",
        "14. `DEEP_GRU_SLHTZB` 不在 F2 zipline pipeline、`20240722_update_factor.pkl` 或 NFQuant ML 源码中出现；唯一来源线索是 `tmp/code/SINGLE_FACTORS_DAILY.py` 里被注释的 `slhtzb.update_factor(factor='DEEP_GRU', ...)`，该 `SLHTZB_FACTOR` 只读取 `/data1/Factor/<factor>/data/*.csv` 的 `factor_value`，因此作为外部本地模型分数空壳，不反推模型公式。",
        "15. 已对 legacy-name 无后缀因子与 `_SLHTZB` 同名因子做 smoke 原值对照：`ROE_Q_DELTA` vs `ROE_Q_DELTA_SLHTZB` 20 日最低相关性 0.0405，`ROA_Q_DELTA` vs `ROA_Q_DELTA_SLHTZB` 最低 -0.3207，`UEPERC` vs `UEPERC_SLHTZB` 最低 0.00116；这些无后缀因子不能当作 `_SLHTZB` 别名复用公式。2026-06-07 追加追溯 `ROE_Q_DELTA`：`20240722_update_factor.pkl` 只含 `/data/Factor/ROE_Q_DELTA/data/20240719.csv` 与 `run/date` 路径时间戳，不含 `FactorList_New` 表达式；无后缀 `n_raw` 与 `_SLHTZB` 的 `n_close` / `n_close_nn` / `pct` / `pct_nn` 任一输出 20 日最低相关性仅约 0.01-0.02，继续保持 `needs_migration`。",
        "15a. `RDExpenseDividedByGrossRevenue` 已补 RQ `r_n_d` raw-direct PIT matrix 并按旧公式语义测试 `r_n_d / operating_revenue`：同报告期非零研发费候选在 10 个有效日期最低相关性 0.997652，但 2015 段每日期只有 1 个非空交集，不能证明全截面；按旧 Wind 逻辑对缺失研发费补 0 后 20 日最低相关性仅 0.019515，未达普通 0.90 门槛。该因子继续保持 `needs_migration`，等待旧 `AShareRDExpenseIndicator` 等价事实源或更完整 RQ 口径证据。",
        "15b. `UEPERC` 已追溯到 `custom_dumpers/dumpers_ueperc.py`：旧 pickle 的实际净利混用 Wind `AShareIncome` / `AShareProfitExpress` / `AShareProfitNotice`，预测端使用 GoGoal `rpt_forecast_stk` 且按 `CREATE_DATE` 与 `ENTRYTIME` 同时过滤。现有 `temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise` 用 GoGoal 明细 + RQ PIT 净利重构，20 日 smoke 对无后缀 `UEPERC` 最低相关性 0.568491、中位 0.999242，低点集中在 20180626-20180702 且非日期偏移问题，未达普通 0.90；对 `UEPERC_SLHTZB` 最低仅 0.001909。二者继续保持 `needs_migration`，不以 RQ/Wind 近似替代旧混合 pickle。",
        f"15c. `PEPS_ADJUST_RETURN_3M` 已基于 GoGoal `earnings_adjust` 明细复核旧 EPS 调整率公式：枚举 42/60/63/65/84 交易日窗口、报告期过滤、report_id 保留 first/last、预测年度选择、EPS 调整率符号口径与 mean/median 聚合；最佳为 63 交易日、报告年晚于 RQ PIT 最新财报期、report_id 保留 first、保留所有预测年度、`(current_eps-previous_eps)/abs(previous_eps)` 中位数，20 日最低/中位 0.887426/0.999092，20200630 最低。T±5 交易日偏移检查最佳仍为 T 日；追加 2020 低点邻近搜索 720 个候选，覆盖是否排除 T 日/包含 T+1、窗口 58-84、`eps_adjust_rate` 字段替代、预测年度选择、零值过滤与 mean/median 聚合，最佳 2020 五低点最低/中位 0.887424/0.891875。追加 raw `report_type` / `is_capital_different` / `eps_adjust_mark` 字段筛选复核：个股报告过滤可把 2020 五低点提高到 0.942993/0.948606，但全 20 日最差转为 20250627、最低 0.879683；窗口 58-84 + report_type + 年度选择全局最佳仍是原 63 日全 report_type/all_years 口径；cap/mark 筛选围绕最优点只会降至 0.874609 或更低。追加旧 `stock_change` 代码合并与 `ENTRYTIME` 缺失边界复核：stock_change 映射仅把 all_years 口径最低相关性从 0.887424 提至 0.887432；排除 T 日记录的最佳全 20 日最低/中位 0.889633/0.998773，仍未过普通 0.90。{PEPS_ADJUST_RETURN_OUTLIER_TEXT} 该因子继续保持 `needs_migration`。",
        "16. F2 旧代码与当前 mkt raw/matrix 未发现 `mkt.cn_eq_stock_val*` 调用；因此当前 0.80 估值门槛桶为空，普通 value 风格仍按 0.90 审计。",
        f"17. `SPREAD_BIAS_5/20/60/120/180/250` 已追溯到旧 `technical.py` 的 `CITICS_LEVEL3` 股票行业归属 + `AIndexIndustriesEODCITICS` 三级行业指数收盘价 + `/data1/zipline_root/Configure/index_list.csv` 行业名到 SID 映射；当前使用 Gild Standard=37 中信2019三级行业历史、Wind 中信三级行业指数旧代码优先映射和 RQ close/prev_close 构建 research-owned temp matrix，20 日 `{SMOKE_AUDIT_SCOPE}` smoke 全部通过普通 0.90 门槛，最低/中位相关性: {SPREAD_BIAS_TEMP_PASS_TEXT}。关键偏差修正为同名新旧 Wind 三级行业指数优先旧/退市代码，解决 120/180/250 在 2020 年窗口跨 2019 中信行业重映射时的低相关。",
        f"18. 当前已迁移公式依赖 PIT 预审计覆盖 {summary['migrated_formula_count']} 个 `formula_migrated_pending_align` 因子、{PIT_DEPENDENCY_AUDIT_FIELD_COUNT} 个唯一 `Dependency.field`：未发现 `wind_cn_eq_stock_fininfo*` 或 `wind_cn_eq_stock_valinfo*` 计算依赖；Wind 计算依赖仅用于 000905 指数 low/preclose 行情矩阵与 SPREAD_BIAS 中信三级行业指数 close matrix。RQ/Gild/GoGoal 财务、公告事件和一致预期矩阵均具备 `ann_date/biz_date` schema 或文档声明；`NP_TTM_ACCL` 已改用 RQ PIT 供应商归母净利 TTM matrix `ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM` 做四点加速度，正式 20 日 `n_raw` smoke 最低/中位相关性 0.931020/0.951563；`NP_EX_TTM_G_ZSCORE` 已按 RQ PIT `net_profit_parent_company - non_recurring_pnl` 组合口径迁移，正式 `smoke_audit.py` 20 日最低/中位相关性 0.914815/0.958817；`GPM` 使用 Gild PIT is/ttm `operatingrevenue/operatingcost` formal fallback，20 日 `{SMOKE_AUDIT_SCOPE}` smoke 最低/中位相关性 0.989161/0.999021；`ROA_EX_Q_DELTA` 使用 Gild PIT derived/pit 扣非净利 qdiff + bs/pit totalassets direct fallback，20 日 `{SMOKE_AUDIT_SCOPE}` smoke 最低/中位相关性 0.957634/0.997272；GoGoal 研报活动度与 EPS 调整 temp matrix 均按 `event_date <= T` 或 `current_create_date <= T` 派生，可视为 PIT 可见日滚动结果；{HF_TEMP_PASS_RESULT['factors']} 个高频 `temp_manual_cn_eq_stock_hf_*` owner temp matrix、{SPREAD_BIAS_TEMP_PASS_RESULT['factors']} 个 SPREAD_BIAS `temp_gild_wind_cn_eq_stock_spread_bias_*` owner temp matrix、GPM `{GPM_GILD_TTM_MATRIX}` 与 ROA_EX_Q_DELTA `{ROA_EX_Q_DELTA_GILD_MATRIX}` 均是收盘后日频截面中间产物，`factor.py` 只依赖 temp matrix 当前截面，不直接读取 raw；`VWAP_CLOSE_EP_*` 使用 Gild 日频成交额/成交量重建旧 `S_DQ_AVGPRICE`，是 RQ vwap 长窗口未过门槛后的市场数据 fallback。后续新增迁移批次仍需增量复审依赖。",
    ])
    return "\n".join(lines) + "\n"


def render_align_report(summary: dict[str, object]) -> str:
    return f"""# legacy_whf_factors_daily 初始对齐报告

## 结论

- 已完成 F2 初始 inventory 与空壳注册。
- `exploration/factor.py` 已迁移批次公式 `{summary["migrated_formula_count"]}` 个，并通过 `replication_status` 区分 `formula_migrated_pending_align`、`needs_migration`、`external_stub` 等状态。
- 用户确认 smoke 样本是多项目混合；`ignored_smoke_only` `{summary["ignored_smoke_only_count"]}` 个只保留在 inventory 中，不进入 F2 `factor.py`。
- 已执行早前 `{SMOKE_AUDIT_RESULT["tested"]}` 个已迁移公式的 `{SMOKE_AUDIT_DATE}` `{SMOKE_AUDIT_SCOPE}` 样本 smoke 审计，并对本轮 {HF_TEMP_PASS_RESULT["factors"]} 个高频 owner temp matrix 因子与 `GPM_SLHTZB` 完成 20 日期 `{SMOKE_AUDIT_SCOPE}` smoke；早前完成 `execute_factor` 级 `{EXECUTE_DRY_RUN_RESULT["bars"]}`-bar dry-run，并用 `FactorRunner` 对 `{FACTOR_RUNNER_SMOKE_RESULT["tested"]}` 个代表因子做内存 score smoke；尚未执行完整 FactorRunner score 落盘/backtest 或全量日期 smoke 数值对齐，因此不能进入 standard。

## 验证目标

1. `load_factor_classes('factor/research/panyue/legacy_whf_factors_daily/exploration/factor.py')` 应加载 `{summary["f2_factor_count"]}` 个 F2 范围内类。
2. 三方因子必须保持 `external_stub`，不因 smoke 有值而自动反推公式。
3. 自建 zipline 因子必须逐批从旧 `CustomFactor.compute()` 迁移，并对 `/Users/panyue/Downloads/trans` 样本做锚点审计；已迁移公式仍处于 pending align。

## 当前样本审计

- 审计日期: {SMOKE_AUDIT_DATE} `{SMOKE_AUDIT_SCOPE}`。
- 早前基线审计对象: `formula_migrated_pending_align` {SMOKE_AUDIT_RESULT["tested"]} 个已迁移批次公式。
- smoke 通过门槛: 普通因子截面相关性 `> {SMOKE_GATE_DEFAULT:.2f}`；仅原始公式调用 `mkt.cn_eq_stock_val*` 远端估值数据的因子截面相关性 `> {SMOKE_GATE_VALUE:.2f}`；fund 类截面相关性 `> {SMOKE_GATE_FUND:.2f}`。
- 破格过筛仅用于已证明的旧值异常或供应商显著数据差异：近门槛/高相关失败因子必须先做极值消融，再对极值股票逐点比较 RQ/Wind/Gild 同标的、同报告期、同指标 PIT 证据；若结论指向复现口径问题，则不得破格，必须回到数据或公式侧修正。
- 当前批次含普通门槛 {SMOKE_AUDIT_RESULT["threshold_counts"][SMOKE_GATE_DEFAULT]} 个、`mkt.cn_eq_stock_val*` 估值门槛 {SMOKE_AUDIT_RESULT["threshold_counts"][SMOKE_GATE_VALUE]} 个、fund 门槛 {SMOKE_AUDIT_RESULT["threshold_counts"][SMOKE_GATE_FUND]} 个；普通门槛通过 {SMOKE_AUDIT_RESULT["pass_by_threshold"][SMOKE_GATE_DEFAULT]} 个、未通过 {SMOKE_AUDIT_RESULT["fail_by_threshold"][SMOKE_GATE_DEFAULT]} 个、缺 legacy 锚点 {SMOKE_AUDIT_RESULT["missing_by_threshold"][SMOKE_GATE_DEFAULT]} 个、有效样本不足 {SMOKE_AUDIT_RESULT["too_few_by_threshold"][SMOKE_GATE_DEFAULT]} 个；估值门槛通过 {SMOKE_AUDIT_RESULT["pass_by_threshold"][SMOKE_GATE_VALUE]} 个；fund 门槛通过 {SMOKE_AUDIT_RESULT["pass_by_threshold"][SMOKE_GATE_FUND]} 个、未通过 {SMOKE_AUDIT_RESULT["fail_by_threshold"][SMOKE_GATE_FUND]} 个、有效样本不足 {SMOKE_AUDIT_RESULT["too_few_by_threshold"][SMOKE_GATE_FUND]} 个。总计通过 {SMOKE_AUDIT_RESULT["pass"]} 个、未通过 {SMOKE_AUDIT_RESULT["fail"]} 个、缺 legacy 锚点 {SMOKE_AUDIT_RESULT["missing_legacy"]} 个、有效样本不足 {SMOKE_AUDIT_RESULT["too_few_valid"]} 个。
- 统计结果: {SMOKE_AUDIT_RESULT["comparable"]} 个有可比较截面的公式中，{SMOKE_AUDIT_RESULT["corr_ge_099"]} 个截面相关系数 >= 0.99；{SMOKE_AUDIT_RESULT["corr_ge_095"]} 个截面相关系数 >= 0.95；{SMOKE_AUDIT_RESULT["mae_le_1e_3"]} 个 MAE <= 1e-3；median MAE = {SMOKE_AUDIT_RESULT["median_mae"]:.10f}。缺 legacy 锚点不计入相关性统计，公式可执行性以 `execute_factor` smoke 与 dry-run 为准。
- `execute_factor` dry-run: `{EXECUTE_DRY_RUN_RESULT["start"]}` 至 `{EXECUTE_DRY_RUN_RESULT["end"]}` 共 `{EXECUTE_DRY_RUN_RESULT["bars"]}` 个交易日、`{EXECUTE_DRY_RUN_RESULT["ids"]}` 只股票样本，`formula_migrated_pending_align` `{EXECUTE_DRY_RUN_RESULT["tested"]}` 个类运行失败 `{EXECUTE_DRY_RUN_RESULT["fail"]}` 个；本次加载依赖矩阵 `{EXECUTE_DRY_RUN_RESULT["dependency_fields_loaded"]}` 个。有 `{EXECUTE_DRY_RUN_RESULT["all_nan"]}` 个类在该窄样本全 NaN，主要来自北向持仓/中性化窄样本覆盖不足或旧名样本覆盖，不构成运行失败。
- `FactorRunner` representative smoke: `{", ".join(FACTOR_RUNNER_SMOKE_RESULT["factors"])}` 共 `{FACTOR_RUNNER_SMOKE_RESULT["tested"]}` 个代表因子，覆盖技术动量、流动性、长窗口波动、财务、FAST、GoGoal 一致预期/调整、JOR 与北向公式族；每个因子 `{FACTOR_RUNNER_SMOKE_RESULT["ids"]}` 只股票、`{FACTOR_RUNNER_SMOKE_RESULT["bars"]}` 个交易日窗口，运行失败 `{FACTOR_RUNNER_SMOKE_RESULT["fail"]}` 个，`raw/n_raw/n_close_nn/market_neutralized/n_close/pct_nn/pct/final` 后处理链路均产出。
- 可重复审计工具: `{SMOKE_AUDIT_TOOL_RESULT["script"]}` 已验证 `{SMOKE_AUDIT_TOOL_RESULT["tested"]}` 个 `{SMOKE_AUDIT_TOOL_RESULT["date"]}` `{SMOKE_AUDIT_TOOL_RESULT["scope"]}` 样本，并基于既有 CSV 逐项相关性按用户更新后的 growth/profit 普通 0.90 门槛重算，结果通过 `{SMOKE_AUDIT_TOOL_RESULT["pass"]}`、未通过 `{SMOKE_AUDIT_TOOL_RESULT["fail"]}`、缺 legacy 锚点 `{SMOKE_AUDIT_TOOL_RESULT["missing_legacy"]}`、有效样本不足 `{SMOKE_AUDIT_TOOL_RESULT["too_few_valid"]}`；结果文件 `{SMOKE_AUDIT_TOOL_RESULT["csv"]}` / `{SMOKE_AUDIT_TOOL_RESULT["json"]}`；示例 `{'; '.join(SMOKE_AUDIT_TOOL_RESULT["examples"])}`。
- 极值消融工具口径: `{SMOKE_AUDIT_TOOL_RESULT["script"]}` 默认输出 residual / legacy_abs / aqh_abs 三种剔除曲线、最佳剔除提升和 top residual outlier JSON；该输出只证明极值敏感性，破格过筛仍必须补 RQ/Wind/Gild 同标的同报告期 PIT 对比结论。
- 高频 owner temp matrix 批次: `{HF_TEMP_PASS_RESULT["factors"]}` 个因子、`{HF_TEMP_PASS_RESULT["dates"]}` 个日期、`{HF_TEMP_PASS_RESULT["tested"]}` 个 `{SMOKE_AUDIT_SCOPE}` 截面全部通过普通 0.90 门槛；结果文件 `{HF_TEMP_PASS_RESULT["csv"]}` / `{HF_TEMP_PASS_RESULT["json"]}`；最低/中位相关性: {HF_TEMP_PASS_TEXT}。
- GPM Gild fallback 批次: `{GPM_GILD_SMOKE_RESULT["factor"]}`、`{GPM_GILD_SMOKE_RESULT["dates"]}` 个日期、`{GPM_GILD_SMOKE_RESULT["tested"]}` 个 `{SMOKE_AUDIT_SCOPE}` 截面全部通过普通 0.90 门槛；结果文件 `{GPM_GILD_SMOKE_RESULT["csv"]}` / `{GPM_GILD_SMOKE_RESULT["json"]}`；最低/中位相关性: {GPM_GILD_SMOKE_TEXT}。
- ROA delta Gild fallback 批次: `{ROA_DELTA_GILD_SMOKE_RESULT["dates"]}` 个日期、`{ROA_DELTA_GILD_SMOKE_RESULT["candidates"]}` 个候选；候选文件 `{ROA_DELTA_GILD_SMOKE_RESULT["csv"]}` / `{ROA_DELTA_GILD_SMOKE_RESULT["json"]}`；正式 `ROA_EX_Q_DELTA` smoke 文件 `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["csv"]}` / `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["json"]}`；摘要: {ROA_DELTA_GILD_SMOKE_TEXT}。
- 本轮修复财务累计/报告期序列依赖的 PIT 保留：`CFOP`、`CFO_NP_DIFF`、`NI_EX`、`EXP`、`INVRATIO` 等公式涉及的 RQ 财务累计字段现在以 `preserve_pit_history=True` 传入，`_nth_latest_by_column` 遇到 `MultiIndex(ann_date,biz_date)` 时先按报告期保留最新可见版本，避免误把公告日当报告期导致全 NaN。
- 本轮修复技术/流动性/股息公式的数据消费口径：`ATR` 直接使用 RQ 原始 `prev_close` 对齐旧 `S_DQ_PRECLOSE`；`TO_RET` 使用原始 `close / prev_close - 1`；`RVOL` 对旧 `S_DQ_PCTCHANGE` 采用 RQ 分段替代口径（2018 年前原始 `close / prev_close - 1`，2018 年后 `close_adj.pct_change()`），且旧 `ValidPricePool` 只用于 too-short 门槛、不再 mask 收益率本身；`VTA_60/120/180` 按 legacy smoke 锚点有效窗口 `40/60/95` 对齐旧生成输出；`DP_TTM` 改用 RQ `cn_cs_dividend` 除息事件 matrix，按过去 365 天税前每股现金分红滚动和 / 当前收盘价复刻旧 Wind `AShareDividend` 公式；`VWAP_CLOSE_EP_5/20/60/120/180/250` 改用 Gild 日频成交额/成交量重建旧均价，并按 `mean((vwap-close)/close)` 加 EP rank 对齐；`TURNOVER`、`TURNOVER_DIF`、`TURNOVER_DIV` 在 RQ 换手率输入上补旧 `ValidPricePool` 风格的有效价格/成交量 mask。`2015-06-26` `n_raw` smoke 中 RVOL/VTA 全族 12 个全部通过，VWAP_CLOSE_EP 全族 6 个全部通过；`RVOL_180`、`DP_TTM` 与 `VWAP_CLOSE_EP_*` 均通过 20 个 smoke 日期。早前 235 个已迁移公式基线审计按新门槛重算结果为通过 {SMOKE_AUDIT_RESULT["pass"]} / 未通过 {SMOKE_AUDIT_RESULT["fail"]}。
- 本轮修复 `APB_MA_5_*` 字段映射：旧公式名义输入为 `S_DQ_AVGPRICE`，但与 F2 smoke 对齐的可观测口径更接近 `(high + low + close) / 3`，而非 RQ 全天 VWAP；统一改用 RQ 原始 high/low/close 构造 HLC3 后，6 个 `APB_MA_5_*` 因子 `2015-06-26` `n_raw` 相关性均提升到 0.9818 以上，通过普通 0.90 门槛。
- `CHIPS_*` 12 个新增迁移项对齐较好，样本截面相关系数均 >= 0.9986。
- `TVALUE` / `CVALUE` / `LG_TVALUE` / `LG_CVALUE` 4 个 size 公式已迁移；市值原值因量级大以相关性和 log 版本误差为主审计。
- `BP` / `EP` / `SP` / `OPP` / `DP_TTM` 5 个 value 风格公式已迁移；本批无 `mkt.cn_eq_stock_val*` 远端估值来源，因此均按普通 0.90 门槛审计。`DP_TTM` 使用 RQ `ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share` 事件 matrix，以除息日过去 365 天税前每股现金分红滚动和 / 当前未复权收盘价对齐旧 Wind `AShareDividend` 公式；`2015-06-26` corr=0.946234，20 个 smoke 日期全部通过。
- `EQUITY` / `NI` / `NI2` / `SALES` / `EPS` / `LEVRATIO` / `ASSETTURNOVER` / `ROA` / `ROE` / `NPM` / `EV` 11 个财务/盈利公式已迁移并通过当前样本 smoke gate；其中 `EV` 按 RQ PIT no-cash 企业价值实效口径对齐 WHF smoke。
- `NI_EX` / `EXP` / `NPM_EX` / `ROE_EX` / `CFOP` / `CFO_NP_DIFF` / `EBIT` / `INVRATIO` 8 个财务累计或扣非口径公式已按旧 TTM/Data_Q 规则迁移并通过当前样本 smoke gate。
- `EP_Q` / `SP_Q` / `OPP_Q` / `EPS_Q` / `CFOP_Q` / `EXP_Q` 6 个 Q0 单季公式已迁移并通过当前样本 smoke gate。
- `ROE_Q` / `ROA_Q` / `ROE_EX_Q` / `ROA_EX_Q` 6 个 Q0/Q1 均值类 quality 公式已迁移；这些 `profit` 类因子按用户新规则需走普通 0.90 门槛，后续扩展审计继续按新门槛复核。其中旧名 `ROE_Q` 未加 `_SLHTZB`，按当前 smoke 口径保留 `Data_Q / Q0 equity` 的 legacy 分母处理。
- `RECRATIO` 已按旧公式迁移为应收账款净额 Q0-Q4 变化 / 营业收入 TTM，并通过普通 smoke gate。
- `ROE_Q_G_YOY` / `ROE_EX_Q_G_YOY` / `ROA_Q_G_YOY` / `ROA_EX_Q_G_YOY` 4 个 Growth_Ratio_Q_YOY 公式已按旧 `Data_Q(A,Q0)/Data(B,Q0)` 同比规则迁移；这些 `profit` 类因子后续按普通 0.90 门槛扩展复审。
- `ROE_Q_DELTA_SLHTZB` / `ROE_EX_Q_DELTA_SLHTZB` / `ROE_EX_Q_DELTA_ZSCORE_SLHTZB` 3 个 ROE Q 差分与 zscore 公式已迁移；这些 `profit` 类因子后续按普通 0.90 门槛扩展复审。无后缀旧名 `ROE_Q_DELTA` 另见 legacy-name 对照审计，不与 `_SLHTZB` 合并。
- `NP_G_YOY` / `OP_G_YOY` / `NP_EX_G_YOY` / `NP_Q_G_YOY` / `OP_Q_G_YOY` / `NP_EX_Q_G_YOY` 6 个非 FAST `Growth_YOY` / `Growth_Q_YOY` 公式已按旧 `get_data` / `get_q_data` 同比规则迁移；这些 `growth` 类因子后续按普通 0.90 门槛扩展复审。`SALE_G_YOY` / `SALE_Q_G_YOY` 使用 RQ `operating_revenue` 的 20 日最低相关性分别为 0.508826 / 0.006747，RQ 日频预计算 `inc_revenue_ttm` 对 `SALE_G_YOY` 最低相关性 0.260081；2026-06-07 追加构建 RQ `revenue` 营业总收入 PIT matrix 后按同公式复测，`SALE_G_YOY` / `SALE_Q_G_YOY` 20 日最低相关性仍仅 0.508546 / 0.249500；追加 Gild PIT 收入 fallback 候选审计，{SALE_GILD_SMOKE_TEXT}，均低于普通 0.90 门槛且不满足极值破格证据链，继续保持 `needs_migration`。
- `CFO_G_YOY`、`SALE/OP_TTM_G_ZSCORE`、`ROE_TTM_ZSCORE`、`ROE_EX_TTM_DELTA_ZSCORE`、`NP/NP_EX_Q_ACCL` 等 growth/盈利变体已按旧 `TTM` / `Data_Q` / 二次项回归加速度规则迁移；其中 `NP_TTM_ACCL` 已由 RQ PIT 供应商 TTM 口径修复并恢复迁移，`NP_EX_TTM_G_ZSCORE` 已由 RQ PIT 归母扣非组合口径修复并恢复迁移；`NP_EX_TTM_ACCL` 在 20150626 按新普通 0.90 门槛失败，继续保持 `needs_migration`。{GROWTH_FORMULA_OUTLIER_TEXT}
- `PNPG_YOY` / `PNPG_YOY_NEXT` 2 个 GoGoal 一致预期净利润同比因子已按旧 `get_consensus_forecast_data(...).iloc[Q]` 规则迁移为 `con_year = base_year + Q`；这些 `growth` 类因子后续按普通 0.90 门槛扩展复审。
- 本批新增 `PNP`、`PNP_CAG_2Y`、`PNP_REVISION_{{1W,1M,3M,6M,1Y}}`、`PEPS`、`PSALE`、`PSALEG_YOY`、`PEQUITY`、`PEP`、`PBP`、`PSP`、`PROE` 共 15 个 GoGoal by-year 一致预期公式；20 个 smoke 日期最低截面相关性均 >= 0.9994。
- 本批新增 `PEGP_1Y`、`PEGP_2Y`、`PEGP2_1Y`、`PEGP2_2Y`、`PEGP3_1Y`、`PEGP3_2Y` 共 6 个 GoGoal 组合 PEG 输出公式；20 个 smoke 日期最低截面相关性均 >= 0.9995。
- 本批新增 `PEP_ROLL_ZSCORE`，按 160 日窗口逐日重建滚动预测收益率、每 20 日抽样 zscore；20 个 smoke 日期最低截面相关性 0.9039，窄幅通过普通 0.90 门槛，后续需重点复核滚动日历口径。
- 本批新增 `TURNOVER_PLUS`，按旧 `high_frequency.py` 日频 Wind 换手率 + 市值无截距残差 + 分组排名 zscore 迁移；20 个 smoke 日期最低截面相关性 0.9917，通过普通 0.90 门槛。
- 本批新增 `ORGAN_NUM_{{10,20,25,60,75}}` 与 `RELATIVE_REPORT_NUM_{{10,20,25,60,75}}`，由 GoGoal `report_event` 构建 owner temp matrix 后按旧 RptForecastSTK 窗口去重规则迁移；20 个 smoke 日期最低截面相关性分别为 0.9648 与 0.9673，均通过普通 0.90 门槛。
- 当前已迁移公式依赖 PIT 预审计覆盖 {summary["migrated_formula_count"]} 个 `formula_migrated_pending_align` 因子、{PIT_DEPENDENCY_AUDIT_FIELD_COUNT} 个唯一 `Dependency.field`：未发现 `wind_cn_eq_stock_fininfo*` 或 `wind_cn_eq_stock_valinfo*` 计算依赖；Wind 计算依赖仅用于 000905 指数 low/preclose 行情矩阵与 SPREAD_BIAS 中信三级行业指数 close matrix。RQ/Gild/GoGoal 财务、公告事件和一致预期矩阵均具备 `ann_date/biz_date` schema 或文档声明；`NP_TTM_ACCL` 新增 RQ PIT 供应商归母净利 TTM matrix 口径，正式 20 日 `n_raw` smoke 最低/中位相关性 0.931020/0.951563；`NP_EX_TTM_G_ZSCORE` 新增 RQ PIT `net_profit_parent_company - non_recurring_pnl` 组合口径，正式 `smoke_audit.py` 20 日 `n_raw` smoke 最低/中位相关性 0.914815/0.958817；`GPM` 在 RQ/Wind 候选未过门槛后使用 Gild PIT is/ttm `operatingrevenue/operatingcost` formal fallback，20 日 `n_raw` smoke 最低/中位相关性 0.989161/0.999021；`ROA_EX_Q_DELTA` 在 RQ 候选未过门槛后使用 Gild PIT derived/pit 扣非净利 qdiff + bs/pit totalassets direct fallback，20 日 `n_raw` smoke 最低/中位相关性 0.957634/0.997272；GoGoal 研报活动度与 EPS 调整 temp matrix 为 `biz_date` 日频派生，重建脚本分别使用 `report_event.create_date <= T` 与 `earnings_adjust.current_create_date <= T` 纳入最近窗口，未使用未来报告；{HF_TEMP_PASS_RESULT["factors"]} 个高频 `temp_manual_cn_eq_stock_hf_*` owner temp matrix、{SPREAD_BIAS_TEMP_PASS_RESULT["factors"]} 个 SPREAD_BIAS `temp_gild_wind_cn_eq_stock_spread_bias_*` owner temp matrix、GPM `{GPM_GILD_TTM_MATRIX}` 与 ROA_EX_Q_DELTA `{ROA_EX_Q_DELTA_GILD_MATRIX}` 是收盘后日频截面中间产物，重建入口分别为 `exploration/build_hf_temp_matrices.py`、`exploration/build_spread_bias_temp_matrices.py`、`exploration/gpm_gild_candidate_audit.py` 与 `exploration/roa_delta_gild_candidate_audit.py`，`factor.py` 只依赖 temp matrix 当前截面，不直接读取 raw。`VWAP_CLOSE_EP_*` 新增 Gild quote 1d 成交额/成交量/收盘价依赖，均为 ann==biz 日频行情，不引入财务 PIT 问题。后续新增迁移批次仍需增量复审依赖。
- 本批新增 RQ 陆股通 `connect_1d` raw-direct matrix 后，按旧 `SHSCChannelholdings.S_RATIO/S_QUANTITY` 公式迁移 `north.py` 13 个北向因子；旧 Wind dumper 会把最近可用股通持仓快照写到当前交易日，因此 AQH 依赖声明使用 `sparse_ffill=True` 对齐该语义。20 个 smoke 日期最低截面相关性均高于 0.96，通过普通 0.90 门槛。
- `JOR` / `JOR_NEUTRAL` 已追溯旧 `JOR_DATA.pickle` 至 `WorkSpace/Dataman/Dataman/dumper/custom_dumpers/dumpers_jor.py`，按公告事件日取股票 low/prev_close 减 000905 指数 low/preclose；因本地 Wind 快报/预告历史事件覆盖不足，最终采用 RQ 正式财报/快报/预告事件，指数低价/昨收使用 Wind 普通指数 matrix。20 个 smoke 日期最低相关性分别为 0.9421 / 0.9394，通过普通 0.90 门槛。
    - `CON_EPS_ROLLING_CHANGE_3M` 已补 GoGoal `con_eps_roll` raw-direct matrix，并按旧 `sessions_window(dt, -63)` 首末滚动 EPS 变化率迁移，20 个 smoke 日期相关性均为 1.0；`consensus_forecast.py` 剩余分析师调整和 `UEPERC` 族还依赖报告明细或自定义 pickle，按原始 GoGoal/Wind 来源补齐前不使用 RQ/Wind 近似替代。
    - `UEPERC` 旧自定义 pickle 源于 `custom_dumpers/dumpers_ueperc.py`，实际值混用 Wind 正式财报/快报/预告，预测端用 GoGoal `rpt_forecast_stk` 并同时过滤 `CREATE_DATE` 与 `ENTRYTIME`。现有 `temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise` 直接值对无后缀 `UEPERC` 20 日最低相关性 0.568491、中位 0.999242，20180626-20180702 集中偏离且 T/T±N 偏移不能修复；对 `UEPERC_SLHTZB` 最低仅 0.001909。该族继续保持 `needs_migration`。
    - `PEPS_UP_RATIO_3M` 已补 F2 owner GoGoal EPS 调整明细 temp matrix `temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m`，按旧 `rpt_earnings_adjust` 63 交易日窗口、report_id/year/organ 去重和 RQ PIT 最新财报期过滤迁移；20 日 smoke 最低相关性 0.903046，通过普通 0.90 门槛。早前 GoGoal `stat_forecast_adjust_num` 成品统计表候选相关性约 0.38-0.75，不能替代旧明细口径；`PEPS_ADJUST_RETURN_3M` 2026-06-07 扩展枚举窗口/报告期过滤/report_id 保留/预测年度/聚合等候选，最优为保留所有预测年度后取 EPS 调整率中位数，20 日最低/中位相关性 0.887426/0.999092，低点集中在 20200624-20200702；T±5 交易日偏移检查最佳仍为 T 日，说明不是简单可见日边界问题。严格旧 most_active 年度口径最低约 0.870491，直接使用 `temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate` 最低约 0.130839；追加 2020 低点邻近搜索 720 个候选，覆盖是否排除 T 日/包含 T+1、窗口 58-84、`eps_adjust_rate` 字段替代、预测年度选择、零值过滤与 mean/median 聚合，最佳仍为 63 日窗口 pct_abs 中位数，2020 五低点最低/中位 0.887424/0.891875。追加 raw `report_type` / `is_capital_different` / `eps_adjust_mark` 字段筛选：个股报告过滤虽把 2020 五低点提高到最低/中位 0.942993/0.948606，但全 20 日最差转为 20250627、最低 0.879683；cap/mark 筛选围绕最优点只会降至 0.874609 或更低。追加旧 `stock_change` 代码合并与 `ENTRYTIME` 缺失边界复核：stock_change 映射仅把 all_years 口径最低相关性从 0.887424 提至 0.887432；排除 T 日记录的最佳全 20 日最低/中位 0.889633/0.998773，仍未过普通 0.90。{PEPS_ADJUST_RETURN_OUTLIER_TEXT} 继续保持 `needs_migration`。
- `VWAP_CLOSE_EP_5/20/60/120/180/250` 已按旧 `S_DQ_AVGPRICE/S_DQ_CLOSE` 日偏离 + EP rank 公式迁移；RQ vwap 长窗口候选未过普通 0.90，最终使用 Gild `turnover_value / turnover_volume` 重建日均价。20 个 smoke 日期最低相关性分别为 0.977441 / 0.978560 / 0.968454 / 0.972804 / 0.974921 / 0.975332，全部通过普通 0.90 门槛。
- `ADJ_TURNOVER` 已按旧公式迁移为对数换手率对数流通市值截面 OLS 残差，并通过普通 smoke gate。
- `VOLUME_MOMENTUM` 已按旧日内/隔夜价量分组公式重新复核，但合法日期对齐后仍未过普通 0.90 门槛。RQ `turnover_1d_today` + 旧 `ValidPricePool` 正式 20 日期 n_raw smoke 20/20 未过，最低/中位相关性 0.422799/0.591514，结果文件 `exploration/volume_momentum_aligned_candidate_fail_n_raw_20dates_20260607.csv` / `.json`；严格按旧 `TURNOVER` 代码 `volume / FLOAT_A_SHR_TODAY` 重建候选最低/中位约 0.576927/0.602990。此前高相关候选来自跨 matrix 按行号位置切片造成的 turnover/价格日期错位，不具备 PIT 合法性，因此继续保持 `needs_migration`。
- `IVOL_20/60/120` 与 `IVR_20/60/120/180/250` 已按旧三因子残差回归公式迁移并通过普通 smoke gate；`IVOL_180/250` 改用更贴近旧 Wind `S_DQ_PCTCHANGE` 的 RQ 原始 `close / prev_close - 1` 收益率后，20 日最低相关性分别为 0.996888 / 0.977012，通过普通 0.90 门槛。
- `SPREAD_BIAS_5/20/60/120/180/250` 已按旧 `get_industry_data('CITICS_LEVEL3')`、`AIndexIndustriesEODCITICS` 收盘价和 `/data1/zipline_root/Configure/index_list.csv` 行业名到 SID 映射语义迁移为 owner temp matrix：Gild Standard=37 中信2019三级行业历史 + Wind 中信三级行业指数旧代码优先映射 + RQ close/prev_close。20 日 smoke 最低/中位相关性: {SPREAD_BIAS_TEMP_PASS_TEXT}，全部通过普通 0.90 门槛。旧代码优先映射用于贴近 WHF 旧 index_list/AIndexDescription，并修复长窗口跨 2019 中信行业重映射的偏差。
- `GPM` 已对 RQ 单季四季求和、RQ 供应商收入 TTM + 旧累计 TTM 成本、Wind 单季四季求和等候选做 20 日 `n_raw` smoke；各单一口径最低相关性分别约 -0.003、0.0098、0.0021，均未达普通 0.90 门槛。按用户数据优先级在 RQ 不满足后采用 Gild PIT is/ttm fallback，formal `operatingrevenue/operatingcost` 口径与旧 `OPER_REV/LESS_OPER_COST` 语义一致，20 日期 `n_raw` smoke 20/20 通过，最低/中位相关性 0.989161/0.999021，迁移为 `{GPM_GILD_TTM_MATRIX}` temp matrix 依赖；该 temp matrix 当前只覆盖 smoke 日期，standard 前需迁移稳定 data pipeline 或拆为 base field matrix 依赖。
- `EBITDA` 已按旧 `EBIT + DEPR_FA_COGA_DPBA + AMORT_INTANG_ASSETS + AMORT_LT_DEFERRED_EXP` 公式迁移：EBIT 使用 RQ `total_profitTTM + financial_expenseTTM`，三项折旧摊销使用 RQ CF 累计字段重建 TTM；20 个 smoke 日期最低截面相关性 0.9838，通过普通 0.90 门槛。RQ 预计算 `ebitda` 候选最低相关性 0.3086，不能替代旧公式。
- `EV` 已按 RQ PIT no-cash 企业价值实效口径迁移：`close*total_shares + short_term_loans + borrowings_from_central_banks + non_current_liability_due_one_year + long_term_loans + bond_payable + minority_interest`；正式 `smoke_audit.py` 20 个 smoke 日期最低/中位相关性 0.993213/0.994943，通过普通 0.90 门槛，结果文件 `exploration/smoke_audit_n_raw_20dates_ev_20260607.csv` / `.json`。旧代码含 `-MONETARY_CAP`，但 RQ `cash_equivalent` 扣现金候选最低相关性仅约 0.224489，因此记录为 WHF 旧数据实效口径差异。`EBEV` / `EBITEV` 追加枚举同一 EV no-cash 分母与全 RQ PIT 分母候选后仍未过线：同一 EV no-cash 分母配 legacy EBITDA / RQ EBIT 最低相关性约 0.119330/0.206839，全候选最优最低也仅约 0.479288/0.477892，低于普通 0.90。按用户裁决 Wind 财务不是 PIT，不使用 Wind 财务兜底；这两个因子继续保持 `needs_migration`。
- `REC_TO_PAY` 已补 RQ `notes_payable` 与 `bill_accts_payable` matrix。按旧拆分公式复测 20 个 smoke 日期，最低相关性 -0.0033、中位相关性 0.3220；合并应收/应付等候选最高中位相关性约 0.5788，但最差日期仍接近 0，未达普通 0.90 门槛。2018/2020 尾部样本存在旧值极端尖峰，说明旧 zipline 财务字段/版本口径与当前 RQ 不一致，继续保持 `needs_migration`。
- `ROA_EX_Q_DELTA_SLHTZB` 已按 Gild PIT `derived/pit npdeductnonrecurringpl` 累计差分单季净利与 `bs/pit totalassets` direct 分母迁移为 `{ROA_EX_Q_DELTA_GILD_MATRIX}`；20 个 smoke 日期 20/20 通过普通 0.90 门槛，最低/中位相关性 0.957634/0.997272，正式结果文件 `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["csv"]}` / `{ROA_EX_Q_DELTA_FORMAL_SMOKE_RESULT["json"]}`。`ROA_Q_DELTA_SLHTZB` 追加 Gild parent net profit direct/avg 候选后仍未过，最佳 13/20 通过，最低/中位相关性 -0.191766/0.900216；旧名 `ROA_Q_DELTA` 最低相关性 -0.3207，继续保持 `needs_migration`。
- `ROE_Q_DELTA_FAST` 已按旧 `Growth_Ratio_Q_DELTA(NoticeNPMin / TOT_SHRHLDR_EQY_EXCL_MIN_INT)` 迁移：正式财报 RQ + 快报 RQ + 预告 RQ `forecast_np_floor`，分母使用 RQ `equity_parent_company` PIT 历史 Q0/Q4；20 个 smoke 日期最低相关性 0.992508，通过普通 0.90 门槛。`ROE_Q_G_YOY_FAST` 已按旧 `Growth_Ratio_Q_YOY(NoticeNPMin / TOT_SHRHLDR_EQY_EXCL_MIN_INT)` 迁移：NoticeNPMin 采用 Gild 预告、RQ 快报、RQ 正式财报的 PIT concat 顺序，让正式财报覆盖同报告期早期披露，分母使用同报告期 RQ equity_parent_company；正式 `smoke_audit.py` 20 日期 `n_raw` 审计 20/20 通过，最低/中位相关性 0.996262/0.999853，最差 20180626，有效样本最少 1644，结果文件 `exploration/smoke_audit_n_raw_20dates_roe_q_g_yoy_fast.csv` / `.json`，通过普通 0.90 门槛。`ROA_Q_DELTA_FAST` 20 日 smoke 最低相关性 0.533364，低于普通门槛，继续保持 `needs_migration`。2026-06-07 对 `ROA_Q_G_YOY_FAST` 做 PIT 长表候选复核：复刻旧 `Growth_Ratio_Q_YOY(NoticeNPMin / BalanceSheet)`，枚举 RQ-only 与 Gild 预告 fallback、`source_lag_days=0..3`、分母是否正值过滤；最好为 Gild fallback + lag0，最低/中位相关性 0.682673/0.891575，继续保持 `needs_migration`。同日对 `ROA_Q_FAST` 做 PIT 长表复核：语义对齐的 `notice_np_rq` / `formal_express` / `notice_np_gild_fallback` 最低相关性分别为 0.633315 / 0.635315 / 0.564956，低于普通 0.90；`forecast_rq_only` 诊断源最低 0.763353 但只覆盖 15 个有效日期且不符合旧 `NoticeNPMin` 混合源语义，不迁移。
- legacy-name 无后缀因子不能直接复用 `_SLHTZB` 公式：`ROE_Q_DELTA` vs `ROE_Q_DELTA_SLHTZB` 的 smoke 原值 20 日最低相关性 0.0405；`ROA_Q_DELTA` vs `ROA_Q_DELTA_SLHTZB` 最低 -0.3207；`UEPERC` vs `UEPERC_SLHTZB` 最低 0.00116。2026-06-07 追加追溯 `ROE_Q_DELTA`，`20240722_update_factor.pkl` 只含 `/data/Factor/ROE_Q_DELTA/data/20240719.csv` 与 `run/date` 路径时间戳，不含 `FactorList_New` 表达式；无后缀 `n_raw` 与 `_SLHTZB` 的 `n_close` / `n_close_nn` / `pct` / `pct_nn` 任一输出 20 日最低相关性仅约 0.01-0.02。上述因子需按各自旧输出继续追口径，不做别名合并。
- 本批先补 RQ 股票级业绩快报/预告 matrix。RQ-only 预告候选中，`forecast_np_floor` 对 `EP_FAST` 的 20 日最低相关性为 0.899127，低于普通 0.90 门槛；`forecast_earning_floor` 最低 0.257351；仅正式财报+RQ快报最低 0.826352。因此仅 `EP_FAST` 单独采用“正式财报 RQ + 快报 RQ + 预告 Gild fallback”。用户更新 gate 后，`NP_G_YOY_FAST` / `ROE_Q_FAST` / `ROE_Q_DELTA_FAST` 使用 RQ-only 的 20 个 smoke 日期最低相关性分别为 0.915559 / 0.960012 / 0.992508，仍通过普通 0.90；`NP_Q_G_YOY_FAST` / `NP_TTM_G_ZSCORE_FAST` 使用 RQ-only 的最低相关性分别为 0.733252 / 0.709232，低于普通 0.90，退回 `needs_migration`。
- `SALE_TTM_G_ZSCORE_FAST` / `OP_TTM_G_ZSCORE_FAST` / `NP_TTM_G_ZSCORE_FAST` 的旧 FAST TTM 增速 zscore 候选源分别为 `ExpressOR` / `ExpressOP` / `NoticeNPMin`；追加 `fast_ttm_growth_zscore_outlier_audit.py` 复核后，SALE / OP 20 个 smoke 日期最低相关性分别为 0.935681 / 0.947025，均通过普通 0.90 门槛并恢复迁移；`NP_TTM_G_ZSCORE_FAST` 最低相关性 0.709232，仍低于普通 0.90，继续保持 `needs_migration`。{FAST_TTM_GROWTH_ZSCORE_PASS_TEXT}
- `OPP_Q_FAST` 的旧 smoke 在 20180629 要求公告源 `ann_date < T`，若使用 AQH 默认 `ann_date <= T` 会因当日公告进入导致最低相关性 0.6132；加入 `source_lag_days=1` 后 20 日最低相关性 0.997439，通过普通 0.90 门槛。
- `OPP_FAST` 已按 RQ PIT `operating_profitTTM / (close*total_shares)` 迁移，正式 `smoke_audit.py` 20 日期 `n_raw` 审计 20/20 通过，最低/中位相关性 0.981006/0.999927，结果文件 `exploration/smoke_audit_n_raw_20dates_opp_fast_20260607.csv` / `.json`；累计报表重建的 RQ-only / RQ+Gild 快报混合源最低约 0.840113 / 0.844101，未过普通门槛，因此记录为 RQ TTM 等价口径而非严格 ExpressOP 混合源复刻。
- `EP_Q_FAST` 的 RQ-only / Gild fallback 20 日最低相关性分别为 0.469364 / 0.481738；`SALE_G_YOY_FAST` / `SALE_Q_G_YOY_FAST` 使用 RQ `operating_revenue` 最低约 0.5088 / 0.0067，追加 RQ `revenue` 营业总收入 matrix 后最低仍约 0.508475 / 0.249457；普通 SALE 的 Gild PIT 收入 fallback 审计见 `{SALE_GILD_SMOKE_RESULT["csv"]}` / `{SALE_GILD_SMOKE_RESULT["json"]}`，仍不能解释 2015/2020 失败段。`ROA_Q_FAST` 的语义对齐 RQ 混合源 / Gild fallback 最低相关性分别为 0.633315 / 0.564956，均未达对应门槛；`SUE0_NP_MIN` 追加复核 RQ/PIT 源顺序、Gild fallback 与公告滞后，最佳为正式财报+RQ快报、滞后 3/5 天，20 日最低/中位相关性 0.608638/0.775666，Gild fallback 最好 0.330693，均低于普通 0.90 门槛，继续保持 `needs_migration`。
- `north.py` 13 个自建因子已全部迁移并通过 smoke gate；高频分钟因子均已追溯到旧 `high_frequency.py`，其原始输入为 `/data1/zipline_root/Data/HMD/MinuteData/Stock/data/{{date}}.pkl` 的逐分钟 close/high/low/volume/turnover。本轮以 manual 1min raw 构建 F2 owner temp matrix，迁移 `HF_AMIHUD_MEAN_5`、`HF_AMIHUD_STD_5`、`HF_VOL_SPIKE_MOMENT_MEAN_5`、`HF_VOL_SPIKE_MOMENT_STD_5`、`HF_PRICE_SPIKE_MOMENT_MEAN_5`、`HF_TURNOVER_SPIKE_MOMENT_MEAN_5`、`HF_TURNOVER_SPIKE_MOMENT_STD_5` {HF_TEMP_PASS_RESULT["factors"]} 个公式；20 日 smoke 全部通过普通 0.90 门槛，最低/中位相关性: {HF_TEMP_PASS_TEXT}。`HF_PRICE_SPIKE_MOMENT_STD_5`、`HF_VOL_PERIOD_MEAN_5`、`HF_VOL_PERIOD_STD_5` 候选未过门槛，最低/中位相关性: {HF_TEMP_FAIL_TEXT}，继续保持 `needs_migration`。2026-06-07 对 `HF_PRICE_SPIKE_MOMENT_STD_5` 复核跨日聚合候选：复用当前单日 `price_spike` score，枚举 `last_n`/旧 `get_avail_date_list` 等选日规则、lookback 4-8、`std(ddof=0/1)`、MAD/range 与缺失补零，原最佳为现有 `last_n, lookback=5, pandas std(ddof=1), skipna`，20 日最低/中位 0.890720/0.987766，2015-07-02 最低。追加低点复核固定旧 spike 公式主体，枚举 2015 低点日的日内窗口边界、future volatility shift、选日和跨日 std；最优为 `93500:150000`、`shift(-5)`、`last5`、跨日 `std(ddof=1)`，完整 20 日最低/中位相关性 0.892656/0.985222，20150701 最低，仍未达普通 0.90。{HF_PRICE_SPIKE_STD_OUTLIER_TEXT}同日对 `HF_VOL_PERIOD_MEAN_5` / `HF_VOL_PERIOD_STD_5` 复核有限候选：枚举日内窗口边界、`std(ddof=0/1)`、高低价分位条件是否含等号、quantile interpolation、`last_n` / `BDay` 闭区间 / 旧 `BDay(lookback+5)` 选日与聚合 std ddof；最佳仍为当前 `94000 < time < 144000`、严格高/低分位条件、单日 std ddof=1、last_n/legacy_plus10 选日，MEAN 最低/中位 0.883934/0.953801，STD 最低/中位 0.853677/0.941125，未过普通 0.90。{HF_VOL_PERIOD_OUTLIER_TEXT} `RDExpenseDividedByGrossRevenue` 依赖旧 Wind `AShareRDExpenseIndicator` 专用口径，仍不使用相近字段近似。
- `DEEP_GRU_SLHTZB` 已完成来源审计：F2 `tmp/to_whf` zipline pipeline、NFQuant ML 源码和 `20240722_update_factor.pkl` 均无 `DEEP_GRU/GRU` 命中；唯一可见入口是 `tmp/code/SINGLE_FACTORS_DAILY.py` 中 `SLHTZB_FACTOR.update_factor(factor='DEEP_GRU', ...)` 的注释调用，而 `SLHTZB_FACTOR.load_local_factor()` 只从 `/data1/Factor/<factor>/data/*.csv` 读取 `factor_value`。因此将其归为 `external_local_model` 空壳，等待模型分数 API/cache 或 checkpoint registry 接入，不做公式近似。
- `RDExpenseDividedByGrossRevenue` 已确认本地 Wind raw/registry 未包含旧 `AShareRDExpenseIndicator` 专表；RQ `r_n_d / operating_revenue` 同报告期非零研发费候选在 10 个有效日期最低相关性 0.997652，但 2015 段每日期只有 1 个非空交集；按旧缺失研发费补 0 语义复测 20 日最低相关性仅 0.019515，未达普通 0.90 门槛，暂不迁移。
- F2 旧代码与当前 mkt raw/matrix 未发现 `mkt.cn_eq_stock_val*` 调用；当前批次 0.80 估值门槛桶保持 0 个，普通 value 风格仍按 0.90 审计。
- 主要偏差来源: FAST 预告/快报口径、旧 Wind/RQ 财务字段版本、长窗口价量覆盖、部分旧 HMD 分钟公式、CITICS_LEVEL3 行业映射和 GoGoal 报告明细缺口，需继续逐批扩展对齐。
- 未通过 smoke gate 或缺少等价事实源的公式不得进入 standard；当前剩余 `needs_migration` 仍集中在 FAST 未过门槛项、EBEV/EBITEV/REC 等财务口径项、长窗口价量/波动项、未过门槛的高频分钟因子和分析师调整明细。

## 当前风险

- 缺少 `FactorList_New.csv` 原始配置，279 个本地输出只能通过 pkl 和源码类名推断，无法完整恢复 `eval(factor)` 表达式。
- smoke-only 非 F2 条目已被排除出 `factor.py`；后续只对 F2 pkl、F2 远程三方、F2 Barra 和 F2 `_SLHTZB` 未列入 pkl 的条目施工。
"""


def render_factor_py(rows: list[dict[str, object]]) -> str:
    factor_specs = []
    for row in rows:
        if row["replication_status"] == "ignored_smoke_only":
            continue
        classification = str(row["classification"])
        if classification.startswith("self_built"):
            origin = "self_built"
        elif classification in {"third_party_public", "third_party_barra_mkt"}:
            origin = "third_party_score"
        else:
            origin = "research_replication"
        factor_specs.append({
            "factor_code": row["factor_code"],
            "factor_name": row["factor_code"],
            "category": row["style"],
            "origin": origin,
            "classification": row["classification"],
            "replication_status": row["replication_status"],
            "reason": row["reason"],
            "legacy_version": row["legacy_version"],
            "source_family": row["source_family"],
            "source_module": row["source_module"],
            "migration_formula": row.get("migration_formula", {}),
        })
    specs_literal = json.dumps(factor_specs, ensure_ascii=False, indent=2)
    return f'''"""AQH placeholders for the WHF legacy factor pool.

Generated by exploration/build_inventory.py. The classes intentionally return
NaN until a migration batch replaces the relevant formulas. Third-party public
factors are registered as external stubs so standardization can later attach an
API/cache-backed implementation without losing the original factor identity.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess


_M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close_adj"
_M_CLOSE_RAW = "ricequant_cn_eq_stock_quote_1d_close"
_M_HIGH_RAW = "ricequant_cn_eq_stock_quote_1d_high"
_M_LOW_RAW = "ricequant_cn_eq_stock_quote_1d_low"
_M_PRE_CLOSE = "ricequant_cn_eq_stock_quote_1d_prev_close"
_M_VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
_M_AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
_M_TURNOVER = "ricequant_cn_eq_stock_turnover_1d_today"
_M_VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"
_M_GILD_TURNOVER_VALUE = "gild_cn_eq_stock_quote_1d_turnover_value"
_M_GILD_TURNOVER_VOLUME = "gild_cn_eq_stock_quote_1d_turnover_volume"
_M_GILD_CLOSE = "gild_cn_eq_stock_quote_1d_close_price"
_M_INDEX_000905_LOW = "wind_cn_eq_index_mktinfo_1d_s_dq_low"
_M_INDEX_000905_PRE_CLOSE = "wind_cn_eq_index_mktinfo_1d_s_dq_preclose"
_M_SHARES_TOTAL = "ricequant_cn_eq_stock_shares_1d_total"
_M_SHARES_CIRC_A = "ricequant_cn_eq_stock_shares_1d_circulation_a"
_M_MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
_M_INDUSTRY_SW1 = "ricequant_cn_eq_stock_industry_sw1_firstindustrycode"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_NP_PARENT_TTM = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0"
_M_NP_PARENT_TTM_Q = "ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM"
_M_OPER_REVENUE_TTM = "ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM"
_M_OPER_PROFIT_TTM = "ricequant_cn_eq_stock_fin_is_all_operating_profitTTM"
_M_DIVIDEND_AMOUNT_TTM0 = "ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0"
_M_DIVIDEND_CASH_EVENT = "ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
_M_TOTAL_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
_M_BS_SHORT_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_short_term_loans"
_M_BS_BORROWINGS_FROM_CENTRAL_BANKS = "ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks"
_M_BS_NON_CURRENT_LIABILITY_DUE_ONE_YEAR = "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year"
_M_BS_LONG_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_long_term_loans"
_M_BS_BOND_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_bond_payable"
_M_BS_MINORITY_INTEREST = "ricequant_cn_eq_stock_fin_bs_all_minority_interest"
_M_NET_PROFIT_TTM = "ricequant_cn_eq_stock_fin_is_all_net_profitTTM"
_M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_OPER_REVENUE_Q = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
_M_OPER_PROFIT_Q = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_CFO_Q = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
_M_NON_RECURRING_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
_M_TOTAL_PROFIT_TTM = "ricequant_cn_eq_stock_fin_is_all_total_profitTTM"
_M_FINANCIAL_EXPENSE_TTM = "ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM"
_M_FIXED_ASSET_DEPRECIATION = "ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation"
_M_INTANGIBLE_ASSET_AMORTIZATION = "ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization"
_M_DEFERRED_EXPENSE_AMORTIZATION = "ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization"
_M_INVENTORY = "ricequant_cn_eq_stock_fin_bs_all_inventory"
_M_ACCTS_RECEIVABLE = "ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable"
_M_FAST_NOTICE_NP = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"
_M_FAST_NOTICE_NP_GILD_FALLBACK = "gild_cn_eq_stock_forecast_object10_eprofitfloor"
_M_FAST_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
_M_FAST_EXPRESS_OR = "ricequant_cn_eq_stock_performance_event_operating_revenue"
_M_FAST_EXPRESS_OP = "ricequant_cn_eq_stock_performance_event_operating_profit"
_M_RQ_FORECAST_NP = _M_FAST_NOTICE_NP
_M_CON_NP = "gogoal_cn_eq_stock_consensus_by_year_con_np"
_M_CON_EPS = "gogoal_cn_eq_stock_consensus_by_year_con_eps"
_M_CON_OR = "gogoal_cn_eq_stock_consensus_by_year_con_or"
_M_CON_NA = "gogoal_cn_eq_stock_consensus_by_year_con_na"
_M_CON_PE = "gogoal_cn_eq_stock_consensus_by_year_con_pe"
_M_CON_PB = "gogoal_cn_eq_stock_consensus_by_year_con_pb"
_M_CON_PS = "gogoal_cn_eq_stock_consensus_by_year_con_ps"
_M_CON_ROE = "gogoal_cn_eq_stock_consensus_by_year_con_roe"
_M_CON_PEG = "gogoal_cn_eq_stock_consensus_by_year_con_peg"
_M_CON_EPS_ROLL = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll"
_M_CON_NPCGRATE_2Y = "gogoal_cn_eq_stock_consensus_by_year_con_npcgrate_2y"
_M_CON_NPGRATE_1W = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_1w"
_M_CON_NPGRATE_4W = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_4w"
_M_CON_NPGRATE_13W = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_13w"
_M_CON_NPGRATE_26W = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_26w"
_M_CON_NPGRATE_52W = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_52w"
_M_CON_NP_YOY = "gogoal_cn_eq_stock_consensus_by_year_con_np_yoy"
_M_CON_NP_TYPE = "gogoal_cn_eq_stock_consensus_by_year_con_np_type"
_M_CON_OR_YOY = "gogoal_cn_eq_stock_consensus_by_year_con_or_yoy"
_M_CON_OR_TYPE = "gogoal_cn_eq_stock_consensus_by_year_con_or_type"
_M_CON_EPS_TYPE = "gogoal_cn_eq_stock_consensus_by_year_con_eps_type"
_M_REPORT_ACTIVITY_PREFIX = "temp_gogoal_cn_eq_stock_report_activity_1d"
_M_PEPS_UP_RATIO_3M = "temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m"
_M_NORTH_SHARES = "ricequant_cn_eq_stock_connect_1d_shares_holding"
_M_NORTH_RATIO = "ricequant_cn_eq_stock_connect_1d_holding_ratio"

_CONSENSUS_MATRIX_BY_FIELD = {{
    "con_np": _M_CON_NP,
    "con_eps": _M_CON_EPS,
    "con_or": _M_CON_OR,
    "con_na": _M_CON_NA,
    "con_pe": _M_CON_PE,
    "con_pb": _M_CON_PB,
    "con_ps": _M_CON_PS,
    "con_roe": _M_CON_ROE,
    "con_peg": _M_CON_PEG,
    "con_npcgrate_2y": _M_CON_NPCGRATE_2Y,
    "con_npgrate_1w": _M_CON_NPGRATE_1W,
    "con_npgrate_4w": _M_CON_NPGRATE_4W,
    "con_npgrate_13w": _M_CON_NPGRATE_13W,
    "con_npgrate_26w": _M_CON_NPGRATE_26W,
    "con_npgrate_52w": _M_CON_NPGRATE_52W,
    "con_np_yoy": _M_CON_NP_YOY,
    "con_np_type": _M_CON_NP_TYPE,
    "con_or_yoy": _M_CON_OR_YOY,
    "con_or_type": _M_CON_OR_TYPE,
    "con_eps_type": _M_CON_EPS_TYPE,
}}

_FAST_FIELD = "__whf_fast_merged__"
# FAST 源遵循 RQ 优先：正式财报、快报与预告默认用 RQ。
# 仅 RQ-only 未过对应 smoke 门槛的因子单独声明 Gild fallback 源。
_FAST_SOURCE_FIELDS = {{
    "notice_np": (_M_NP_PARENT_Q, _M_FAST_EXPRESS_NP, _M_FAST_NOTICE_NP),
    "notice_np_gild_fallback": (_M_NP_PARENT_Q, _M_FAST_EXPRESS_NP, _M_FAST_NOTICE_NP_GILD_FALLBACK),
    "notice_np_formal_priority_gild_fallback": (_M_FAST_NOTICE_NP_GILD_FALLBACK, _M_FAST_EXPRESS_NP, _M_NP_PARENT_Q),
    "express_np": (_M_NP_PARENT_Q, _M_FAST_EXPRESS_NP),
    "express_or": (_M_OPER_REVENUE_Q, _M_FAST_EXPRESS_OR),
    "express_op": (_M_OPER_PROFIT_Q, _M_FAST_EXPRESS_OP),
}}
_INDEX_000905_CANDIDATES = ("000905.XSHG", "000905.SH")
_JOR_EVENT_FIELDS = (_M_NP_PARENT_Q, _M_FAST_EXPRESS_NP, _M_RQ_FORECAST_NP)


_WHF_POST_PROCESSING = (
    PostProcess("n_raw", "identity", {{}}, index=10),
    PostProcess("n_close_nn", "mad_zscore", {{"source": "n_raw"}}, index=20),
    PostProcess(
        "market_neutralized",
        "neutralize",
        {{
            "field": _M_MARKET_CAP,
            "method": "ols_residual",
            "standardize_field": "mad_zscore",
            "fit_intercept": False,
            "min_count": 2,
            "source": "n_close_nn",
        }},
        index=30,
    ),
    PostProcess(
        "n_close",
        "industry_group_zscore",
        {{"field": _M_INDUSTRY_SW1, "source": "market_neutralized", "ddof": 1}},
        index=40,
    ),
    PostProcess("pct_nn", "standardize", {{"method": "rank_pct", "source": "n_close_nn"}}, index=50),
    PostProcess("pct", "standardize", {{"method": "rank_pct", "source": "n_close"}}, index=60),
)


_FACTOR_SPECS = {specs_literal}


def _finite(out: pd.Series) -> pd.Series:
    values = pd.to_numeric(out, errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
    values[~np.isfinite(values)] = np.nan
    return pd.Series(values, index=out.index, dtype="float64")


def _min_count_mask(frame: pd.DataFrame, window: int) -> pd.Series:
    return frame.notna().sum(axis=0) >= (float(window) * 0.5)


def _returns_pct(close: pd.DataFrame, window: int) -> pd.DataFrame:
    return close.pct_change(fill_method=None).tail(window) * 100.0


def _raw_returns_pct(data: dict[str, pd.DataFrame], window: int) -> pd.DataFrame:
    close = data[_M_CLOSE_RAW].tail(window)
    prev_close = data[_M_PRE_CLOSE].reindex(close.index).tail(window)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (close / prev_close - 1.0) * 100.0


def _rvol_returns_pct(data: dict[str, pd.DataFrame], window: int) -> pd.DataFrame:
    current_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1])
    if current_date >= pd.Timestamp("2018-01-01") and _M_CLOSE in data:
        return _returns_pct(data[_M_CLOSE], window)
    return _raw_returns_pct(data, window)


def _valid_price_mask(data: dict[str, pd.DataFrame], index: pd.Index) -> pd.DataFrame | None:
    if _M_CLOSE_RAW not in data or _M_VOLUME not in data:
        return None
    close = data[_M_CLOSE_RAW].reindex(index)
    volume = data[_M_VOLUME].reindex(index)
    return close.notna() & volume.notna() & volume.ne(0)


def _calc_mom(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    r = _returns_pct(data[_M_CLOSE], window)
    with np.errstate(invalid="ignore"):
        out = pd.Series(np.nanprod(r.to_numpy(dtype="float64") / 100.0 + 1.0, axis=0) - 1.0, index=r.columns)
    out[~_min_count_mask(r, window)] = np.nan
    return _finite(out)


def _calc_rvol(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    r = _rvol_returns_pct(data, window)
    valid = _valid_price_mask(data, r.index)
    out = pd.Series(np.nanstd(r.to_numpy(dtype="float64"), axis=0), index=r.columns)
    if valid is not None:
        out[valid.sum(axis=0) < float(window) * 0.5] = np.nan
    else:
        out[~_min_count_mask(r, window)] = np.nan
    return _finite(out)


def _calc_tamnt(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    amount = data[_M_AMOUNT].tail(window)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.log(amount.mean(axis=0, skipna=True))
    out[~_min_count_mask(amount, window)] = np.nan
    return _finite(out)


def _turnover_mean(data: dict[str, pd.DataFrame], window: int, *, apply_valid: bool = False) -> pd.Series:
    turnover = data[_M_TURNOVER].tail(window) / 10000.0
    if apply_valid:
        valid = _valid_price_mask(data, turnover.index)
        if valid is not None:
            turnover = turnover.where(valid)
    out = turnover.mean(axis=0, skipna=True)
    out[~_min_count_mask(turnover, window)] = np.nan
    return _finite(out)


def _calc_turnover(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    return _turnover_mean(data, window, apply_valid=True)


def _calc_turnover_dif(data: dict[str, pd.DataFrame], window_1: int, window_2: int) -> pd.Series:
    return _finite(
        _turnover_mean(data, window_1, apply_valid=True)
        - _turnover_mean(data, window_2, apply_valid=True)
    )


def _calc_turnover_div(data: dict[str, pd.DataFrame], window_1: int, window_2: int) -> pd.Series:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (
            _turnover_mean(data, window_1, apply_valid=True)
            / _turnover_mean(data, window_2, apply_valid=True)
        )
    return _finite(out)


def _ols_resid_no_const(y: pd.Series, x: pd.Series) -> pd.Series:
    out = pd.Series(np.nan, index=y.index, dtype="float64")
    mask = y.notna() & x.notna() & np.isfinite(y) & np.isfinite(x)
    if int(mask.sum()) < 3:
        return out
    xx = x.loc[mask].to_numpy(dtype="float64")
    yy = y.loc[mask].to_numpy(dtype="float64")
    denom = float((xx * xx).sum())
    if denom <= 0.0:
        return out
    beta = float((xx * yy).sum() / denom)
    out.loc[mask] = yy - beta * xx
    return _finite(out)


def _calc_turnover_plus(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    turnover = data[_M_TURNOVER].tail(window)
    turnover_mean = turnover.mean(axis=0, skipna=True)
    turnover_std = turnover.std(axis=0, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        mkt_cap = np.log(data[_M_MARKET_CAP].iloc[-1])
    mkt_cap = _finite(mkt_cap)
    common = turnover_mean.index.intersection(turnover_std.index).intersection(mkt_cap.index)
    turn22 = _ols_resid_no_const(_finite(turnover_mean.loc[common]), mkt_cap.loc[common])
    std = _ols_resid_no_const(_finite(turnover_std.loc[common]), mkt_cap.loc[common])
    score1 = std.rank()
    out = pd.Series(np.nan, index=data[_M_TURNOVER].columns, dtype="float64")
    valid = std.dropna()
    if valid.empty:
        return out
    median = float(valid.median())
    low = std < median
    score2_low = turn22.loc[low[low].index].rank(ascending=False)
    score2_high = turn22.loc[low[~low].index].rank(ascending=True)
    total = pd.Series(np.nan, index=common, dtype="float64")
    total.loc[score2_low.index] = score1.loc[score2_low.index] + score2_low
    total.loc[score2_high.index] = score1.loc[score2_high.index] + score2_high
    with np.errstate(divide="ignore", invalid="ignore"):
        total = (total - total.mean()) / total.std()
    out.loc[total.index.intersection(out.index)] = total.loc[total.index.intersection(out.index)]
    return _finite(out)


def _calc_adj_turnover(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    turnover = _turnover_mean(data, window)
    fvalue = _calc_cvalue(data)
    with np.errstate(divide="ignore", invalid="ignore"):
        y = np.log(turnover)
        x = np.log(fvalue)
    y = y.replace([np.inf, -np.inf], np.nan)
    x = x.replace([np.inf, -np.inf], np.nan)
    mask = ~(y.isna() | x.isna())
    out = pd.Series(np.nan, index=turnover.index, dtype="float64")
    if int(mask.sum()) < 2:
        return out
    xm = x[mask]
    ym = y[mask]
    x_centered = xm - xm.mean()
    denom = float((x_centered ** 2).sum())
    if denom <= 0.0:
        return out
    beta = float((x_centered * (ym - ym.mean())).sum() / denom)
    alpha = float(ym.mean() - beta * xm.mean())
    out[mask] = ym - (alpha + beta * xm)
    return _finite(out)


def _factor_leg(ret_zero: np.ndarray, size: np.ndarray, signal: np.ndarray) -> np.ndarray:
    valid = ~np.isnan(signal)
    if int(valid.sum()) < 3:
        return np.full(ret_zero.shape[0], np.nan)
    signal_valid = signal[valid]
    size_valid = size[valid]
    ret_valid = ret_zero[:, valid]
    high_cut = np.sort(signal_valid)[int(len(signal_valid) * (2.0 / 3.0))]
    low_cut = np.sort(signal_valid)[int(len(signal_valid) * (1.0 / 3.0))]
    high = signal_valid > high_cut
    low = signal_valid < low_cut
    if not high.any() or not low.any():
        return np.full(ret_zero.shape[0], np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        high_w = size_valid[high] / np.nansum(size_valid[high])
        low_w = size_valid[low] / np.nansum(size_valid[low])
    high_w = np.nan_to_num(high_w, nan=0.0, posinf=0.0, neginf=0.0)
    low_w = np.nan_to_num(low_w, nan=0.0, posinf=0.0, neginf=0.0)
    return ret_valid[:, low] @ low_w - ret_valid[:, high] @ high_w


def _calc_ivol_ivr(data: dict[str, pd.DataFrame], window: int, output: str, return_mode: str = "adj_pct_change") -> pd.Series:
    if return_mode == "raw_close_prev_close":
        close = data[_M_CLOSE_RAW].tail(window)
        prev_close = data[_M_PRE_CLOSE].reindex(close.index).tail(window)
        ret = (close / prev_close - 1.0) * 100.0
    else:
        ret = _returns_pct(data[_M_CLOSE], window)
    volume = data[_M_VOLUME].reindex(ret.index)
    ret = ret.where(volume != 0)
    cols = ret.columns
    ret_np = ret.to_numpy(dtype="float64")
    ret_zero = np.where(np.isnan(ret_np), 0.0, ret_np)
    size = _calc_cvalue(data).reindex(cols).to_numpy(dtype="float64")
    bp = _calc_value_ratio(data, _M_EQUITY_PARENT).reindex(cols).to_numpy(dtype="float64")
    size_w = np.nan_to_num(size, nan=0.0, posinf=0.0, neginf=0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        size_w = size_w / np.nansum(size_w)
    size_w = np.nan_to_num(size_w, nan=0.0, posinf=0.0, neginf=0.0)
    mkt = ret_zero @ size_w
    smb = _factor_leg(ret_zero, size, size)
    hml = _factor_leg(ret_zero, size, bp)
    x = np.column_stack([mkt, smb, hml])
    values = []
    for pos in range(ret_np.shape[1]):
        y = ret_np[:, pos]
        missing = np.isnan(y)
        if missing.sum() >= len(y) * 0.5:
            values.append(np.nan)
            continue
        mask = ~missing & np.isfinite(x).all(axis=1)
        if int(mask.sum()) <= 4:
            values.append(np.nan)
            continue
        yy = y[mask]
        xx = x[mask]
        if float(np.nanstd(yy)) == 0.0:
            values.append(np.nan)
            continue
        design = np.column_stack([np.ones(len(xx)), xx])
        beta, *_ = np.linalg.lstsq(design, yy, rcond=None)
        resid = yy - design @ beta
        if output == "ivol":
            values.append(float(np.nanstd(resid) * (243 ** 0.5)))
        else:
            ss_res = float(np.sum(resid ** 2))
            ss_tot = float(np.sum((yy - yy.mean()) ** 2))
            if ss_tot <= 0.0 or len(yy) <= 4:
                values.append(np.nan)
            else:
                r2 = 1.0 - ss_res / ss_tot
                r2_adj = 1.0 - (1.0 - r2) * ((len(yy) - 1.0) / (len(yy) - 4.0))
                values.append(1.0 - r2_adj)
    return _finite(pd.Series(values, index=cols, dtype="float64"))


def _price_range_inputs(
    data: dict[str, pd.DataFrame],
    window: int,
    *,
    raw_prev_close: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if raw_prev_close:
        close = data[_M_CLOSE_RAW].tail(window)
        high = data[_M_HIGH_RAW].reindex(close.index)
        low = data[_M_LOW_RAW].reindex(close.index)
        pre_close = data[_M_PRE_CLOSE].reindex(close.index)
        with np.errstate(divide="ignore", invalid="ignore"):
            ret = close / pre_close - 1.0
    else:
        ret = data[_M_CLOSE].pct_change(fill_method=None).tail(window)
        close = data[_M_CLOSE_RAW].reindex(ret.index)
        high = data[_M_HIGH_RAW].reindex(ret.index)
        low = data[_M_LOW_RAW].reindex(ret.index)
        pre_close = close / (1.0 + ret)
    return high, low, pre_close, ret


def _calc_atr(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    high, low, pre_close, _ret = _price_range_inputs(data, window, raw_prev_close=True)
    t_max = pd.DataFrame(np.maximum(high.to_numpy(dtype="float64"), pre_close.to_numpy(dtype="float64")), index=high.index, columns=high.columns)
    t_min = pd.DataFrame(np.minimum(low.to_numpy(dtype="float64"), pre_close.to_numpy(dtype="float64")), index=low.index, columns=low.columns)
    tr = (t_max - t_min) / pre_close
    valid = _valid_price_mask(data, tr.index)
    if valid is not None:
        tr = tr.where(valid)
    out = tr.mean(axis=0, skipna=True)
    out[~_min_count_mask(tr, window)] = np.nan
    return _finite(out)


def _calc_illiq(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    high, low, pre_close, _ret = _price_range_inputs(data, window, raw_prev_close=False)
    amount_legacy_unit = data[_M_AMOUNT].reindex(high.index) / 1000.0
    illiq = ((high - low).abs() / pre_close) / amount_legacy_unit
    out = illiq.mean(axis=0, skipna=True) * 1e5 / 2.0
    out[~_min_count_mask(illiq, window)] = np.nan
    return _finite(out)


def _calc_vta(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    high, low, _pre_close, _ret = _price_range_inputs(data, window, raw_prev_close=False)
    amount_legacy_unit = data[_M_AMOUNT].reindex(high.index) / 1000.0
    vta = (high - low) / amount_legacy_unit
    out = vta.mean(axis=0, skipna=True) * 1e5
    out[~_min_count_mask(vta, window)] = np.nan
    return _finite(out)


def _calc_to_ret(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    r = _raw_returns_pct(data, window)
    turnover = (data[_M_TURNOVER].reindex(r.index) / 10000.0)
    prod = turnover * r
    valid = _valid_price_mask(data, prod.index)
    if valid is not None:
        prod = prod.where(valid)
    out = prod.sum(axis=0, skipna=True)
    out[~_min_count_mask(prod, window)] = np.nan
    return _finite(out)


def _calc_apb_ma(data: dict[str, pd.DataFrame], window_1: int, window_2: int) -> pd.Series:
    total_window = window_1 + window_2 - 1
    price = (
        data[_M_HIGH_RAW].tail(total_window)
        + data[_M_LOW_RAW].tail(total_window)
        + data[_M_CLOSE_RAW].tail(total_window)
    ) / 3.0
    volume = data[_M_VOLUME].reindex(price.index)
    vals = []
    for pos in range(window_1 - 1, len(price)):
        vw = price.iloc[pos - window_1 + 1 : pos + 1]
        vo = volume.iloc[pos - window_1 + 1 : pos + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            apb = np.log(vw.mean(axis=0, skipna=True) * vo.mean(axis=0, skipna=True) / (vo * vw).sum(axis=0, skipna=True))
        vals.append(_finite(apb))
    if not vals:
        return pd.Series(np.nan, index=vwap.columns, dtype="float64")
    return _finite(pd.concat(vals, axis=1).mean(axis=1, skipna=True))


def _calc_chips(data: dict[str, pd.DataFrame], window: int, output: str) -> pd.Series:
    total_window = window + 1
    volume = data[_M_VOLUME].tail(total_window)
    amount = data[_M_AMOUNT].reindex(volume.index)
    turnover = (data[_M_TURNOVER].reindex(volume.index) / 100.0).fillna(0.0)
    avg_price = (amount / volume.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)

    with np.errstate(divide="ignore", invalid="ignore"):
        rc_return = (avg_price.iloc[-1] - avg_price) / avg_price.iloc[-1].replace(0.0, np.nan)
    rc_return = rc_return.replace([np.inf, -np.inf], np.nan)

    temp = 1.0 - np.flip(turnover.to_numpy(dtype="float64"), axis=0).copy()
    temp[temp < 0.0] = 0.0
    with np.errstate(divide="ignore", invalid="ignore"):
        adj_turnover_np = turnover.to_numpy(dtype="float64") * np.flip(np.cumprod(temp, axis=0) / temp, axis=0)
    adj_turnover = pd.DataFrame(adj_turnover_np, index=turnover.index, columns=turnover.columns).replace([np.inf, -np.inf], np.nan)

    rc = rc_return.iloc[:-1]
    adj = adj_turnover.iloc[:-1]
    n_days = len(volume)
    n = ((~rc.isna()) & (adj != 0.0)).sum(axis=0)
    n2 = ((~rc.iloc[30:].isna()) & (adj.iloc[30:] != 0.0)).sum(axis=0)
    valid_stock = (n2 >= 15) & (n >= 2.0 / 3.0 * (n_days - 1))
    denom = adj.sum(axis=0, skipna=True)

    arc = (adj * rc).sum(axis=0, skipna=True) / denom
    vrc = (n_days - 1) * (adj * (rc - arc) ** 2).sum(axis=0, skipna=True) / ((n_days - 2) * denom)
    src = (n_days - 1) * (adj * (rc - arc) ** 3).sum(axis=0, skipna=True) / ((n_days - 2) * (vrc ** 1.5) * denom)
    krc = (n_days - 1) * (adj * (rc - arc) ** 4).sum(axis=0, skipna=True) / ((n_days - 2) * (vrc ** 2) * denom)

    outputs = {{"ARC": arc, "VRC": vrc, "SRC": src, "KRC": krc}}
    out = outputs[output].copy()
    out[~valid_stock] = np.nan
    return _finite(out)


def _calc_tvalue(data: dict[str, pd.DataFrame]) -> pd.Series:
    return _finite(data[_M_CLOSE_RAW].iloc[-1] * data[_M_SHARES_TOTAL].iloc[-1])


def _calc_cvalue(data: dict[str, pd.DataFrame]) -> pd.Series:
    return _finite(data[_M_CLOSE_RAW].iloc[-1] * data[_M_SHARES_CIRC_A].iloc[-1])


def _calc_ev_debt_no_cash(data: dict[str, pd.DataFrame]) -> pd.Series:
    ev = _calc_tvalue(data)
    for field in (
        _M_BS_SHORT_TERM_LOANS,
        _M_BS_BORROWINGS_FROM_CENTRAL_BANKS,
        _M_BS_NON_CURRENT_LIABILITY_DUE_ONE_YEAR,
        _M_BS_LONG_TERM_LOANS,
        _M_BS_BOND_PAYABLE,
        _M_BS_MINORITY_INTEREST,
    ):
        latest, _ = _nth_latest_by_column(data[field], 0)
        ev = ev.add(latest.reindex(ev.index).fillna(0.0), fill_value=0.0)
    return _finite(ev)


def _calc_log_value(data: dict[str, pd.DataFrame], base: str) -> pd.Series:
    value = _calc_tvalue(data) if base == "tvalue" else _calc_cvalue(data)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(np.log(value))


def _calc_value_ratio(data: dict[str, pd.DataFrame], numerator_field: str) -> pd.Series:
    numerator = data[numerator_field].iloc[-1]
    denominator = _calc_tvalue(data)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denominator)


def _calc_dp_ttm(data: dict[str, pd.DataFrame]) -> pd.Series:
    close = data[_M_CLOSE_RAW].iloc[-1]
    events = data[_M_DIVIDEND_CASH_EVENT]
    if events.empty or not isinstance(events.index, pd.MultiIndex):
        return pd.Series(0.0, index=close.index, dtype="float64")
    current_date = pd.Timestamp(close.name)
    biz_dates = pd.to_datetime(events.index.get_level_values("biz_date"))
    start_date = current_date - pd.Timedelta(days=365)
    visible = events.loc[(biz_dates >= start_date) & (biz_dates <= current_date)]
    if visible.empty:
        cash_per_share = pd.Series(0.0, index=close.index, dtype="float64")
    else:
        cash_per_share = visible.sum(axis=0, skipna=True).reindex(close.index).fillna(0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(cash_per_share / close)


def _calc_ebitda(data: dict[str, pd.DataFrame]) -> pd.Series:
    total_profit = data[_M_TOTAL_PROFIT_TTM].iloc[-1]
    ebit = _finite(total_profit + data[_M_FINANCIAL_EXPENSE_TTM].iloc[-1].fillna(0.0))
    ebit[total_profit <= 0.0] = np.nan
    out = _finite(
        ebit
        + _calc_ttm_from_cumulative(data, _M_FIXED_ASSET_DEPRECIATION).fillna(0.0)
        + _calc_ttm_from_cumulative(data, _M_INTANGIBLE_ASSET_AMORTIZATION).fillna(0.0)
        + _calc_ttm_from_cumulative(data, _M_DEFERRED_EXPENSE_AMORTIZATION).fillna(0.0)
    )
    out[out == 0.0] = np.nan
    return out


def _nth_latest_by_column(frame: pd.DataFrame, n: int = 0) -> tuple[pd.Series, pd.Series]:
    if isinstance(frame.index, pd.MultiIndex) and frame.index.nlevels == 2:
        frame = _last_visible_by_biz(frame)
    values = {{}}
    dates = {{}}
    for col in frame.columns:
        series = pd.to_numeric(frame[col], errors="coerce").dropna()
        if len(series) > n:
            values[col] = float(series.iloc[-1 - n])
            dates[col] = pd.Timestamp(series.index[-1 - n])
        else:
            values[col] = np.nan
            dates[col] = pd.NaT
    return pd.Series(values, dtype="float64"), pd.Series(dates)


def _last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        return frame.apply(pd.to_numeric, errors="coerce").astype("float64")
    cached = frame.attrs.get("_whf_last_visible_by_biz")
    if cached is not None:
        return cached
    numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index(kind="mergesort")
    filled = numeric.groupby(level="biz_date", sort=True).ffill()
    last = filled.groupby(level="biz_date", sort=True).tail(1)
    if last.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    out = last.copy()
    out.index = pd.DatetimeIndex(out.index.get_level_values("biz_date"))
    out = out.sort_index()
    frame.attrs["_whf_last_visible_by_biz"] = out
    return out


def _concat_fast_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    valid = [frame for frame in frames if frame is not None and not frame.empty]
    if not valid:
        return pd.DataFrame(dtype="float64")
    columns: list[str] = []
    seen: set[str] = set()
    normalized: list[pd.DataFrame] = []
    for frame in valid:
        for column in frame.columns:
            if column not in seen:
                columns.append(column)
                seen.add(column)
        numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64")
        numeric = numeric.dropna(axis=1, how="all")
        if not numeric.empty:
            normalized.append(numeric)
    if not normalized:
        return pd.DataFrame(columns=columns, dtype="float64")
    return pd.concat(normalized, axis=0).sort_index(kind="mergesort").reindex(columns=columns)


def _filter_fast_ann_lag(frame: pd.DataFrame, bar_date: pd.Timestamp | None, lag_days: int) -> pd.DataFrame:
    if lag_days <= 0 or bar_date is None or frame.empty:
        return frame
    if not isinstance(frame.index, pd.MultiIndex) or "ann_date" not in frame.index.names:
        return frame
    cutoff = pd.Timestamp(bar_date).normalize() - pd.Timedelta(days=lag_days)
    ann = pd.to_datetime(frame.index.get_level_values("ann_date"), errors="coerce")
    return frame.loc[ann <= cutoff]


def _fast_source_frame(
    data: dict[str, pd.DataFrame],
    source: str,
    *,
    bar_date: pd.Timestamp | None = None,
    source_lag_days: int = 0,
) -> pd.DataFrame:
    fields = _FAST_SOURCE_FIELDS[source]
    return _last_visible_by_biz(
        _concat_fast_frames(
            *(
                _filter_fast_ann_lag(data[field], bar_date, source_lag_days)
                for field in fields
                if field in data
            )
        )
    )


def _fast_data(
    data: dict[str, pd.DataFrame],
    source: str,
    *,
    bar_date: pd.Timestamp | None = None,
    source_lag_days: int = 0,
) -> dict[str, pd.DataFrame]:
    return {{_FAST_FIELD: _fast_source_frame(data, source, bar_date=bar_date, source_lag_days=source_lag_days)}}


def _consensus_base_year(bar_date: pd.Timestamp) -> int:
    return bar_date.year - 1 if (bar_date.month, bar_date.day) >= (5, 1) else bar_date.year - 2


def _consensus_pick(frame: pd.DataFrame, bar_date: pd.Timestamp, q: int) -> pd.Series:
    by_year = _last_visible_by_biz(frame)
    target = pd.Timestamp(f"{{_consensus_base_year(bar_date) + q}}-12-31")
    if target in by_year.index:
        return _finite(by_year.loc[target])
    return pd.Series(np.nan, index=by_year.columns, dtype="float64")


def _consensus_pick_asof(frame: pd.DataFrame, bar_date: pd.Timestamp, q: int) -> pd.Series:
    if isinstance(frame.index, pd.MultiIndex) and "ann_date" in frame.index.names:
        visible = frame.loc[frame.index.get_level_values("ann_date") <= bar_date]
        return _consensus_pick(visible, bar_date, q)
    return _consensus_pick(frame.loc[:bar_date], bar_date, q)


def _consensus_pick_panel(frame: pd.DataFrame, dates: pd.DatetimeIndex, q: int) -> pd.DataFrame:
    out = pd.DataFrame(np.nan, index=dates, columns=frame.columns, dtype="float64")
    if frame.empty or len(dates) == 0:
        return out
    if not isinstance(frame.index, pd.MultiIndex) or "biz_date" not in frame.index.names:
        hist = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index()
        aligned = hist.reindex(hist.index.union(dates)).sort_index().ffill().reindex(dates)
        return aligned.reindex(columns=frame.columns)
    target_by_date = pd.Series(
        [pd.Timestamp(f"{{_consensus_base_year(pd.Timestamp(d)) + q}}-12-31") for d in dates],
        index=dates,
    )
    numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index()
    for target, target_dates in target_by_date.groupby(target_by_date).groups.items():
        if target not in numeric.index.get_level_values("biz_date"):
            continue
        hist = numeric.xs(target, level="biz_date")
        hist = hist.reindex(hist.index.union(target_dates)).sort_index().ffill().reindex(target_dates)
        out.loc[target_dates] = hist.reindex(columns=out.columns)
    return out


def _calc_pnpg_yoy(data: dict[str, pd.DataFrame], next_year: bool) -> pd.Series:
    bar_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1])
    type_q1 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 1)
    type_q2 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 2)
    flag1 = type_q1.eq(1.0)
    flag2 = type_q1.eq(0.0) & type_q2.eq(1.0)
    first_q = 2 if next_year else 1
    second_q = 3 if next_year else 2
    value_q1 = _consensus_pick(data[_M_CON_NP_YOY], bar_date, first_q)
    value_q2 = _consensus_pick(data[_M_CON_NP_YOY], bar_date, second_q)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    out.loc[flag1[flag1].index.intersection(out.index)] = value_q1.loc[flag1[flag1].index.intersection(value_q1.index)]
    out.loc[flag2[flag2].index.intersection(out.index)] = value_q2.loc[flag2[flag2].index.intersection(value_q2.index)]
    return _finite(out)


def _calc_consensus_select(
    data: dict[str, pd.DataFrame],
    value_field: str,
    type_field: str,
    multiplier: float = 1.0,
    inverse: bool = False,
) -> pd.Series:
    bar_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1])
    value_matrix = _CONSENSUS_MATRIX_BY_FIELD[value_field]
    type_matrix = _CONSENSUS_MATRIX_BY_FIELD[type_field]
    type_q1 = _consensus_pick(data[type_matrix], bar_date, 1)
    type_q2 = _consensus_pick(data[type_matrix], bar_date, 2)
    flag1 = type_q1.eq(1.0)
    flag2 = type_q1.eq(0.0) & type_q2.eq(1.0)
    value_q1 = _consensus_pick(data[value_matrix], bar_date, 1)
    value_q2 = _consensus_pick(data[value_matrix], bar_date, 2)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    idx1 = flag1[flag1].index.intersection(out.index).intersection(value_q1.index)
    idx2 = flag2[flag2].index.intersection(out.index).intersection(value_q2.index)
    out.loc[idx1] = value_q1.loc[idx1] * multiplier
    out.loc[idx2] = value_q2.loc[idx2] * multiplier
    if inverse:
        with np.errstate(divide="ignore", invalid="ignore"):
            out = 1.0 / out.replace(0.0, np.nan)
    return _finite(out)


def _calc_pegp_1y(data: dict[str, pd.DataFrame]) -> pd.Series:
    bar_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1])
    type_q1 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 1)
    type_q2 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 2)
    pe_q1 = _consensus_pick(data[_M_CON_PE], bar_date, 1)
    pe_q2 = _consensus_pick(data[_M_CON_PE], bar_date, 2)
    yoy_q2 = _consensus_pick(data[_M_CON_NP_YOY], bar_date, 2)
    yoy_q3 = _consensus_pick(data[_M_CON_NP_YOY], bar_date, 3)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    flag1 = type_q1.eq(1.0) & pe_q1.gt(0.0) & yoy_q2.gt(0.0)
    flag2 = type_q1.eq(0.0) & type_q2.eq(1.0) & pe_q2.gt(0.0) & yoy_q3.gt(0.0)
    idx1 = flag1[flag1].index.intersection(out.index)
    idx2 = flag2[flag2].index.intersection(out.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out.loc[idx1] = yoy_q2.loc[idx1] / (pe_q1.loc[idx1] * 0.01)
        out.loc[idx2] = yoy_q3.loc[idx2] / (pe_q2.loc[idx2] * 0.01)
    return _finite(out)


def _calc_pegp2_1y(data: dict[str, pd.DataFrame]) -> pd.Series:
    ep = _calc_value_ratio(data, _M_NP_PARENT_TTM)
    growth = _calc_pnpg_yoy(data, next_year=True)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    mask = ep.gt(0.0) & growth.gt(0.0)
    out.loc[mask[mask].index.intersection(out.index)] = ep.loc[mask[mask].index.intersection(ep.index)] * growth.loc[mask[mask].index.intersection(growth.index)] / 0.01
    return _finite(out)


def _calc_pegp2_2y(data: dict[str, pd.DataFrame]) -> pd.Series:
    ep = _calc_value_ratio(data, _M_NP_PARENT_TTM)
    cag = _calc_consensus_select(data, "con_npcgrate_2y", "con_np_type")
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    mask = ep.gt(0.0) & cag.gt(0.0)
    idx = mask[mask].index.intersection(out.index).intersection(ep.index).intersection(cag.index)
    out.loc[idx] = ep.loc[idx] * cag.loc[idx]
    return _finite(out)


def _calc_pegp3_1y(data: dict[str, pd.DataFrame]) -> pd.Series:
    bar_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1])
    type_q1 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 1)
    type_q2 = _consensus_pick(data[_M_CON_NP_TYPE], bar_date, 2)
    pni_q1 = _consensus_pick(data[_M_CON_NP], bar_date, 1)
    pni_q2 = _consensus_pick(data[_M_CON_NP], bar_date, 2)
    pni_q3 = _consensus_pick(data[_M_CON_NP], bar_date, 3)
    tvalue = _calc_tvalue(data)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    delta1 = pni_q2 - pni_q1
    delta2 = pni_q3 - pni_q2
    flag1 = type_q1.eq(1.0) & delta1.ne(0.0) & tvalue.gt(0.0)
    flag2 = type_q1.eq(0.0) & type_q2.eq(1.0) & delta2.ne(0.0) & tvalue.gt(0.0)
    idx1 = flag1[flag1].index.intersection(out.index).intersection(delta1.index).intersection(tvalue.index)
    idx2 = flag2[flag2].index.intersection(out.index).intersection(delta2.index).intersection(tvalue.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out.loc[idx1] = delta1.loc[idx1] * 1_000_000.0 / tvalue.loc[idx1]
        out.loc[idx2] = delta2.loc[idx2] * 1_000_000.0 / tvalue.loc[idx2]
    return _finite(out)


def _calc_pegp3_2y(data: dict[str, pd.DataFrame]) -> pd.Series:
    pnp = _calc_consensus_select(data, "con_np", "con_np_type", multiplier=10000.0)
    cag = _calc_consensus_select(data, "con_npcgrate_2y", "con_np_type")
    tvalue = _calc_tvalue(data)
    out = pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
    mask = pnp.gt(0.0) & cag.gt(0.0) & tvalue.gt(0.0)
    idx = mask[mask].index.intersection(out.index).intersection(pnp.index).intersection(cag.index).intersection(tvalue.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out.loc[idx] = pnp.loc[idx] * cag.loc[idx] / tvalue.loc[idx]
    return _finite(out)


def _calc_pep_roll_zscore(data: dict[str, pd.DataFrame], window: int, step: int) -> pd.Series:
    close = data[_M_CLOSE_RAW].tail(window).copy()
    original_index = close.index
    dates = pd.DatetimeIndex(pd.to_datetime(original_index)).normalize()
    close.index = dates
    shares = data[_M_SHARES_TOTAL].reindex(original_index).copy()
    shares.index = dates
    if close.empty:
        return pd.Series(np.nan, index=close.columns, dtype="float64")
    pnp1 = _consensus_pick_panel(data[_M_CON_NP], dates, 1)
    pnp2 = _consensus_pick_panel(data[_M_CON_NP], dates, 2)
    pnp3 = _consensus_pick_panel(data[_M_CON_NP], dates, 3)
    tvalue_wan = (close * shares) / 10000.0
    month = pd.Series(dates.month, index=dates, dtype="float64")
    year = pd.Series(dates.year, index=dates, dtype="int64")
    year1 = pd.Series([_consensus_base_year(pd.Timestamp(d)) + 1 for d in dates], index=dates)
    w1 = ((12.0 - month + 1.0) / 12.0).to_numpy()[:, None]
    w2 = ((month - 1.0) / 12.0).to_numpy()[:, None]
    current_year_roll = (pnp1 * w1 + pnp2 * w2) / tvalue_wan
    previous_year_roll = (pnp2 * w1 + pnp3 * w2) / tvalue_wan
    roll = previous_year_roll.copy()
    current_mask = year.eq(year1).to_numpy()
    roll.iloc[current_mask, :] = current_year_roll.iloc[current_mask, :]
    roll = roll.reindex(columns=close.columns)
    sampled = roll.iloc[::-step]
    mean = sampled.mean(axis=0, skipna=True)
    std = sampled.std(axis=0, ddof=0, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (sampled.iloc[0] - mean) / std
    return _finite(out)


def _report_activity_matrix(kind: str, window: int) -> str:
    return f"{{_M_REPORT_ACTIVITY_PREFIX}}_{{kind}}_{{window}}d"


def _calc_report_activity(data: dict[str, pd.DataFrame], kind: str, window: int) -> pd.Series:
    return _finite(data[_report_activity_matrix(kind, window)].iloc[-1])


def _calc_peps_up_ratio_3m(data: dict[str, pd.DataFrame]) -> pd.Series:
    return _finite(data[_M_PEPS_UP_RATIO_3M].iloc[-1])


def _north_shares(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return data[_M_NORTH_SHARES].apply(pd.to_numeric, errors="coerce").fillna(0.0)


def _north_ratio(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return data[_M_NORTH_RATIO].apply(pd.to_numeric, errors="coerce").fillna(0.0)


def _north_dv(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    shares = _north_shares(data)
    return shares.diff().iloc[-20:].fillna(0.0)


def _calc_north(data: dict[str, pd.DataFrame], mode: str) -> pd.Series:
    if mode == "holdper":
        return _finite(_north_ratio(data).iloc[-1])
    if mode == "mholdper":
        return _finite(_north_ratio(data).tail(20).mean(axis=0))
    if mode == "hold":
        shares = _north_shares(data)
        out = shares.iloc[-1] * data[_M_CLOSE_RAW].iloc[-1]
        return _finite(out.fillna(0.0))
    if mode == "mhold":
        shares = _north_shares(data).tail(20)
        close = data[_M_CLOSE_RAW].reindex(shares.index)
        return _finite((shares * close).mean(axis=0).fillna(0.0))
    if mode == "dholdper":
        ratio = _north_ratio(data).tail(20)
        return _finite(ratio.iloc[-1] - ratio.iloc[0])
    if mode == "dif_volume":
        return _finite(_north_shares(data).diff().iloc[-1].fillna(0.0))
    dv = _north_dv(data)
    shares = _north_shares(data).tail(20)
    shares_mean = shares.mean(axis=0)
    if mode == "dv2hold":
        with np.errstate(divide="ignore", invalid="ignore"):
            out = dv.tail(5).mean(axis=0) / shares_mean
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    if mode == "dv2dv_std":
        with np.errstate(divide="ignore", invalid="ignore"):
            out = dv.mean(axis=0) / dv.std(axis=0, ddof=0)
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    abs_mean = dv.abs().mean(axis=0)
    if mode == "dv2absdv":
        with np.errstate(divide="ignore", invalid="ignore"):
            out = dv.tail(5).mean(axis=0) / abs_mean
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    if mode == "dv2hold_maxcp":
        close = data[_M_CLOSE_RAW].reindex(dv.index)
        close_flag = close.ge(close.quantile(0.85, axis=0), axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            out = (dv * close_flag).mean(axis=0) / shares_mean
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    if mode == "dv2absdv_maxvol":
        volume = data[_M_VOLUME].reindex(dv.index)
        vol_flag = volume.ge(volume.quantile(0.85, axis=0), axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            out = (dv * vol_flag).mean(axis=0) / abs_mean
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    if mode == "dv2hold_maxvol":
        volume = data[_M_VOLUME].reindex(dv.index)
        vol_flag = volume.ge(volume.quantile(0.85, axis=0), axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            out = (dv * vol_flag).mean(axis=0) / shares_mean
        return _finite(out.replace([np.inf, -np.inf], 0.0))
    return pd.Series(np.nan, index=data[_M_NORTH_SHARES].columns, dtype="float64")


def _pick_index_series(frame: pd.DataFrame) -> pd.Series:
    for symbol in _INDEX_000905_CANDIDATES:
        if symbol in frame.columns:
            return pd.to_numeric(frame[symbol], errors="coerce").astype("float64")
    return pd.Series(np.nan, index=frame.index, dtype="float64")


def _jor_event_records(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    records = []
    for source_order, field in enumerate(_JOR_EVENT_FIELDS):
        frame = data.get(field)
        if frame is None or frame.empty:
            continue
        if not isinstance(frame.index, pd.MultiIndex) or "ann_date" not in frame.index.names:
            continue
        numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64")
        stacked = numeric.stack(future_stack=True).dropna()
        if stacked.empty:
            continue
        rec = stacked.reset_index(name="event_value")[["ann_date", "biz_date", "symbol"]]
        rec["source_order"] = source_order
        records.append(rec)
    if not records:
        return pd.DataFrame(columns=["ann_date", "biz_date", "symbol", "source_order"])
    events = pd.concat(records, ignore_index=True)
    events["ann_date"] = pd.to_datetime(events["ann_date"], errors="coerce").dt.normalize()
    events["biz_date"] = pd.to_datetime(events["biz_date"], errors="coerce").dt.normalize()
    events["symbol"] = events["symbol"].astype(str)
    return events.dropna(subset=["ann_date", "biz_date"])


def _calc_jor_raw(data: dict[str, pd.DataFrame]) -> pd.Series:
    low = data[_M_LOW_RAW].apply(pd.to_numeric, errors="coerce").astype("float64")
    pre_close = data[_M_PRE_CLOSE].apply(pd.to_numeric, errors="coerce").astype("float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        stock_ratio = (low / pre_close).replace([np.inf, -np.inf], np.nan)
    stock_ratio.index = pd.DatetimeIndex(pd.to_datetime(stock_ratio.index, errors="coerce")).normalize()
    index_low = _pick_index_series(data[_M_INDEX_000905_LOW])
    index_pre_close = _pick_index_series(data[_M_INDEX_000905_PRE_CLOSE])
    with np.errstate(divide="ignore", invalid="ignore"):
        index_ratio = (index_low / index_pre_close).replace([np.inf, -np.inf], np.nan)
    index_ratio.index = pd.DatetimeIndex(pd.to_datetime(index_ratio.index, errors="coerce")).normalize()
    out = pd.Series(np.nan, index=low.columns, dtype="float64")
    if stock_ratio.empty or index_ratio.empty:
        return out
    price_dates = pd.DatetimeIndex(stock_ratio.index).sort_values().unique()
    if len(price_dates) == 0:
        return out
    events = _jor_event_records(data)
    if events.empty:
        return out
    events = events[events["ann_date"].ge(price_dates[0])]
    if events.empty:
        return out
    positions = price_dates.searchsorted(pd.DatetimeIndex(events["ann_date"]))
    valid = positions < len(price_dates)
    events = events.loc[valid].copy()
    if events.empty:
        return out
    events["trade_dt"] = price_dates[positions[valid]]
    bar_date = pd.Timestamp(stock_ratio.index[-1]).normalize()
    events = events[events["trade_dt"].le(bar_date)]
    if events.empty:
        return out
    events["jor"] = np.nan
    for trade_dt, row_index in events.groupby("trade_dt").groups.items():
        if trade_dt not in stock_ratio.index or trade_dt not in index_ratio.index:
            continue
        symbols = events.loc[row_index, "symbol"]
        available = [symbol for symbol in symbols.unique() if symbol in stock_ratio.columns]
        if not available:
            continue
        values = stock_ratio.loc[trade_dt, available] - index_ratio.loc[trade_dt]
        events.loc[row_index, "jor"] = symbols.map(values).astype("float64").to_numpy()
    events = events.dropna(subset=["jor"])
    if events.empty:
        return out
    latest = (
        events.sort_values(["symbol", "biz_date", "ann_date", "trade_dt", "source_order"])
        .drop_duplicates("symbol", keep="last")
        .set_index("symbol")["jor"]
    )
    out.loc[latest.index.intersection(out.index)] = latest.loc[latest.index.intersection(out.index)]
    return _finite(out)


def _legacy_boxplot_winsorize(series: pd.Series) -> pd.Series:
    out = pd.to_numeric(series, errors="coerce").astype("float64").copy()
    valid = out.dropna()
    if valid.empty:
        return out
    q1 = float(np.nanpercentile(valid, 25))
    q3 = float(np.nanpercentile(valid, 75))
    iqr = q3 - q1
    return _finite(out.clip(q1 - 3.0 * iqr, q3 + 3.0 * iqr))


def _legacy_zscore(series: pd.Series) -> pd.Series:
    out = pd.to_numeric(series, errors="coerce").astype("float64")
    std = float(out.std(skipna=True, ddof=1))
    if not np.isfinite(std) or std <= 0.0:
        return pd.Series(np.nan, index=out.index, dtype="float64")
    return _finite((out - float(out.mean(skipna=True))) / std)


def _legacy_size_industry_neutral(factor: pd.Series, market_cap: pd.Series, industry: pd.Series) -> pd.Series:
    out = pd.Series(np.nan, index=factor.index, dtype="float64")
    common = factor.index.intersection(market_cap.index).intersection(industry.index)
    if common.empty:
        return out
    y = pd.to_numeric(factor.loc[common], errors="coerce").astype("float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        size = np.log(pd.to_numeric(market_cap.loc[common], errors="coerce").astype("float64"))
    ind = industry.loc[common]
    mask = y.notna() & size.notna() & np.isfinite(y) & np.isfinite(size) & ind.notna()
    if int(mask.sum()) < 3:
        return out
    y_valid = y.loc[mask].to_numpy(dtype="float64")
    size_valid = size.loc[mask].to_numpy(dtype="float64").reshape(-1, 1)
    industry_dummy = pd.get_dummies(ind.loc[mask].astype(str), drop_first=True).to_numpy(dtype="float64")
    x = np.column_stack([np.ones(len(y_valid), dtype="float64"), size_valid, industry_dummy])
    beta = np.linalg.lstsq(x, y_valid, rcond=None)[0]
    out.loc[mask.index[mask]] = y_valid - x @ beta
    return _finite(out)


def _calc_jor_neutral(data: dict[str, pd.DataFrame]) -> pd.Series:
    raw = _calc_jor_raw(data)
    zscore = _legacy_zscore(_legacy_boxplot_winsorize(raw))
    market_cap = data[_M_MARKET_CAP].iloc[-1]
    industry = data[_M_INDUSTRY_SW1].iloc[-1]
    return _legacy_size_industry_neutral(zscore, market_cap, industry)


def _calc_data_q_from_cumulative(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    return _calc_data_q_from_cumulative_at(data, field, 0)


def _calc_data_q_from_cumulative_at(data: dict[str, pd.DataFrame], field: str, offset: int) -> pd.Series:
    frame = _last_visible_by_biz(data[field])
    q0, report_dates = _nth_latest_by_column(frame, 0)
    if offset:
        q0, report_dates = _nth_latest_by_column(frame, offset)
    q1, _ = _nth_latest_by_column(frame, offset + 1)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    return _finite(out)


def _calc_avg_latest_two(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    frame = _last_visible_by_biz(data[field])
    q0, _ = _nth_latest_by_column(frame, 0)
    q1, _ = _nth_latest_by_column(frame, 1)
    return _finite(pd.concat([q0, q1], axis=1).mean(axis=1, skipna=True))


def _calc_ratio_q(data: dict[str, pd.DataFrame], numerator_field: str, denominator_field: str, offset: int) -> pd.Series:
    numerator = _calc_data_q_from_cumulative_at(data, numerator_field, offset)
    denominator, _ = _nth_latest_by_column(data[denominator_field], offset)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denominator.where(denominator > 0.0))


def _calc_ratio_q_yoy(data: dict[str, pd.DataFrame], numerator_field: str, denominator_field: str) -> pd.Series:
    ratio_q0 = _calc_ratio_q(data, numerator_field, denominator_field, 0)
    ratio_q4 = _calc_ratio_q(data, numerator_field, denominator_field, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((ratio_q0 - ratio_q4) / ratio_q4.abs())


def _calc_ratio_q_delta(data: dict[str, pd.DataFrame], numerator_field: str, denominator_field: str) -> pd.Series:
    return _finite(_calc_ratio_q(data, numerator_field, denominator_field, 0) - _calc_ratio_q(data, numerator_field, denominator_field, 4))


def _calc_ratio_q_delta_zscore(data: dict[str, pd.DataFrame], numerator_field: str, denominator_field: str) -> pd.Series:
    ratios = [_calc_ratio_q(data, numerator_field, denominator_field, offset) for offset in range(12)]
    frame = pd.concat(ratios[::-1], axis=1)
    delta = frame.iloc[:, 4:].to_numpy(dtype="float64") - frame.iloc[:, :-4].to_numpy(dtype="float64")
    last = delta[:, -1]
    mean = np.nanmean(delta, axis=1)
    std = np.nanstd(delta, axis=1, ddof=1)
    count = np.isfinite(delta).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (last - mean) / std
    out[count < 4] = np.nan
    return _finite(pd.Series(out, index=frame.index, dtype="float64"))


def _calc_ttm_from_cumulative(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    return _calc_ttm_from_cumulative_at(data, field, 0)


def _calc_ttm_from_cumulative_at(data: dict[str, pd.DataFrame], field: str, offset: int) -> pd.Series:
    vals = []
    dates = []
    for idx in range(offset, offset + 7):
        value, report_date = _nth_latest_by_column(data[field], idx)
        vals.append(value)
        dates.append(report_date)
    q0 = vals[0].fillna(0.0)
    q1, q2, q3, q4, q5, q6 = vals[1:]
    missing = [value.isna() for value in vals]
    mmdd = dates[0].dt.month * 100 + dates[0].dt.day
    out = pd.Series(np.nan, index=data[field].columns, dtype="float64")

    is_q1 = mmdd == 331
    q4_filled = q4.copy()
    q1_filled = q1.copy()
    flag = is_q1 & missing[4]
    q4_filled[flag] = q3[flag] / 2.0
    flag = is_q1 & missing[4] & missing[3]
    q4_filled[flag] = q2[flag] / 3.0
    flag = is_q1 & missing[4] & missing[3] & missing[2]
    q4_filled[flag] = q1[flag] / 4.0
    flag = is_q1 & missing[1]
    q1_filled[flag] = q2[flag] / 3.0 * 4.0
    flag = is_q1 & missing[1] & missing[2]
    q1_filled[flag] = q3[flag] * 2.0
    flag = is_q1 & missing[1] & missing[2] & missing[3]
    q1_filled[flag] = q4[flag] * 4.0
    flag = is_q1 & missing[1] & missing[2] & missing[3] & missing[4]
    q1_filled[flag] = q0[flag] * 4.0
    q4_filled[flag] = q0[flag]
    out[is_q1] = q0[is_q1] + q1_filled[is_q1] - q4_filled[is_q1]

    is_q2 = mmdd == 630
    q4_filled = q4.copy()
    q2_filled = q2.copy()
    flag = is_q2 & missing[4]
    q4_filled[flag] = q3[flag] / 3.0 * 2.0
    flag = is_q2 & missing[4] & missing[3]
    q4_filled[flag] = q5[flag] * 2.0
    flag = is_q2 & missing[4] & missing[3] & missing[5]
    q4_filled[flag] = q2[flag] / 2.0
    flag = is_q2 & missing[2]
    q2_filled[flag] = q3[flag] / 3.0 * 4.0
    flag = is_q2 & missing[2] & missing[3]
    q2_filled[flag] = q4[flag] * 2.0
    flag = is_q2 & missing[2] & missing[3] & missing[4]
    q2_filled[flag] = q5[flag] * 4.0
    flag = is_q2 & missing[2] & missing[3] & missing[4] & missing[5]
    q2_filled[flag] = q0[flag] * 2.0
    q4_filled[flag] = q0[flag]
    out[is_q2] = q0[is_q2] + q2_filled[is_q2] - q4_filled[is_q2]

    is_q3 = mmdd == 930
    q4_filled = q4.copy()
    q3_filled = q3.copy()
    flag = is_q3 & missing[4]
    q4_filled[flag] = q3[flag] / 4.0 * 3.0
    flag = is_q3 & missing[4] & missing[3]
    q4_filled[flag] = q5[flag] / 2.0 * 3.0
    flag = is_q3 & missing[4] & missing[3] & missing[5]
    q4_filled[flag] = q6[flag] * 3.0
    flag = is_q3 & missing[3]
    q3_filled[flag] = q4[flag] / 3.0 * 4.0
    flag = is_q3 & missing[3] & missing[4]
    q3_filled[flag] = q5[flag] * 2.0
    flag = is_q3 & missing[3] & missing[4] & missing[5]
    q3_filled[flag] = q6[flag] * 4.0
    flag = is_q3 & missing[3] & missing[4] & missing[5] & missing[6]
    q3_filled[flag] = q0[flag] / 3.0 * 4.0
    q4_filled[flag] = q0[flag]
    out[is_q3] = q0[is_q3] + q3_filled[is_q3] - q4_filled[is_q3]

    is_q4 = mmdd == 1231
    out[is_q4] = q0[is_q4]
    return _finite(out)


def _calc_ttm_growth_zscore(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    ttms = [_calc_ttm_from_cumulative_at(data, field, offset) for offset in range(9)]
    growths = [_finite((ttms[idx] - ttms[idx + 1]) / ttms[idx + 1].abs()) for idx in range(8)]
    frame = pd.concat(growths, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((frame.iloc[:, 0] - mean) / std)


def _calc_np_ex_ttm_g_zscore_parent_minus_nonrec(data: dict[str, pd.DataFrame]) -> pd.Series:
    ttms = []
    for offset in range(9):
        parent_ttm = _calc_ttm_from_cumulative_at(data, _M_NP_PARENT_Q, offset)
        nonrec_ttm = _calc_ttm_from_cumulative_at(data, _M_NON_RECURRING_PNL, offset)
        ttms.append(_finite(parent_ttm - nonrec_ttm))
    growths = [_finite((ttms[idx] - ttms[idx + 1]) / ttms[idx + 1].abs()) for idx in range(8)]
    frame = pd.concat(growths, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((frame.iloc[:, 0] - mean) / std)


def _calc_roe_ttm_zscore(data: dict[str, pd.DataFrame]) -> pd.Series:
    ratios = []
    for offset in range(8):
        numerator = _calc_ttm_from_cumulative_at(data, _M_NP_PARENT_Q, offset)
        denominator, _ = _nth_latest_by_column(data[_M_EQUITY_PARENT], offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratios.append(_finite(numerator / denominator))
    frame = pd.concat(ratios, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((frame.iloc[:, 0] - mean) / std)


def _calc_roe_ex_ttm_delta_zscore(data: dict[str, pd.DataFrame]) -> pd.Series:
    ratios = []
    for offset in range(8, -1, -1):
        numerator = _calc_ttm_from_cumulative_at(data, _M_NP_DEDUCT, offset)
        denominator, _ = _nth_latest_by_column(data[_M_EQUITY_PARENT], offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = _finite(numerator / denominator)
        ratio[denominator <= 0.0] = np.nan
        ratios.append(ratio)
    frame = pd.concat(ratios, axis=1)
    delta = np.diff(frame.to_numpy(dtype="float64"), axis=1)
    last = delta[:, -1]
    mean = np.nanmean(delta, axis=1)
    std = np.nanstd(delta, axis=1, ddof=1)
    count = np.isfinite(delta).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (last - mean) / std
    out[count < 4] = np.nan
    return _finite(pd.Series(out, index=frame.index, dtype="float64"))


def _calc_accl_from_series(series_list: list[pd.Series]) -> pd.Series:
    frame = pd.concat(series_list, axis=1)
    y = frame.to_numpy(dtype="float64").T
    out = np.full(y.shape[1], np.nan)
    valid = np.isfinite(y).all(axis=0)
    if valid.any():
        x = np.array([[1.0, 1.0], [2.0, 4.0], [3.0, 9.0], [4.0, 16.0]], dtype="float64")
        x_std = (x - x.mean(axis=0)) / x.std(axis=0, ddof=0)
        x_aug = np.column_stack([np.ones(x_std.shape[0]), x_std])
        y_valid = y[:, valid]
        y_std = y_valid.std(axis=0, ddof=0)
        y_z = np.zeros_like(y_valid)
        nonzero = y_std > 0.0
        y_z[:, nonzero] = (y_valid[:, nonzero] - y_valid[:, nonzero].mean(axis=0)) / y_std[nonzero]
        beta = np.linalg.pinv(x_aug) @ y_z
        out[np.flatnonzero(valid)] = beta[-1, :]
    return _finite(pd.Series(out, index=frame.index, dtype="float64"))


def _calc_ttm_accl(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    return _calc_accl_from_series([_calc_ttm_from_cumulative_at(data, field, offset) for offset in (3, 2, 1, 0)])


def _calc_direct_ttm_accl(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    frame = _last_visible_by_biz(data[field])
    return _calc_accl_from_series([_nth_latest_by_column(frame, offset)[0] for offset in (3, 2, 1, 0)])


def _calc_q_accl(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    return _calc_accl_from_series([_calc_data_q_from_cumulative_at(data, field, offset) for offset in (3, 2, 1, 0)])


def _calc_vwap_close_ep(data: dict[str, pd.DataFrame], window: int) -> pd.Series:
    value = data[_M_GILD_TURNOVER_VALUE].apply(pd.to_numeric, errors="coerce").astype("float64").tail(window)
    volume = data[_M_GILD_TURNOVER_VOLUME].apply(pd.to_numeric, errors="coerce").astype("float64").tail(window)
    gild_close = data[_M_GILD_CLOSE].apply(pd.to_numeric, errors="coerce").astype("float64").tail(window)
    rq_close = data[_M_CLOSE_RAW].apply(pd.to_numeric, errors="coerce").astype("float64").tail(window)
    close = gild_close.where(gild_close.notna(), rq_close)
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap = value / volume.replace(0.0, np.nan)
        vcdiff = ((vwap - close) / close).mean(axis=0, skipna=True)
    count = close.notna().sum(axis=0)
    close_mean = close.mean(axis=0, skipna=True)
    vcdiff[(count < 10) & (close_mean <= 0.0)] = np.nan
    x = vcdiff.rank()
    y = _calc_value_ratio(data, _M_NP_PARENT_TTM).rank()
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(x / x.count() + y / y.count())


def _calc_latest(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    return _finite(data[field].iloc[-1])


def _calc_simple_ratio(data: dict[str, pd.DataFrame], numerator_field: str, denominator_field: str) -> pd.Series:
    numerator = data[numerator_field].iloc[-1]
    denominator = data[denominator_field].iloc[-1].where(data[denominator_field].iloc[-1] > 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denominator)


def _calc_growth_yoy(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    q0, _ = _nth_latest_by_column(data[field], 0)
    q4, _ = _nth_latest_by_column(data[field], 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((q0 - q4) / q4.abs())


def _calc_growth_q_yoy(data: dict[str, pd.DataFrame], field: str) -> pd.Series:
    q0 = _calc_data_q_from_cumulative_at(data, field, 0)
    q4 = _calc_data_q_from_cumulative_at(data, field, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((q0 - q4) / q4.abs())


def _calc_fast_value_ratio(
    data: dict[str, pd.DataFrame],
    source: str,
    mode: str,
    source_lag_days: int = 0,
) -> pd.Series:
    bar_date = pd.Timestamp(data[_M_CLOSE_RAW].index[-1]) if _M_CLOSE_RAW in data and not data[_M_CLOSE_RAW].empty else None
    source_data = _fast_data(data, source, bar_date=bar_date, source_lag_days=source_lag_days)
    numerator = (
        _calc_ttm_from_cumulative(source_data, _FAST_FIELD)
        if mode == "ttm"
        else _calc_data_q_from_cumulative(source_data, _FAST_FIELD)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / _calc_tvalue(data))


def _calc_fast_growth_yoy(data: dict[str, pd.DataFrame], source: str) -> pd.Series:
    return _calc_growth_yoy(_fast_data(data, source), _FAST_FIELD)


def _calc_fast_growth_q_yoy(data: dict[str, pd.DataFrame], source: str) -> pd.Series:
    return _calc_growth_q_yoy(_fast_data(data, source), _FAST_FIELD)


def _calc_fast_ttm_growth_zscore(data: dict[str, pd.DataFrame], source: str) -> pd.Series:
    return _calc_ttm_growth_zscore(_fast_data(data, source), _FAST_FIELD)


def _calc_delta_q_yoy_at(data: dict[str, pd.DataFrame], field: str, offset: int) -> pd.Series:
    q0 = _calc_data_q_from_cumulative_at(data, field, offset)
    q4 = _calc_data_q_from_cumulative_at(data, field, offset + 4)
    return _finite(q0 - q4)


def _calc_fast_sue(data: dict[str, pd.DataFrame], source: str) -> pd.Series:
    source_data = _fast_data(data, source)
    deltas = [_calc_delta_q_yoy_at(source_data, _FAST_FIELD, offset) for offset in range(9)]
    history = pd.concat(deltas[1:], axis=1)
    count = history.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (deltas[0] - history.mean(axis=1, skipna=True)) / history.std(axis=1, ddof=1, skipna=True)
    out[count < 4] = np.nan
    return _finite(out)


def _calc_con_eps_rolling_change_3m(data: dict[str, pd.DataFrame]) -> pd.Series:
    frame = data[_M_CON_EPS_ROLL].apply(pd.to_numeric, errors="coerce").astype("float64")
    first = {{}}
    last = {{}}
    for column in frame.columns:
        series = frame[column].dropna()
        if series.empty:
            first[column] = np.nan
            last[column] = np.nan
        else:
            first[column] = float(series.iloc[0])
            last[column] = float(series.iloc[-1])
    eps_0 = pd.Series(first, dtype="float64")
    eps_t = pd.Series(last, dtype="float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((eps_t - eps_0) / eps_0.abs())


def _calc_fast_ratio_q(data: dict[str, pd.DataFrame], source: str, denominator: str) -> pd.Series:
    numerator = _calc_data_q_from_cumulative(_fast_data(data, source), _FAST_FIELD)
    if denominator == "equity":
        denom = _calc_avg_latest_two(data, _M_EQUITY_PARENT)
    elif denominator == "assets":
        denom = _calc_avg_latest_two(data, _M_TOTAL_ASSETS)
    else:
        raise ValueError(f"unsupported fast_ratio_q denominator: {{denominator}}")
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denom.where(denom > 0.0))


def _calc_fast_ratio_q_at(data: dict[str, pd.DataFrame], source: str, denominator: str, offset: int) -> pd.Series:
    numerator = _calc_data_q_from_cumulative_at(_fast_data(data, source), _FAST_FIELD, offset)
    if denominator == "equity":
        denom_field = _M_EQUITY_PARENT
    elif denominator == "assets":
        denom_field = _M_TOTAL_ASSETS
    else:
        raise ValueError(f"unsupported fast_ratio_q denominator: {{denominator}}")
    denom_frame = _last_visible_by_biz(data[denom_field])
    denom, _ = _nth_latest_by_column(denom_frame, offset)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denom.where(denom > 0.0))


def _series_at_biz_dates(frame: pd.DataFrame, biz_dates: pd.Series) -> pd.Series:
    values = {{}}
    if frame.empty or biz_dates.empty:
        return pd.Series(dtype="float64")
    for column, biz_date in biz_dates.dropna().items():
        if column not in frame.columns:
            continue
        ts = pd.Timestamp(biz_date)
        if ts not in frame.index:
            continue
        value = frame.at[ts, column]
        if pd.notna(value):
            values[column] = float(value)
    return pd.Series(values, dtype="float64")


def _calc_fast_ratio_q_yoy(data: dict[str, pd.DataFrame], source: str, denominator: str) -> pd.Series:
    source_data = _fast_data(data, source)
    source_frame = source_data[_FAST_FIELD]
    q0 = _calc_data_q_from_cumulative_at(source_data, _FAST_FIELD, 0)
    q4 = _calc_data_q_from_cumulative_at(source_data, _FAST_FIELD, 4)
    _, q0_biz = _nth_latest_by_column(source_frame, 0)
    _, q4_biz = _nth_latest_by_column(source_frame, 4)
    if denominator == "equity":
        denom_field = _M_EQUITY_PARENT
    elif denominator == "assets":
        denom_field = _M_TOTAL_ASSETS
    else:
        raise ValueError(f"unsupported fast_ratio_q_yoy denominator: {{denominator}}")
    denom_frame = _last_visible_by_biz(data[denom_field])
    denom0 = _series_at_biz_dates(denom_frame, q0_biz)
    denom4 = _series_at_biz_dates(denom_frame, q4_biz)
    idx0 = q0.index.intersection(denom0.index)
    idx4 = q4.index.intersection(denom4.index)
    ratio0 = q0.reindex(idx0) / denom0.reindex(idx0)
    ratio4 = q4.reindex(idx4) / denom4.reindex(idx4)
    idx = ratio0.index.intersection(ratio4.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((ratio0.reindex(idx) - ratio4.reindex(idx)) / ratio4.reindex(idx).abs())


def _calc_fast_ratio_q_delta(data: dict[str, pd.DataFrame], source: str, denominator: str) -> pd.Series:
    return _finite(
        _calc_fast_ratio_q_at(data, source, denominator, 0)
        - _calc_fast_ratio_q_at(data, source, denominator, 4)
    )


def _dependencies_for_spec(spec: dict) -> tuple[Dependency, ...]:
    formula = (spec.get("migration_formula") or {{}}).get("formula")
    if formula in {{"hf_temp_matrix", "temp_matrix"}}:
        return (Dependency(str(spec["migration_formula"]["matrix"]), window=1),)
    if formula == "mom":
        return (Dependency(_M_CLOSE, window=int(spec["migration_formula"]["window"]) + 1),)
    if formula == "rvol":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE, window=window + 1),
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_PRE_CLOSE, window=window),
            Dependency(_M_VOLUME, window=window),
        )
    if formula == "tamnt":
        return (Dependency(_M_AMOUNT, window=int(spec["migration_formula"]["window"])),)
    if formula == "turnover":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_TURNOVER, window=window),
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_VOLUME, window=window),
        )
    if formula == "adj_turnover":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_TURNOVER, window=window),
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_CIRC_A, window=1),
        )
    if formula in {{"ivol", "ivr"}}:
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE, window=window + 1),
            Dependency(_M_VOLUME, window=window),
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_CIRC_A, window=1),
            Dependency(_M_EQUITY_PARENT, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
        )
    if formula == "ivol_raw_return":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_PRE_CLOSE, window=window),
            Dependency(_M_VOLUME, window=window),
            Dependency(_M_SHARES_CIRC_A, window=1),
            Dependency(_M_EQUITY_PARENT, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
        )
    if formula in {{"turnover_dif", "turnover_div"}}:
        max_window = max(int(spec["migration_formula"]["window_1"]), int(spec["migration_formula"]["window_2"]))
        return (
            Dependency(_M_TURNOVER, window=max_window),
            Dependency(_M_CLOSE_RAW, window=max_window),
            Dependency(_M_VOLUME, window=max_window),
        )
    if formula == "turnover_plus":
        return (
            Dependency(_M_TURNOVER, window=int(spec["migration_formula"]["window"])),
            Dependency(_M_MARKET_CAP, window=1),
        )
    if formula == "atr":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_PRE_CLOSE, window=window),
            Dependency(_M_HIGH_RAW, window=window),
            Dependency(_M_LOW_RAW, window=window),
            Dependency(_M_VOLUME, window=window),
        )
    if formula in {{"illiq", "vta"}}:
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE, window=window + 1),
            Dependency(_M_CLOSE_RAW, window=window + 1),
            Dependency(_M_HIGH_RAW, window=window),
            Dependency(_M_LOW_RAW, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    if formula == "to_ret":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_PRE_CLOSE, window=window),
            Dependency(_M_TURNOVER, window=window),
            Dependency(_M_VOLUME, window=window),
        )
    if formula == "apb_ma":
        total_window = int(spec["migration_formula"]["window_1"]) + int(spec["migration_formula"]["window_2"]) - 1
        return (
            Dependency(_M_HIGH_RAW, window=total_window),
            Dependency(_M_LOW_RAW, window=total_window),
            Dependency(_M_CLOSE_RAW, window=total_window),
            Dependency(_M_VOLUME, window=total_window),
        )
    if formula == "chips":
        total_window = int(spec["migration_formula"]["window"]) + 1
        return (
            Dependency(_M_VOLUME, window=total_window),
            Dependency(_M_AMOUNT, window=total_window),
            Dependency(_M_TURNOVER, window=total_window),
        )
    if formula == "vwap_close_ep":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_GILD_TURNOVER_VALUE, window=window),
            Dependency(_M_GILD_TURNOVER_VOLUME, window=window),
            Dependency(_M_GILD_CLOSE, window=window),
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_NP_PARENT_TTM, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
        )
    if formula in {"tvalue", "lg_tvalue"}:
        return (Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula in {"cvalue", "lg_cvalue"}:
        return (Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_CIRC_A, window=1))
    if formula == "ev_debt_no_cash":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
            Dependency(_M_BS_SHORT_TERM_LOANS, window=1, preserve_pit_history=True),
            Dependency(_M_BS_BORROWINGS_FROM_CENTRAL_BANKS, window=1, preserve_pit_history=True),
            Dependency(_M_BS_NON_CURRENT_LIABILITY_DUE_ONE_YEAR, window=1, preserve_pit_history=True),
            Dependency(_M_BS_LONG_TERM_LOANS, window=1, preserve_pit_history=True),
            Dependency(_M_BS_BOND_PAYABLE, window=1, preserve_pit_history=True),
            Dependency(_M_BS_MINORITY_INTEREST, window=1, preserve_pit_history=True),
        )
    if formula == "bp":
        return (Dependency(_M_EQUITY_PARENT, window=1), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "ep":
        return (Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "sp":
        return (Dependency(_M_OPER_REVENUE_Q, window=7, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "opp":
        return (Dependency(_M_OPER_PROFIT_Q, window=7, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "opp_fast_ttm_direct":
        return (Dependency(_M_OPER_PROFIT_TTM, window=1, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "dp_ttm":
        return (Dependency(_M_DIVIDEND_CASH_EVENT, window=1, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1))
    if formula == "equity":
        return (Dependency(_M_EQUITY_PARENT, window=1),)
    if formula == "ni":
        return (Dependency(_M_NET_PROFIT_TTM, window=1),)
    if formula == "ni2":
        return (Dependency(_M_NP_PARENT_TTM, window=1),)
    if formula == "sales":
        return (Dependency(_M_OPER_REVENUE_TTM, window=1),)
    if formula == "eps":
        return (Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "levratio":
        return (Dependency(_M_TOTAL_LIABILITIES, window=1), Dependency(_M_TOTAL_ASSETS, window=1))
    if formula == "assetturnover":
        return (Dependency(_M_OPER_REVENUE_Q, window=7, preserve_pit_history=True), Dependency(_M_TOTAL_ASSETS, window=1, preserve_pit_history=True))
    if formula == "roe":
        return (Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_EQUITY_PARENT, window=1))
    if formula == "roa":
        return (Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_TOTAL_ASSETS, window=1))
    if formula == "npm":
        return (Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_OPER_REVENUE_TTM, window=1))
    if formula == "ni_ex":
        return (Dependency(_M_NP_DEDUCT, window=7, preserve_pit_history=True),)
    if formula == "exp":
        return (Dependency(_M_NP_DEDUCT, window=7, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "npm_ex":
        return (Dependency(_M_NP_DEDUCT, window=7, preserve_pit_history=True), Dependency(_M_OPER_REVENUE_TTM, window=1))
    if formula == "roe_ex":
        return (Dependency(_M_NP_DEDUCT, window=7, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=1))
    if formula == "cfop":
        return (Dependency(_M_CFO_Q, window=7, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "cfo_np_diff":
        return (Dependency(_M_CFO_Q, window=7, preserve_pit_history=True), Dependency(_M_NP_PARENT_TTM, window=1), Dependency(_M_OPER_REVENUE_TTM, window=1))
    if formula == "ebit":
        return (Dependency(_M_TOTAL_PROFIT_TTM, window=1), Dependency(_M_FINANCIAL_EXPENSE_TTM, window=1))
    if formula == "ebitda":
        return (
            Dependency(_M_TOTAL_PROFIT_TTM, window=1),
            Dependency(_M_FINANCIAL_EXPENSE_TTM, window=1),
            Dependency(_M_FIXED_ASSET_DEPRECIATION, window=7, preserve_pit_history=True),
            Dependency(_M_INTANGIBLE_ASSET_AMORTIZATION, window=7, preserve_pit_history=True),
            Dependency(_M_DEFERRED_EXPENSE_AMORTIZATION, window=7, preserve_pit_history=True),
        )
    if formula == "invratio":
        return (Dependency(_M_INVENTORY, window=5, preserve_pit_history=True), Dependency(_M_OPER_REVENUE_TTM, window=1))
    if formula == "ep_q":
        return (Dependency(_M_NP_PARENT_Q, window=2, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "sp_q":
        return (Dependency(_M_OPER_REVENUE_Q, window=2, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "opp_q":
        return (Dependency(_M_OPER_PROFIT_Q, window=2, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "eps_q":
        return (Dependency(_M_NP_PARENT_Q, window=2, preserve_pit_history=True), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "cfop_q":
        return (Dependency(_M_CFO_Q, window=2, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula == "exp_q":
        return (Dependency(_M_NP_DEDUCT, window=2, preserve_pit_history=True), Dependency(_M_CLOSE_RAW, window=1), Dependency(_M_SHARES_TOTAL, window=1))
    if formula in {"roe_q", "roe_q_legacy"}:
        return (Dependency(_M_NP_PARENT_Q, window=2, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=2, preserve_pit_history=True))
    if formula == "roa_q":
        return (Dependency(_M_NP_PARENT_Q, window=2, preserve_pit_history=True), Dependency(_M_TOTAL_ASSETS, window=2, preserve_pit_history=True))
    if formula == "roe_ex_q":
        return (Dependency(_M_NP_DEDUCT, window=2, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=2, preserve_pit_history=True))
    if formula == "roa_ex_q":
        return (Dependency(_M_NP_DEDUCT, window=2, preserve_pit_history=True), Dependency(_M_TOTAL_ASSETS, window=2, preserve_pit_history=True))
    if formula == "recratio":
        return (Dependency(_M_ACCTS_RECEIVABLE, window=5, preserve_pit_history=True), Dependency(_M_OPER_REVENUE_TTM, window=1))
    if formula == "cfo_g_yoy":
        return (Dependency(_M_CFO_Q, window=5, preserve_pit_history=True),)
    if formula == "np_g_yoy":
        return (Dependency(_M_NP_PARENT_Q, window=5, preserve_pit_history=True),)
    if formula == "op_g_yoy":
        return (Dependency(_M_OPER_PROFIT_Q, window=5, preserve_pit_history=True),)
    if formula == "np_ex_g_yoy":
        return (Dependency(_M_NP_DEDUCT, window=5, preserve_pit_history=True),)
    if formula == "np_q_g_yoy":
        return (Dependency(_M_NP_PARENT_Q, window=6, preserve_pit_history=True),)
    if formula == "op_q_g_yoy":
        return (Dependency(_M_OPER_PROFIT_Q, window=6, preserve_pit_history=True),)
    if formula == "np_ex_q_g_yoy":
        return (Dependency(_M_NP_DEDUCT, window=6, preserve_pit_history=True),)
    if formula == "np_ttm_g_zscore":
        return (Dependency(_M_NP_PARENT_Q, window=15, preserve_pit_history=True),)
    if formula == "sale_ttm_g_zscore":
        return (Dependency(_M_OPER_REVENUE_Q, window=15, preserve_pit_history=True),)
    if formula == "op_ttm_g_zscore":
        return (Dependency(_M_OPER_PROFIT_Q, window=15, preserve_pit_history=True),)
    if formula == "np_ex_ttm_g_zscore":
        return (Dependency(_M_NP_DEDUCT, window=15, preserve_pit_history=True),)
    if formula == "np_ex_ttm_g_zscore_parent_minus_nonrec":
        return (
            Dependency(_M_NP_PARENT_Q, window=15, preserve_pit_history=True),
            Dependency(_M_NON_RECURRING_PNL, window=15, preserve_pit_history=True),
        )
    if formula == "roe_ttm_zscore":
        return (Dependency(_M_NP_PARENT_Q, window=14, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=8, preserve_pit_history=True))
    if formula == "roe_ex_ttm_delta_zscore":
        return (Dependency(_M_NP_DEDUCT, window=15, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=9, preserve_pit_history=True))
    if formula == "np_ttm_accl_direct_ttm":
        return (Dependency(_M_NP_PARENT_TTM_Q, window=4, preserve_pit_history=True),)
    if formula == "np_ttm_accl":
        return (Dependency(_M_NP_PARENT_Q, window=10, preserve_pit_history=True),)
    if formula == "np_q_accl":
        return (Dependency(_M_NP_PARENT_Q, window=5, preserve_pit_history=True),)
    if formula == "np_ex_ttm_accl":
        return (Dependency(_M_NP_DEDUCT, window=10, preserve_pit_history=True),)
    if formula == "np_ex_q_accl":
        return (Dependency(_M_NP_DEDUCT, window=5, preserve_pit_history=True),)
    if formula in {{"roe_q_g_yoy", "roe_q_delta"}}:
        return (Dependency(_M_NP_PARENT_Q, window=6, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=5, preserve_pit_history=True))
    if formula == "roa_q_g_yoy":
        return (Dependency(_M_NP_PARENT_Q, window=6, preserve_pit_history=True), Dependency(_M_TOTAL_ASSETS, window=5, preserve_pit_history=True))
    if formula in {{"roe_ex_q_g_yoy", "roe_ex_q_delta"}}:
        return (Dependency(_M_NP_DEDUCT, window=6, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=5, preserve_pit_history=True))
    if formula == "roa_ex_q_g_yoy":
        return (Dependency(_M_NP_DEDUCT, window=6, preserve_pit_history=True), Dependency(_M_TOTAL_ASSETS, window=5, preserve_pit_history=True))
    if formula == "roe_ex_q_delta_zscore":
        return (Dependency(_M_NP_DEDUCT, window=13, preserve_pit_history=True), Dependency(_M_EQUITY_PARENT, window=12, preserve_pit_history=True))
    if formula in {{"jor", "jor_neutral"}}:
        deps = [
            Dependency(_M_LOW_RAW, window=260),
            Dependency(_M_PRE_CLOSE, window=260),
            Dependency(_M_INDEX_000905_LOW, window=260, preserve_columns=True),
            Dependency(_M_INDEX_000905_PRE_CLOSE, window=260, preserve_columns=True),
            Dependency(_M_NP_PARENT_Q, window=1, preserve_pit_history=True),
            Dependency(_M_FAST_EXPRESS_NP, window=1, preserve_pit_history=True),
            Dependency(_M_RQ_FORECAST_NP, window=1, preserve_pit_history=True),
        ]
        if formula == "jor_neutral":
            deps.extend([
                Dependency(_M_MARKET_CAP, window=1),
                Dependency(_M_INDUSTRY_SW1, window=1, sparse_ffill=True),
            ])
        return tuple(deps)
    if formula in {{"fast_value_ratio", "fast_growth_yoy", "fast_growth_q_yoy", "fast_ttm_growth_zscore", "fast_sue", "fast_ratio_q", "fast_ratio_q_yoy", "fast_ratio_q_delta"}}:
        source = str(spec["migration_formula"]["source"])
        deps = [
            Dependency(field, window=1, preserve_pit_history=True)
            for field in _FAST_SOURCE_FIELDS[source]
        ]
        if formula == "fast_value_ratio":
            deps.extend([
                Dependency(_M_CLOSE_RAW, window=1),
                Dependency(_M_SHARES_TOTAL, window=1),
            ])
        if formula in {{"fast_ratio_q", "fast_ratio_q_yoy", "fast_ratio_q_delta"}}:
            denominator = str(spec["migration_formula"].get("denominator", ""))
            if denominator == "equity":
                deps.append(Dependency(_M_EQUITY_PARENT, window=1, preserve_pit_history=True))
            elif denominator == "assets":
                deps.append(Dependency(_M_TOTAL_ASSETS, window=1, preserve_pit_history=True))
        return tuple(deps)
    if formula in {{"pnpg_yoy", "pnpg_yoy_next"}}:
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_CON_NP_YOY, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "con_eps_rolling_change_3m":
        return (Dependency(_M_CON_EPS_ROLL, window=64),)
    if formula in {{"consensus_select", "consensus_inverse_select"}}:
        value_matrix = _CONSENSUS_MATRIX_BY_FIELD[str(spec["migration_formula"]["value_field"])]
        type_matrix = _CONSENSUS_MATRIX_BY_FIELD[str(spec["migration_formula"]["type_field"])]
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(value_matrix, window=1, preserve_pit_history=True),
            Dependency(type_matrix, window=1, preserve_pit_history=True),
        )
    if formula == "pegp_1y":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_CON_PE, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_YOY, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "pegp2_1y":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
            Dependency(_M_NP_PARENT_TTM, window=1),
            Dependency(_M_CON_NP_YOY, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "pegp2_2y":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
            Dependency(_M_NP_PARENT_TTM, window=1),
            Dependency(_M_CON_NPCGRATE_2Y, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "pegp3_1y":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
            Dependency(_M_CON_NP, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "pegp3_2y":
        return (
            Dependency(_M_CLOSE_RAW, window=1),
            Dependency(_M_SHARES_TOTAL, window=1),
            Dependency(_M_CON_NP, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NPCGRATE_2Y, window=1, preserve_pit_history=True),
            Dependency(_M_CON_NP_TYPE, window=1, preserve_pit_history=True),
        )
    if formula == "pep_roll_zscore":
        window = int(spec["migration_formula"]["window"])
        return (
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_SHARES_TOTAL, window=window),
            Dependency(_M_CON_NP, window=1, preserve_pit_history=True),
        )
    if formula == "report_activity":
        return (
            Dependency(
                _report_activity_matrix(
                    str(spec["migration_formula"]["kind"]),
                    int(spec["migration_formula"]["window"]),
                ),
                window=1,
            ),
        )
    if formula == "peps_up_ratio_3m":
        return (Dependency(_M_PEPS_UP_RATIO_3M, window=1),)
    if formula in {{"north_holdper", "north_mholdper", "north_dholdper"}}:
        return (Dependency(_M_NORTH_RATIO, window=20, sparse_ffill=True),)
    if formula in {{"north_hold", "north_mhold"}}:
        return (Dependency(_M_NORTH_SHARES, window=20, sparse_ffill=True), Dependency(_M_CLOSE_RAW, window=20))
    if formula == "north_dif_volume":
        return (Dependency(_M_NORTH_SHARES, window=2, sparse_ffill=True),)
    if formula in {{"north_dv2hold", "north_dv2dv_std", "north_dv2absdv"}}:
        return (Dependency(_M_NORTH_SHARES, window=21, sparse_ffill=True),)
    if formula == "north_dv2hold_maxcp":
        return (
            Dependency(_M_NORTH_SHARES, window=21, sparse_ffill=True),
            Dependency(_M_CLOSE_RAW, window=20),
        )
    if formula == "north_dv2hold_maxvol":
        return (
            Dependency(_M_NORTH_SHARES, window=21, sparse_ffill=True),
            Dependency(_M_VOLUME, window=20),
        )
    if formula == "north_dv2absdv_maxvol":
        return (
            Dependency(_M_NORTH_SHARES, window=21, sparse_ffill=True),
            Dependency(_M_VOLUME, window=20),
        )
    return (Dependency(_M_CLOSE, window=1),)


def _nan_like(data: dict[str, pd.DataFrame]) -> pd.Series:
    if not data:
        return pd.Series(dtype="float64")
    frame = next(iter(data.values()))
    if isinstance(frame, pd.Series):
        return pd.Series(np.nan, index=frame.index, dtype="float64")
    return pd.Series(np.nan, index=frame.columns, dtype="float64")


def _make_calc(spec: dict):
    def calc(self, data: dict, *, data_meta=None) -> pd.Series:
        formula = (spec.get("migration_formula") or {{}}).get("formula")
        if formula == "mom":
            out = _calc_mom(data, int(spec["migration_formula"]["window"]))
        elif formula == "rvol":
            out = _calc_rvol(data, int(spec["migration_formula"]["window"]))
        elif formula == "tamnt":
            out = _calc_tamnt(data, int(spec["migration_formula"]["window"]))
        elif formula == "turnover":
            out = _calc_turnover(data, int(spec["migration_formula"]["window"]))
        elif formula == "adj_turnover":
            out = _calc_adj_turnover(data, int(spec["migration_formula"]["window"]))
        elif formula == "ivol":
            out = _calc_ivol_ivr(data, int(spec["migration_formula"]["window"]), "ivol")
        elif formula == "ivol_raw_return":
            out = _calc_ivol_ivr(data, int(spec["migration_formula"]["window"]), "ivol", "raw_close_prev_close")
        elif formula == "ivr":
            out = _calc_ivol_ivr(data, int(spec["migration_formula"]["window"]), "ivr")
        elif formula == "turnover_dif":
            out = _calc_turnover_dif(data, int(spec["migration_formula"]["window_1"]), int(spec["migration_formula"]["window_2"]))
        elif formula == "turnover_div":
            out = _calc_turnover_div(data, int(spec["migration_formula"]["window_1"]), int(spec["migration_formula"]["window_2"]))
        elif formula == "turnover_plus":
            out = _calc_turnover_plus(data, int(spec["migration_formula"]["window"]))
        elif formula == "atr":
            out = _calc_atr(data, int(spec["migration_formula"]["window"]))
        elif formula == "illiq":
            out = _calc_illiq(data, int(spec["migration_formula"]["window"]))
        elif formula == "vta":
            out = _calc_vta(data, int(spec["migration_formula"]["window"]))
        elif formula == "to_ret":
            out = _calc_to_ret(data, int(spec["migration_formula"]["window"]))
        elif formula == "apb_ma":
            out = _calc_apb_ma(data, int(spec["migration_formula"]["window_1"]), int(spec["migration_formula"]["window_2"]))
        elif formula == "chips":
            out = _calc_chips(data, int(spec["migration_formula"]["window"]), str(spec["migration_formula"]["output"]))
        elif formula == "vwap_close_ep":
            out = _calc_vwap_close_ep(data, int(spec["migration_formula"]["window"]))
        elif formula in {{"hf_temp_matrix", "temp_matrix"}}:
            out = _finite(data[str(spec["migration_formula"]["matrix"])].iloc[-1])
        elif formula == "tvalue":
            out = _calc_tvalue(data)
        elif formula == "cvalue":
            out = _calc_cvalue(data)
        elif formula == "ev_debt_no_cash":
            out = _calc_ev_debt_no_cash(data)
        elif formula == "lg_tvalue":
            out = _calc_log_value(data, "tvalue")
        elif formula == "lg_cvalue":
            out = _calc_log_value(data, "cvalue")
        elif formula == "bp":
            out = _calc_value_ratio(data, _M_EQUITY_PARENT)
        elif formula == "ep":
            out = _calc_value_ratio(data, _M_NP_PARENT_TTM)
        elif formula == "sp":
            numerator = _calc_ttm_from_cumulative(data, _M_OPER_REVENUE_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "opp":
            numerator = _calc_ttm_from_cumulative(data, _M_OPER_PROFIT_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "opp_fast_ttm_direct":
            numerator_frame = _last_visible_by_biz(data[_M_OPER_PROFIT_TTM])
            numerator = (
                numerator_frame.iloc[-1]
                if not numerator_frame.empty
                else pd.Series(np.nan, index=data[_M_CLOSE_RAW].columns, dtype="float64")
            )
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "dp_ttm":
            out = _calc_dp_ttm(data)
        elif formula == "equity":
            out = _calc_latest(data, _M_EQUITY_PARENT)
        elif formula == "ni":
            out = _calc_latest(data, _M_NET_PROFIT_TTM)
        elif formula == "ni2":
            out = _calc_latest(data, _M_NP_PARENT_TTM)
        elif formula == "sales":
            out = _calc_latest(data, _M_OPER_REVENUE_TTM)
        elif formula == "eps":
            out = _calc_simple_ratio(data, _M_NP_PARENT_TTM, _M_SHARES_TOTAL)
        elif formula == "levratio":
            out = _calc_simple_ratio(data, _M_TOTAL_LIABILITIES, _M_TOTAL_ASSETS)
        elif formula == "assetturnover":
            numerator = _calc_ttm_from_cumulative(data, _M_OPER_REVENUE_Q)
            denominator, _ = _nth_latest_by_column(data[_M_TOTAL_ASSETS], 0)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / denominator.where(denominator > 0.0))
        elif formula == "roe":
            out = _calc_simple_ratio(data, _M_NP_PARENT_TTM, _M_EQUITY_PARENT)
        elif formula == "roa":
            out = _calc_simple_ratio(data, _M_NP_PARENT_TTM, _M_TOTAL_ASSETS)
        elif formula == "npm":
            out = _calc_simple_ratio(data, _M_NP_PARENT_TTM, _M_OPER_REVENUE_TTM)
        elif formula == "ni_ex":
            out = _calc_ttm_from_cumulative(data, _M_NP_DEDUCT)
        elif formula == "exp":
            ni_ex = _calc_ttm_from_cumulative(data, _M_NP_DEDUCT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(ni_ex / _calc_tvalue(data))
        elif formula == "npm_ex":
            ni_ex = _calc_ttm_from_cumulative(data, _M_NP_DEDUCT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(ni_ex / data[_M_OPER_REVENUE_TTM].iloc[-1].where(data[_M_OPER_REVENUE_TTM].iloc[-1] > 0.0))
        elif formula == "roe_ex":
            ni_ex = _calc_ttm_from_cumulative(data, _M_NP_DEDUCT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(ni_ex / data[_M_EQUITY_PARENT].iloc[-1].where(data[_M_EQUITY_PARENT].iloc[-1] > 0.0))
        elif formula == "cfop":
            cfo = _calc_ttm_from_cumulative(data, _M_CFO_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(cfo / _calc_tvalue(data))
        elif formula == "cfo_np_diff":
            cfo = _calc_ttm_from_cumulative(data, _M_CFO_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite((cfo - data[_M_NP_PARENT_TTM].iloc[-1]) / data[_M_OPER_REVENUE_TTM].iloc[-1].where(data[_M_OPER_REVENUE_TTM].iloc[-1] > 0.0))
        elif formula == "ebit":
            out = _finite(data[_M_TOTAL_PROFIT_TTM].iloc[-1] + data[_M_FINANCIAL_EXPENSE_TTM].iloc[-1])
        elif formula == "ebitda":
            out = _calc_ebitda(data)
        elif formula == "invratio":
            inventory_q0, _ = _nth_latest_by_column(data[_M_INVENTORY], 0)
            inventory_q4, _ = _nth_latest_by_column(data[_M_INVENTORY], 4)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite((inventory_q0 - inventory_q4) / data[_M_OPER_REVENUE_TTM].iloc[-1].where(data[_M_OPER_REVENUE_TTM].iloc[-1] > 0.0))
        elif formula == "ep_q":
            numerator = _calc_data_q_from_cumulative(data, _M_NP_PARENT_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "sp_q":
            numerator = _calc_data_q_from_cumulative(data, _M_OPER_REVENUE_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "opp_q":
            numerator = _calc_data_q_from_cumulative(data, _M_OPER_PROFIT_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "eps_q":
            numerator = _calc_data_q_from_cumulative(data, _M_NP_PARENT_Q)
            denominator = data[_M_SHARES_TOTAL].iloc[-1].where(data[_M_SHARES_TOTAL].iloc[-1] > 0.0)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / denominator)
        elif formula == "cfop_q":
            numerator = _calc_data_q_from_cumulative(data, _M_CFO_Q)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(numerator / _calc_tvalue(data))
        elif formula == "exp_q":
            ni_ex_q = _calc_data_q_from_cumulative(data, _M_NP_DEDUCT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(ni_ex_q / _calc_tvalue(data))
        elif formula in {"roe_q", "roe_q_legacy"}:
            profit_q = _calc_data_q_from_cumulative(data, _M_NP_PARENT_Q)
            equity = _calc_latest(data, _M_EQUITY_PARENT) if formula == "roe_q_legacy" else _calc_avg_latest_two(data, _M_EQUITY_PARENT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(profit_q / equity.where(equity > 0.0))
        elif formula == "roa_q":
            profit_q = _calc_data_q_from_cumulative(data, _M_NP_PARENT_Q)
            assets = _calc_avg_latest_two(data, _M_TOTAL_ASSETS)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(profit_q / assets.where(assets > 0.0))
        elif formula == "roe_ex_q":
            profit_q = _calc_data_q_from_cumulative(data, _M_NP_DEDUCT)
            equity = _calc_avg_latest_two(data, _M_EQUITY_PARENT)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(profit_q / equity.where(equity > 0.0))
        elif formula == "roa_ex_q":
            profit_q = _calc_data_q_from_cumulative(data, _M_NP_DEDUCT)
            assets = _calc_avg_latest_two(data, _M_TOTAL_ASSETS)
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite(profit_q / assets.where(assets > 0.0))
        elif formula == "recratio":
            receivable_q0, _ = _nth_latest_by_column(data[_M_ACCTS_RECEIVABLE], 0)
            receivable_q4, _ = _nth_latest_by_column(data[_M_ACCTS_RECEIVABLE], 4)
            sales = data[_M_OPER_REVENUE_TTM].iloc[-1]
            with np.errstate(divide="ignore", invalid="ignore"):
                out = _finite((receivable_q0 - receivable_q4) / sales.where(sales > 0.0))
        elif formula == "cfo_g_yoy":
            out = _calc_growth_yoy(data, _M_CFO_Q)
        elif formula == "np_g_yoy":
            out = _calc_growth_yoy(data, _M_NP_PARENT_Q)
        elif formula == "op_g_yoy":
            out = _calc_growth_yoy(data, _M_OPER_PROFIT_Q)
        elif formula == "np_ex_g_yoy":
            out = _calc_growth_yoy(data, _M_NP_DEDUCT)
        elif formula == "np_q_g_yoy":
            out = _calc_growth_q_yoy(data, _M_NP_PARENT_Q)
        elif formula == "op_q_g_yoy":
            out = _calc_growth_q_yoy(data, _M_OPER_PROFIT_Q)
        elif formula == "np_ex_q_g_yoy":
            out = _calc_growth_q_yoy(data, _M_NP_DEDUCT)
        elif formula == "np_ttm_g_zscore":
            out = _calc_ttm_growth_zscore(data, _M_NP_PARENT_Q)
        elif formula == "sale_ttm_g_zscore":
            out = _calc_ttm_growth_zscore(data, _M_OPER_REVENUE_Q)
        elif formula == "op_ttm_g_zscore":
            out = _calc_ttm_growth_zscore(data, _M_OPER_PROFIT_Q)
        elif formula == "np_ex_ttm_g_zscore":
            out = _calc_ttm_growth_zscore(data, _M_NP_DEDUCT)
        elif formula == "np_ex_ttm_g_zscore_parent_minus_nonrec":
            out = _calc_np_ex_ttm_g_zscore_parent_minus_nonrec(data)
        elif formula == "roe_ttm_zscore":
            out = _calc_roe_ttm_zscore(data)
        elif formula == "roe_ex_ttm_delta_zscore":
            out = _calc_roe_ex_ttm_delta_zscore(data)
        elif formula == "np_ttm_accl_direct_ttm":
            out = _calc_direct_ttm_accl(data, _M_NP_PARENT_TTM_Q)
        elif formula == "np_ttm_accl":
            out = _calc_ttm_accl(data, _M_NP_PARENT_Q)
        elif formula == "np_q_accl":
            out = _calc_q_accl(data, _M_NP_PARENT_Q)
        elif formula == "np_ex_ttm_accl":
            out = _calc_ttm_accl(data, _M_NP_DEDUCT)
        elif formula == "np_ex_q_accl":
            out = _calc_q_accl(data, _M_NP_DEDUCT)
        elif formula == "roe_q_g_yoy":
            out = _calc_ratio_q_yoy(data, _M_NP_PARENT_Q, _M_EQUITY_PARENT)
        elif formula == "roe_ex_q_g_yoy":
            out = _calc_ratio_q_yoy(data, _M_NP_DEDUCT, _M_EQUITY_PARENT)
        elif formula == "roa_q_g_yoy":
            out = _calc_ratio_q_yoy(data, _M_NP_PARENT_Q, _M_TOTAL_ASSETS)
        elif formula == "roa_ex_q_g_yoy":
            out = _calc_ratio_q_yoy(data, _M_NP_DEDUCT, _M_TOTAL_ASSETS)
        elif formula == "roe_q_delta":
            out = _calc_ratio_q_delta(data, _M_NP_PARENT_Q, _M_EQUITY_PARENT)
        elif formula == "roe_ex_q_delta":
            out = _calc_ratio_q_delta(data, _M_NP_DEDUCT, _M_EQUITY_PARENT)
        elif formula == "roe_ex_q_delta_zscore":
            out = _calc_ratio_q_delta_zscore(data, _M_NP_DEDUCT, _M_EQUITY_PARENT)
        elif formula == "jor":
            out = _calc_jor_raw(data)
        elif formula == "jor_neutral":
            out = _calc_jor_neutral(data)
        elif formula == "fast_value_ratio":
            out = _calc_fast_value_ratio(
                data,
                str(spec["migration_formula"]["source"]),
                str(spec["migration_formula"]["mode"]),
                int(spec["migration_formula"].get("source_lag_days", 0)),
            )
        elif formula == "fast_growth_yoy":
            out = _calc_fast_growth_yoy(data, str(spec["migration_formula"]["source"]))
        elif formula == "fast_growth_q_yoy":
            out = _calc_fast_growth_q_yoy(data, str(spec["migration_formula"]["source"]))
        elif formula == "fast_ttm_growth_zscore":
            out = _calc_fast_ttm_growth_zscore(data, str(spec["migration_formula"]["source"]))
        elif formula == "fast_sue":
            out = _calc_fast_sue(data, str(spec["migration_formula"]["source"]))
        elif formula == "fast_ratio_q":
            out = _calc_fast_ratio_q(
                data,
                str(spec["migration_formula"]["source"]),
                str(spec["migration_formula"]["denominator"]),
            )
        elif formula == "fast_ratio_q_yoy":
            out = _calc_fast_ratio_q_yoy(
                data,
                str(spec["migration_formula"]["source"]),
                str(spec["migration_formula"]["denominator"]),
            )
        elif formula == "fast_ratio_q_delta":
            out = _calc_fast_ratio_q_delta(
                data,
                str(spec["migration_formula"]["source"]),
                str(spec["migration_formula"]["denominator"]),
            )
        elif formula == "pnpg_yoy":
            out = _calc_pnpg_yoy(data, next_year=False)
        elif formula == "pnpg_yoy_next":
            out = _calc_pnpg_yoy(data, next_year=True)
        elif formula == "con_eps_rolling_change_3m":
            out = _calc_con_eps_rolling_change_3m(data)
        elif formula == "consensus_select":
            out = _calc_consensus_select(
                data,
                str(spec["migration_formula"]["value_field"]),
                str(spec["migration_formula"]["type_field"]),
                float(spec["migration_formula"].get("multiplier", 1.0)),
                inverse=False,
            )
        elif formula == "consensus_inverse_select":
            out = _calc_consensus_select(
                data,
                str(spec["migration_formula"]["value_field"]),
                str(spec["migration_formula"]["type_field"]),
                1.0,
                inverse=True,
            )
        elif formula == "pegp_1y":
            out = _calc_pegp_1y(data)
        elif formula == "pegp2_1y":
            out = _calc_pegp2_1y(data)
        elif formula == "pegp2_2y":
            out = _calc_pegp2_2y(data)
        elif formula == "pegp3_1y":
            out = _calc_pegp3_1y(data)
        elif formula == "pegp3_2y":
            out = _calc_pegp3_2y(data)
        elif formula == "pep_roll_zscore":
            out = _calc_pep_roll_zscore(
                data,
                int(spec["migration_formula"]["window"]),
                int(spec["migration_formula"]["step"]),
            )
        elif formula == "report_activity":
            out = _calc_report_activity(
                data,
                str(spec["migration_formula"]["kind"]),
                int(spec["migration_formula"]["window"]),
            )
        elif formula == "peps_up_ratio_3m":
            out = _calc_peps_up_ratio_3m(data)
        elif formula == "north_holdper":
            out = _calc_north(data, "holdper")
        elif formula == "north_mholdper":
            out = _calc_north(data, "mholdper")
        elif formula == "north_hold":
            out = _calc_north(data, "hold")
        elif formula == "north_mhold":
            out = _calc_north(data, "mhold")
        elif formula == "north_dholdper":
            out = _calc_north(data, "dholdper")
        elif formula == "north_dif_volume":
            out = _calc_north(data, "dif_volume")
        elif formula == "north_dv2hold":
            out = _calc_north(data, "dv2hold")
        elif formula == "north_dv2dv_std":
            out = _calc_north(data, "dv2dv_std")
        elif formula == "north_dv2absdv":
            out = _calc_north(data, "dv2absdv")
        elif formula == "north_dv2hold_maxcp":
            out = _calc_north(data, "dv2hold_maxcp")
        elif formula == "north_dv2hold_maxvol":
            out = _calc_north(data, "dv2hold_maxvol")
        elif formula == "north_dv2absdv_maxvol":
            out = _calc_north(data, "dv2absdv_maxvol")
        else:
            out = _nan_like(data)
        out.name = self.factor_code
        return out

    return calc


for _spec in _FACTOR_SPECS:
    _attrs = {{
        "__module__": __name__,
        "__doc__": f"WHF legacy factor {{_spec['factor_code']}} ({{_spec['classification']}})",
        "factor_code": _spec["factor_code"],
        "factor_name": _spec["factor_name"],
        "author": "panyue",
        "version": "0.1.0",
        "category": _spec["category"],
        "market": "CN_STOCK",
        "frequency": "D",
        "origin": _spec["origin"],
        "description": _spec["reason"],
        "legacy_source": "tmp/to_whf",
        "legacy_smoke_root": "/Users/panyue/Downloads/trans",
        "legacy_version": _spec["legacy_version"],
        "legacy_classification": _spec["classification"],
        "legacy_source_family": _spec["source_family"],
        "legacy_source_module": _spec["source_module"],
        "replication_status": _spec["replication_status"],
        "unreplicable_reason": _spec["reason"],
        "dependencies": _dependencies_for_spec(_spec),
        "post_processing": _WHF_POST_PROCESSING,
        "calc": _make_calc(_spec),
    }}
    globals()[_spec["factor_code"]] = type(_spec["factor_code"], (BaseFactor,), _attrs)


del _spec, _attrs
'''


def write_inventory_csv(path: Path, rows: list[dict[str, object]]) -> None:
    fieldnames = [
        "factor_code",
        "base_code",
        "classification",
        "replication_status",
        "style",
        "legacy_version",
        "source_family",
        "source_module",
        "has_compute",
        "has_factory_new",
        "migration_formula",
        "reason",
        "smoke_scopes",
        "smoke_sample_dates",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            item = dict(row)
            item["smoke_scopes"] = ";".join(item["smoke_scopes"])
            item["smoke_sample_dates"] = ";".join(item["smoke_sample_dates"])
            item["migration_formula"] = json.dumps(item.get("migration_formula", {}), ensure_ascii=False, sort_keys=True)
            writer.writerow({key: item.get(key, "") for key in fieldnames})


def main() -> None:
    rows, summary = build_inventory()
    write_json(PROJECT / "manifest.json", render_manifest(summary))
    write_text(PROJECT / "SPEC.md", render_spec(summary))
    write_text(PROJECT / "DATA_INVENTORY.md", render_data_inventory(rows, summary))
    write_text(PROJECT / "ALIGN_REPORT.md", render_align_report(summary))
    write_json(PROJECT / "exploration/factor_inventory.json", {"summary": summary, "factors": rows})
    write_inventory_csv(PROJECT / "exploration/factor_inventory.csv", rows)
    write_text(PROJECT / "exploration/factor.py", render_factor_py(rows))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
