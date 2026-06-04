# ricequant_cn_eq_stock_basic_static_symbol

> 上游: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_instrument.symbol
- 数据变形描述: OV static stock display name snapshot
- 初始化时间: 2026-06-01
- 更新时间: 2026-06-01
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]]
- raw 字段: secu_code, symbol
- 提取片段: df[['secu_code', 'symbol']].drop_duplicates('secu_code')

## 3. 使用限制 + 数据局限
- 适用范围: A-share stocks from RiceQuant cn_cs_instrument
- 时间范围: static snapshot generated on 2026-06-01
- 复权方式: not adjusted
- 频率: static
- 已知局限: static latest instrument snapshot; delisted historical name changes are not versioned

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
