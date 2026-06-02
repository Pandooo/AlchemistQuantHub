# ricequant cn_cs_industry_change

## 用途

从 `.data/raw/ricequant/cn_cs_industry_change/snapshot.parquet` 的行业区间记录构建 PIT 安全的行业状态 matrix。

## 产物

| matrix | 说明 |
|---|---|
| `ricequant_cn_eq_stock_industry_change_industry_code` | 行业名称映射为稳定数值 code 后的 event-state snapshot |

## 构建

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py
```

## 口径说明

- raw 是 `[start_date, cancel_date)` 区间数据，必须先还原为完整事件日快照，再通过 `raw_to_matrix` 写入 matrix。
- `cancel_date >= 2100-01-01` 视为仍然有效，不生成 2200 年退出事件。
- matrix 值为本脚本内 `INDUSTRY_CODE_MAP` 的稳定数值 code；新增行业名称时脚本会报错，需要显式审计后扩展映射。
- ricequant raw 未声明申万/中信标准，当前仅作为用户确认的新一轮研究口径使用，不等同于原 standard v1 的 gild 中信一级行业。

