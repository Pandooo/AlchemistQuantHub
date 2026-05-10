# 基金基础数据指标映射 (THS_BD)

> 来源: 超级命令终端 → 基础数据 → 基金理财
> 验证日期: 2026-04-01
> Pipeline: `data/pipeline/sources/ifind/cn_fund/`

## API 接口

- **端点**: POST `https://quantapi.51ifind.com/api/v1/basic_data_service`
- **函数**: THS_BD
- **请求格式**: `indipara` 数组格式（**不是** `indicators` 字符串！）

```json
{
  "codes": "000001.OF,000002.OF",
  "indipara": [
    {"indicator": "ths_fund_short_name_fund", "indiparams": []},
    {"indicator": "ths_fund_full_name_fund", "indiparams": []}
  ]
}
```

## 重要发现

### 请求格式
- THS_BD 基金数据**必须**使用 `indipara` 数组格式
- 使用 `indicators` 字符串格式会返回 errorcode -4210
- `ThsClient.ths_bd()` 方法使用 `indicators`，基金数据需直接调用 `client._post('/basic_data_service', payload)`

### 响应格式
- `tables[]` 每个元素对应一只基金
- `tables[i].thscode` = 基金代码（如 "000001.OF"）
- `tables[i].table` = 字典，key 为指标名，value 为单元素列表
- `dataVol` = codes数量 × indicators数量

### 基金代码后缀
- `.OF` — 场外基金（绝大多数公募基金）
- `.SH` / `.SZ` — 场内交易的 ETF/LOF

### 单次限制
- THS_BD: 10,000 行
- 每批最大 codes 数 = 10,000 ÷ indicators数量
- 16 个指标时: 每批最多 625 只基金

## 基金代码列表获取

### 方法: data_pool p03291 (板块成份)

使用 `data_pool` p03291 报表，以基金分类 sectorId 作为 `blockname`：

```json
{
  "reportname": "p03291",
  "functionpara": {"date": "20260401", "blockname": "051001021"},
  "outputpara": "p03291_f002,p03291_f003"
}
```

### 基金分类 sectorId 映射

| 分类 | blockname (sectorId) | 基金数量 (2026-04-01) |
|------|---------------------|---------------------|
| 股票型开放式基金 | 051001021 | 6,525 |
| 债券型开放式基金 | 051001022 | 7,801 |
| 混合型开放式基金 | 051001023 | 9,218 |
| 指数型开放式基金 | 051001025 | 6,098 |
| 货币市场基金 | 051001012 | 970 |
| QDII基金 | 051001005 | 710 |

> 注意: 分类间有重叠（如指数型与股票型），去重后约 24,631 只

### 浏览器端隐藏接口 (仅参考)

```
GET https://quantapi.10jqka.com.cn/quantapigw/data_browser_web/plate_tree/get_plate_data_v2
  ?sectorId={id}&filterFlag=name,py,thscode
```

此接口需浏览器 session cookie 认证，不适合 pipeline 使用。`data_pool` p03291 是稳定替代。

## 已验证指标 (16个)

| # | iFinD 指标名 | 简化列名 | 中文名 | 参数 |
|---|-------------|---------|--------|------|
| 1 | ths_fund_short_name_fund | fund_short_name | 基金简称 | 无 |
| 2 | ths_fund_full_name_fund | fund_full_name | 基金全称 | 无 |
| 3 | ths_fund_code_fund | fund_code | 基金代码 | 无 |
| 4 | ths_fund_establishment_date_fund | establishment_date | 基金成立日 | 无 |
| 5 | ths_fund_expiry_date_fund | expiry_date | 基金到期日 | 无 |
| 6 | ths_fund_supervisor_fund | supervisor | 基金管理人 | 无 |
| 7 | ths_fund_mandator_fund | mandator | 基金托管人 | 无 |
| 8 | ths_invest_type_first_classi_fund | invest_type_first | 投资类型(一级) | 无 |
| 9 | ths_invest_type_second_classi_fund | invest_type_second | 投资类型(二级) | 无 |
| 10 | ths_tzlxsjfl_fund | invest_type_third | 投资类型(三级) | 无 |
| 11 | ths_is_original_fund_fund | is_original | 是否初始基金 | 无 |
| 12 | ths_isindexfund_fund | is_index | 是否指数基金 | 无 |
| 13 | ths_is_grylj_fund | is_grylj | 是否个人养老金基金 | 无 |
| 14 | ths_invest_area_fund | invest_area | 投资区域 | 无 |
| 15 | ths_fund_original_code_fund | original_code | 基金初始代码 | 无 |
| 16 | ths_perf_comparative_benchmark_fund | perf_benchmark | 业绩比较基准 | 无 |

## 指标命名规律

基金指标命名模式: `ths_{field}_fund`

注意不规则命名:
- `ths_tzlxsjfl_fund` — 三级分类，不遵循 `ths_invest_type_third_*` 模式
- `ths_fund_supervisor_fund` — "supervisor" 对应基金管理人（不是托管人）
- `ths_fund_mandator_fund` — "mandator" 对应基金托管人（不是管理人）
- `ths_isindexfund_fund` — 驼峰式，不是 `ths_is_index_fund_fund`

## 指标树结构 (基础数据 → 基金理财)

从终端可见的指标分类树:
```
基金理财
├── 基本资料
│   ├── 基金概况 ← 主要指标来源
│   ├── 相关机构
│   ├── 基金分类
│   ├── 重要日期
│   ├── 基金费率
│   ├── LOF/ETF/分级/保本/QDII/REITs/阳光私募
│   └── ...
└── ...
```

## 浏览器操作路径

1. 导航到 `#/BasicData`
2. 标的范围下拉切换: `股票` → `基金理财`
3. 标的分类树展开: 开放式基金 → 各子分类
4. 指标树展开: 基本资料 → 基金概况/相关机构/基金分类/重要日期
5. 点击 "生成并取数"

## 数据质量说明

- `expiry_date`: 大部分为空（多数基金无固定到期日）
- `invest_type_third`: 约 16% 为空
- `invest_area`: 约 97% 为空（仅 QDII 基金有值）
- `establishment_date`: 格式 YYYYMMDD（如 "20130614"）
