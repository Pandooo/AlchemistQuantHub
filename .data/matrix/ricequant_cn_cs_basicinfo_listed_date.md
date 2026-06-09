# ricequant_cn_cs_basicinfo_listed_date

> 上游: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_instrument.listed_date
- matrix 类型: raw_direct
- 数据变形描述: OV single-field snapshot
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]]
- raw 字段: secu_code, listed_date
- 提取片段: df[['secu_code','listed_date']].drop_duplicates('secu_code')

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场（不含北交所）
- 时间范围: 1970-01-01 - 1970-01-01
- 复权方式: 不复权
- 频率: static
- 已知局限: cn_cs_instrument 是当前/冻结快照，不可当作历史状态回填；listed_date 字段自身可作为静态属性使用。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
