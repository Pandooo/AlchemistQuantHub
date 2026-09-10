---
name: tinysoft
description: 天软 TinySoft 数据运维工具。两条独立通道 — pyTSL 历史取数 (2014 起 Level-2 逐笔委托/成交/快照/最优价50 + 133 个数据包) 与 tshq_py 盘中 NATS 推送。天软已封装 L2 撤单指标 (撤单量/笔数/占比 + 委买卖总量), 撤单率的分子分母直接给, 无需自行配对逐笔。触发词：/auto-data:tinysoft、天软、TinySoft、TSL、pyTSL、L2 指标、撤单指标。插件：auto-data
argument-hint: [doctor | cancel --symbols --date | fetch --symbol --date --kind]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "天软账号: 历史取数与盘中推送是两套独立凭据, 均向天软市场部申请 (推送还需单独的 GUID 订阅口令)"
  - "pyTSL: pip install tspytsl (纯 Python 包, 不依赖天软客户端, 支持 Linux/macOS/Windows)"
  - "tshq_py: 需向天软市场部索取压缩包 (非 pip 分发), 内含 wheel"
produces:
  - ".data/raw/tinysoft/<dataset>/<YYYYMMDD>.parquet (历史取数落盘)"
---

# /auto-data:tinysoft — 天软数据运维

## 🚨 先看这条: 撤单率的分母, 天软直接给

`GetOrderBookData_Cache(截止时点, 字段名, 统计类型, **订单类别**, 买卖方向, **返回类型**)`
—— 订单类别传 `D`(删除订单＝撤单), 返回类型传 `1`(占比%), **一次调用直接得到撤单率**。
另有 `TotalBidVol()` / `TotalAskVol()` 给委买委卖总量作分母。

对比自建路径 (绿联 NAS 上的 7z 归档 + 自行配对):

| | NAS 7z 自建 | 天软 API |
|---|---|---|
| 单日数据量 | **6 GB** 归档 | KB–MB 级指标值 |
| 单日加工 | 解压+配对 **486–859 秒** | 一次调用 |
| 撤单率分母 | **拿不到** (只存了已撤销的委托) | 直接给, 还给占比 |
| 覆盖 | 深市, 2017-08 止 | 沪深全覆盖, 2014-01-02 起 |

**有对应数据包权限时, 优先走天软**; 只有当需要天软没封装的自定义口径 (如撤单存活时长分布、
盘口档位距离) 才回到逐笔明细自己算 —— 那时也应该用天软的逐笔委托 (`.c`) + 逐笔成交 (`.t`),
而不是解压 7z。

## 两条通道 (凭据体系分开, 别混)

| 通道 | 包 | 用途 | 平台 | 凭据 |
|---|---|---|---|---|
| 历史取数 | `pyTSL` (`pip install tspytsl`) | T 日及以前 | Linux/macOS/Win | 用户名 + 密码 + 服务器 + 端口 |
| 盘中推送 | `tshq_py` (向天软索取压缩包) | 实时 tick / 分钟线 / 监控信号 | Linux/Win | 同上 **+ GUID 订阅口令** |

**GUID 是独立于账密的订阅权限标识**, 必须单独向市场部申请 —— 最容易漏的一项。
推送底层是 **NATS**, 官方支持第三方标准 NATS 客户端 (仅即时行情), 不绑死天软 SDK。

配置落 `config/settings.yaml` 的 `data_sources.tinysoft`(已 gitignore)。

## 命令

```bash
S=agent/skills/data/tinysoft/scripts/tinysoft_client.py

.venv/bin/python3 $S doctor          # 体检: 依赖/两套凭据/连通性 (无账号也可跑, 列出待办)
.venv/bin/python3 $S cancel --symbols SZ000002,SH600000 --date 20260325
.venv/bin/python3 $S fetch --symbol SZ000002 --date 20260325 --kind orderbook --out /tmp/x.parquet
```

`--kind`: `snapshot`(快照) / `orderbook`(逐笔委托) / `tick`(逐笔成交) / `top50`(最优价前50)

Python 侧:

```python
import sys; sys.path.insert(0, "agent/skills/data/tinysoft/scripts")
from tinysoft_client import TinySoftClient

with TinySoftClient() as ts:                      # 自动登录 + 开 L2 缓存
    with ts.symbol_scope("SZ000002", "20260325"): # 退出时强制释放缓存
        ind = ts.cancel_indicators("SZ000002", "20260325")
```

## 🚨 批量取数纪律 (硬约束)

天软的 L2 指标会在 `"LV2_*"+代码+日期` 下**缓存逐笔明细** (单票单日可达百万行)。
官方要求: 开 `LV2TradeDataIsCache` 加速, 但**每票每日算完必须 `SetTickCacheNil()` 释放**,
否则跑全市场必然吃爆内存。

`tinysoft_client.py` 的 `symbol_scope()` 上下文管理器已强制这一点 —— **不要绕过它自己拼 TSL**。

## 其他易错点

1. **表名后缀决定取到哪种数据**: 快照 `"SH600000"` / 逐笔委托 `"SH600000.c"` /
   逐笔成交 `"SH600000.t"` / 最优价50 `"SH600000.o2"`; 分钟线查 `markettable` 而非 `tradetable`。
   **写错不报错, 只是取到另一种数据**。详见 [[references/tsl_tables|TSL 取数契约]]。
2. **两所逐笔委托语义不同**: 上交所连续竞价阶段发布的是"即时成交后的剩余委托量", 且
   下单即全部成交的订单**不发布委托信息**; 深交所每笔都是原始委托。跨市场对比会有系统性偏差。
3. **时间上界要带小时**: `datekey 20260205T to 20260205T + 18/24`, 不加 `+18/24` 只到当日 00:00, 取空。
4. **订单类别取值两所不同**: 上交所 `A`/`D`, 深交所 `1`/`2`/`U`/`D`。撤单在两所都是 `D`。

## 数据盘点 (商城 133 个包, 2026-09-09 实测)

| 类别 | 数量 | 内容 |
|---|---|---|
| 行情数据 | 40 | 10 类资产 × 4 频率层 (快照/秒级/分钟/日线及低频) |
| 因子数据 | 34 | **高频组: 高频价量·资金流向·委托订单·时段交易·微观结构 (均 2000 年起)**; 另有基本面/价量/统计/事件驱动/行为金融/关联/风格 1.0·2.0/指数风险模型/期货期权/宏观 |
| 基础数据 | 27 | 财务报告及附注、公司行为、ESG、沪深港通、宏观(统计局+央行)、公募基金、指数成分权重等 |
| 即时行情API | 22 | 10 类资产快照+高频时序订阅, A股监控信号(含定制) |
| 债券因子 | 6 | 可转债因子/风格/活跃券/市场统计/风格模型 1.0·1.1 |
| 指标API | 4 | 股票财务/基本资料/市场交易/价值与风险收益 |

商城目录可脚本化重新盘点 (接口已逆出):
`POST https://www.tinysoft.com.cn:9443/tsdn/api.tsl`,
表单 `optype=familydatacontrol&infostr={"op":"getTable","filter":{"filter_key":<1-7>,...,"size":500}}`,
响应是 **GB2312** 编码, 需 `TextDecoder("gb18030")` 解码。
`filter_key`: 1=基础数据 2=行情数据 3=因子数据 4=即时行情API 5=债券因子 7=指标API。

## 覆盖与更新时点

- Level-2 起始 **2014-01-02**; 上期所/郑商所/大商所/广期所 2025-10-28 起 (仅快照+高频)
- **每日盘后 22:00 更新, T+1 日可提取 T 日行情** ← 定时任务按此排
- 因子数据多为 **T 日 20:00** 更新

## 参考

- [[references/l2_indicators|L2 指标字典]] — 撤单/大中小单/OFI/盘口, 含缓存释放纪律
- [[references/tsl_tables|TSL 取数契约]] — 表名后缀/周期常量/函数签名/字段定义

## 状态与待办

| 项 | 状态 |
|---|---|
| 配置位 `data_sources.tinysoft` | ✅ 已建 (两套凭据 + 取数纪律 + entitlements 声明位) |
| `tinysoft_client.py` | ✅ 已建, `doctor` 可在无账号下跑通并列出待办 |
| references (指标字典 / TSL 契约) | ✅ 已建 |
| **真实账号联调** | ⏳ **等凭据** — 返回结构 (`_flatten_pairs`) 首次连通后需校验 |
| `pip install tspytsl` | ⏳ 等账号后再装 (装了也无法验证) |
| 推送 `ts_subscribe.py` | ⏳ 等天软提供 `tshq_py` 压缩包 (非 pip 分发, 无包无法写正确实现) |
| raw 落地 + matrix 契约 | ⏳ 首次取数后按实际 schema 补 |

## 上下游

- **下游**: `.data/raw/tinysoft/` → `/auto-data:matrix` 建 `matrix/tinysoft/*.py`
- **相关**: [[../ugreen/SKILL|/auto-data:ugreen]] (绿联 NAS; 天软数据可落 NAS 池由其托管)
