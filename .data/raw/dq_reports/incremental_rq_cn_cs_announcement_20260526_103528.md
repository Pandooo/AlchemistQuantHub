# 数据质量检测报告

> 时间: 2026-05-26 10:35:28 | 模式: incremental | 范围: rq_cn_cs_announcement

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_cn_cs_announcement | 资产数量变化 | FAIL | 最近期资产数下降 35.2% |
| rq_cn_cs_announcement | 指标数量变化 | PASS | 指标数量稳定 (10 列) |
| rq_cn_cs_announcement | 重复记录 | FAIL | 检测到 2233 条重复记录 (1109 组) |

**通过: 1/3 | 警告: 0/3 | 失败: 2/3**

---

## 详情

### rq_cn_cs_announcement — [c] 资产数量变化

| 期 | 20260522 | 20260523 | 20260524 | 20260525 | 20260526 |
|---|---|---|---|---|---|
| Latest | 1,175 | 761 | 11 | 425 | 571 |
| MOM | 935 | 1,076 | 1,247 | 1,060 | 16 |
| YOY | 1,054 | 1,042 | 672 | 8 | 437 |

### rq_cn_cs_announcement — [e] 重复记录

重复记录: 2233 条 (1109 组)

示例 (前 5 组):
| secu_code | info_date | announcement_link | title | 重复次数 |
|---|---|---|---|------|
| 000001.SZ | 2025-01-14 00:00:00 | https://www.cfae.cn/SFTP/download?fileName=平安银行股份有限公司2021年度经审计的合并及母公司财务报告.pdf&fileAdd=2024/04/23/19/5844892f208c44cda250fbe414b93564.pdf | 平安银行股份有限公司2021年度经审计的合并及母公司财务报告 | 2 |
| 000001.SZ | 2025-04-21 00:00:00 | https://www.cfae.cn/SFTP/download?fileName=平安银行股份有限公司2023年度经审计的合并及母公司财务报告.pdf&fileAdd=2024/04/24/11/0080494000fe44c0a53eff3ce8f58b21.pdf | 平安银行股份有限公司2023年度经审计的合并及母公司财务报告 | 2 |
| 000001.SZ | 2025-04-28 00:00:00 | https://www.chinabond.com.cn/xxpl/ywzc_fxyfxdh/fxyfxdh_zqzl/zqzl_syyhz/syyhz_ptz/ptz_qtggtz/202504/P020250428578788538287.pdf | 平安银行股份有限公司绿色金融债券募集资金使用情况报告 | 2 |
| 000001.SZ | 2025-09-08 00:00:00 | https://www.cfae.cn/SFTP/download?fileName=平安银行股份有限公司2025年度第一期25诚泰租赁SCP002信用风险缓释凭证创设说明书.pdf&fileAdd=2025/09/08/19/a24741db437443109729ad9dc5268d77.pdf | 平安银行股份有限公司2025年度第一期25诚泰租赁SCP002信用风险缓释凭证创设说明书 | 2 |
| 000002.SZ | 2025-02-28 00:00:00 | http://disc.static.szse.cn/download/disc/disk03/finalpage/2025-02-28/af4519f1-3d42-4f0d-ace8-595d261f8b80.PDF | 万科企业股份有限公司2022年面向专业投资者公开发行公司债券（第一期）（品种二）2025年付息公告 | 2 |
