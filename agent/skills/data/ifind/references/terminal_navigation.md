# iFinD 超级命令终端 — 后端接口与页面替代方案

> 终端页面的所有功能都可通过后端 API 替代，无需访问浏览器。
> 发现日期: 2026-03-31 (隐藏接口: 2026-04-01)

## 结论：浏览器仅用于首次登录

终端页面是纯前端 GUI，所有数据来自后端 API。唯一需要浏览器的场景：
1. **首次登录**获取 session cookie（后续 API 调用需要 cookie 认证）
2. **验证码**等交互式认证

---

## 页面元素 → API 映射

| 页面元素 | 后端接口 | 是否依赖 type | 说明 |
|---------|---------|:---:|------|
| 选择类型（下拉） | `get_api_function_tree` | — | 返回每个 func 支持的 type 列表 |
| 标的范围（树） | `block_from_config` | ✅ func+type | 返回板块分类树 |
| 标的列表 | `get_plate_data_v2` 或 `data_pool p03291` | — | 按 sectorId 获取标的列表 |
| 指标选择（树） | `index_tree/list_by_seq` | ✅ type | 递归获取指标树 |
| 已选指标参数（齿轮） | 同上 `paramList` | — | 叶子节点自带完整参数定义 |
| 参数设置（下拉） | **无接口，前端静态** | — | 固定选项，见下表 |
| 生成并取数（按钮） | **无后端调用** | — | 纯前端 JS 拼接 API 请求 |

---

## 1. 类型选择: `get_api_function_tree`

```
GET /quantapigw/xlsslug_bff/config/get_api_function_tree
```

返回每个数据函数（func）支持的资产类型（type）列表。

| func | 支持的 type |
|------|-----------|
| BasicData | stk, global, bond, index, fund, fxrate, future, spot, option, company, sector, usector, hsector |
| DateSeries | 同 BasicData |
| HQ | stk, hk, usk, uk, fund, index, bond, fxrate, option, future, ametf |
| HighFrequency | stk, hk, fund, index, bond, option, future |
| RealTime | stk, hk, usk, fund, index, bond, fxrate, option, future |
| Snapshot | stk, fund, index, bond, future, option |
| ReportQuery | stk, bond, fund, hk |

> type 值用于 `block_from_config` 和 `index_tree/list_by_seq` 的 `type` 参数。

---

## 2. 标的范围树: `block_from_config`

```
GET /quantapigw/data_browser_web/block_tree/block_from_config?business=quantApi&func={func}&type={type}
```

**依赖 func + type**，不同组合返回不同的板块分类树。

| func + type | 返回内容 | 节点数 |
|-------------|---------|--------|
| BasicData/stk | 股票市场类、行业分类、地域类等 | 23 |
| BasicData/fund | 中国公募基金、阳光私募、REITs等 | 10 |
| HQ/fund | 基金市场类、投资风格分类等 | 14 |
| BasicData/bond | 同花顺分类、中债分类、概念板块等 | 28 |
| BasicData/index | 股票/基金/债券/期货/外汇指数类 | 7 |
| BasicData/future | 上期所、大商所、郑商所等 | 31 |

返回字段: `sectorid`（板块 ID）, `name`, `islastnode`

---

## 3. 标的列表

### 方式 A: 浏览器隐藏接口（需 cookie）

```
GET /quantapigw/data_browser_web/plate_tree/get_plate_data_v2?sectorId={id}&filterFlag=name,py,thscode
```

### 方式 B: 稳定 API（推荐，pipeline 使用）

```python
client._post('/data_pool', {
    "reportname": "p03291",
    "functionpara": {"date": "20260401", "blockname": "{sectorId}"},
    "outputpara": "p03291_f002,p03291_f003"
})
```

---

## 4. 指标树: `index_tree/list_by_seq`

```
GET /quantapigw/data_browser_web/index_tree/list_by_seq?seq={seq}&type={type}
```

**依赖 type**，递归展开指标树。`seq=0` 返回根节点。

### 各类型根节点

| type | 根节点 seq | 根节点名称 |
|------|-----------|-----------|
| stk | 599 | 股票全部指标 (26个一级分类) |
| fund | 627107 / 697107 | 基金理财全部指标 / REITs全部指标 |
| bond | 646491 / 651577 / 651579 | 债券 / 回购 / 可转债 |
| index | 660325 | 指数全部指标 |
| future | 657455 | 期货全部指标 |
| option | 661628 | 期权全部指标 |
| fxrate | 691326 | 外汇全部指标 |
| spot | 680802 | 现货全部指标 |
| hk | 655302 | 港股全部指标 |
| global | 691160 | 全球股票全部指标 |

### 叶子节点字段（= 已选指标齿轮按钮的全部信息）

| 字段 | 说明 | 示例 |
|------|------|------|
| `idxEnName` | **API 字段名** | `ths_pe_ttm_stock` |
| `idxName` | 中文显示名 | "市盈率(PE,TTM)" |
| `idxPath` | 指标树路径 | "//股票全部指标/估值指标" |
| `dataType` | 数据类型 | DT_DOUBLE / DT_STRING |
| `idxFrequency` | 频率 | D(日) |
| `paramList` | **完整参数定义** | 见下 |

### paramList 结构（= 齿轮按钮的参数面板）

每个参数对象:

| 字段 | 说明 | 示例 |
|------|------|------|
| `pId` | 参数 ID (对应 indiparams 位置) | TD, SEQ, D, N, UNIT |
| `pName` | 参数中文名 | "交易日期", "排名", "报告期" |
| `pDefault` | 默认值 | "1", "100", "8" |
| `pStyles` | UI 组件类型 | RadioDateButton, DropDownBox, MultipleRptComb |
| `dateFlag` | 是否日期参数 | 1=是, 0=否 |
| `enumeration[]` | 枚举选项 | `[{name:"第1名", value:"1"}, {name:"第2名", value:"2"}, ...]` |
| `enumeration[].oldValue` | API 实际传值 | 排名用 oldValue("1"~"10"), 日期类用 oldValue("100","101"...) |

> **关键**: `enumeration[].oldValue` 是传给 API `indiparams` 数组的实际值，`value` 是前端内部值。

---

## 5. 参数设置（前端静态，无 API）

### DateSeries (日期序列) 参数

| 参数 | API 映射 | 选项 | 默认 |
|------|---------|------|------|
| 日期切片方式 | — (前端) | 默认序列 / 自定义序列 | 默认序列 |
| 时间范围 | `startdate` / `enddate` | 日期选择器 | — |
| 非交易间隔处理 | `functionpara.Fill` | **沿用之前数据**(Previous) / **空值**(Blank) / 自定义数值 | 沿用之前数据 |
| 时间周期 | `functionpara.Interval` | 日(D) / 周(W) / 月(M) / 季 / 半年 / 年 / 日历日 | 日 |
| 日期类型 | — | 交易日 / 日历日 | 交易日 |

### HQ (历史行情) 参数

| 参数 | API 映射 | 选项 | 默认 |
|------|---------|------|------|
| 复权方式 | `functionpara.CPS` | **不复权**(1) / 前复权(2) / 后复权(3) | 不复权 |
| 价格类型 | — | **净价** / 全价 (债券) | 净价 |
| 日期类型 | — | 交易日 / 日历日 | 交易日 |
| 时间周期 | `functionpara.Interval` | 日(D) / 周(W) / 月(M) | 日 |

---

## 6. 辅助页面

### DateQuery (日期查询) → `get_trade_dates`

```python
client._post('/get_trade_dates', {
    "marketcode": "212001",    # 上交所
    "startdate": "2026-03-01",
    "enddate": "2026-04-01"
})
```

| 查询模式 | 说明 |
|---------|------|
| 查询区间日期 | startdate + enddate → 返回交易日列表 |
| 查询区间日期数目 | 同上 + 计数 |

| marketcode | 交易所 |
|-----------|--------|
| 212001 | 上交所 |
| 212100 | 深交所 |
| 220001 | 港交所 |

### EDB (经济数据库) → `edb_service` + `search/associate` + `get_zb_node`

EDB 页面有三个后端 API：

| 功能 | BFF API | 状态 | 说明 |
|------|---------|------|------|
| **关键词搜索指标** ⭐ | `POST /quantapigw/macro_service/search/associate` | ✅ 正常 | 需 session cookie，返回 top-10 |
| 指标树浏览 | `POST /quantapigw/macro_service/edb_web/get_zb_node` | ⚠️ 429 限速 | 需 session cookie |
| 数据拉取 | `POST /api/v1/edb_service` | ✅ 正常 | 需 access_token |

**关键词搜索 API**（`search/associate`，优先使用）:
```python
# 通过浏览器 session 调用（CDP）或直接用脚本：
# .venv/bin/python3 skills/ifind/scripts/search_edb.py CPI
resp = page.evaluate("""async () => {
    const r = await fetch('https://quantapi.10jqka.com.cn/quantapigw/macro_service/search/associate', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'keyword=CPI'
    });
    return await r.json();
}""")
```

**指标树 API**（`get_zb_node`，树 API 恢复后可用）:
```python
# 根节点
resp = cdp_fetch(BFF + '/macro_service/edb_web/get_zb_node', {"p_id": "1"})
# 子节点
resp = cdp_fetch(BFF + '/macro_service/edb_web/get_zb_node', {"p_id": "2136504"})
```

根节点 (p_id=1): 2136504=中国宏观 2078812=行业经济 2560088=全球宏观 2134031=利率 3994481=世界经济 3573325=区域宏观 4=公司
叶子节点 `type=2` 包含: `displayid`(前缀+9位数字), `frequency`, `unit`, `datasource`, `datebegin`, `dateend`

详见 [indicators_edb.md](indicators_edb.md)。

### TopicReport (专题报表) → `data_pool`

专题报表在 iframe 中加载，但底层调用的是 `data_pool` API。详见 [indicators_topic_report.md](indicators_topic_report.md)。

### WcQuery (智能选股) → `smart_stock_picking`

详见 [smart_stock_picking.md](smart_stock_picking.md)。

---

## 7. 终端路由参考

| Hash | 页面 | 对应 API | 是否需要浏览器 |
|------|------|---------|:---:|
| `#/BasicData` | 基础函数 | `basic_data_service` | ❌ |
| `#/DateSeries` | 日期序列 | `date_sequence` | ❌ |
| `#/HistoryData` | 历史行情 | `cmd_history_quotation` | ❌ |
| `#/RealTime` | 实时行情 | `real_time_quotation` | ❌ |
| `#/HighFrequency` | 高频序列 | `high_frequency` | ❌ |
| `#/EDB` | 经济数据库 | `edb_service` | ❌ |
| `#/TopicReport/:key` | 专题报表 | `data_pool` | ❌ |
| `#/WcQuery` | 智能选股 | `smart_stock_picking` | ❌ |
| `#/DateQuery` | 日期查询 | `get_trade_dates` | ❌ |
| `#/ReportQuery` | 公告查询 | `report_query` | ❌ |
| `#/AccountDetails` | 账号详情 | `get_data_volume` | ❌ |

---

## CSS 选择器参考（仅在必须使用浏览器时）

| 元素 | 选择器 |
|------|--------|
| 导航节点 | `.nav-menu_node-title` |
| vxe-table 展开 | `.vxe-cell--tree-btn` |
| 标的添加 | `.custom-cell_icon-add` |
| 生成并取数 | `button:has-text('生成并取数')` |
| 命令结果 | `[contenteditable]` |

## 入口 URL

- 超级命令终端: `https://quantapi.10jqka.com.cn/gwstatic/static/ds_web/super-command-web/index.html`
