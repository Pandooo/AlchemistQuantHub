# EXPERIENCE NOTE — fundamental_factor_recon / v2

> 导航: [[../SUMMARY|← 经验摘要]]

> 本文件记录该因子版本在复现完成后的经验沉淀。
> 由 `/auto-factor-replicate:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。

## 成功经验

- 13 个单因子先完成 r14 full align, 再统一标准化为 v2, 避免把“评价域残差”误当成标准化阻断项。标准包验证显示 13/13 均为 11/11 PASS, StateIndex 均为 `registered` 且 `validation_status=accepted_with_residual`.

## 失败经验

- [[../entries/standard_reactivation_lifecycle|标准化重激活]]: 撤回后的 standard 因子重新入库时, pipeline 会尊重旧 `withdrawn` 生命周期; 只改 `latest`/重扫 StateIndex 不足以恢复可更新状态.

## 理论经验

- [[../entries/standard_artifact_derivation_boundaries|标准派生产物分层]]: 标准包、score cache、analysis 是不同层级产物。批量标准化应先保证核心标准资产可用, 再用管线统一刷新必要 analysis, 以免单因子的完整 analysis 阻塞整批入库.
