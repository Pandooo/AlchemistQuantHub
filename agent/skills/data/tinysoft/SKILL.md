---
name: tinysoft
description: 天软数据运维 (2026-09-18 起暂停，NAS 仅保留外壳与历史账号/权限结论，供暂停与恢复参考)。
---

# /auto-data:tinysoft — 天软数据运维

> ## ⏸ 这条线 2026-09-18 起暂停
> 用户裁定: **天软整体暂停**, NAS 上**只保留外壳** (代码 / venv / 配置 / symlink), **不落数据集**。
> 已做: 定时器停用并 disable · 数据池 `/volume2/market/tinysoft` 清空 (删了 821 MB: 9 个日线 + 1 个冒烟快照)。
> 日线**不再采** —— 米筐等源已覆盖日频, 留着反而会被误用。
> 恢复方法见 [[references/nas_delegation#10-暂停与恢复|NAS 托管实录 §10]]; 账号与权限结论仍然有效。

## 🚨 先看这条: 当前账号是 **Level-1 + 基本面**, 不含 Level-2

试用账号 `nffundit01` 于 **2026-09-17 逐项实测**, 结论与销售宣传的"L2 撤单指标直给"**不符**:

| | 状态 |
|---|---|
| 日/周/月线 (1991起) · 分钟线 (2000起) · 秒线 (2010起) · **五档**快照 (2005起) | ✅ |
| 基本面 154 张表 (财报/股东/沪深港通/两融/转融通/基金持仓/可转债条款/指数成份) | ✅ |
| A股(含北交所)/B股/ETF/可转债/指数/期货/**港股**/新三板 | ✅ |
| **逐笔委托 `.c` · 逐笔成交 `.t` · 最优价50 `.o2`** | ❌ 全空 |
| **L2 指标函数** (撤单量/占比 · 大中小单 · OFI · `GetOrderBookData_Cache`) | ❌ 函数不存在 |
| **天软因子库** (4,776 个因子代码可见但取不到值) | ❌ |
| **宏观数据** (40 张表 GDP/CPI/PPI/PMI/社融/央行) | ❌ 全空 |

完整清单见 [[references/account_entitlements|账号实测权限清单]] — **动手前先读它**, 免得对着
没权限的数据反复调参。要 L2 / 因子 / 宏观须**向天软加购**。

> ★ 判据: 天软对无权限数据**静默返回 0 行, 不报错**; 无权限函数直接不出现在函数列表里,
> 调用时的报错与"函数名拼错"完全一样。所以"取到空"必须先排除日期/代码/周期写法 (见 §易错点)。

### 撤单研究当前只能自建

天软封装好的撤单分子分母 (`GetOrderBookData_Cache(..., 'D', ..., 返回类型=1)` 一次给撤单率)
**本账号不可用**。撤单链路仍走 [[ugreen/SKILL.md|绿联 NAS 的 7z 逐笔归档]] 自行配对
(单日 6 GB / 解压配对 486–859 秒, 且分母拿不到)。天软加购 L2 后此账重算才有意义。

## 两条通道 (凭据体系分开, 别混)

| 通道 | 包 | 用途 | 凭据 | 状态 |
|---|---|---|---|---|
| 历史取数 | `pyTSL` (已装, `.venv/lib/.../pyTSL.so`) | T 日及以前 | 用户名 + 密码 + 服务器 + 端口 | ✅ 可用 |
| 盘中推送 | `tshq_py` (向天软索取压缩包) | 实时 tick / 分钟线 / 监控信号 | 同上 **+ GUID 订阅口令** | ⏳ 无凭据无包 |

**GUID 是独立于账密的订阅权限标识**, 必须单独向市场部申请 —— 最容易漏的一项。
推送底层是 **NATS**, 官方支持第三方标准 NATS 客户端 (仅即时行情), 不绑死天软 SDK。

配置落 `config/settings.yaml` 的 `data_sources.tinysoft` (已 gitignore)。

## NAS 托管 (2026-09-18 上线)

拉取全部委托绿联 NAS 无人值守跑, 本机只读:

```
天软 ──[NAS systemd timer, 周二至周六 22:40]──→ /volume2/market/tinysoft/
                                  │
                        本机 .data/market/tinysoft/  ← symlink 直读
```

```bash
S=agent/skills/data/tinysoft/scripts/deploy_to_nas.py
.venv/bin/python3 $S check|deploy|install|smoke|timer|link
```

**★ 账号总连接上限 4 条, 本机与 NAS 不能同时拉** (会互相踢掉)。本机临时取数前先确认:
`ssh panyue10@192.168.31.127 'pgrep -af "[u]pdate_all.py"'`

**每晚跑什么**: `--only-snapshot --max-days 2` —— 只补快照, 单轮最多 2 个交易日 (约 5.3 小时),
正常每天补 1 日即可, 有缺口时逐晚追平。**不给 `--start` 就只回看 10 天**, 所以 timer
永远不会自己滚成历史长跑; 回填是人工发起的一次性作业, 必须显式传 `--start`。

数据集与增量编排见 `scripts/{ts_fetcher,update_all}.py`, 部署细节与 6 个坑见
[[references/nas_delegation|NAS 托管实录]]。

## 命令

```bash
S=agent/skills/data/tinysoft/scripts/tinysoft_client.py

.venv/bin/python3 $S doctor          # 体检: 依赖/两套凭据/连通性
.venv/bin/python3 $S fetch --symbol SZ000002 --date 20260325 --kind snapshot --out /tmp/x.parquet
```

`--kind`: `snapshot`(五档快照, ✅) / `orderbook` / `tick` / `top50` (后三者本账号无权限)

Python 侧:

```python
import sys; sys.path.insert(0, "agent/skills/data/tinysoft/scripts")
from tinysoft_client import TinySoftClient

with TinySoftClient() as ts:
    df = ts.dataframe("return select * from tradetable "
                      "datekey 20260910T to 20260910T+18/24 of 'SZ000002' end;")
```

直接用 pyTSL 的批量接口 (取全市场行情最快的路子):

```python
c.query(stock=codes, cycle="日线", begin_time=20260810, end_time=20260910,
        fields='StockID,date,open,high,low,close,vol,amount')   # 5,565 只单日 1.1 秒
```

## 🚨 批量取数纪律 (有 L2 权限后才需要)

天软的 L2 指标会在 `"LV2_*"+代码+日期` 下**缓存逐笔明细** (单票单日可达百万行)。
官方要求: 开 `LV2TradeDataIsCache` 加速, 但**每票每日算完必须 `SetTickCacheNil()` 释放**。
`tinysoft_client.py` 的 `symbol_scope()` 已强制这一点 —— 不要绕过它自己拼 TSL。
**本账号 `SetTickCacheNil` 不存在**, 该纪律暂时空转, 加购 L2 后立即生效。

## 易错点 (全部实测踩过)

1. **服务器地址必须带 `.cn`** — `tsl.tinysoft.com` 登录失败, 而 `last_error()` 返回 `[0, '']`
   (错误码 0 + 空消息), 看着像"没出错"。正确: `tsl.tinysoft.com.cn:443`。
2. **`login()` 成功返回 1, 失败返回 0** — 不是 0=成功的 C 约定, 按 C 约定写判断会把成功当失败。
3. **周期名写错静默退化为日线** — `cycle='周'`/`'分笔'` 都不报错, 返回日线行数。
   合法: `日线` `周线` `月线` `季线` `1分钟线`…`120分钟线` `1秒线`…`30秒线`。
4. **`begin_time == end_time` 取分钟/秒线返回空** — 取单日要把 `end_time` 写成
   `'2026-09-10 15:30:00'` 或设为次日。日线不受影响。
5. **表名后缀决定取到哪种数据**: 快照 `"SH600000"` / 逐笔委托 `"SH600000.c"` /
   逐笔成交 `"SH600000.t"` / 最优价50 `"SH600000.o2"`; 分钟线查 `markettable` 而非 `tradetable`。
   **写错不报错, 只是取到另一种数据**。详见 [[references/tsl_tables|TSL 取数契约]]。
6. **时间上界要带小时**: `datekey 20260205T to 20260205T + 18/24`, 不加 `+18/24` 只到当日 00:00, 取空。
7. **`getbk` 而非 `GetBkByDate`** — 后者实测恒空; 历史成分用 `call("GetAbkbyDate", "A股", date)`。
8. **两所逐笔委托语义不同** (加购 L2 后才相关): 上交所连续竞价发布的是"即时成交后的剩余委托量",
   下单即全部成交的订单**不发布**; 深交所每笔都是原始委托。跨市场对比有系统性偏差。

## 数据字典入口

天软的表结构字典走 `download`, 不是 TSL 查询:

```python
r = c.download(0x5001, '基本面信息', 0, 120000)     # 7,662 行字段字典, 234 张表
df = pd.DataFrame(pyTSL.DecodeStream(r[1]['data']))  # id/name/comment/info/datatype
tables = df[df['datatype'] == 5]                     # datatype=5 的行即"表"
```

`download_list(type)` 列关键字: `0x2001` 系统板块 (4,820) · `0x5001` 基本面表描述 ·
`0x6003` 系统公用函数 (13,608) · `0x6004` 系统函数 (1,160) · `0x6002` 共享函数 (550)。
**函数列表就是权限清单** —— 未授权的函数不出现在里面。

## 覆盖与更新时点

- **每日盘后 22:00 更新, T+1 日可提取 T 日行情** ← 定时任务按此排
- 因子数据多为 T 日 20:00 更新 (本账号无权限)

## 参考

- [[references/account_entitlements|账号实测权限清单]] ★ — 有/无权限逐项实测, 动手前先读
- [[references/nas_delegation|NAS 托管实录]] ★ — 部署/定时/连接预算/6 个坑 (含沪市同秒多笔快照)
- [[references/intraday_vwap_plan|日内高频 VWAP 采集盘点]] — ★ 1 秒线是空壳(3 秒是物理上限)/速率/规模/并发上限 4
- [[references/l2_indicators|L2 指标字典]] — 撤单/大中小单/OFI/盘口 (**需加购**)
- [[references/tsl_tables|TSL 取数契约]] — 表名后缀/周期常量/函数签名/字段定义

## 状态与待办

| 项 | 状态 |
|---|---|
| 账号联调 + 权限盘点 | ✅ 有效 — 见 [[references/account_entitlements|权限清单]] |
| NAS 外壳 (工作区/venv/代码/配置/symlink) | ✅ 保留可用, 随时能恢复 |
| **每日自动采集** | ⏸ **已停** (timer stop + disable) |
| **数据集** | ⏸ **已清空** — 数据池 0 条目; 日线按用户要求删除 |
| 历史回填 | ⏸ 暂停 — 以后按研究需要单独启动 |
| 本机 `.data/market` symlink | ✅ 保留 (指向 NAS `market` 池) |
| 推送通道 `tshq_py` | ⏳ 无 GUID 无包, 未动 |

## 上下游

- **下游**: `.data/raw/tinysoft/` → `/auto-data:matrix` 建 `matrix/tinysoft/*.py`
- **相关**: [[ugreen/SKILL.md|/auto-data:ugreen]] (绿联 NAS; 撤单逐笔链路当前仍靠它)
