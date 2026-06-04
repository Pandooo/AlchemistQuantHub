# manual_cn_eq_stock_msnew_30min_amount_bar08

> 上游: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]

## 1. 来源信息
- matrix 来源: manual cn_eq_stock_mktinfo_1min
- 数据变形描述: 1min → 30min aggregation: amount for bar 8/8
- 初始化时间: 2026-05-27
- 更新时间: 2026-05-27
- 初始化用户: panyue
- 当前版本: r1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]]
- raw 字段: ts_code, trade_time, open, close, high, low, amount
- 提取片段: factor/research/panyue/resnet_e2e_factor/exploration/build_msnew_matrices.py

## 3. 使用限制 + 数据局限
- 适用范围: A股全市场
- 时间范围: 2010-01-04 - 2026-03-13
- 复权方式: 不复权; msnew 因子使用 prev_close / negotiable_mv 标准化
- 频率: 1d
- 已知局限: manual frozen snapshot, no programmatic refresh; provisional matrix builder, to be migrated to data pipeline; raw starts from 2010; bar08 boundaries: see _assign_bar() in source

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar04.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar04
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar08.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar08
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar01.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar01
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar01.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar01
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar08.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar08
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar03.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar03
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar07.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar07
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar02.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar02
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar06.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar06
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar05.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar05
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar02.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar02
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar04.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar04
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar07.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar07
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar02.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar02
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar06.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar06
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar03.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar03
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar08.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar08
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar03.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar03
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar05.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar05
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar01.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar01
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar04.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar04
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar06.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar06
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar06.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar06
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar03.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar03
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar07.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar07
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar02.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar02
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar05.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar05
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar01.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar01
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar07.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar07
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar05.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar05
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar03.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar03
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar07.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar07
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar05.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar05
- .data/matrix/manual_cn_eq_stock_msnew_30min_amount_bar02.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_amount_bar02
- .data/matrix/manual_cn_eq_stock_msnew_30min_low_bar06.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_low_bar06
- .data/matrix/manual_cn_eq_stock_msnew_30min_close_bar04.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_close_bar04
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar08.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar08
- .data/matrix/manual_cn_eq_stock_msnew_30min_open_bar04.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_open_bar04
- .data/matrix/manual_cn_eq_stock_msnew_30min_high_bar01.parquet: 同 (源/大类/子类/类型) 不同 indicator: manual_cn_eq_stock_msnew_30min_high_bar01
