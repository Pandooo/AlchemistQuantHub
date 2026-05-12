# 米筐官方在线文档查询指南

> 当本地 `api_catalog.md` 不足以覆盖 (新 API / 罕用参数 / 待研究算子) 时，按本指南拉官方文档。
> 原则 — **静态目录优先 → scripts 探索 → 在线文档兜底**。不要直接绕过前两层。

## 文档体系总览

米筐文档主入口: `https://www.ricequant.com/doc/`

| 组件 | 用途 | 主目录 |
|------|------|--------|
| **RQData** | 数据 API (本 skill 主战场) | `/doc/sources/rqdata/python/` |
| **RQAlphaPlus** | 回测框架 (策略侧引用) | `/doc/sources/rqalpha-plus/api/` |
| **RQFactor** | 因子计算引擎 | `/doc/sources/rqfactor/api/` |
| **RQOptimizer** | 组合优化器 | `/doc/sources/rqoptimizer/api/` |
| **RQPAttr** | 业绩归因 | `/doc/sources/rqpattr/api/` |
| **RQSDK** | 本地开发套件 | `/doc/sources/rqsdk/` |

---

## 1. 拉文档索引 (列出所有可用 md)

```bash
curl -s "https://www.ricequant.com/doc/document-index.txt" > /tmp/rq_doc_index.txt
grep "rqdata/python" /tmp/rq_doc_index.txt
```

返回示例:
```
https://www.ricequant.com/doc/sources/rqdata/python/generic-api.md
https://www.ricequant.com/doc/sources/rqdata/python/stock-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/futures-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/options-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/fund-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/convertible-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/macro-economy.md
https://www.ricequant.com/doc/sources/rqdata/python/risk-factors-mod.md
https://www.ricequant.com/doc/sources/rqdata/python/alternative-data.md
```

---

## 2. RQData 文档清单 (按业务速查)

| 文档 | 内容 |
|------|------|
| `generic-api.md` | 合约信息 / `get_price` / 交易日历 / 利率 |
| `stock-mod.md` | A股财务/因子/股本/分红/行业/指数/融资融券/陆股通 |
| `futures-mod.md` | 期货 (主力/基差/展期/会员排名/仓单) |
| `options-mod.md` | 期权 (Greeks/PCR/skew) |
| `fund-mod.md` | 公募基金 (净值/持仓/ETF/经理/费率/评级) |
| `convertible-mod.md` | 可转债 (40+ 衍生指标/转股进度/强赎回售) |
| `macro-economy.md` | 宏观 (CPI/PPI/M0M1M2/准备金/收益率/Shibor) |
| `risk-factors-mod.md` | BARRA 风险因子 (CNE5/CNLT/HK) |
| `alternative-data.md` | 一致预期 / 分析师评级 / 超预期评估 |

---

## 3. 取单份文档 (用于查 API 详情)

```bash
# 保存到 /tmp 后用 Read 工具阅读
curl -s "https://www.ricequant.com/doc/sources/rqdata/python/stock-mod.md" \
  -o /tmp/rq_stock-mod.md

# 直接 grep 定位 API
curl -s "https://www.ricequant.com/doc/sources/rqdata/python/stock-mod.md" \
  | grep -n "get_pit_financials_ex\|get_factor"
```

定位到 API 后用 Read 工具按行号读取上下文 (含参数/返回值/示例)。

---

## 4. 跨组件查询场景

### RQAlphaPlus 回测配置 (策略侧用)

```bash
curl -s "https://www.ricequant.com/doc/sources/rqalpha-plus/api/config.md" \
  -o /tmp/rqalpha_config.md
```

主要文档:
- `config.md` — 参数配置
- `entrance.md` — 入口函数 (`run_func`, `run_file`)
- `default-api.md` — 约定函数 (`init`, `handle_bar`, `before_trading`)
- `trade-api.md` — 交易接口 (`order_shares`, `order_target_percent`)
- `data-api.md` — 数据查询接口 (策略内调用)

### RQFactor 因子开发 (跨域引用)

```bash
curl -s "https://www.ricequant.com/doc/sources/rqfactor/api/factor-calculation.md"
```

- `factor-calculation.md` — `execute_factor` / `Factor` 类
- `builtin-factors.md` — 内置因子库
- `operators.md` — 内置算子 (横截面/时序/数学)
- `user-defined.md` — 自定义算子开发

### RQOptimizer 选股优化

```bash
curl -s "https://www.ricequant.com/doc/sources/rqoptimizer/api/portfolio_optimize.md"
```

### RQPAttr 业绩归因

```bash
curl -s "https://www.ricequant.com/doc/sources/rqpattr/api/factor_attribute.md"
```

---

## 5. 网络异常时的兜底

curl 失败时按顺序尝试:

```bash
# 1. 跟随重定向
curl -L -s -o /tmp/<file>.md "<url>"

# 2. 显式检查 HTTP 状态
curl -s -o /tmp/<file>.md -w "%{http_code}\n" "<url>"

# 3. 走代理 (项目无强制代理, 仅在用户配置时)
HTTPS_PROXY=$AQH__PROXY curl -s "<url>"

# 4. 检查域名解析
ping -c 1 www.ricequant.com
```

仍失败 → 转用 `scripts/browse_rqdata.py sample` / `fields` 通过实际调用 API 推断字段，作为离线兜底。

---

## 6. 缓存策略 (轻量, 临时)

官方文档可缓存到 `/tmp/` 或 skill 的 `.cache/`，但**不放入 git**:

```bash
# 缓存目录 (gitignore)
mkdir -p agent/skills/data/ricequant/.cache/online_docs
curl -s "https://www.ricequant.com/doc/sources/rqdata/python/stock-mod.md" \
  -o agent/skills/data/ricequant/.cache/online_docs/stock-mod.md
```

注意:
- skill 内 cache 仅作临时加速，**正式信息源仍是 `references/api_catalog.md`** (经过 AQH 覆盖审计)
- 任何新 API 接入管道前需先反映到 `references/api_catalog.md` 和 `.data/raw/ricequant/FIELD_INDEX.md`
- 严禁把缓存当作运行时依赖 (违反 P11 项目独立性原则会被 P3 数据三层规范覆盖, 但缓存本身允许)
