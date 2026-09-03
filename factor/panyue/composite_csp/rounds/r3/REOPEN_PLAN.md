# REOPEN PLAN — COMPOSITE_CSP r3

> 生成日期: 2026-06-01
> 触发原因: 用户确认当前复现与研报原文差距巨大，standard 结果撤回，重新开始对齐、研究和复现。

## 0 撤回结论

- 撤回对象: `factor/standard/other/composite_csp/v1`
- cache 证据保留: `.data/cache/factor/other/composite_csp/`
- 当前处理: standard `latest` 退出 `v1`，StateIndex 标记为 `withdrawn`，pipeline 增量更新关闭。
- r3 目标: 不沿用 r1/r2 的“已对齐”结论，重新从原文页 6-14 的形态定义、滚动验证、CSP 构造和复合 CSP 分域锚点开始。

## 1 已发现硬问题

| 优先级 | 问题 | 证据 | 影响 |
|---|---|---|---|
| P0 | standard 与 SPEC 数据合约漂移 | `SPEC.5` / research factor 使用 gild OHLCV；`factor/standard/other/composite_csp/v1/factor.py` 和 cache meta 使用 ricequant OHLCV | standard 结果不可视作该 SPEC 的复现结果 |
| P0 | standard 评价口径漂移 | cache 分析为 `analysis_10d_20g`、2005-2026；SPEC 要求 20日、10组、2014-01-01 至 2024-07-01 | 与原文图表 29/30 锚点不可直接比较 |
| P0 | r1 align 未补中间锚点却放行 standard | r1 `ALIGN_REPORT.md` 将 A1-A12 全部标 unmatched，但仍建议 standard | 对齐 hard gate 实质失效 |
| P1 | 训练标签的 style residual 口径需复核 | 当前实现用当期 T 行业/市值计算整段训练窗口残差；原文样本 ret 应按样本日期 t 的风格暴露定义 | 可能改变形态 IR 映射，需原文和数据口径复审 |

## 2 r3 工作顺序

1. 重做 `align --mode spec-only`: 逐页复核 PDF p6-p14，把 SPEC 中的 `[假设]` 与原文字面证据重新分级。
2. 修订 SPEC 到 v0.2.0: 先写明撤回事件、数据合约、评价口径和必须补齐的中间锚点。
3. construct r3: 只在 SPEC v0.2.0 通过后改 `exploration/factor.py`，不得沿用 standard v1 的 ricequant 漂移字段。
4. backtest r3: 先跑原文主锚点口径 `20d/10g/2014-2024`，再补图表 30 的 5d/10d/20d 与指数池分域。
5. full align r3: A1-A12 不得再作为非阻塞 unmatched；基础 CSP、复合 CSP、分域绩效至少给出可核验产物或明确阻塞原因。

## 3 禁止项

- 不把数据缺口通过改窗口、改频率、改分组数绕过去。
- 不用 standard v1 cache 作为 r3 的结果种子。
- 不在 full align 通过前重新 standard 入库。
