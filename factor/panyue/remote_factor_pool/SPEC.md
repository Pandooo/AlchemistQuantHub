# SPEC: 远程三方因子池

## §1 概述

| 属性 | 值 |
|------|-----|
| 名称 | remote_factor_pool |
| 来源 | 五家券商远程因子池 (GF/ZXJT/HY/DF/FZ) |
| 类型 | 第三方预计算因子值 (origin=third_party_score) |
| 研究状态 | 已标准化入库 (264/264) |
| 暂停推进 | 无 |
| 版本 | v0.4 |

## §2 数据源

| 券商 | broker_id | 因子数 | 类型 |
|------|-----------|--------|------|
| 广发 | gf | 107 | 高频微观结构因子 |
| 中信建投 | zxjt | 95 | 行为金融 + 高频因子 (163 远端可用, 68 因共享表架构/远端 SQL 错误未拉取) |
| 华源 | hy | 6 | 深度学习综合打分 |
| 东方 | df | 14 | 多模型打分 |
| 方正 | fz | 42 | 多因子选股系列 |

## §3 因子封装

每个远程因子封装为 BaseFactor 子类:
- `origin = "third_party_score"`
- `dependencies = (Dependency("<matrix_name>", window=1),)`
- `calc()` 返回当日截面 (passthrough, 无计算逻辑)
- matrix 命名: `remote_<broker>_<factor_code>`
- 动态注册: `load_all_remote_factors()` 扫描 `.data/matrix/remote_*.parquet` 自动生成 BaseFactor 子类
- 工厂函数: `make_remote_factor(broker, factor_code)` 可单独生成

## §4 数据管线

```
远程 DB → data.pipeline.sources.remote_factor.fetcher.fetch_and_build()
  → .data/raw/remote_factor/<broker>/<factor>/score.parquet
  → .data/matrix/remote_<broker>_<factor>.parquet (MultiIndex ann_date==biz_date)

批量: batch_fetch_and_build(broker, factor_codes)
探索: data.pipeline.sources.remote_factor.explorer.{list_factors, describe_factor, sample_factor}
```

## §5 券商连接

| 券商 | 协议 | 备注 |
|------|------|------|
| GF/ZXJT/HY/DF | MySQL (pymysql) | 连接配置在 config.yaml |
| FZ | factor_reader SDK | token 认证, 按日拉取 |

## §6 标准化

264 个因子全部通过简化分支入库 (third_party_score, 无 backtest/align):
- 标准包路径: `.data/factor/code/other/remote_<broker>_<factor_code>/v1/factor.py`
- 结果缓存路径: `.data/factor/result/other/remote_<broker>_<factor_code>/score.parquet`
- 入库脚本: `agent/skills/factor/standard/scripts/batch_standardize_remote.py`
- 契约校验: verify_standard.py 11/11 PASS (全部 264 个)

| 券商 | 入库数 | category |
|------|--------|----------|
| GF | 107 | other |
| ZXJT | 95 | other |
| HY | 6 | other |
| DF | 14 | other |
| FZ | 42 | other |

## §7 版本记录

| 版本 | 日期 | 变更 |
|------|------|------|
| v0.1 | 2026-06-10 | 初始版本: 五家券商接入, 数据管线 + BaseFactor 封装 |
| v0.2 | 2026-06-10 | 全量批量拉取 332 因子 + 动态 BaseFactor 注册 |
| v0.3 | 2026-06-10 | 全量拉取完成 264/332 因子, 修复路径解析 (REPO_ROOT), 重拉 ZXJT PRS/SACov + GF ftrans9 成功 |
| v0.4 | 2026-06-10 | 264 个因子全部标准化入库 (batch_standardize_remote.py), 11 项契约校验全通过, StateIndex 289 个标准因子 |
