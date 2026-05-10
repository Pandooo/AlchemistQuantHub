# 钢联 MDS API 3.0 接口参考

> 提炼自钢联官方《MDS数据服务API接口文档》。完整文档请联系钢联数据服务获取。

---

## 统一端点

```
POST https://mds.mysteel.com/dynamic/order/api/JObfHKN/A
```

所有请求共用同一个 URL，通过 **Header `infoOrData`** 切换两种模式:
- `info` — 方法 I: 获取指标信息 (目录遍历)
- `data` — 方法 II: 获取指标数据 (时序数据)

### 公共请求头

| Header | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `Content-Type` | string | 是 | `application/json` |
| `accessTokenSign` | string | 是 | 访问令牌，由钢联数据服务分配 |
| `infoOrData` | string | 是 | `info` 或 `data`，决定请求模式 |

---

## 方法 I: 获取指标信息 (infoOrData = "info")

分页遍历已购买/授权的全量指标目录，返回指标元数据。

### 请求体

```json
{
  "pageNum": 1,
  "pageSize": 200,
  "includeInfo": true
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `pageNum` | int | 是 | 页码，从 1 开始 |
| `pageSize` | int | 是 | 每页条数，最大 200 |
| `includeInfo` | bool | 否 | 是否返回指标维度信息 (默认 true) |

### 响应体

```json
{
  "code": "200",
  "success": true,
  "message": "SUCCESS",
  "data": {
    "total": 12345,
    "list": [
      {
        "indexCode": "ID00001234",
        "indexName": "螺纹钢:HRB400E 20mm:上海",
        "breed": "螺纹钢",
        "frequency": "日",
        "unit": "元/吨",
        "source": "钢联数据",
        "city": "上海",
        ...
      }
    ]
  }
}
```

### 指标元数据关键字段

以下为最常用的 ~20 个字段，完整列表约 80+ 字段:

| 字段名 | 类型 | 说明 | 示例 |
|--------|------|------|------|
| `indexCode` | string | 指标唯一编码 (用于数据获取) | `"ID00001234"` |
| `indexName` | string | 指标全名 | `"螺纹钢:HRB400E 20mm:上海"` |
| `breed` | string | 品种 | `"螺纹钢"` |
| `frequency` | string | 数据频度 | `"日"` / `"周"` / `"月"` |
| `unit` | string | 计量单位 | `"元/吨"` / `"万吨"` |
| `source` | string | 数据来源 | `"钢联数据"` |
| `city` | string | 城市 | `"上海"` |
| `province` | string | 省份 | `"上海市"` |
| `port` | string | 港口 | `"青岛港"` |
| `cp` | string | 企业/厂商 | `"宝钢"` |
| `startDate` | string | 数据起始日期 | `"2010-01-04"` |
| `endDate` | string | 数据截止日期 | `"2026-04-15"` |
| `updateDate` | string | 最近更新日期 | `"2026-04-15"` |
| `status` | string | 指标状态 | `"正常"` / `"停更"` |
| `categoryFirst` | string | 一级分类 | `"黑色金属"` |
| `categorySecond` | string | 二级分类 | `"建筑钢材"` |
| `categoryThird` | string | 三级分类 | `"螺纹钢"` |
| `specification` | string | 规格 | `"HRB400E 20mm"` |
| `dataType` | string | 数据类型 | `"价格"` / `"库存"` / `"产量"` |
| `region` | string | 区域 | `"华东"` |
| `country` | string | 国家 | `"中国"` |

---

## 方法 II: 获取指标数据 (infoOrData = "data")

批量获取指标的时序数据，单次最多 150 个 indexCode。

### 请求体

```json
{
  "indexCodes": ["ID00001234", "ID00005678"],
  "startTime": "2024-01-01",
  "endTime": "2024-12-31",
  "order": "asc"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `indexCodes` | string[] | 是 | 指标编码列表，**最多 150 个** |
| `startTime` | string | 是 | 开始日期，格式 `YYYY-MM-DD` |
| `endTime` | string | 是 | 结束日期，格式 `YYYY-MM-DD` |
| `order` | string | 否 | 排序方式: `"asc"` (默认) / `"desc"` |

### 响应体

```json
{
  "code": "200",
  "success": true,
  "message": "SUCCESS",
  "data": [
    {
      "indexCode": "ID00001234",
      "indexName": "螺纹钢:HRB400E 20mm:上海",
      "unit": "元/吨",
      "frequency": "日",
      "dataList": [
        {
          "publishTime": "2024-01-02",
          "dataValue": "3850.00"
        },
        {
          "publishTime": "2024-01-03",
          "dataValue": "3860.00"
        }
      ]
    }
  ]
}
```

### dataList 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `publishTime` | string | 数据发布日期，格式 `YYYY-MM-DD` |
| `dataValue` | string | 数据值 (字符串格式，需自行转换为数值；空值为 `""` 或 `null`) |

**注意事项:**
- `dataValue` 返回字符串类型，解析时需处理空字符串和 null
- 单次请求 indexCodes 超过 150 个会报错，需客户端分批
- 请求间隔建议 ≥300ms，避免触发频率限制
- 日期范围过大时单个指标的 dataList 可能包含数千条记录

---

## 错误处理

| code | 含义 | 处理方式 |
|------|------|---------|
| `200` | 成功 | — |
| 非 200 + message 含 `token`/`sign` | Token 无效或过期 | 重新获取 accessTokenSign |
| 其他非 200 | 业务错误 | 重试 (客户端默认 3 次) |

---

## 客户端封装

```python
from data.pipeline.clients.mysteel_client import create_mysteel_mds_client

client = create_mysteel_mds_client()

# 目录遍历
catalog = client.fetch_catalog_all(page_size=200)

# 数据获取 (单批 ≤150)
resp = client.fetch_data(["ID00001234"], "2024-01-01", "2024-12-31")

# 数据获取 (自动分批)
all_data = client.fetch_data_batch(large_code_list, "2024-01-01", "2024-12-31", batch_size=150)
```
