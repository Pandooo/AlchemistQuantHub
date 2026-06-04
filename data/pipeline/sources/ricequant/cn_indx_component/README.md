# cn_indx_component matrix build

## 用途

从 [[raw/ricequant/cn_indx_component/README|RiceQuant 指数成分事件快照]] 构建主要指数成分变动 matrix，并可用 申万一级 `801xxx.INDX` 指数成分构建股票行业归属 matrix。

## 入口

```bash
.venv/bin/python3 -m data.pipeline.sources.ricequant.cn_indx_component.build_component_matrices
.venv/bin/python3 -m data.pipeline.sources.ricequant.cn_indx_component.build_component_matrices --sw1-industry
```

## 输出

- `.data/matrix/ricequant_cn_eq_stock_index_component_event_<index>_member.parquet`
- `.data/matrix/ricequant_cn_eq_stock_industry_sw1_firstindustrycode.parquet`
- 同名 `.md`

## 规则

- 只做 raw 到 matrix 的确定性转换，不拉取 RiceQuant raw。
- 每个事件日保存完整成分状态，`1` 表示成员，`NaN` 表示显式非成员。
- SW1 行业 matrix 仅使用 `801010-801230`、`801710-801790`、`801880`、`801890`、`801950-801980` 这 38 个申万一级行业指数；`ann_date == biz_date == 成分快照日`，值为 `801xxx` 数字行业代码。
- 消费端应使用 `MatrixAdapter.load_state_panel()` 或 `state_at()` 展开到交易日历。
