# GoGoal 个股滚动一致预期 matrix

本目录从已落地 `.data/raw/gogoal/consensus_roll/` 构建 GoGoal 原生 TTM 滚动一致预期字段 matrix。该表是供应商源内统计结果，构建过程只做字段转宽表，不做平滑、预测年度选择或研究特征加工。

## 输入

- raw: `.data/raw/gogoal/consensus_roll/*.parquet`
- 字段: `stock_code`, `con_date`, 以及 `con_*_roll`

## 输出

命名格式：`gogoal_cn_eq_stock_consensus_roll_raw_1d_<field>`。

当前默认构建：

- `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll`

已有历史矩阵：

- `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`

## 运行

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_consensus_roll/build_consensus_roll_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_consensus_roll/build_consensus_roll_matrices.py
```
