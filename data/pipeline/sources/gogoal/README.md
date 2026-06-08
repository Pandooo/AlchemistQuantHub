# gogoal — GoGoal raw 派生 matrix 管线

## 概述

GoGoal 原始数据由 `/auto-data:gogoal` skill 负责在授权 Oracle 环境导出并落到 `.data/raw/gogoal/`。本目录只放已落地 raw 的 matrix 派生脚本，不直连 Oracle。

## 当前子管线

- `cn_eq_industry_analyst_prosperity/`: TEAM 行业轮动分析师景气扩散基础矩阵。
- `cn_eq_stock_consensus_by_year/`: GoGoal 个股一致预期年度预测字段，按 `con_year` 生成 PIT by-year 矩阵。
- `cn_eq_stock_consensus_roll/`: GoGoal 个股 TTM 滚动一致预期字段，按 `con_date` 生成日频 raw_direct 矩阵。
- `cn_eq_stock_eps_adjust/`: GoGoal EPS 盈利预测调整明细 temp matrix，复刻 WHF 旧版 PEPS 调整因子。
- `cn_eq_stock_forecast_adjust_num/`: GoGoal 个股一致预期调整报告数，按 `con_year` 生成 PIT by-year 矩阵。
- `cn_eq_stock_report_activity/`: GoGoal 研报事件活动度 temp matrix，复刻旧版报告数/机构数窗口统计。

## 约束

- 不在本目录新增 raw 拉取逻辑。
- 策略/因子不得直接消费 `.data/raw/gogoal/`，必须先转入 `.data/matrix/`、`.data/temp_matrix/` 或 `.data/cache/`。
- GoGoal 成品情绪/统计表可用于 align 参考，但严格复现时优先用底层 `rpt_*`、研究员、机构表构造。
