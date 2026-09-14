"""gild cn_eq_stock_capflow_1d — A 股个股交易资金流向 (日频, 4 档 × {buy/sell} × {value/volume}).

聚源 QT_TradingCapitalFlow, 按单笔成交金额分 4 档: 小单 [0,5w) / 中单 [5w,30w) / 大单 [30w,100w) / 超大单 [100w,+inf).
仅含二级市场, 不含大宗交易. 每档有主买主卖金额 (元) 与量 (股), 共 16 个字段.

注意: 本地档位阈值 (5w/30w/100w) 与华泰报告 C 投资者类型阈值 (4w/20w/100w) 存在差异, 见 SPEC §5.3.
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW = "gild/cn_eq_stock_capflow_1d"
_DEP_REF = ".data/raw/gild_legacy/cn_eq_stock_capflow_1d"

_KL = ("不含大宗交易; 北交所 2021-11-15 前无数据; 档位阈值 5w/30w/100w 与华泰报告 4w/20w/100w 有差异",)


class GildCnEqStockCapflow1dBuyValueSMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_s"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_value_s"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_value_s"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_value_s"], "dropna_subset": ["buy_value_s"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_value_s")),)


class GildCnEqStockCapflow1dSellValueSMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_s"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_value_s"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_value_s"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_value_s"], "dropna_subset": ["sell_value_s"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_value_s")),)


class GildCnEqStockCapflow1dBuyVolumeSMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_s"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_volume_s"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_volume_s"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_volume_s"], "dropna_subset": ["buy_volume_s"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_volume_s")),)


class GildCnEqStockCapflow1dSellVolumeSMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_s"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_volume_s"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_volume_s"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_volume_s"], "dropna_subset": ["sell_volume_s"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_volume_s")),)


class GildCnEqStockCapflow1dBuyValueMMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_m"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_value_m"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_value_m"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_value_m"], "dropna_subset": ["buy_value_m"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_value_m")),)


class GildCnEqStockCapflow1dSellValueMMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_m"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_value_m"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_value_m"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_value_m"], "dropna_subset": ["sell_value_m"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_value_m")),)


class GildCnEqStockCapflow1dBuyVolumeMMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_m"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_volume_m"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_volume_m"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_volume_m"], "dropna_subset": ["buy_volume_m"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_volume_m")),)


class GildCnEqStockCapflow1dSellVolumeMMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_m"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_volume_m"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_volume_m"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_volume_m"], "dropna_subset": ["sell_volume_m"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_volume_m")),)


class GildCnEqStockCapflow1dBuyValueLMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_l"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_value_l"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_value_l"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_value_l"], "dropna_subset": ["buy_value_l"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_value_l")),)


class GildCnEqStockCapflow1dSellValueLMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_l"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_value_l"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_value_l"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_value_l"], "dropna_subset": ["sell_value_l"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_value_l")),)


class GildCnEqStockCapflow1dBuyVolumeLMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_l"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_volume_l"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_volume_l"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_volume_l"], "dropna_subset": ["buy_volume_l"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_volume_l")),)


class GildCnEqStockCapflow1dSellVolumeLMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_l"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_volume_l"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_volume_l"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_volume_l"], "dropna_subset": ["sell_volume_l"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_volume_l")),)


class GildCnEqStockCapflow1dBuyValueXlMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_xl"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_value_xl"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_value_xl"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_value_xl"], "dropna_subset": ["buy_value_xl"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_value_xl")),)


class GildCnEqStockCapflow1dSellValueXlMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_xl"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_value_xl"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_value_xl"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_value_xl"], "dropna_subset": ["sell_value_xl"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_value_xl")),)


class GildCnEqStockCapflow1dBuyVolumeXlMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_xl"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - buy_volume_xl"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "buy_volume_xl"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "buy_volume_xl"], "dropna_subset": ["buy_volume_xl"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "buy_volume_xl")),)


class GildCnEqStockCapflow1dSellVolumeXlMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_xl"
    source = "gild"; author = "panyue"; form = "OTV"
    raw_dataset = "gild_cn_eq_stock_capflow_1d"; raw_cache_dir = _RAW
    matrix_source = "gild.cn_eq_stock_capflow_1d - sell_volume_xl"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct capflow field pivot"
    scope = "A 股全市场"; adjusted = "不复权"; frequency = "1d"
    known_limitations = _KL
    fields_spec = {"date_col": "trading_day", "ann_date_col": "trading_day", "biz_date_col": "trading_day", "symbol_col": "secu_code", "field": "sell_volume_xl"}
    loader = {"type": "ParquetPartitionLoader", "mode": "incremental_with_overlap", "overlap_days": 10, "select_columns": ["trading_day", "secu_code", "sell_volume_xl"], "dropna_subset": ["sell_volume_xl"]}
    dependencies = (MatrixDependency(ref=_DEP_REF, ref_type="raw", fields=("secu_code", "trading_day", "sell_volume_xl")),)
