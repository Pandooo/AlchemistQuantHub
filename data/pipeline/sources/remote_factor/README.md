# 远程三方因子 (remote_factor)

## 用途

接入外部券商/私募三方因子池，将预计算的因子值拉取到 AQH 数据层，封装为 BaseFactor 消费。

## 数据源

| 券商 | broker_id | 数据库类型 | 因子数量 | 时间范围 | 特点 |
|------|-----------|-----------|---------|---------|------|
| 广发 (GF) | `gf` | MySQL (腾讯云) | 107 | 2007-至今 | 高频微观结构因子, 有 factor_info 元数据表 |
| 中信建投 (ZXJT) | `zxjt` | MySQL (腾讯云) | 163 | 2010-至今 | 行为金融 + 高频因子, 分 4 表 2 库 |
| 华源 (HY) | `hy` | MySQL | 6 | 2018-至今 | 深度学习综合打分 (scores_v0~v4) |
| 东方 (DF) | `df` | MySQL | 40+ | 2017-至今 | 多模型打分 (tra/factorvae/hist/scores) |
| 方正 (FZ) | `fz` | factor_reader SDK | 42 | 2017-至今 | 多因子选股系列 (适度冒险/潮汐/勇攀高峰等) |

## 数据流

```
远程 MySQL DB
  ↓ client.py (按 broker 连接)
  ↓ explorer.py (列因子 / 查元数据 / 采样)
  ↓ fetcher.py (拉因子值 → wide DataFrame)
  ↓ 写入 .data/raw/remote_factor/<broker>/<factor>/score.parquet
  ↓ raw_to_matrix 或直接 matrix 写入
.data/matrix/remote_<broker>_<factor>.parquet
  ↓ BaseFactor (origin="third_party_score", Dependency 消费 matrix)
factor/panyue/<name>/exploration/factor.py
```

## 使用方式

```python
from data.pipeline.sources.remote_factor.client import RemoteFactorClient
from data.pipeline.sources.remote_factor.explorer import list_factors, describe_factor

# 浏览因子池
factors = list_factors("gf")
info = describe_factor("gf", "real_var")

# 拉取因子值
client = RemoteFactorClient("gf")
df = client.fetch_factor("real_var", start="20200101", end="20260609")
```

## 股票代码格式

各券商远端数据均使用或转换为 Wind 代码 (XXXXXX.SZ/SH)，与 AQH matrix 一致。

## 凭证管理

连接配置唯一事实源是 `config/settings.yaml#data_sources.remote_factor.brokers` (2026-09-18 起; 本目录不再自带 `config.yaml`)。脱敏模板见 `config/settings.example.yaml` 同一位置。
