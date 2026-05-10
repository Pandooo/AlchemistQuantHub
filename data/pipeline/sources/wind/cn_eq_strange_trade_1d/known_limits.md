# cn_eq_strange_trade_1d — 已知限制

## 1. 无 InvestorType 字段

**说明**: Wind ASHARESTRANGETRADE 只有营业部名称 (`S_STRANGE_TRADERNAME`)，无明确投资者类型标记。
gild `LC_7PercentChange` 含 `InvestorType` (机构/营业部/两融专用席位区分)。

**影响**: 交叉校验时无法按投资者类型分组对比，只能汇总层面对齐。
**建议**: 若需分类，可依营业部名称规则推断 (含"证金"/"机构"等关键词)，但精度有限。

## 2. S_STRANGE_VOLUME 单位为万股 (非手)

**说明**: Wind 原始字段 `S_STRANGE_VOLUME NUMBER(20,4)` 单位是**万股**，不是手 (100股)。
- 换算: `手数 = 万股 × 10000 / 100 = 万股 × 100`
- parquet 中保留 Wind 原始值 (万股)，下游使用时须注意单位。

**影响**: 与 gild 成交量字段直接比较前须统一单位。

## 3. BGDATE+ENDDATE 区间语义 vs gild 单日信号

**说明**: Wind 记录的是**多日异动区间**事件:
- `S_STRANGE_BGDATE`: 异动区间起始日
- `S_STRANGE_ENDDATE`: 异动区间截止日
- 同一股票可能有多行，对应不同区间

gild `LC_7PercentChange` 是**单日触发信号**: 当日涨幅 ≥ 7% 时产生一条记录。

**影响**: 两源之间不能直接按日期 JOIN，需将 Wind 区间展开到每个交易日后再对比。

**建议对齐方法** (留到 align 阶段):
```python
# 展开 Wind 区间到日级别 (需配合交易日历)
import pandas as pd
# 对每行 (wind_code, bgdate, enddate), 生成 [bgdate, ..., enddate] 中的交易日
# 再按 (wind_code, 交易日) 与 gild 信号 JOIN
```

## 4. S_VARIANT_TYPE 枚举未在 Wind references/ 中记录

**说明**: `skills/wind/references/` 下无 ASHARESTRANGETRADE 的静态字典, S_VARIANT_TYPE 枚举值未知。

**建议**: 搬运后运行 `cli recognize` 查看实际枚举值:
```bash
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_strange_trade_1d.cli recognize \
    .cache/wind/cn_eq_strange_trade_1d_raw/all.parquet
```
然后将枚举值补充到 `FIELD_INDEX.md` 和本文件。

## 5. 数据实际起始时间未知

**说明**: 搬运前无法确认 `min(S_STRANGE_ENDDATE)` 的实际值。
预计约 2003 年前后 (龙虎榜制度 2005 年正式引入，部分异动数据可能更早)。
搬运后须检查并记录。
