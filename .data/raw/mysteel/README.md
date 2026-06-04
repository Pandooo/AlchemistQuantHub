---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 源级/总览 README 仅用于导航和字段索引；ann/biz 角色以 leaf raw dataset README 为准。
---

# mysteel — 钢联大宗商品数据

> 导航: [[MOC|← 数据总览]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel Client API (逆向)
> 接入方式: skill 脚本直拉 (`skills/mysteel/scripts/fetch_data.py`)
> 策略场景: 大宗商品现货价格 / 基差 / 利润 / 库存 / 运费
> 维护: `/auto-data:mysteel`

## 选源定位

在多源矩阵中: **RiceQuant 主 → GILD 指数成分/权重 → Wind 专项参考 → iFinD 兜底 → Mysteel 商品专项**.

- **mysteel 补充**: 大宗商品现货价格/期现基差/产业利润/库存，主线 A 股数据源不覆盖，是做基本面因子/商品择时的专项来源。
- **对应期货行情**: 商品期货行情不沿用 GILD 默认入口；如需联动研究，先按数据可用性盘点确认对应 matrix。
- **仅用于商品研究**: 不涵盖股票/债券/宏观.

## 与主线数据源的区别

mysteel 采用 "skill 脚本 + parquet 直出" 模式, **不构建** `data_pipeline/sources/mysteel/` 完整流水线:

| 维度 | 主线数据源 | mysteel |
|------|-------------------|---------|
| 拉取方式 | Fetcher→Recognizer→Structurer→Storage | `fetch_data.py` 一把拉 listValue |
| CLI | `run {pipeline}` | `--codes` 参数指定指标 |
| 增量 | 年份分区扫描 | 全量 size=9999 一次拉完 |
| 代码位置 | `data_pipeline/sources/{source}/` | `skills/mysteel/scripts/` (本地, 不入 git) |
| 数据密级 | 公开数据 / 数据库搬运 | L3 加密 token, 逆向获取 |

因此 mysteel 在 `data_pipeline/` 中**只注册 registry.yaml 供 loader 读取**, 不放置获取代码.

## 目录结构 (4 级规范)

```
.cache/mysteel/
└── cn_{spot|fut}_{variety_code}/{indicator_type}/data.parquet
                │          │            └─ price / freight / basis / inventory / margin
                │          └── 期货合约代码 (i/rb/ma/l/pg/sa/ta)
                └── spot (现货) / fut (期货/基差) 分类
```

**variety_code** 统一采用国内期货合约代码缩写:
- `i` = 铁矿石 (Iron Ore, DCE)
- `rb` = 螺纹钢 (Rebar, SHFE)
- `ma` = 甲醇 (Methanol, CZCE)
- `l` = 聚乙烯 (LLDPE, DCE; 本项目含 LDPE + LLDPE)
- `pg` = 液化石油气 (LPG, DCE)
- `sa` = 纯碱 (Soda Ash, CZCE)
- `ta` = PTA (Purified Terephthalic Acid, CZCE)

**indicator_type** 枚举:
- `price` — 现货市场价 (各地区/各品牌)
- `freight` — 运费 / 贸易毛利反推运费
- `basis` — 钢联预计算的期现基差 (现货 - 期货主力)
- `inventory` — 厂内/行业/期末库存 (周/月频)
- `margin` — 生产毛利 / 进口利润 (原料成本法)
- `shipping_out` — 港口疏港量 (下游提货量, 周频)
- `arrival` — 港口到港量 (到岸量, 周频)
- `shipment` — 原产地发货/发运量 (周频)
- `steel_mill` — 247 家样本钢厂生产状况 (铁水/开工/产能/盈利, 周频)

## 数据集清单 (17 个子目录)

| 路径 | 指标数 | 行数 | 频度 | 主要用途 |
|------|-------|------|------|---------|
| [[raw/mysteel/cn_spot_i/price/README|cn_spot_i/price/]] | 2 | 6,107 | 日 | 铁矿石青岛港品位价差 |
| [[raw/mysteel/cn_spot_i/margin/README|cn_spot_i/margin/]] | 3 | 8,430 | 日 | 铁矿石进口利润（PB粉/超特粉/巴混）|
| [[raw/mysteel/cn_spot_i/shipping_out/README|cn_spot_i/shipping_out/]] | 2 | 1,193 | 周 | 铁矿石日均疏港量（41港/45港）|
| [[raw/mysteel/cn_spot_i/steel_mill/README|cn_spot_i/steel_mill/]] | 4 | 2,864 | 周 | 247 家钢厂铁水/开工/产能/盈利 |
| [[raw/mysteel/cn_spot_i/arrival/README|cn_spot_i/arrival/]] | 2 | 1,262 | 周 | 铁矿石到港量（北方港口/26港）|
| [[raw/mysteel/cn_spot_i/shipment/README|cn_spot_i/shipment/]] | 3 | 2,054 | 周 | 澳大利亚/FMG/巴西发货量 |
| [[raw/mysteel/cn_spot_i/basis/README|cn_spot_i/basis/]] | 1 | 3,125 | 日 | DCE 铁矿石基差 |
| [[raw/mysteel/cn_spot_rb/price/README|cn_spot_rb/price/]] | 2 | 8,431 | 日 | 螺纹钢出口 FOB (独联体/中国) |
| [[raw/mysteel/cn_spot_ma/price/README|cn_spot_ma/price/]] | 3 | 13,941 | 日 | 甲醇产销地市场价 |
| [[raw/mysteel/cn_spot_ma/freight/README|cn_spot_ma/freight/]] | 3 | 5,739 | 日 | 甲醇运费+贸易毛利 |
| [[raw/mysteel/cn_spot_l/price/README|cn_spot_l/price/]] | 2 | 4,378 | 日 | 聚乙烯 LDPE+LLDPE 临沂价 |
| [[raw/mysteel/cn_spot_pg/price/README|cn_spot_pg/price/]] | 1 | 2,609 | 日 | LPG 华东民用气现货 |
| [[raw/mysteel/cn_spot_sa/price/README|cn_spot_sa/price/]] | 1 | 4,200 | 日 | 纯碱重碱华东市场价 |
| [[raw/mysteel/cn_spot_sa/basis/README|cn_spot_sa/basis/]] | 1 | 1,573 | 日 | 纯碱 CZCE 预计算基差 |
| [[raw/mysteel/cn_spot_sa/inventory/README|cn_spot_sa/inventory/]] | 1 | 485 | 周 | 纯碱厂内库存 |
| [[raw/mysteel/cn_spot_ta/margin/README|cn_spot_ta/margin/]] | 2 | 4,123 | 日/周 | PTA 生产毛利 |
| [[raw/mysteel/cn_spot_ta/inventory/README|cn_spot_ta/inventory/]] | 2 | 343 | 周/月 | PTA 行业+期末库存 |

## 字段统一约定

所有数据集均为**长表** schema:

| 列 | 类型 | 说明 |
|----|------|------|
| `index_code` | str | 钢联指标代码 (ID/RE/FU/BS 开头 + 8 位数字) |
| `date` | datetime64 | 观测日期 (统计周期末) |
| `value` | float | 指标值 |
| `publish_time` | datetime64 | 钢联发布时间 (PIT 对齐用) |

**主键**: `(index_code, date)`, 全数据集统一.

## 使用示例

```python
import pandas as pd
from pathlib import Path

# 单数据集 → 宽表
df = pd.read_parquet('.cache/mysteel/cn_spot_rb/price/data.parquet')
wide = df.pivot(index='date', columns='index_code', values='value')

# 同品种多指标类型聚合 (如 SA 做基差 + 库存联合研究)
sa_dir = Path('.cache/mysteel/cn_spot_sa')
frames = [pd.read_parquet(p / 'data.parquet') for p in sa_dir.iterdir() if (p / 'data.parquet').exists()]
sa_all = pd.concat(frames, ignore_index=True).drop_duplicates(['index_code', 'date'])

# 跨品种 (所有现货价格汇总)
root = Path('.cache/mysteel')
all_prices = pd.concat(
    [pd.read_parquet(p / 'price' / 'data.parquet') for p in root.glob('cn_spot_*') if (p / 'price' / 'data.parquet').exists()],
    ignore_index=True,
)
```

## 加密 token 依赖

`fetch_data.py` 依赖 L3 加密 token (`~/mySteel/encrypted_token.txt`, 有效期约数小时):

```bash
# token 失效后刷新 (需 sudo + tshark)
sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py
```

详见 `skills/mysteel/SKILL.md`.

## 字段索引

详见 [[raw/mysteel/FIELD_INDEX|FIELD_INDEX]]

## 相关文档

- skill 脚本与规范: `skills/mysteel/SKILL.md`
- 品种代码词表: `skills/mysteel/references/commodity_code_glossary.md`
- 逆向分析 playbook: `skills/mysteel/references/reverse_engineering_playbook.md`

## 已知限制

- **本地专用**: `skills/mysteel/` 与 `fetch_data.py` 代码不入 git, 新环境需从本地迁移.
- **token 生命周期**: 加密 token 数小时失效, 批量拉取前务必刷新.
- **数据密级**: 钢联有按量计费, 高频重跑需谨慎.
- **2026-04-20 重构**: 从旧 `cn_cm_{topic}_{type}_1d` 扁平结构迁移到 `cn_{spot|fut}_{variety}/{indicator}` 四级结构, 原 8 个目录已拆分为 11 个子目录, 重复数据 (FU00024313 纯碱基差) 已消除.
