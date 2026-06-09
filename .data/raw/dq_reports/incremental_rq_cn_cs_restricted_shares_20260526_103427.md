# 数据质量检测报告

> 时间: 2026-05-26 10:34:27 | 模式: incremental | 范围: rq_cn_cs_restricted_shares

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_cn_cs_restricted_shares | 资产数量变化 | FAIL | 最近期资产数下降 62.5% |
| rq_cn_cs_restricted_shares | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_cs_restricted_shares | 重复记录 | PASS | 无重复记录 |

**通过: 2/3 | 警告: 0/3 | 失败: 1/3**

---

## 详情

### rq_cn_cs_restricted_shares — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260523 | 20260526 |
|---|---|---|---|---|---|
| Latest | 8 | 3 | 4 | 6 | 3 |
| MOM | 1 | 8 | 4 | 3 | 4 |
| YOY | 4 | 10 | 4 | 6 | 2 |
