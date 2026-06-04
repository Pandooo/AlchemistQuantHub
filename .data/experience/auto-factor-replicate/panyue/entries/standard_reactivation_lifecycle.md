---
tag: "标准化重激活"
category: 失败
contributor: panyue
sources: "fundamental_factor_recon / v2"
keywords: [标准化, lifecycle_state, withdrawn, StateIndex, factor_standard]
---

# [标准化重激活] 撤回后的标准因子重新入库必须在 pipeline 前恢复 lifecycle

> 导航: [[../SUMMARY|← 经验摘要]] · [[standard_artifact_derivation_boundaries|标准派生产物分层]]

- 来源因子: fundamental_factor_recon / v2
- 结论: 已撤回的 standard 因子重新标准化时, 只更新 `latest` 和重新扫描 StateIndex 不够; 必须在调用 factor_standard pipeline 前把对应 `factor_standard` 实体的 `lifecycle_state` 恢复为 `registered`.
- 证据: 本轮 `RECON_CASH_VAL` 首次标准化被旧状态阻断, pipeline 返回 `lifecycle_state=withdrawn; standard factor withdrawn`. 修复后在标准包写入后、pipeline seed 前调用 `set_lifecycle(..., "registered")`, 13 个因子均通过 11/11 标准包校验.
- 规避建议: 标准化脚本的事务顺序应固定为 `write standard package -> scan -> restore lifecycle -> seed/update cache -> verify -> commit`; 撤回态重入库不要依赖后置 metadata 更新函数兜底.
