# SPEC.md 头部模板 — model 域

> **使用**: 创建 `model/research/{user}/{name}/SPEC.md` 时, 复制本块到文件开头. 与
> `quant_core.model.legacy.BaseModel` 类字段强制一一对应, construct skill 的 scaffold_model.py
> 直接从 header 提取生成 model.py.

```markdown
# SPEC — {model_name_snake}

> **用途**: 人与助理在动代码之前对齐逻辑的 model 合约文件.

## §2.1 header (BaseModel 必填 8 字段)

- model_code: `EXAMPLE_LINEAR_COMBO`        ← UPPER_SNAKE, 全局唯一索引
- model_name: `示例线性组合 model`             ← 中文名 web 展示
- author: `panyue`                          ← 与 model/research/{user}/ 一致
- version: `0.1.0`                          ← SemVer, SPEC 每次 fork 同步 bump
- category: `equity_alpha`                  ← 单选, 影响 standard 入库 model/standard/{category}/
- market: `cn_eq`/`cn_fut`/`multi`           ← 资产范围
- frequency: `daily`/`weekly`/`monthly`      ← model 评估频率
- description: `一句话经济逻辑`               ← ≤ 80 字 web 摘要

## §2.2 业务语义 (BaseModel 必填 4 字段 — model 域独有强约束)

- theme: `momentum_x_volatility`            ← 见 references/semantics_vocab.md §1
- sub_logic: `cross_factor_combo`           ← §2
- variable_classes: `("price",)`            ← §3, tuple 可多选
- factor_structure: `linear`                ← §4

## §2.3 SPEC 独有字段 (BaseModel 无)

- origin: `factor_combo` / `hybrid`         ← factor_combo=纯因子集; hybrid=因子集+raw matrix
- scorer_hint: `linear` / `tree` / `nn` / `combine` / `custom`   ← model-train 选 scorer 用
- 来源类型: `research_replication` / `self_built`
- 来源报告: `{报告简称}（{机构}）`                          ← research_replication 必填
- 文献ID: `{doc_id}`                          ← research_replication 必填
```

## 命名规则

- `{model_name_snake}` (目录名 + SPEC 文件名) 用 snake_case
- `model_code` 用 UPPER_SNAKE_CASE — 二者派生关系: `model_code = model_name_snake.upper()`
- 例: 目录 `model/research/panyue/example_linear_combo/` ↔ `model_code = "EXAMPLE_LINEAR_COMBO"`
