---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: info_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: info_date
    symbol: secu_code
---

# cn_cs_announcement — A股公告

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_announcement(codes, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 22 个分区文件

## 用途

提供上市公司公告的结构化元数据，常用于：

- 事件驱动策略：按公告类型（业绩预告、重组、增减持等）筛选事件窗口
- 信息不对称研究：基于公告披露时间分析市场反应
- 文本分析前置过滤：通过 `category` 和 `title` 快速定位目标公告，再下载全文
- 公告密度特征：统计单位时间内公告数量作为信息活跃度因子

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_announcement/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 134 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 公告日期 |
| media | object | 披露媒体（如上交所、深交所官网） |
| category | float64 | 公告分类编码（米筐内部分类体系） |
| title | object | 公告标题 |
| language | object | 语言（如 `cn`、`en`） |
| file_type | object | 文件类型（如 `pdf`、`html`） |
| info_type | object | 信息类型（细分的公告子类） |
| announcement_link | object | 公告原文链接 |
| create_tm | datetime64 | 公告创建时间（原始时间戳） |
| rice_create_tm | datetime64 | 米筐入库时间 |

## 主键

`(secu_code, date, title)`

> 注意：同一股票同一日期可能有多条公告，以 `title` 区分。极少数情况下同标题重复披露，需额外去重。

## 已知限制

- `category` 为数值编码，需参考米筐文档对照分类含义，本地未存储分类说明表
- `announcement_link` 为外部链接，长期有效性不保证（部分交易所链接存在过期风险）
- 部分历史早期公告的 `create_tm` 精度较低（仅到日）
- 不含公告正文内容，需通过 `announcement_link` 单独抓取

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_announcement(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2023-12-31",
)
# 按分类筛选业绩预告（category 编码需查文档确认）
# df_perf = df[df["category"] == xxx]
```
