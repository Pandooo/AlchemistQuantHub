# 聚源数据库 (JYDB) 数据字典总览

> 数据字典网站: https://dd.gildata.com/ (账号配置见 `config/settings.yaml` 的 `data_sources.gild.dict_username/dict_password`, 模板在 `config/settings.example.yaml`; 凭据不入 git)
> 产品 ID: 8 (聚源新版数据库), 共 32 个一级分类

## 编码体系

聚源数据库使用内部编码系统，**不直接使用市场通用代码**（如 600519.SH）。

### 核心编码

| 编码字段 | 含义 | 全局唯一性 | 说明 |
|---------|------|----------|------|
| **InnerCode** | 证券内部编码 | 全局唯一 | 同一公司的 A 股、B 股、H 股各有独立 InnerCode |
| **CompanyCode** | 公司内部编码 | 全局唯一 | 同一公司所有证券品种共享一个 CompanyCode |
| **SecuCode** | 证券代码 | 同市场内唯一 | 纯数字（如 "600519"），不含交易所后缀 |
| **SecuMarket** | 证券市场 | — | 常量值，如 83=上交所, 90=深交所 |
| **SecuCategory** | 证券类别 | — | 常量值，如 1=股票, 8=基金, 6=债券 |

### SecuMain — 证券主表（全局枢纽）

所有业务表通过 `InnerCode` 或 `CompanyCode` 关联到 SecuMain。

| 字段 | 类型 | 说明 |
|------|------|------|
| InnerCode | number(10) | 证券内部编码 (PK) |
| CompanyCode | number(10) | 公司代码 |
| SecuCode | varchar2(30) | 证券代码 |
| ChiName | varchar2(200) | 中文名称 |
| SecuAbbr | varchar2(100) | 证券简称 |
| SecuMarket | number(10) | 证券市场 |
| SecuCategory | number(10) | 证券类别 |
| ListedDate | date | 上市日期 |
| ListedState | number(10) | 上市状态 |
| ListedSector | number(10) | 上市板块 |
| ISIN | varchar2(20) | ISIN 代码 |

**过滤条件示例**:
```sql
-- A 股
WHERE SecuCategory = 1 AND SecuMarket IN (83, 90)
-- 公募基金
WHERE SecuCategory = 8
-- 指数
WHERE SecuCategory = 4
```

### 常量表 — CT_SystemConst

所有 `number(10)` 类型的分类字段（如 SecuMarket、SecuCategory、IfMerged 等）的含义需查询此表解码。

| 字段 | 说明 |
|------|------|
| LB | 类别编码（对应目标表字段的分类维度） |
| LBMC | 类别名称 |
| DM | 代码值 |
| MS | 含义描述 |

**常用常量映射**:
- `LB=201` SecuMarket: 83=上海证券交易所, 90=深圳证券交易所
- `LB=301` SecuCategory: 1=股票, 4=指数, 6=债券, 8=基金
- `LB=207` IfMerged: 1=合并, 2=母公司
- `LB=1467` EnterpriseType: 1=一般企业, 2=商业银行, 3=证券公司, 4=保险公司

## 关键分类目录

| 分类 ID | 名称 | 核心表 | 本项目关注 |
|---------|------|--------|----------|
| 132 | 上市公司基本资料 | LC_StockArchives | ✅ |
| 137 | 上市公司财务报表 | LC_BalanceSheetAll, LC_IncomeStatementAll, LC_CashFlowStatementAll | ✅ |
| 138 | 上市公司财务报表附注 | LC_BalanceSheetPSCN, LC_IncomeStatementPSCN | ✅ |
| 187 | 公募基金基本资料 | MF_FundArchives | ✅ |
| 194 | 公募基金投资组合 | MF_KeyStockPortfolio, MF_StockPortfolioDetail | ✅ |
| 236 | 指数基本资料 | LC_IndexBasicInfo | ✅ |
| 239 | 指数权重信息 | LC_IndexComponentsWeight | ✅ |
| 543 | 指数成份构成 | LC_IndexComponent | ✅ |
| 240 | 宏观行业常规 | ED_ConsumerPriceIndex, ED_ProducerPIForMP | ✅ |
| 172 | 债券收益率曲线 | Bond_SAPYieldCurve | ✅ |

## 通用字段约定

| 字段 | 出现位置 | 含义 |
|------|---------|------|
| XGRQ | 几乎所有表 | 更新时间（数据维护用） |
| JSID | 几乎所有表 | 聚源内部记录 ID |
| InfoPublDate | 财务/公告类 | 信息发布日期（披露日） |
| EndDate | 财务/宏观 | 截止日期（报告期） |
| InsertTime | 部分表 | 首次录入时间 |
| UpdateTime | 部分表 | 最后更新时间 |

## ⚠️ 已知限制: 分类树不完整

**数据字典 API 的分类树 (`api/tables/:cpId/:gid`) 可能不返回某分类下的所有表。**

典型案例: **分类 138 (上市公司财务报表附注)**
- API 返回: 8 张表
- 实际存在: 22+ 张表 (ID 集中在 412-438，另有 2387/2393/2607)

**原因**: 数据字典页面通过内嵌 PNG 图片展示完整的表关系结构（如 `SSGSJBZLWKX006.png`），
而 API 仅返回该分类下直接注册的表，未包含关联的明细表。

**应对策略**:
1. 始终查看数据字典网页中分类描述内嵌的**关系图** (`groupDesc` 字段中的图片 URL)
2. 对可疑的不完整分类，通过 `api/table/:id` **ID 范围扫描**查找遗漏的表
3. 已发现的完整列表记录在 `references/tables_*.md` 中

## 数据字典 API

浏览器工具 `browse_gildata.py` 使用以下 API：

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/captcha` | GET | 获取登录验证码图片 |
| `/api/authentication` | POST | 登录（x-www-form-urlencoded） |
| `/api/productGroup/:id` | GET | 获取分类树 |
| `/api/tables/:cpId/:gid` | GET | 获取分类下的表列表 |
| `/api/table/:id` | GET | 获取表详情（tableName, description 等） |
| `/api/column/:tableId` | GET | 获取表字段列表 |
