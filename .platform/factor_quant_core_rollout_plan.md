# Factor Quant Core Rollout Plan

> 日期: 2026-05-28
> 目标: 因子研究、标准化、数据流维护和 Web 回测全部收敛到 `quant_core.factor`, 避免 skill / pipeline / Web 各自维护一套因子计算与回测逻辑。

## 0. 背景

已完成:

- `auto-factor-replicate:spec` 已对齐新 SPEC.1-SPEC.9 章节, 新增 `SPEC.7 Backtest 参数表`。
- `auto-factor-replicate:backtest` 已拆成 `FactorRunner.run_many` score 计算 + `run_score_backtest` 标准回测。
- `auto-factor-replicate:align` 已增加 `SPEC.7` Backtest 参数与原文/产物三方对齐。

后续原则:

- LLM / skill / pipeline / Web 只做编排、展示和审计。
- 因子值、IC、分组、净值、图表输入、cache 写入统一走 `quant_core.factor`。
- `data/pipeline/source/factor_standard` 只负责任务调度, 不再自行构建因子逻辑。

## 1. 回归 auto-factor-replicate 全流程

- [ ] 选择 2-3 个已复现因子作为 golden cases:
  - [ ] 单阶段 research_replication 因子
  - [ ] multi_stage / matrix_derived 因子
  - [ ] 有较完整原文锚点和 backtest 预期的因子
- [ ] 用新版 `auto-factor-replicate:spec` 重新生成或升级 SPEC:
  - [ ] 检查 SPEC.1-SPEC.9 章节完整
  - [ ] 检查 SPEC.6 因子集声明与 factor.py 拓扑一致
  - [ ] 检查 SPEC.7 score/backtest 参数无遗漏
- [ ] 用新版 `construct` 重新生成 factor.py 或升级已有脚本:
  - [ ] factor.py 只从 `quant_core.factor` 导入
  - [ ] `Dependency` / `Mask` 与 SPEC.5 一致
  - [ ] 多因子拓扑由 FactorRunner 正确发现
- [ ] 用新版 `backtest` 跑完整 score + backtest:
  - [ ] `score_params.json` 与 SPEC.7.1 一致
  - [ ] `params.json` 与 SPEC.7.2 一致
  - [ ] 标准产物通过 `validate_artifacts.py`
- [ ] 用新版 `align` 审计:
  - [ ] SPEC.8 锚点能对齐标准产物
  - [ ] SPEC.7 Backtest 参数能与原文/产物三方对齐
  - [ ] 发现偏差时能正确路由到 construct / backtest / standard
- [ ] 记录 regression report:
  - [ ] 每个 golden case 的通过/失败点
  - [ ] skill 文档或脚本遗漏
  - [ ] 需要沉淀到 `.data/experience/` 的经验

## 2. 标准因子数据流维护接入 quant_core.factor

- [ ] 盘点 `data/pipeline/source/factor_standard` 当前逻辑:
  - [ ] 哪些脚本自行 import standard factor.py
  - [ ] 哪些脚本自行计算 score/cache
  - [ ] 哪些脚本自行管理 cache 路径或 parquet 写入
- [ ] 定义新职责边界:
  - [ ] pipeline 只负责发现 standard 因子、排程、传参、记录运行状态
  - [ ] 因子计算统一调用 `FactorRunner`
  - [ ] 标准回测或巡检统一调用 `run_score_backtest`
  - [ ] cache 路径由 runner/settings 派生, pipeline 不手写
- [ ] 改造 factor standard 维护管线:
  - [ ] 用 StateIndex / registry 发现 standard factor
  - [ ] 用 standard 包 MANIFEST/SPEC 解析运行参数
  - [ ] 统一写 `score_params.json` / `params.json` / 运行摘要
  - [ ] 保留 pipeline 任务状态, 不保留业务计算实现
- [ ] 增加契约测试:
  - [ ] research → standard 后仍可独立 import
  - [ ] 删除 research 目录后 standard 仍能跑
  - [ ] standard cache 输出路径与旧消费端兼容或有迁移说明

## 3. Web 因子回测接入 quant_core.factor

- [ ] 盘点 Web 当前因子回测入口:
  - [ ] 后端 API route
  - [ ] 前端参数表单
  - [ ] 结果展示组件
  - [ ] 旧回测/图表数据格式依赖
- [ ] 后端改造:
  - [ ] Web 只提交 factor id + score 参数 + `FactorScoreBacktestParams`
  - [ ] 后端调用 `FactorRunner.run_many`
  - [ ] 后端调用 `run_score_backtest`
  - [ ] 回测状态写入统一 run record / StateIndex
- [ ] 前端改造:
  - [ ] 参数 UI 对齐 SPEC.7 字段命名
  - [ ] `horizons` 改为 `rebalance_period`
  - [ ] 展示标准产物: summary / ic_series / group_nav / long_nav / drawdown / charts
- [ ] 兼容与迁移:
  - [ ] 旧 Web 结果对象映射到新标准产物
  - [ ] 旧链接或历史 run 可读
  - [ ] Web 不直接读 raw, 不绕过 matrix/cache
- [ ] 回归验证:
  - [ ] 选一个 research factor 跑 Web 回测
  - [ ] 选一个 standard factor 跑 Web 回测
  - [ ] Web 结果与 CLI backtest 产物一致

## 4. 全链路稳定后迁移 auto-factor-physics 与相关复现因子

触发条件: §1-§3 的 golden cases、standard 数据流维护、Web 因子回测和基础审计全部通过后再启动。不要在主链路尚未稳定时同步改 physics 分支, 避免把问题来源混在一起。

- [ ] 盘点 `auto-factor-physics` 当前依赖:
  - [ ] canonical skill 与 Codex wrapper 是否仍引用旧 backtest / legacy `horizons`
  - [ ] 相关复现因子是否依赖旧产物路径或旧回测字段
  - [ ] 是否存在 physics 专属脚本自写 factor score / IC / NAV 逻辑
- [ ] 更新 `auto-factor-physics`:
  - [ ] SPEC / backtest / align 文档对齐 `SPEC.7` 和 `quant_core.factor`
  - [ ] 回测入口统一走 `FactorRunner.run_many` + `run_score_backtest`
  - [ ] 参数审计继承 `auto-factor-replicate:align` 的 Backtest 参数三方对齐规则
- [ ] 更新相关复现因子:
  - [ ] 将旧 SPEC 升级到 SPEC.1-SPEC.9
  - [ ] 补齐 `SPEC.7 Backtest 参数表`
  - [ ] 重新跑 construct / backtest / align
  - [ ] 对比迁移前后关键锚点, 判断是正常口径变化还是迁移 bug
- [ ] 收尾:
  - [ ] 将 physics 迁移经验沉淀到 `.data/experience/`
  - [ ] 更新 plugin-contract-audit / workflow-audit 对 physics 插件的检查项
  - [ ] 确认 physics 相关 Web / standard / cache 消费路径无旧依赖

## 5. 可能遗漏的补齐项

- [ ] 同步插件上下文:
  - [ ] 运行 `bin/sync_agent_context.py`
  - [ ] 确认 Codex wrapper 指向 canonical skill
  - [ ] 确认 `.agents/plugins/marketplace.json` 无旧描述残留
- [ ] 更新 standard skill:
  - [ ] standard 入库检查 SPEC.7 是否完整
  - [ ] standard MANIFEST 记录 score/backtest 参数来源
  - [ ] standard 入库前要求 align 的 Backtest 参数对齐无 hard fail
- [ ] 更新 scaffold / audit:
  - [ ] plugin-contract-audit 增加 `quant_core.factor` 单一计算入口检查
  - [ ] workflow-audit 检查 skill 是否仍引用 legacy `horizons`
  - [ ] scaffold audit 检查 standard factor 不依赖 research
- [ ] 更新文档:
  - [ ] `agent/skills/factor/backtest/references/data_format.md`
  - [ ] `agent/skills/factor/backtest/templates/artifacts_spec.md`
  - [ ] `factor/README.md`
  - [ ] `quant_core/factor/README.md`
  - [ ] Web 用户说明或 API 文档
- [ ] 清理 legacy:
  - [ ] 搜索并处理 `horizons`
  - [ ] 搜索并处理旧 `Phase A` 产物称呼
  - [ ] 搜索自写 NAV / forward return / IC / group return 逻辑
  - [ ] 删除或兼容旧脚本前先确认无外部入口依赖
- [ ] 增加全局回归:
  - [ ] quant_core factor 单测
  - [ ] auto-factor-replicate golden cases
  - [ ] standard factor cache 维护 dry-run
  - [ ] Web factor backtest smoke
  - [ ] auto-factor-physics smoke (仅在 §4 迁移完成后)

## 6. 建议执行顺序

1. 先跑 `auto-factor-replicate` golden cases, 验证 spec / construct / backtest / align 新链路稳定。
2. 再改 standard 数据流维护, 因为 standard 是 Web 和下游消费的稳定入口。
3. 最后改 Web, 让 Web 直接消费已经稳定的 `quant_core.factor` 标准产物。
4. 跑 scaffold / workflow / plugin contract 审计, 清掉 legacy 调用和文档残留。
5. 一切妥当后再迁移 `auto-factor-physics` 和相关复现因子, 迁移后单独做 physics smoke 与锚点回归。
