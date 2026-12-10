# 天软数据委托绿联 NAS 维护 — 部署实录

> 目标: Level-1 数据的拉取与每日增量全部由 NAS 无人值守完成, 本机只读。
> 上游: [[tinysoft/SKILL.md|/auto-data:tinysoft]] · 同构参考: [[ricequant/references/nas_delegation|米筐 NAS 托管]]
> 状态: **2026-09-18 部署并验证通过, 同日按用户要求暂停** —— 只留外壳, 不落数据 (见 §10)

## 1. 架构

```
天软 ──[NAS systemd timer, 周二至周六 22:40]──→ /volume2/market/tinysoft/
                                                        │
                                              [SMB 挂载 + symlink]
                                                        ↓
                                    本机 .data/market/tinysoft/ ──→ 直接读
```

与米筐**不同**: 米筐是 `pull` 到本地真实目录 (主力源天天读, 不能走 SMB)。
天软目前是 **symlink 直读** —— 按用户要求落 `.data/market`, 单日快照文件 85 MB 级,
SMB 读 40 MB/s 可接受; 若将来变成天天全量扫, 再改成 pull 模式。

## 2. 工作区 — 与米筐**共用** `aqh_worker`

```
/volume2/market/aqh_worker/                   ← 池内唯一工作区, PROJECT_ROOT (parents[5] 推断)
├── agent/skills/data/tinysoft/scripts/{ts_fetcher,update_all}.py
├── agent/skills/data/ricequant/scripts/...   ← 米筐同处一区
├── config/settings.yaml                      ← ★ 合并式: 含 ricequant + tinysoft 两段
├── .data/raw/{ricequant,tinysoft} → /volume2/market/{ricequant,tinysoft}
├── ops/{ricequant,tinysoft}_update.sh        ← ★ 入口按源命名, 不用通用名
├── logs/{ricequant,tinysoft}/
└── .venv/                                    ← 共用 (rqdatac + tspytsl 共存)
```

> **2026-09-18 修正**: 最初为"不碰已验证的米筐部署"另起了 `aqh_worker_tinysoft/`,
> 结果是两套 venv、两份 settings.yaml、两个同名 `daily_update.sh`, 且两边的 deploy 脚本
> 会互相覆盖配置。当日合并回 `aqh_worker/` 并删除。
> **隔离风险靠按源命名 + 合并式写入解决, 不是靠再开一个工作区** —— 见
> NAS 上的 `/volume2/market/README.md` §4 工作准则。

## 3. 一键部署

```bash
S=agent/skills/data/tinysoft/scripts/deploy_to_nas.py
.venv/bin/python3 $S check     # 探测环境 (只读)
.venv/bin/python3 $S deploy    # 骨架 + 代码(走 SMB) + 精简配置 + symlink
.venv/bin/python3 $S install   # venv + 依赖 (pandas/pyarrow/PyYAML/tspytsl, 版本与本机 pin 一致)
.venv/bin/python3 $S smoke     # dry-run
.venv/bin/python3 $S timer     # systemd user timer
.venv/bin/python3 $S link      # 本机 .data/market → /Volumes/market
```

`pyTSL` 在 NAS 上走 `pip install tspytsl` (有 `cp311-manylinux1_x86_64` wheel, 5.4 MB),
**不能从本机拷** —— 本机是 macOS arm64 的 `.so`。

## 4. 踩过的坑

**坑① 并发预算要留给编排层**
天软账号总连接上限 **4**, 编排层自己要占 1 条 (取板块成分/交易日历), 所以 worker 只能开 **3**。
开满 4 条 worker 时整个数据集直接失败 (`[2, 'Relogin refused!']`), 不是降速而是报错。

**坑② ★ 快照不能按 (代码, 时间) 去重 —— 会静默删掉沪市成交**
**上交所同一秒内会推多笔快照** (不同成交价), 深交所每秒唯一。用 `(secu_code, date)`
当去重键时:

| | 原始行数 | 去重后 | 快照成交量 vs 日线 |
|---|---|---|---|
| SH600000 | 4,905 | 4,803 | **少 7–9%** |
| SH110086 | 3,970 | 3,924 | **少 8.8%** |
| SZ000002 | 4,804 | 4,804 | 分毫不差 |
| SZ123071 | 1,892 | 1,892 | 分毫不差 |

**只用深市标的验证是发现不了的** —— 这正是当初漏掉的地方。
现在快照走 `mode="overwrite"`: 按日存, 一个文件就是一天的完整切片, 重跑整体替换, 本就不需要合并。
排序用 `kind="stable"` 保住沪市同秒多笔的推送先后。
验收判据: **快照成交量/成交额按标的加总 == 日线**, 实测可转债 310/310 全等。

**坑③ 时间戳必须 round 到秒**
天软日期是 Excel 序列号浮点, 换算有精度损失: 原始 08:43:00 会变成 `08:42:59.999999814`。
不 round 会让下游时点对齐与 groupby 全部错位。快照原生是整秒故无损;
将来若接 L2 毫秒级逐笔, 要改成 `'1ms'`。

**坑④ 日线必须按年分批 query**
一次取全市场 × 全历史 (5,565 标的 × 35 年 ≈ 4,450 万行) 会撑爆 NAS 的 7.2 GB 内存。
按年切成 ~135 万行一批, 且中断后已完成年份不用重来。

**坑⑤ 多源共用工作区: 配置必须合并式写入, 入口必须按源命名**
`config/settings.yaml` 由各源的 `deploy_to_nas.py` 共同维护 —— 整体覆盖会抹掉别的源的凭据,
让对方的每日拉取静默失败。两边的 `_minimal_settings()` 均已改为"读现有再合并, 只动自己那一段"。
`ops/` 下入口一律 `<source>_update.sh`, 通用名 `daily_update.sh` 会在多源共存时互相覆盖
(米筐的已从 `daily_update.sh` 改名为 `ricequant_update.sh`, unit 同步更新)。

**坑⑥ systemd unit 不能用 heredoc 经 SSH 写**
一整条 `cmd1 && cat > f <<'EOF' ... && cmd3` 里 heredoc 的换行会被破坏, 远端报
`here-document delimited by end-of-file` 且文件写不全。改用 `echo <base64> | base64 -d >`。

**坑⑦ `getbk('沪深300指数')` 返回的是股指期货合约**
返回 `IF2609/IF2610/...` 不是指数。宽基指数没有对应板块, 只能显式列代码
(`BROAD_INDEX_CODES`)。板块名里带"指数"二字不代表内容是指数。

## 5. 定时任务

| 文件 | 作用 |
|---|---|
| `~/.config/systemd/user/aqh-tinysoft-update.service` | oneshot → `ops/tinysoft_update.sh`, 带 `ConditionPathIsDirectory=/volume2/market/tinysoft` |
| `…/aqh-tinysoft-update.timer` | `OnCalendar=Tue-Sat 22:40`, `Persistent=true`, `RandomizedDelaySec=300` |

天软盘后 **22:00** 更新, T+1 可提 T 日 → 排 22:40。周二至周六对应"T 日收盘后的那个晚上"。
`Linger=yes` 已开 (米筐那次遗留项已解决), SSH 断开后 timer 照跑。

```bash
ssh panyue10@192.168.31.127 'systemctl --user list-timers aqh-tinysoft-update.timer'
ssh panyue10@192.168.31.127 'journalctl --user -u aqh-tinysoft-update -n 50'
tail -f /Volumes/market/aqh_worker/logs/tinysoft/update_$(date +%Y%m).log
```

## 6. ★ 连接冲突: 本机与 NAS 不能同时拉

账号总连接上限 4 条, 两边同时跑会互相踢掉 (与米筐的配额冲突同理)。
**决策: 拉取全部委托 NAS, 本机只读 `.data/market/tinysoft`。**
本机确需临时取数 (探索/验证) 时, 先确认 NAS 没在跑:
`ssh panyue10@192.168.31.127 'pgrep -af "[u]pdate_all.py"'`

## 7. 实测基线 (2026-09-18)

| 项 | 值 |
|---|---|
| 取数速率 (3 worker) | **0.77 秒 / 标的-日** (50 列快照) |
| 列数对耗时 (单连接) | 3 列 0.30s · 8 列 0.32s · 18 列 0.43s · **50 列 0.86s** · `select *` 1.14s |
| 存储密度 | **72–93 字节/行** (zstd-9); 可转债单日 311 标的 118 万行 = **85 MB** |
| 标的数 | A股 5,565 · 港股 2,857 · ETF 1,673 · 期货 870 · 指数 596 · LOF 403 · 可转债 320 · B股 79 · 回购 40 = **12,403**; 期权另有 **25,954** |
| 每日增量 (全品种不含期权) | 12,403 × 0.77 ≈ **2.65 小时/日** ✓ 夜间窗口够 |
| 每日增量 (含期权) | ≈ **8.2 小时/日** ✗ 超出夜间窗口 |

## 7b. 采集口径 (用户 2026-09-18 裁定)

| 项 | 决定 |
|---|---|
| 日线 | **停采** — 米筐等源已覆盖日频。已落地的 9 个数据集 657 MB 保留不删, 不再更新 |
| 期权 | **全不采** — 历史与每日增量都不要。2.6 万合约占总标的数 2/3, `enabled=False` 排除 |
| 历史回填 | **暂停** — 以后按研究需要单独启动, 不做全量铺底 |
| 每日增量 | 只跑 3 秒快照全品种 (9 个数据集, 12,403 标的), 单轮上限 2 个交易日 |

`update_all.py` **不给 `--start` 时只回看 10 天**, 所以 timer 不会自己滚成长跑;
回填必须显式传 `--start`, 属人工发起的一次性作业。

## 7c. ★ 板块成分只含存续标的 —— 回填时必须补退市池

`getbk()` 给的是**当前在市**的标的, 用它取历史会有幸存者偏差, 且早年数据直接缺失。
已落地日线的起点就是证据: 可转债只到 2020 / 期货只到 2023 —— 不是天软没有,
是当前板块里没有那些已摘牌的标的。

天软有对应的退市池 (实测可取到完整历史日线):

| 品种 | 当前在市 | 退市池 | 板块名 |
|---|---:|---:|---|
| A股 | 5,565 | **10,077** | `终止上市股票` (★ 混入港股 HK 代码, 要按前缀过滤) |
| 可转债 | 320 | **808** | `退市可转债` |
| 期货 | 870 | **9,871** | `退市期货` |
| 港股 | 2,857 | 583 | `终止上市港股` |
| B股 | 79 | 36 | `终止上市B股` |
| 回购 | 40 | 84 | `退市回购` |

快照走的 `members_asof()` (逐日 `GetAbkbyDate`) 已天然避开这个问题; **日线路径没有**,
将来若重启日线回填需要并上退市池。

## 8. 日常运维

```bash
# 看水位与缺口 (不实拉)
ssh panyue10@192.168.31.127 'cd /volume2/market/aqh_worker && \
  .venv/bin/python3 agent/skills/data/tinysoft/scripts/update_all.py --dry-run'

# 历史回填 (分批, --max-days 控制单轮规模)
ssh panyue10@192.168.31.127 'cd /volume2/market/aqh_worker && nohup \
  .venv/bin/python3 agent/skills/data/tinysoft/scripts/update_all.py \
  --datasets cn_eq_stock_snap_3s --start 20200102 --max-days 30 \
  > logs/tinysoft/backfill.log 2>&1 &'

# 本机读
python3 -c "import pandas as pd; print(pd.read_parquet('.data/market/tinysoft/cn_cb_snap_3s/2026/20260916.parquet').shape)"
```

## 9. 验收判据 (每次回填后跑)

快照按标的加总的**成交量与成交额**必须等于同日日线 —— 沪深都要查, 只看深市会漏掉坑②。


## 10. 暂停与恢复

**2026-09-18 用户裁定暂停**: 天软整条线停下, NAS 上只保留外壳, 不落数据集。

已执行:

```bash
systemctl --user stop    aqh-tinysoft-update.timer
systemctl --user disable aqh-tinysoft-update.timer     # 移除 timers.target.wants 链接
rm -rf /volume2/market/tinysoft/*                      # 清空数据池 (821 MB: 9 个日线 + 1 个冒烟快照)
```

保留不动的外壳: `/volume2/market/aqh_worker/` 全部 (`.venv` 含 pyTSL/pandas ·
`agent/.../scripts/` · `config/settings.yaml` · `ops/tinysoft_update.sh` · `.data/raw/tinysoft` symlink),
以及本机 `.data/market → /Volumes/market`。unit 文件也还在 `~/.config/systemd/user/`, 只是没启用。

**恢复采集** (三步, 不需要重新部署):

```bash
# 1. 代码若有改动先同步 (走 SMB)
cp agent/skills/data/tinysoft/scripts/{ts_fetcher,update_all}.py \
   /Volumes/market/aqh_worker/agent/skills/data/tinysoft/scripts/

# 2. 确认要采什么 —— 默认只回看 10 天的快照, 不会滚成长跑
ssh panyue10@192.168.31.127 'cd /volume2/market/aqh_worker && \
  .venv/bin/python3 agent/skills/data/tinysoft/scripts/update_all.py --dry-run --only-snapshot'

# 3. 重新启用定时器
ssh panyue10@192.168.31.127 'systemctl --user enable --now aqh-tinysoft-update.timer'
```

**日线已停采且不建议恢复** —— 米筐等源已覆盖日频, 天软日线留着会造成同一口径多源并存、容易被误用。
真要用时注意 §7c: 日线路径用的是当前板块成分, 有幸存者偏差, 需并上退市池。
