# iFinD EDB (经济数据库) 接口参考

> 发现日期: 2026-04-02
> 数据范围: 中国宏观、行业经济、全球宏观、利率、世界经济、区域宏观、公司数据

---

## 1. 数据拉取 API — THS_EDB

**Endpoint**: `POST /api/v1/edb_service`
**Auth**: access_token (header)
**额度池**: 与 THS_DS/THS_BD 共享 BasicDataStat

### 请求参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| indicators | string | 是 | EDB 指标代码，逗号分隔。格式: `M` + 9位数字 (如 `M002826730`) |
| startdate | string | 是 | 开始日期 `YYYY-MM-DD` |
| enddate | string | 是 | 结束日期 `YYYY-MM-DD` |

> **注意**: EDB API 不需要 `codes` 参数。指标代码直接通过 `indicators` 传递。
> ThsClient.ths_edb() 的 `codes` 参数可随意填写（API 忽略），仅 `indicators` 有效。

### 请求示例

```python
# 方式 1: 直接 POST (推荐)
result = client._post('/edb_service', {
    "indicators": "M002826730,M002826732",
    "startdate": "2025-01-01",
    "enddate": "2025-12-31",
})

# 方式 2: 用 ths_edb 方法 (codes 参数被忽略)
result = client.ths_edb(
    codes="",  # 无意义，API 忽略
    indicators="M002826730",
    startdate="2025-01-01",
    enddate="2025-12-31",
)
```

### 响应格式

```json
{
  "errorcode": 0,
  "errmsg": "success",
  "dataVol": 6,
  "tables": [
    {
      "id": ["M002826730"],
      "time": ["2025-06-30", "2025-05-31", "2025-04-30", ...],
      "value": ["0.1", "-0.1", "-0.1", ...],
      "index_name": ["CPI:当月同比", "CPI:当月同比", ...],
      "rtime": ["2025-07-09 09:36:48", "2025-06-09 09:37:14", ...]
    }
  ]
}
```

| 返回列 | 说明 |
|--------|------|
| id | 指标代码 (所有行相同) |
| time | 数据日期 (YYYY-MM-DD) |
| value | 数据值 (字符串，需转为数字) |
| index_name | 指标中文名 |
| rtime | 数据发布时间 (YYYY-MM-DD HH:MM:SS) |

### 额度消耗

- **dataVol** = 指标数 × 日期数
- 3 个月度指标 × 5个月 = 15 dataVol
- 消耗 **BasicDataStat** 池 (与 THS_DS/THS_BD 共用)

---

## 2. 指标关键词搜索 API — search/associate ⭐ 优先使用

**Endpoint**: `POST /quantapigw/macro_service/search/associate`
**Auth**: Session cookie (需要 Chrome 已登录 iFinD 终端)
**用途**: 通过关键词快速搜索 EDB 指标，返回 top-10 相关度排序结果
**状态**: ✅ 正常可用（2026-04-15 验证）

> ⚠️ **`get_zb_node` 树 API 目前被限速（429）**，因此使用此搜索 API 替代指标发现。

### 请求参数

```
Content-Type: application/x-www-form-urlencoded
Body: keyword=<关键词>
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| keyword | string | 是 | 搜索关键词，支持中文/英文/缩写（如 CPI、社会融资、PMI） |

> 不支持分页，固定返回最多 10 条结果。`page`/`pageSize`/`module`/`type` 参数测试无效。

### 响应格式

```json
{
  "code": 1,
  "msg": "success",
  "data": [
    {
      "displayid": "M002826730",
      "name": "CPI:当月同比",
      "country": "中国",
      "module": "中国宏观",
      "frequencyEn": "M",
      "frequency": "月",
      "unit": "%",
      "datasource": "国家统计局",
      "sdate": "19870131",
      "edate": "20260331",
      "udate": "20260410",
      "parent_id": "2826594",
      "id": "2826730",
      "decimal": 2,
      "type": "0"
    }
  ]
}
```

### 响应字段说明

| 字段 | 说明 | 示例 |
|------|------|------|
| `displayid` | **EDB 指标代码**，直接用于 `edb_service` | `M002826730` |
| `name` | 指标中文名 | `CPI:当月同比` |
| `country` | 国家/地区 | `中国` |
| `module` | 所属模块 | `中国宏观` |
| `frequencyEn` | 频率代码 | `M` (月) |
| `frequency` | 频率中文 | `月` |
| `unit` | 单位 | `%` |
| `datasource` | 数据来源 | `国家统计局` |
| `sdate` | 起始日期 (YYYYMMDD) | `19870131` |
| `edate` | 最新数据日期 (YYYYMMDD) | `20260331` |
| `udate` | 最近更新日期 (YYYYMMDD) | `20260410` |
| `parent_id` | **父节点 ID** — 用于 locate 定位树路径 | `2826594` |
| `id` | 节点 ID（= displayid 去前缀去零） | `2826730` |
| `decimal` | 小数位数 | `2` |

### 快捷脚本

```bash
# 需要 Chrome 已登录
.venv/bin/python3 skills/ifind/scripts/search_edb.py CPI
.venv/bin/python3 skills/ifind/scripts/search_edb.py 社会融资
.venv/bin/python3 skills/ifind/scripts/search_edb.py GDP --module 中国宏观
.venv/bin/python3 skills/ifind/scripts/search_edb.py 钢铁产量 --module 行业经济
.venv/bin/python3 skills/ifind/scripts/search_edb.py PMI --json   # JSON 输出
```

### 利用 search 结果定位树路径 (locate)

search API 返回的 `parent_id` 和 `module` 字段可用于定位指标在 EDB 树中的位置:

1. **`module` → 根分类**: 直接映射到 config.yaml 的组名
   - `中国宏观` → `china_macro` (M-prefix)
   - `利率走势` → `interest_rate` (L-prefix)
   - `全球宏观` → `global_macro` (G-prefix)
   - `行业经济` → `industry_economy` (S-prefix)
   - `世界经济` → `world_economy` (W-prefix)
   - `区域宏观` → `regional_macro` (Q-prefix)

2. **`parent_id` → 树路径**: 调 `get_zb_node(parent_id)` 获取兄弟节点, 其中目标指标含 `pathName`

```bash
# 定位单个指标
.venv/bin/python3 skills/ifind/scripts/locate_edb.py M002826730

# 含完整树路径
.venv/bin/python3 skills/ifind/scripts/locate_edb.py --with-path M002826730

# 验证 config.yaml 所有指标分类
.venv/bin/python3 skills/ifind/scripts/locate_edb.py --from-config
```

此方法是绕过树 API 限流的核心策略: 每个指标仅需 1-2 次 API 调用 (search + 可选 get_zb_node), 远少于全量树遍历。

---

## 3. 指标树浏览 API — get_zb_node

**Endpoint**: `POST /quantapigw/macro_service/edb_web/get_zb_node`
**Auth**: Session cookie (需要 Chrome 已登录 iFinD 终端)
**用途**: 递归浏览 EDB 指标分类树，获取指标代码和元数据
**状态**: ⚠️ 2026-04-08 起被限速（429），预计恢复时间未知

> **当树 API 被限速时，改用 §2 的关键词搜索 API**

### 请求参数

```json
{"p_id": "1"}  // 根节点
```

| 参数 | 类型 | 说明 |
|------|------|------|
| p_id | string | 父节点 ID。根节点为 `"1"` |

### 响应格式

```json
{
  "errno": 0,
  "data": [{
    "id": "1",
    "nodes": [
      {
        "id": "2136504",
        "name": "中国宏观数据",
        "type": 1,
        "parent_id": "1",
        "pathName": "中国宏观数据",
        "nodes": []
      }
    ]
  }]
}
```

### 节点类型

| type | 含义 | 说明 |
|------|------|------|
| 1 | 文件夹 | 有子节点，需用 `p_id=<id>` 继续展开 |
| 2 | 叶子指标 | 包含完整指标元数据 |

### 叶子节点字段

| 字段 | 说明 | 示例 |
|------|------|------|
| id | 节点 ID | `2826730` |
| name | 指标名称 | `CPI:当月同比` |
| displayid | **EDB 指标代码** (= M + id 左补零到9位) | `M002826730` |
| frequency | 频率代码 | `M` (月) |
| unit | 单位 | `%` |
| datasource | 数据来源 | `国家统计局` |
| country | 国家 | `中国` |
| datebegin | 起始日期 (YYYYMMDD) | `19870131` |
| dateend | 结束日期 (YYYYMMDD) | `20260228` |
| rtime | 最近更新日期 (YYYYMMDD) | `20260309` |
| pathName | 分类路径 | `CPI:当月同比` |
| type | 节点类型 | `2` (叶子) |

### 频率代码

| 代码 | 含义 |
|------|------|
| D | 日 |
| W | 周 |
| M | 月 |
| Q | 季 |
| SA | 半年 |
| Y | 年 |

---

## 4. displayid 前缀与模块对应

| 前缀 | 模块 | 示例 |
|------|------|------|
| `M` | 中国宏观 | `M002826730` (CPI:当月同比) |
| `G` | 全球宏观 | `G002600362` (美国:CPI:当月同比) |
| `W` | 世界经济 | `W009192877` (消费者价格指数:中国) |
| `L` | 利率走势 | `L004609506` (LPR:1年) |
| `Q` | 区域宏观 | `Q003023933` (北京:GDP) |
| `S` | 行业经济 | `S009010644` (钢铁:产量:粗钢) |

> 补零规则: `displayid = 前缀 + str(id).zfill(9)` — id 左补零到 9 位

---

## 5. 指标树结构 (根节点 p_id=1)

| ID | 名称 | 说明 |
|----|------|------|
| 2136504 | 中国宏观数据 | 国民经济核算/价格指数/金融/财政等 25 个子类 |
| 2078812 | 行业经济数据 | 农林牧渔/采矿/制造/建筑等行业 |
| 2560088 | 全球宏观数据 | 200国/地区, 495K+指标 → **详见 [edb_tree_global_macro.md](edb_tree_global_macro.md)** |
| 2134031 | 利率走势分析 | 债券市场/货币市场/存贷款利率 |

---

## 6. adaboost_short_term_timing 补数映射

> 发现日期: 2026-04-28
> 方法: `skills/ifind/scripts/search_edb.py <关键词> --json`
> 用途: 兴业证券《系统化资产配置系列之三》AdaBoost短期择时 51 因子补齐。

| 原文因子 | displayid | iFinD 名称 | 频率 | 模块 | 说明 |
|----------|-----------|------------|------|------|------|
| 银行间同业拆借加权利率:1天 | S002838647 | 全国银行间同业拆借交易:加权平均利率:1天 | 月 | 行业经济 | 原生月频，策略侧交易日 ffill |
| 7天期回购利率 / 银行间质押式回购加权利率:7天 | S002838673 | 全国银行间质押式回购交易:加权平均利率:7天 | 月 | 行业经济 | 原生月频，策略侧交易日 ffill |
| Shibor:隔夜 | M002816448 | Shibor:隔夜 | 日 | 中国宏观 | 已有 multi_horizon 组，本策略组重复登记便于追踪 |
| Shibor:1周 | M002816449 | Shibor:1周 | 日 | 中国宏观 | search_edb 精确命中 |
| Shibor:2周 | M002816450 | Shibor:2周 | 日 | 中国宏观 | 已有 multi_horizon 组 |
| Shibor:1月 | M002816451 | Shibor:1月 | 日 | 中国宏观 | search_edb 精确命中 |
| Shibor:3月 | M002816452 | Shibor:3月 | 日 | 中国宏观 | search_edb 精确命中 |
| Shibor:6月 | M002816453 | Shibor:6月 | 日 | 中国宏观 | search_edb 精确命中 |
| 中债国债到期收益率:0年 | L003783671 | 中债国债到期收益率:0年 | 日 | 利率走势 | 已在 interest_rate 组 |
| 中债国债到期收益率:1月 | L003783672 | 中债国债到期收益率:1月 | 日 | 利率走势 | 已在 interest_rate 组 |
| 中债国债到期收益率:2月 | L003783673 | 中债国债到期收益率:2月 | 日 | 利率走势 | 已在 interest_rate 组 |
| 中债国开债到期收益率:3年 | L002959791 | 中债国开债到期收益率:3年 | 日 | 利率走势 | search_edb 精确命中 |
| WTI原油连续结算价 | S000006456 | 期货结算价(连续):WTI原油:NYMEX | 日 | 行业经济 | 1983 起，优先于 2015 起新版合约 |
| 标普500 | G002856507 | 标准普尔500指数 | 日 | 全球宏观 | 已在 residual_momentum_global_equity 组 |

仍未精确映射:
- `Beta分离度指标`: 原文未给公式；需回到报告上下文或 Wind 指标定义确认，不能凭名称猜。
| 3994481 | 世界经济数据 | IMF/世界银行等国际组织数据 (待探索) |
| 3573325 | 区域宏观数据 | 中国各省市宏观数据 |
| 4 | 公司数据 | 企业级经济指标 |

### 中国宏观数据 子分类 (id=2136504)

| ID | 名称 |
|----|------|
| 1620245 | 国民经济核算 |
| 1625508 | 国内贸易 |
| — | 固定资产投资 |
| — | 对外贸易 |
| — | 景气调查 |
| — | 价格指数 → CPI, PPI, RPI 等 |
| — | 金融 |
| — | 利率 |
| — | 财政 |
| — | 汇率 |
| — | 国际收支 |
| — | 工业 |
| — | 建筑业 |
| — | 农业 |
| — | 服务业 |
| — | 能源 |
| — | 人口 |
| — | 就业薪酬 |
| — | 人民生活 |
| — | 资源环境 |
| — | 宏观分省 |
| — | 宏观分市 |
| — | 宏观预测 |
| — | 综合年鉴数据 |
| — | 普查数据 |

---

## 6. 常用指标速查

### CPI 居民消费价格指数

| 代码 | 名称 | 频率 | 起始 |
|------|------|------|------|
| M002826730 | CPI:当月同比 | M | 1987-01 |
| M002826732 | CPI:食品:当月同比 | M | 1994-01 |
| M002826748 | CPI:非食品:当月同比 | M | 2002-03 |
| M002840897 | CPI:消费品:当月同比 | M | 2002-03 |
| M002840898 | CPI:服务项目:当月同比 | M | 2002-01 |
| M004037496 | CPI:不包括食品和能源:当月同比 | M | 2006-01 |
| M004164262 | CPI:食品烟酒:当月同比 | M | 2016-01 |

> CPI:全国:同比(月) 分类下共 135 个叶子指标

### 银行间市场流动性 (日频)

| 代码 | 名称 | 频率 | 起始 | 量级 |
|------|------|------|------|------|
| M004369945 | 成交量:银行间质押式回购 | D | 2004-05 | ~2.4 万亿元/日 (主体, ~98%) |
| M012344300 | 成交量:银行间买断式回购 | D | 2004-05 | ~340 亿元/日 (补充) |

> 用途: 银行间日频流动性代理, 替代 Wind M0041739 "银行间市场成交量"。两指标按日累加。
> 银行间债券市场现券成交 (M005658987) 仅有月频, 日频不可得。

---

## 7. 探索脚本

### 关键词搜索（推荐，树 API 限速时使用）

```bash
# 需要 Chrome 已登录 iFinD
.venv/bin/python3 skills/ifind/scripts/search_edb.py CPI
.venv/bin/python3 skills/ifind/scripts/search_edb.py 社会融资
.venv/bin/python3 skills/ifind/scripts/search_edb.py GDP --module 中国宏观
.venv/bin/python3 skills/ifind/scripts/search_edb.py 钢铁产量 --module 行业经济
.venv/bin/python3 skills/ifind/scripts/search_edb.py PMI --json   # JSON 输出
```

### 递归探索指标树（树 API 恢复后可用，目前限速 429）

```bash
# 需要 Chrome 已登录 iFinD
.venv/bin/python3 skills/ifind/scripts/explore_edb.py tree --depth 4 --output /tmp/edb_tree.json
```

### 数据拉取测试

```bash
.venv/bin/python3 skills/ifind/scripts/explore_edb.py fetch --codes "M002826730,M002826732" --start 2024-01-01 --end 2024-12-31
```

---

## 8. 与其他 API 的差异

| 特性 | THS_EDB | THS_DS / THS_BD |
|------|---------|----------------|
| 标的参数 | 无 codes | codes 必填 |
| 指标参数 | indicators = M-代码 | indicators = 字段名 |
| 代码格式 | M + 9位数字 | ths_xxx_stock |
| 日期格式 | YYYY-MM-DD | YYYY-MM-DD |
| 返回结构 | time/value/index_name/rtime | 自定义列名 |
| 一次多指标 | ✅ 逗号分隔 | ✅ indipara 数组 |

---

## 踩坑记录

1. **P_id 大小写**: BFF API 参数是 `p_id` (小写), 不是 `P_id`
2. **codes 参数无效**: THS_EDB 忽略 codes, 只看 indicators
3. **value 是字符串**: 返回值 value 是字符串类型, 需手动转 float
4. **displayid 补零规则**: `displayid = 前缀 + str(id).zfill(9)` — id 左补零到 9 位（前缀不只是 M，见 §4）
5. **树数据不在 JS bundle**: 指标树通过 BFF API 动态加载, 不是前端静态数据
6. **树 API 限速**: `get_zb_node` 在大量调用后会返回 429，恢复时间不确定。替代方案: 使用 `search/associate` 关键词搜索
7. **搜索 API 固定返回 10 条**: `search/associate` 不支持分页，如果结果不够精确，换更具体的关键词再搜
8. **英文全称搜索无效**: `search/associate` 不认识 "United States GDP"，应该搜 "美国GDP" 或 "美国:GDP"
