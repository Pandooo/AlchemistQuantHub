# cn_eq_stock_fininfo_x — A 股财务衍生数据 (聚源原始字段)

## 概述

**衍生管道**, 从已落地的 gild 原始财务报表 (MRQ) 推导出 **Q / TTM / H / YoY** 各种口径。产出 **15 个衍生数据集**, 全部落盘到 `.cache/gild/cn_eq_stock_fininfo/{statement}/{frequency}/`。

> **定位与 `cn_eq_stock_fininfo_wind/` 的区别**:
> - `cn_eq_stock_fininfo_x/` → 保留 **gild 原始字段名** (secucode / camelCase 英文名), 衍生 Q/TTM/YoY 等口径
> - `cn_eq_stock_fininfo_wind/` → 将 gild 数据映射到 **Wind schema** (wind_code / snake_case 标准字段名), 衍生同样的口径
>
> 策略代码**首选 `fininfo_wind/`** (命名业内通用)；若需要 gild 独有字段 (如二级附注) 则用 `fininfo_x/` 衍生。

- **源码**: `data_pipeline/sources/gild/cn_eq_stock_fininfo_x/`
- **CLI**: `.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_x.cli --help`
- **配置**: `config.yaml` + `field_types.yaml` (字段分流规则)

## 依赖输入 (上游)

| 依赖数据集 | 路径 | 说明 |
|-----------|------|------|
| `gild_cn_eq_stock_fininfo_is` | `.cache/gild/cn_eq_stock_fininfo/is/MRQ/` | 利润表 MRQ (单季累计, gild 原始) |
| `gild_cn_eq_stock_fininfo_cf` | `.cache/gild/cn_eq_stock_fininfo/cf/MRQ/` | 现金流量表 MRQ |
| `gild_cn_eq_stock_fininfo_bs` | `.cache/gild/cn_eq_stock_fininfo/bs/MRQ/` | 资产负债表 MRQ (时点) |

## 产出输出 (下游 15 个数据集)

### IS (利润表) — 7 个口径
| 口径 | 路径 | 转换 |
|------|------|------|
| Q | `is/Q/` | Q_from_MRQ (当季 = 当期 MRQ − 上期 MRQ) |
| TTM | `is/TTM/` | TTM_from_MRQ (滚动 4 期) |
| H | `is/H/` | H_from_MRQ (半年 = 当期 MRQ − 上一半年 MRQ) |
| Q_YOY | `is/Q_YOY/` | YOY (Q 同比, 依赖 Q) |
| MRQ_YOY | `is/MRQ_YOY/` | YOY (MRQ 同比) |
| TTM_YOY | `is/TTM_YOY/` | YOY (TTM 同比, 依赖 TTM) |
| H_YOY | `is/H_YOY/` | YOY (H 同比, 依赖 H) |

### CF (现金流量表) — 7 个口径 (结构同 IS)
`cf/Q/`, `cf/TTM/`, `cf/H/`, `cf/Q_YOY/`, `cf/MRQ_YOY/`, `cf/TTM_YOY/`, `cf/H_YOY/`

### BS (资产负债表) — 1 个口径
| 口径 | 路径 | 转换 |
|------|------|------|
| MRQ_YOY | `bs/MRQ_YOY/` | YOY (时点数据仅适用 MRQ_YOY, 无 Q/TTM/H) |

## 依赖拓扑

```
MRQ ─┬─→ Q   ──→ Q_YOY
     ├─→ TTM ──→ TTM_YOY
     ├─→ H   ──→ H_YOY
     └─→ MRQ_YOY          (直接从 MRQ 算同比)
```

> BS 因为是时点数据, 只做 MRQ_YOY; IS / CF 是流量数据, 四种口径齐全。

## 字段分流 (`field_types.yaml`)

源表字段按语义分三类, 不同类型的转换行为不同:
- **累计型** (Revenue, NetProfit 等): 参与 Q/TTM/H 的差分推导
- **均值/比率型** (ROE, GrossMargin 等): 不差分, 按口径重新加权
- **标识/枚举型** (BulletinType, AccountingStandards 等): 保留最后一期值

## 典型工作流

```bash
# 1. 查看即将衍生的数据集 (15 个)
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_x.cli list

# 2. 执行全部衍生 (依赖已就位的 MRQ 源表)
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_x.cli run --all

# 3. 只衍生单个数据集
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_x.cli run --dataset fininfo_is_ttm

# 4. 状态查看
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_fininfo_x.cli status
```

## 触发时机

- **MRQ 源表刷新后必须重跑**: `.cache/gild/cn_eq_stock_fininfo/{is,cf,bs}/MRQ/` 有新年度或新科创板数据合入 → 必须重跑 `fininfo_x` 才能让衍生口径同步;
- **科创板补合并后**: P0 科创板分表合并完成后 (2026-04-22), `fininfo_x` 需重跑以覆盖科创板 688/689 行。

## 数据起点

`data_range.start_year = 1991` (IS 字段自 1991 起有数据), `end_year = 2026`。

## 已知限制

- **Q_from_MRQ 精度**: 当某期 MRQ 缺失时 (部分公司滞后发布), 该期 Q 置 NaN, 不向前/向后填充;
- **TTM 边界**: 前 3 期 TTM 无法算 (缺少历史 4 期), 置 NaN;
- **BulletinType 行为**: 衍生口径保留原始 BulletinType = 20 (正式) 行; 预告/修正 (30/70) 在 MRQ 层已有, 衍生层不重复追踪;
- **科创板 NaN**: 科创板在 gild 原始层 accountingstandards / bulletintype 字段为 NaN, 衍生层同样为 NaN, 策略按新准则处理。

## 关联文件

- 配置: [`config.yaml`](config.yaml)
- 字段分流规则: [`field_types.yaml`](field_types.yaml)
- CLI 入口: [`cli.py`](cli.py)
- Pipeline 逻辑: [`pipeline.py`](pipeline.py)
- Transformer: [`transformer.py`](transformer.py)
- Storage: [`storage.py`](storage.py)
