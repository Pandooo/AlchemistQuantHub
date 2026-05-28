# SPEC.6 多因子声明模板 (多因子模式必填)

> 适用: 单 factor.py 内多 Factor 类场景 — 一篇研报含多个独立子因子 / 同 SPEC 内对照实验 / 同一逻辑参数化变体.

## 约束

- 主 Factor 类**必须命名为 `Factor`** (BaseFactor 子类), SPEC header 8 字段对应主 Factor
- 其他 Factor 子类**任意命名** (推荐 `FactorXxx` / `MomentumNeutralFactor` 等), 各自独立 factor_code / dependencies / calc
- 各 Factor 类共享 author / market (允许独立 version / category / frequency / description)
- **factor_code 全局唯一**: `FactorClassRegistry().discover()` 会 raise 冲突

## 复制到 SPEC.md 6 因子集声明段

```markdown
## 6 因子集声明

### 6.1 多因子声明

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description |
|---|---|---|---|---|---|
| `Factor` (主) | `MOMENTUM_1M` | 1月动量 | momentum | M | 月末 21 日 close 收益率 |
| `MomentumNeutralFactor` | `MOMENTUM_1M_NEUTRAL` | 1月动量(行业中性) | momentum | M | 主因子 + 申万一级中性化 |
| `MomentumQnormFactor` | `MOMENTUM_1M_QNORM` | 1月动量(qnorm 标准化) | momentum | M | 主因子 + rank-based normal score |
```

> 每个 Factor 类用 SPEC.4.x 的 1 小节分别说明因子定义 (e.g. 4.1 主因子, 4.2 对照因子), SPEC.8 预期分别列各因子的 IC/IR.
