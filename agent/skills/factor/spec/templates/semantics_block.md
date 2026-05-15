# SPEC.md 语义块模板 (D1 业务语义层 — 紧随 BaseFactor header 之后)

> **使用**: 创建 `factor/research/{user}/{factor_name_snake}/SPEC.md` 时, 把以下 yaml frontmatter 块**追加在 BaseFactor 8 字段之后**, 替换 `{...}` 占位符。
>
> **枚举值**: 严格走 `references/semantics_vocab.md`, 不允许自由填写。
>
> **强制性**: 自 schema_version 1.0.0 起为**软警告** (validate_spec 报 WARN, 不阻塞), 老因子可暂不补齐。1.1.0+ 升为 FAIL, 届时统一 migration。

---

## 完整 yaml 块 (复制到 SPEC header 末尾)

```yaml
---
# ── 业务语义层 (D1) — 机器可读 ──
semantics:
  schema_version: "1.0.0"
  theme: "{single_theme}"              # 单选, 枚举见 semantics_vocab §1
  sub_logic: "{snake_case_sub_logic}"  # 自由字段, e.g. cross_section_momentum / institutional_inflow_drift
  variable_classes:                    # 多选, 至少 1 项, 枚举见 semantics_vocab §2
    - "{class_1}"
    - "{class_2}"
  factor_structure: "{single_structure}"  # 单选, 枚举见 semantics_vocab §3
---
```

## 示例 1: 资金流 + 价格未反应 (本案研究方向)

```yaml
---
semantics:
  schema_version: "1.0.0"
  theme: "capital_flow"
  sub_logic: "institutional_inflow_with_price_lag"
  variable_classes:
    - "capital_inflow"
    - "continuous_inflow"
    - "price_unresponse"
    - "tradability"
  factor_structure: "ratio"
---
```

## 示例 2: 经典横截面动量

```yaml
---
semantics:
  schema_version: "1.0.0"
  theme: "momentum"
  sub_logic: "cross_section_momentum"
  variable_classes:
    - "momentum_signal"
  factor_structure: "single"
---
```

## 示例 3: 分析师预期偏差 (现有 panyue/analyst_forecast_bias 因子可回填)

```yaml
---
semantics:
  schema_version: "1.0.0"
  theme: "expectation_gap"
  sub_logic: "consensus_minus_actual_eps"
  variable_classes:
    - "expectation_signal"
    - "quality_metric"
  factor_structure: "residual"
---
```

## 示例 4: 三通道复合 (M2 落地复杂算子时)

```yaml
---
semantics:
  schema_version: "1.0.0"
  theme: "capital_flow"
  sub_logic: "multichannel_capital_pricevol_fundamental_fusion"
  variable_classes:
    - "capital_inflow"
    - "short_alpha"
    - "quality_metric"
  factor_structure: "multi_factor_composite"
---
```

---

## 填写指引 (SPEC 苏格拉底时引导问)

1. **theme**: "这个因子的核心投资逻辑属于 6 大主题中的哪一个? 如果同时涉及多个, 哪个是主导?"
2. **sub_logic**: "在 {theme} 主题内, 这个因子更具体的子逻辑是什么? 用 snake_case 简写。"
3. **variable_classes**: "把这个因子用到的变量类全列出来 (允许多选)。" — 对照 §2 枚举勾选
4. **factor_structure**: "因子最终公式形态是单变量 / 比率 / 残差 / 条件分组 / 多因子合成中的哪一种?"

**对 matrix_derived 因子的特殊处理**: matrix_derived 中间产物可暂不填 `semantics` 块 (它是处理过程不是终态); 终端因子 SPEC 必填。validate_spec 对 `origin = matrix_derived` 不强制语义块。

---

## 与 BaseFactor 类字段对应

`semantics` yaml 块的字段在 factor.py 中由 `BaseFactor` 子类 3 个类字段 + 1 个 method 落地 (详见 `quant_core/factor/legacy.py`):

| yaml 字段 | BaseFactor 类字段 | 类型 | 说明 |
|---|---|---|---|
| `theme` | `BaseFactor.theme` | `str` | 单选枚举 |
| `sub_logic` | `BaseFactor.sub_logic` | `str` | 自由字符串 |
| `variable_classes` | `BaseFactor.variable_classes` | `tuple[str, ...]` | 多选枚举 (class 字段为 tuple 便于 frozen) |
| `factor_structure` | `BaseFactor.factor_structure` | `str` | 单选枚举 |

`BaseFactor.semantics_signature()` → `(theme, sub_logic, frozenset(variable_classes), factor_structure)` 元组, 供 D4 / D6 用。

construct skill 的 `scaffold.py` 会自动从 SPEC frontmatter 提取这 4 字段写到生成的 factor.py 类字段中 (M1 落地)。

---

## 校验 (validate_spec 软警告 → 1.1.0 后 FAIL)

```bash
.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py \
    factor/research/{user}/{name}/SPEC.md
```

`check_semantics_block` 校验项 (schema 1.0.0):
- yaml frontmatter 是否存在 + 是否含 `semantics:` 顶层节
- `theme` 是否在受控枚举内
- `variable_classes` 是否每项在受控枚举内 + 至少 1 项
- `factor_structure` 是否在受控枚举内
- `schema_version` 是否与 `semantics_vocab.md` 当前版本一致

任一不通过 → WARN (schema 1.0.0) / FAIL (schema 1.1.0+)。
