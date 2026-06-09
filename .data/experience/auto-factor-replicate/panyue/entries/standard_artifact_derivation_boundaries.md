---
tag: "标准派生产物分层"
category: 方法
contributor: panyue
sources: "fundamental_factor_recon / v2"
keywords: [标准化, analysis, score_cache, 批量落库]
---

# [标准派生产物分层] 批量标准化时先落标准包和 score cache, 派生产物统一刷新

> 导航: [[../SUMMARY|← 经验摘要]] · [[standard_reactivation_lifecycle|标准化重激活]]

- 来源因子: fundamental_factor_recon / v2
- 结论: 多因子批量标准化应把核心交付和派生产物拆开执行: 先逐因子完成 `factor.py` 标准包、score cache、StateIndex 和契约校验, 再统一刷新必要的 analysis.
- 证据: 本轮 `RECON_BP` 默认完整标准 analysis 单因子耗时约 40 分钟; 后续因子使用 `--skip-standard-backtest` 快速落库。
- 复用建议: 对 3 个以上因子的批量 standard 操作, 默认采用“核心落库 + 派生产物批处理”的两段式流程; 单因子交付或需要立即展示 Web 详情时再同步跑完整 analysis.
