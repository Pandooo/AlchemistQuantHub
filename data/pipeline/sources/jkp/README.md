# JKP Global Factor Data (jkp)

## 用途

接入 Jensen, Kelly & Pedersen (2023, *Journal of Finance* 78(5)) 的 Global Factor Data
主题因子收益, 作为因子模型的「先验因子」时间序列 (例如 PRISM-VQ 复现用的中国 13 主题日收益)。

## 数据源

- 官网: https://jkpfactors.com (Data Download 页)
- 文件: `https://data.jkpfactors.com/public/[country]_[theme]_[frequency]_[weight].zip`
  (方括号 URL 编码为 `%5B` / `%5D`), zip 内一个同名 CSV 长表
- CSV 列: `location, name, freq, weighting, n_factors, date, ret`
- 无需登录; 数据许可 **CC BY-NC 4.0** (非商业 + 署名), 使用须引用 JKP (2023)
- 版本: 官网按年更新, 2026-04 版数据截至 2025-12-31

## 数据流

```
jkpfactors.com zip
  ↓ fetcher.py (下载 / 校验 location·freq·weighting / (date,name) 唯一)
  ↓ name 主题转列 → 每日一行宽表, 数值原样
.data/raw/jkp/<country>_theme_return_<1d|1m>_<weight>/{year}.parquet + _manifest.json
  ↓ raw_registry 自动注册 (jkp_<dataset>)
matrix/jkp/<dataset>.py (BaseMatrix, 宽表 melt 成 date × 主题 OTV)
```

## 使用方式

```bash
# 中国 13 主题日收益 (capped value weight)
.venv/bin/python3 -m data.pipeline.sources.jkp.fetcher --country chn --theme all_themes --frequency daily --weight vw_cap
# 已有本地 zip 时不联网
.venv/bin/python3 -m data.pipeline.sources.jkp.fetcher --zip <path>.zip
```

## 已落地数据集

| 数据集 | 内容 | 覆盖 |
|---|---|---|
| `chn_theme_return_1d_vw_cap` | 中国 13 主题日收益, 多空, capped value weight | 1993-11 ~ 2025-12-31 (各主题起点不同) |

## 注意

- 整表重落 (官网每次发布全量文件); 目录里出现本次未覆盖的分区时拒绝写入, 不静默保留旧分区
- 不做累计、缩放、缺失填充; 这些属于 matrix / 消费端
