---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# author_honor (研究员荣誉明细表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_author_honor` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| author_id | 研究员ID | int | 对应研究员信息表(rpt_author_information)中的研究员ID(author_id)字段 |
| author | 研究员 | varchar |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的机构代码（organ_id） |
| organ_name | 机构简称 | varchar |  |
| stock_code | 组合代码 | varchar | 股票/新财富行业/宏观代码 |
| stock_name  | 组合简称 | varchar |  |
| stock_type | 组合类型 | int |  |
| honor_type | 荣誉类型 | int |  |
| begin_date | 开始日期 | date | 研究员荣誉有效区间的起始日，也是该条数据的计算时点 |
| end_date | 结束日期 | date | 研究员荣誉有效区间的截止日 |

## 枚举值定义与算法说明

### stock_code (组合代码)

```
代码 说明
0100 采掘业
0200 传播与文化
0300 电子
0400 房地产
0500 纺织和服装
0600 非金属类建材
0700 钢铁
0800 环保
0900 计算机
1000 家电
1100 建筑和工程
1200 交通运输仓储
1300 金融
1400 农林牧渔
1500 批发和零售贸易
1600 汽车和汽车零部件
1700 社会服务业
1800 石油化工
1900 食品饮料
2000 电力、煤气及水等公用事业
2100 通信
2200 医药生物
2300 有色金属
2400 轻工造纸
2500 宏观经济
2600 债券研究
2700 机械
2800 基础化工
2900 策略研究
3000 金融工程
3100 电力设备与新能源
3200 公路港口航运
3300 航空运输
3400 煤炭开采
3500 银行
3600 衍生品研究
3700 非银行金融
3800 固定收益研究
3900 军工
4000 中小市值研究
注释：行业为新财富行业分类
```

### stock_type (组合类型)

```
数值 说明 注释
1 股票 （仅针对honor_type为1和6的荣誉类型）
2 行业/宏观/债券 行业为新财富行业分类
```

### honor_type (荣誉类型)

```
数值 说明
1 个股核心研究员
2 行业核心研究员
3 宏观核心研究员
4 金融工程核心研究员
6 最新1年核心研究员
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/author_honor/all.parquet')
```
