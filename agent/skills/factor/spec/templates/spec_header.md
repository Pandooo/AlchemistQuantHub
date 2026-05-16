# SPEC.md 头部模板 (复制到因子 SPEC.md 第 1 块)

> **使用**: 创建 `factor/research/{user}/{factor_name_snake}/SPEC.md` 时, 把以下块复制到文件开头, 替换 `{...}` 占位符. 8 字段与 `quant_core.factor.BaseFactor` 子类 class 字段强制一一对应, construct skill `scaffold.py` 直接从 header 提取生成 factor.py.

```markdown
# SPEC — {factor_name_snake}

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `ANALYST_FORECAST_BIAS`             ← UPPER_SNAKE, 全局唯一索引, cache / standard 入库 key
> - **factor_name**: `分析师预期偏差`                     ← 中文名, web 前端展示
> - **author**: `panyue`                                 ← 因子作者 (与 factor/research/{user}/ 目录一致)
> - **version**: `0.1.0`                                  ← SemVer, SPEC 每次 fork 同步 bump
> - **category**: `value`/`profit`/`momentum`/`liquidity`/`growth`/`other`   ← 单选, 影响 standard 入库 factor/standard/{category}/
> - **market**: `CN_STOCK`/`CN_FUT`/`CN_OPT`/`CN_BOND`/`CN_CB`/`CN_FUND`/`MULTI`   ← 资产类型
> - **frequency**: `D`/`W`/`M`/`Q`/`Y`                    ← 因子值更新频率; runner 据此 filter 调仓日 (空=日频)
> - **description**: `一句话经济逻辑`                     ← ≤ 80 字, web 前端摘要
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `research_replication` / `matrix_derived`   ← research_replication=研报复现; matrix_derived=matrix 公式直接衍生
> - **来源报告**: `{报告简称}（{机构}）`              ← 研报复现必须; 自研/衍生留空
> - **文献ID**: `{doc_id}`                            ← 研报复现必须; 从 prompt 透传, 用于 literature↔research 单向溯源
> - **因子族**: `{family_id}`                         ← 可选; 同机构系列研报标注
> - **风格预分类**: `{自由填写}`                      ← 可选元信息, **不校验不词表** (agent 用于经验前视检索 / web 弱过滤; model 域 4 字段强语义另走 quant_core.model)
> - **架构路径**: `single_stage` / `multi_stage`        ← §1.3 框架选择决策; multi_stage = 含 matrix_derived 中间因子
> - **架构依据**: `{计算拓扑描述 + 判定理由}`             ← §1.3 决策记录
```

## 命名规则

- `factor_name_snake` (目录名 + SPEC 文件名) 用 snake_case 全小写
- `factor_code` (BaseFactor 字段) 用 UPPER_SNAKE_CASE — 二者派生关系: `factor_code = factor_name_snake.upper()`
- 例: 目录 `factor/research/panyue/analyst_forecast_bias/` ↔ `factor_code = "ANALYST_FORECAST_BIAS"`

## 单因子 vs 多因子

- **单因子模式**: SPEC header 8 字段对应**唯一** Factor 类 (类名 `Factor`)
- **多因子模式**: header 8 字段对应**主因子** (类名 `Factor`), 同 factor.py 含其他 Factor 子类 — 同时使用 `templates/multi_factor_declaration.md` 模板填 SPEC §2.7
