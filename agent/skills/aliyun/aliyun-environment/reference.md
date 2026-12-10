# 环境结构与权限参考

## 目录图

```text
/lakebase/                          # quant02 为 /mnt/lakebase 的兼容入口
├── README.md                       # root 管理，已核验 0444
├── public/                         # 唯一公共消费入口，目录 0755
│   ├── docs/                       # AGENT_GUIDE / DAILY_STATUS / GPU_QUEUE_GUIDE
│   ├── current -> releases/<release>
│   ├── DATA_RELEASE.json -> current/DATA_RELEASE.json
│   ├── releases/<release>/          # 已核验的消费快照，不写入
│   ├── matrix/                     # 指向 current 对应文件，先读同名 .md
│   ├── factors/code -> ../current/factors/code
│   ├── factors/result -> ../current/factors/result
│   ├── raw/                        # 原始数据/字典，研究不得直接绕过 Matrix 消费
│   ├── ext_factor/                 # 指向既有 ExtFactor，不保证与 current 同水位
│   ├── features/                   # 预留，内容以现场为准
│   ├── strategies/                 # 预留，内容以现场为准
│   └── envs/                       # 整理时为空，不是现有 GPU 底座
├── <本人CPU用户名>/                 # 顶层 0700
│   ├── workspace/                  # 0700，代码、数据、实验、日志、checkpoint
│   ├── envs/                       # 0700，个人增量环境/缓存
│   ├── submit/                     # 0700，人工审核交付预留
│   │   ├── features/
│   │   ├── factors/
│   │   ├── models/
│   │   └── strategies/
│   ├── jobs/                       # 0700，可选作业副本
│   └── 其他存量目录                 # 不假定历史子文件全部可写
├── envs/torch29-cu128-py310/        # root 管理的 GPU 公共底座
├── ops/                            # root:root 0700，普通研究员不进入
└── 其他既有业务目录                 # 本次环境治理未搬迁生产路径
```

图中是消费入口及用途，不是要求重建/修改的目录清单。软链可达性与实际读写权限取决于所有父目录、目标属主、mode/ACL 和挂载策略；不要根据链接自身 0777 判断目标权限。

## CPU 账号表

以下是已验收的 UID=主 GID。用户名不代表本人堡垒机用户名或数据库角色。

| CPU 用户 | UID/GID | quant01 | quant02 |
|---|---:|---|---|
| wuhengfeng | 1000 | 有，个人管理员 | 有，个人管理员 |
| xierui | 1001 | 有 | 有 |
| panyue | 1002 | 有 | 有 |
| lintuoyu | 1003 | 有 | 有 |
| qianziwen | 1004 | 有 | 有 |
| youtao | 1005 | 有 | 有 |
| fujiongyi | 1006 | 未在本次范围开户 | 有 |
| chenjiemin | 1007 | 未在本次范围开户 | 有 |
| zuoyafei | 1014 | 未在本次范围开户 | 有 |
| zhangjiaqi1 | 1015 | 未在本次范围开户 | 有 |
| xugonglei | 1016 | 未在本次范围开户 | 有 |
| wanghansheng | 1017 | 未在本次范围开户 | 有 |
| shizhanshuo | 1018 | 未在本次范围开户 | 有 |
| niyukai | 1019 | 未在本次范围开户 | 有 |

普通研究员无 sudo。共享盘可能以数字显示别机独有 UID，不代表文件没人拥有；不要在 quant01 为了让 ls 显示用户名就自行开户。

历史专项：xierui 旧目录属主迁移已核验，软链目标未跟随；zuoyafei 旧 GID1001 已改为本人 GID1014，软链目标未跟随。其余历史子文件仍按现场权限，不外推“全部完成迁移”。

## 当前公共 Matrix 与因子范围

整理时清单包含 5 组 Matrix（每组 Parquet + 同名 .md）：
- `gild_cn_eq_stock_industry_sw1_firstindustrycode`
- `gild_cn_eq_stock_quote_1d_close_price`
- `gild_cn_eq_stock_universe_1d_all_market_member`
- `gild_cn_eq_stock_valuation_1d_totalmv`
- `gogoal_cn_all_market_trading_calendar_1d_is_open`

准入因子仅 `SM_MKT_CAP`：`factors/code/size/sm_mkt_cap/v1/factor.py` 和 `factors/result/size/sm_mkt_cap/{meta.md,score.parquet}`。这是当前共享快照准入范围，不是代码仓库注册表的全部因子。

固定 release `2026-12-03-951650593830` 的 20 文件共 278481243 字节，target_date `2026-12-03`。清单中的 source_generation 是来源标识，不代表研究员可访问生产源或在其中运行更新。

ExtFactor 的 Barra、DongFang_Features、RemoteFactor、RemoteTable 为既有外部目录的消费链接；最新业务日、来源准入和缺口需另行确认，不能从存在/可读推导健康。

## GPU 与环境边界

两 Pod 由 StatefulSet 管理，不能照旧文档当作裸 Pod。整卡队列为协作式租约：普通 UID + CUDA_VISIBLE_DEVICES 不是设备级恶意用户强隔离。每人最多 2 个活跃作业、合计 8 卡、20 排队；单作业最多 8 卡、同一 Pod；默认不自动重跑。实时规范通过公共 GPU_QUEUE_GUIDE 读取，不直接读运维目录。

GPU 权威账本在 quant01 本地 `/var/lib/aqh-gpu/queue.sqlite3`，共享运维区有备份；普通用户经 CLI 查状态/日志，不直接操作账本、机器 mTLS 凭据或服务。个人 jobs 是副本，不是权威记录。

CPU AQH 项目与 GPU 底座环境分离；不能用 GPU Python3.10 跑要求 Python3.13 的全部平台代码，也不能把 `/lakebase/public/envs` 误当 `/lakebase/envs/torch29-cu128-py310`。

## 已上线、未知与未交付

已核验：两机普通账号无 sudo、个人顶层与标准新目录隔离、公共快照只读消费、GPU 队列与身份网关。

需现场核对：实时 GPU 空闲量、供数到货和任务状态、ExtFactor 业务水位、本人只读数据库角色/有效权限、非专项历史子文件可写性。

尚未上线或交付：自动公共日更、/home 独立盘与硬配额、自动提交验收、MKT/同花顺 L2、通用多用户技能 Git 仓、uv 工具及幂等开户工具。目录骨架或旧服务存活不能替代这些能力的交付证明。

既有生产路径与业务任务未因本次环境治理搬迁/停止。环境说明 skill 不授权更改供数、因子/策略流水线、服务、Pod 或历史文件。
