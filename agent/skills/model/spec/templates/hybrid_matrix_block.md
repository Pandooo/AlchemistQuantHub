# SPEC §5 matrix 依赖模板 (hybrid origin 用)

> **使用**: 当 model `origin = hybrid` (因子集 + 直接 raw matrix 字段) 时必填. 纯
> `factor_combo` (origin=factor_combo) **不需要**本段.

```markdown
## §5 matrix 依赖 (hybrid origin 强制)

| matrix 全名 | window | rationale | factor 替代品 (若有) |
|---|---|---|---|
| gild_cn_eq_stock_quote_1d_volume | 60 | 流动性过滤 (低成交剔除) | TURNOVER_60 (若已 standard) |
| gild_cn_eq_stock_fundamental_pe_ratio | 1 | 估值过滤层 | PE_NORMALIZED (若已 standard) |

> **审计建议** (align skill 会问): 上述 matrix 字段是否可以挪到 factor 层 (新建一个
> factor 复现该字段) 而非 model 直读? 通常的优先级:
> 1. **首选**: 抽出一个新 factor (single-stage), 入 standard 库
> 2. **次选**: 用现有 factor 替代
> 3. **最后**: 才走 hybrid model 直接读 matrix

直接读 matrix 的合理场景 (≤ 3 个):
- 过滤层 (e.g. 流动性下限) — 不入 score 公式只做样本筛选
- 状态变量 (e.g. 行业 dummy) — 与 model.predict 输出无单调关系
- 跨频率信号 (e.g. 月频财报 → 日频 model) — 通过 matrix.shift_factor 自然防前视

### §5.1 防前视

- 每个 matrix 字段必须显式声明 PIT 安全性 (与 factor 域 SPEC §6 同款审计)
- model.predict 内部访问 data 参数时, 仅消费 t 时点及之前的值
```
