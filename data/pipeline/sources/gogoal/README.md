# gogoal — GoGoal raw 派生 matrix 管线

## 概述

GoGoal 原始数据由 `/auto-data:gogoal` skill 负责在授权 Oracle 环境导出并落到 `.data/raw/gogoal/`。本目录现为源文档占位，不放 matrix 构建代码，不直连 Oracle。

## matrix 构建落点

GoGoal raw 的 matrix / temp matrix 构建已全部 class 化, 落在 `matrix/gogoal/`:

- `matrix/gogoal/consensus.py` · `consensus_roll.py` · `report.py`: 一致预期 / 滚动 / 研报 matrix。
- `matrix/gogoal/cn_eq_stock_eps_adjust.py`: EPS 盈利预测调整明细 temp matrix (WHF 旧版 PEPS, 1 产物)。
- `matrix/gogoal/cn_eq_stock_report_activity.py`: 研报事件活动度 temp matrix (报告数/机构数滑窗, 10 产物)。

> 2026-07-03: 原 `data/pipeline/sources/gogoal/*` 派生脚本 (含两个 temp matrix owner 脚本) 已随
> matrix 去类型区分随 temp-class 化全部迁 `matrix/gogoal/` 并删除; 本目录不再有构建代码。

## 约束

- 不在本目录新增 raw 拉取逻辑。
- 策略/因子不得直接消费 `.data/raw/gogoal/`，必须先转入 `.data/matrix/`、`.data/temp_matrix/` 或 `.data/cache/`。
- GoGoal 成品情绪/统计表可用于 align 参考，但严格复现时优先用底层 `rpt_*`、研究员、机构表构造。
