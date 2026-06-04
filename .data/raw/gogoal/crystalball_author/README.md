---
matrix_schema:
  symbol_col: author_id
  form: OV
  field_roles:
    symbol: author_id
---

# crystalball_author (水晶球奖研究员表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_crystalball_author` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| author_id | 研究员ID | int | 对应研究员信息表(rpt_author_information)中的研究员ID(author_id)字段 |
| author | 研究员 | varchar |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的机构代码（organ_id） |
| organ_name | 机构简称 | varchar |  |
| report_year | 获奖年度 | int |  |
| list_type | 榜单类型 | int |  |
| industry_code | 水晶球奖行业代码 | int | 对应水晶球奖行业，非行业则为null |
| industry_name | 水晶球奖行业名称 | varchar |  |
| prize_awarded | 获奖名次 | varchar |  |
| is_in_team | 是否为研究团队 | int |  |

## 枚举值定义与算法说明

### list_type (榜单类型)

```
代码	中文名
1	总榜单
2	公募榜单
3	非公募榜单
```

### industry_code (水晶球奖行业代码)

```
代码	中文名
1001	宏观经济
1002	策略研究
1003	金融工程及衍生品研究
1004	债券
1005	农林牧渔
1006	食品饮料
1007	纺织和服饰
1008	轻工造纸
1009	煤炭开采
1010	石油化工
1011	基础化工
1012	电子
1013	非金属类建材
1014	钢铁
1015	有色金属
1016	家电、休闲品和奢侈品
1017	汽车及零部件
1018	机械
1019	电力设备
1020	医药生物
1021	公用事业
1022	建筑和工程
1023	交通运输
1024	通信
1025	计算机
1026	批发和零售贸易
1027	银行
1028	非银行金融机构
1029	房地产
1030	社会服务业
1031	传播与文化
1032	中小盘
1033	军工
1034	新能源
1035	环保
1036	新三板
1037	海外
1038	金牌领队
1040        新兴产业
```

### is_in_team (是否为研究团队)

```
代码	是否团队
1	是
0	否
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/crystalball_author/all.parquet')
```
