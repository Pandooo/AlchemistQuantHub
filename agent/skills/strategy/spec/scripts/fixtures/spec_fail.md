# SPEC — bad_strategy

> **用途**: 故意缺章节, 用于验证 validate_spec 退出码 2.
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `bad_strategy`           ← 错: 不是 UPPER_SNAKE
> - **strategy_name**: `坏策略`
> - **author**: `panyue`
> - **version**: `1.0`                          ← 错: 不是 SemVer
> - **category**: `mystery`                    ← 错: 不在合法集
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: 测试用
>
> - **来源类型**: `research_replication`        ← 但缺文献ID + 来源报告
> - **来源报告**: `{报告简称}（{机构}）`        ← 占位未填
> - **文献ID**: `{doc_id}`                       ← 占位未填

## 1. 来源
- 无.

## 2. 策略逻辑
随便.

## 3. 参数词汇表

| 参数 | 含义 |
|---|---|
| `xxx` | 啥 |

## 4. 信号定义+调仓
没有公式.

## 5. 数据合约
- `gild_cn_eq_index_quote_1d_close_price`

## 9. 回测区间与预期
- 预期 Sharpe: 10 ~ 50      ← 异常高

(缺 SPEC.6 SPEC.7 SPEC.10 章节)
