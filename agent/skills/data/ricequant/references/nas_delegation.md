# 米筐数据委托绿联 NAS 维护 — 部署实录

> 目标: 把「每日增量拉取」从本机搬到 NAS, 解决**本机关机/带走就漏更新**的痛点。
> 相关: [[ricequant/SKILL.md|/auto-data:ricequant]] · [[ugreen/SKILL.md|/auto-data:ugreen]]
> 状态: **2026-12-03 新增 8 集托管，白天试跑与回拉验收通过，收尾修复已部署**；首次正式夜间日更仍待验收（见 §12）。`Linger=yes` 已实查，无需再开启。
> 授权提醒: NAS 日志提示当前米筐授权约于 **2026-12-27** 到期，需提前续期；不在日志或本文展示 license。

## 1. 架构 — NAS 负责拉, 本地负责读

```
米筐 API ──[NAS systemd timer, 交易日 22:30]──→ /volume2/market/ricequant/
                                                      │
                                                [ugreen pull 增量]
                                                      ↓
                                  本地 .data/raw/ricequant/ (真实目录) ──→ matrix
```

**为什么本地不 symlink 直挂** (与 level2 池的处理不同): 米筐是**主力数据源** —— matrix 构建
与日常研究天天读, 162 GB / 151 数据集。直挂会让每次构建过 SMB (读 40 MB/s), 且**断网即全面瘫痪**。

## 2. NAS 实况

| 项 | 值 |
|---|---|
| 系统 | Debian 12 (bookworm), 内核 6.18.15 x86_64 |
| CPU / 内存 | AMD Ryzen Embedded R2514, 8 核 / **7.2 GB** |
| SSH 用户 | `panyue10` (uid 1000, 组 admin/users/ughomeusers), **无免密 sudo**, **不在 docker 组** |
| 数据池 | SMB 共享 `market` = NAS 上的 **`/volume2/market`** (13 T ext4, 7.7 T 可用) |
| 家目录 | `/home/panyue10` (volume1, btrfs 2 T) |
| 出网 | DNS ✓ / PyPI ✓ / 米筐服务器 ✓ (公网 ICMP 被禁, 不影响) |

> **★ 根文件系统是 overlay** (`/rom` + `/overlay/upper`) —— 固件升级可能重置系统层。
> 所以工作区、venv、日志**全部落 `/volume2`**, 只有 systemd user unit 在 `/home` (btrfs, 也安全)。

## 3. 工作区布局

```
/volume2/market/aqh_worker/                        ← PROJECT_ROOT (parents[5] 推断得到)
├── agent/skills/data/ricequant/scripts/{rq_fetcher,rq_quota,update_all}.py
├── data/pipeline/base/config.py                   ← ★ 必带, 见 §5 坑②
├── config/settings.yaml                           ← ★ 合并式, 现含 ricequant + tinysoft 两段
├── .data/raw/ricequant → /volume2/market/ricequant  ← symlink, 输出直落数据池
├── logs/ricequant/{.quota,.progress,update_YYYYMM.log}
├── ops/ricequant_update.sh                        ← timer 入口 (★ 按源命名, 2026-09-18 从 daily_update.sh 改名)
└── .venv/                                         ← Python 3.11.2
```

拉取代码用 `PROJECT_ROOT = Path(__file__).resolve().parents[5]` 从**脚本自身位置**推断项目根,
所以复刻这个层级即可**零改动运行** —— 已实测确认推断结果正确。

## 4. 一键部署

```bash
S=agent/skills/data/ricequant/scripts/deploy_to_nas.py
.venv/bin/python3 $S check     # 探测环境 (只读)
.venv/bin/python3 $S deploy    # 建骨架 + 传代码(走 SMB) + 写精简配置
.venv/bin/python3 $S install   # 装依赖
.venv/bin/python3 $S smoke     # dry-run 冒烟
```

前置: `ssh-copy-id -i ~/.ssh/id_ed25519.pub panyue10@192.168.31.127`

## 5. 踩过的坑 (重装时直接照这里避)

**坑① `python3 -m venv` 失败 —— ensurepip 缺失**
Debian 把 ensurepip 拆在 `python3-venv` 包里, NAS 没装且无免密 sudo。
**不是 noexec 问题**(三个目录实测都能执行)。解法(无需 root):

```bash
python3 -m venv --without-pip .venv
curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
.venv/bin/python3 /tmp/get-pip.py
```

**坑② `data/pipeline/base/config.py` 与 PyYAML 必须带**
`rq_quota._load_quota_config()` 用 `try/except: pass` 读它 —— 缺文件**或缺 PyYAML** 都**不报错**,
但配额限额静默退回默认 1 GiB, 把主账号 20 GiB 授权砍成 1/20, 表现为"拉一会儿就说配额用完"。
验证方法: `update_all.py --quota` 应显示 acct0 限额 **20480 MB**。

**坑③ 依赖版本必须与本机对齐**
NAS 默认装到 pandas **3.0.5**, 本机是 **2.3.3** —— pandas 3.0 把字符串列默认改为
PyArrow-backed dtype, 两边写出的 parquet schema 会漂移, **且不报错**。已 pin:

```
pandas==2.3.3  pyarrow==24.0.0  PyYAML==6.0.3  rqdatac==3.5.1  click  loguru
```

> `click` / `loguru` 是 `data/pipeline/` 那套的依赖 —— **只部署单个 `config.py` 时不需要**,
> 一旦补全 `data/pipeline/base/` 目录, `config.py` 的 import 链会经 `logger.py` 拉进 loguru。
> 缺了会让 `get_config()` 失败 → 又回到坑② 的静默降配额。补装后务必用 `--quota` 复验 20480 MB。

> `rqdatac==3.5.1.1` (本机版本, 疑似米筐私有源) 在 PyPI 上不存在, 取最接近的 3.5.1。
> 注意 pip 是原子的: 一个包版本不存在会导致**整条命令失败**, 其他包也装不上 —— 要分步装。

**坑④ dry-run 被 OOM 杀掉 (退出码 137)**
`update_all._infer_meta` 原本 `pd.read_parquet(pf)` **全量载入**最新 parquet 只为拿列名/行数/末日期。
本池最大单文件 **5.2 GB** (`cn_news_smartag/news_info/2023.parquet`), 解压后膨胀数倍 →
7.2 GB 内存的 NAS 直接被 OOM killer 杀。**已修**: 改为 `pq.ParquetFile` 读 metadata +
只读日期单列。新旧结果实测完全一致, 本机全量 dry-run 从数分钟降到 **6.2 秒**, NAS 24 秒。
(这个隐患本机也有, 只是 24 GB 内存侥幸没爆。)

**坑⑤ pipeline_pit 类数据集需要整套 `data/pipeline/`**
`cn_cs_forecast` / `cn_cs_performance` 走 `RqPipeline`, 只带 `config.py` 会报
`ModuleNotFoundError: No module named 'data.pipeline.sources'`。需连带部署
`data/pipeline/{__init__.py,base/,sources/__init__.py,sources/ricequant/}` (共 20 个 .py, 736K)。

**坑⑥ `ConditionPathIsDirectory` 属于 `[Unit]` 不是 `[Service]`**
写错 section 不报错, 只在 journal 里留一行 `Unknown key ... ignoring`, 条件**静默失效**。
校验: `systemctl --user show <unit> -p ConditionPathIsDirectory` 应有值。

**坑⑦ 用 heredoc 写 unit 文件会带上可执行/world-writable 位**
`systemd-analyze verify` 会警告 `marked executable` / `marked world-writable`。写完补一句:
`chmod 644 ~/.config/systemd/user/aqh-ricequant-update.*`

> 另注: `systemctl show -p ConditionPathIsDirectory` 在 systemd 252 上**返回空**是正常的
> (条件统一收在 `Conditions=[unprintable]`)。判断条件是否放行看 **`-p ConditionResult`**,
> 且该值反映**上次执行时**的状态 —— 改完 unit 要真正触发一次才会刷新, 别被陈旧值误导。

**坑⑧ 普通用户不能用 crontab**
`/var/spool/cron/` 与 `/etc/cron.*` 均不可写 (`mkstemp: Permission denied`),
`rc.local` / `init.d` 也不可写。改用 **systemd user timer** (见 §6)。

**坑⑨ 全量因子库宽表合并 OOM（2026-12-03 修复）**
原 `_write_factor_category_year` 逐行组 `read_row_group` + `to_pandas`。income_statement 有 3,644 个因子，
旧文件单个约 48 万行的行组解码后约 **14 GB**，超过 NAS 7.2 GB 内存。
现改为小批、单线程读取，按列数换算攒成约 512 MB 解码体积的行组，再追加增量；
该预算约束的是数值列批量，不是进程总内存硬上限。长缺口按 `factor_window_trading_days=5` 顺序分窗，
每个窗口原子替换，失败保留旧文件及暂存 parts，不越过失败窗口。NAS 专用 `factor_merge_after_pool=True`
等下载 worker 退出后才合并，避免多进程与宽表合并同时占用内存。

12-03 三分类联合试验耗时 **1,139 秒**，最终 `errors=[] / skipped=[] / rc=0`。
但系统最低 `MemAvailable` 仅 **143 MB**，当时进程 PSS 约 2,879 MB、swap 约 2.18 GB：
**通过不等于余量充足**，不提高并发，不与其他大内存任务叠加；首次完整夜间轮次仍须观察。

**坑⑩ 因子库「末日+1」会永久跳过白天空行（2026-12-03 修复）**
当日因子盘后才就绪。现回看 `overlap_trading_days=3` 个交易日，末日等于目标日时也照常回补；
`factor_ready_hour=20` 之前不把今天列为目标日。写入前拒绝整市场全空日、缺交易日、字段组主键不一致；
替换窗口若缺旧主键也拒绝写入，只替换完整取得的区间，并保留后续尚未处理日期。
白天已落地因子截至 **12-02**，**12-03 必须待夜间验证，不能提前判为修好**。
历史已发现的 **06-12 / 06-16 / 06-17 / 07-09** 空日超出滚动回看范围，不在本次修补范围；
其他十类因子也不因本次托管而自动修复。

**坑⑪ NAS 的 scp/SFTP 路径与 shell 不一致**
scp 可能报 `dest open ... No such file or directory`；本次用 SSH stdin 传输，先备份，
再同目录临时文件原子替换，部署后核对 SHA256。NAS 无 `/usr/bin/time`、psutil 或 pytest，
不为验收安装依赖；内存观测用 `/proc`，Python 3.11 语法/导入和 dry-run 用现有环境验证。

**坑⑫ 失败可能被误记成成功（2026-12-03 收尾修复）**
新增 ST、风险风格及 ALL 三表启用 A/C/E 严格批次：普通错误直接上抛，配额接力后重试同一批，
不产出不完整年度；ST 全 False 和财报无新披露是合法空结果，不误判为 API 故障。
因子空窗口、子进程异常退出及未完成分类均记失败，`update_all.py` 有失败/部分完成/配额中断时返回非零。
外层 shell 必须立即保存 Python 的退出码，不能让最后的 echo 把 systemd 状态变成成功（见 §6）。

## 6. 定时任务 (systemd user timer)

unit 落 `/home/panyue10/.config/systemd/user/`:

| 文件 | 作用 |
|---|---|
| `aqh-ricequant-update.service` | oneshot, 调 `/volume2/market/aqh_worker/ops/ricequant_update.sh`; 带 `ConditionPathIsDirectory=/volume2/market/ricequant` 防数据池未挂载时空跑 |
| `aqh-ricequant-update.timer` | `OnCalendar=Mon-Fri 22:30`, `Persistent=true` (关机错过开机补跑), `RandomizedDelaySec=300` |

```bash
ssh panyue10@192.168.31.127 'systemctl --user list-timers aqh-ricequant-update.timer'
ssh panyue10@192.168.31.127 'journalctl --user -u aqh-ricequant-update -n 50'
tail -f /Volumes/market/aqh_worker/logs/ricequant/update_$(date +%Y%m).log   # 本机看日志
```

2026-12-03 仅修复现有 `ops/ricequant_update.sh` 的退出码透传，**未改 service/timer 或运行参数**。
入口的日志块末尾必须保持如下顺序（在原脚本中，不是另建任务）：

```bash
  .venv/bin/python3 agent/skills/data/ricequant/scripts/update_all.py --window 20
  rc=$?
  echo "$(date '+%F %T') 结束 (rc=$rc)"
  exit "$rc"
```

已用不调用米筐的 stub 验证 `0 / 1 / 37` 三种返回值可原样传出，`bash -n` 通过。
定时安排仍为工作日 22:30 加 0–300 秒随机延时，12-03 实查下一次为 **22:33:25 CST**。
新增长跑诊断须用 `systemd-run --user`；不要用 nohup/setsid，以免 SSH 断开后任务被终止。

## 7. linger（2026-12-03 实查已开）

当前为 **`Linger=yes`**。若重装后变为 `Linger=no`，SSH 断开后 user session 结束，timer 会停止，届时再开启：

```bash
sudo loginctl enable-linger panyue10          # 在 NAS 上执行, 需要密码
```

验证: `loginctl show-user panyue10 | grep Linger` 应为 `Linger=yes`。

## 8. 配额协调 (已决策)

配额记在各自的 `logs/ricequant/.quota`, **本机与 NAS 互不可见**。两边都拉 = 同一份数据拉两次
(双倍流量), 而两边各自以为只用了一半 → 实际早已超限。

**决策: 本机停止拉米筐, 全部委托 NAS**, 本机只做 `ugreen pull` 取回。
落实: 检查本机 crontab 与 `bin/factor_daily_maintenance.sh` 是否含米筐拉取步骤。

## 8b. ★ 工作区自 2026-09-18 起由多源共用

天软也部署在同一个 `aqh_worker` 下 (池内只允许一个工作区, 见 NAS 的
`/volume2/market/README.md` §4)。两条配套约束:

- `_minimal_settings()` 已改为**合并式** —— 读现有 settings.yaml, 只增改 `ricequant` 段,
  不整体覆盖 (否则会抹掉天软凭据)
- 入口脚本改名 `ops/ricequant_update.sh` (原 `daily_update.sh`), unit 的 ExecStart 同步更新;
  通用名在多源共存时会被覆盖

## 9. 日常运维

```bash
S=agent/skills/data/ugreen/scripts/ugreen_nas.py
.venv/bin/python3 $S pull ricequant .data/raw/ricequant \
    --exclude cn_news_smartag --exclude cn_cs_news_sentiment \
    --exclude .tmp_factor_categories --bwlimit 20000
.venv/bin/python3 $S verify .data/raw/ricequant ricequant --sample 30
```

新闻两集本机不留，子任务暂存目录也不回拉。pull 默认带 `-u`，不覆盖本地更新的文件；
**本机不要再调用米筐取数**，避免与 NAS 抢登录以及本地新文件被 `-u` 跳过后形成分叉。
若发现分叉先备份和核对，不直接改用 `--overwrite-newer` 或 `--delete`。

默认走 **rsync daemon (873)**, 比 SMB 挂载点快 4 倍 (差异扫描 6s vs 25s) —— 详见
[[ugreen/SKILL.md|ugreen skill]] 的「通道选择」。2026-09-11 首次 pull 实测:
32 文件增量、传 314 MB、**21 秒**, 校验 0 差异。

先确认当晚 service 已结束且目标数据集成功，再回拉；扩容后**不再假定 23:10 已完成**。
NAS 定时拉取不依赖本机开机，但仍可能受配额、授权、网络或资源限制；本机 pull 与自动验收需本机开机联网。

**新闻两集本地不留 (2026-11-18 用户裁定)**: `cn_news_smartag` (28 GB) 与 `cn_cs_news_sentiment` 的本地 parquet
已在全量 md5 一致后删除, NAS 是唯一副本; 日常 pull 必须带上面两个 `--exclude`, 否则会把 28 GB 原样拉回。
要用时单独 `pull ricequant/cn_news_smartag .data/raw/ricequant/cn_news_smartag`。
`verify` 不支持排除, 整源校验会报这两集约 120 个文件「本地缺失」, 属预期, 不是同步故障。

## 10. 实测基线 (2026-09-10)

| 项 | 值 |
|---|---|
| 米筐 raw 规模 | 151 数据集 / 5006 文件 / **162.0 GiB** |
| 全量迁移 | 173.99 GB 传输, 限速 50 MB/s 下约 1 小时, 校验 0 差异 |
| SMB 写 / 读 | **84 / 40 MB/s** (写有客户端缓冲); 小文件开销 25 ms/个 |
| dry-run 耗时 | 本机 6.2 s / NAS 24 s (修复 OOM 后) |
| 首次全量更新 | **成功 42 个数据集, 配额仅耗 90 MB (0.4%)** |
| 可增量数据集 | **40 个** (price 5 / pipeline_pit 2 / generic_by_symbols 30 / generic_market_wide 5) |
| 端到端实拉 | `cn_cb_quote_1d` 319 标的 4388 行 0.6 MB, 末日 2026-08-17 → **2026-09-09** |
| 配额 | 5 账号共 24576 MB/天 (acct0 20480 + 其余各 1024) |

## 11. 托管范围（2026-12-03 扩容）

本次新增 **4 个顶层目录、8 个数据集**，不改变其他目录已有调度：

| 目录 | 调度档 | 委派与范围 |
|---|---|---|
| `cn_cs_st` | pipeline_pit | `RqPipeline.update_dataset`；按日 ST=True 关系集合，不是一次性快照 |
| `cn_risk_style_1d` | pipeline_pit | 同上；风险风格日频数据 |
| `cn_cs_fin` | pipeline_pit | 逐个更新 `cn_cs_fin/{bs,is,cf}/ALL`；mode E 包含上一报告年度以覆盖跨年披露，某表失败不阻断其他表，但总体返回失败 |
| `cn_cs_factor_1d` | factor_lib | `update_all_factors`，仅 `eod_indicator / financial_indicator / income_statement` |

factor_lib 始终最后执行，在全新 spawn 子进程中运行，结束后释放其内存；子任务池默认 **4 workers**。
即使外层使用 `--workers>1`，也先关闭数据集池，再执行 factor_lib；NAS 的因子下载池退出后才合并宽表。
3 日回看与 5 交易日分窗控制单次增量规模，不是全量年度重建。实际每日配额/全轮次耗时需夜间日志确认，
不能把白天追补的 1,139 秒当作每日固定耗时，或把整年行数当作当天新增行数。

**不在本次新增托管范围**：其余十类因子（如 balance_sheet、cash_flow_statement、other），以及风险暴露、
描述子、股票 beta 等未实现数据集。若以后需要，另行确认范围/配额/资源，仍由 NAS 执行，不恢复本机取数。
历史空日、其他分类暂存文件及 matrix 构建均未处理；不得借验收顺手全量重拉或删数据。

## 12. 本次验收与待办（2026-12-03）

### 12.1 已完成：白天数据、回拉与离线保护

白天原版本试跑日志 `trial_20261203.log`、`trial2_20261203.log` 返回 0；后续三分类联合测试
`logs/ricequant/memtest_20261203/memtest2.log` 在 13:21:17 完成，3 类均为 1,150,294 行。
这些记录验证已产生的数据与内存路径，**不能代替下述收尾新版本的首次真实夜间执行**。

正式回拉使用 §9 命令，默认 `-u`，没有 `--delete / --overwrite-newer / --inplace`。
本次传回 **15 个文件，文件总大小 1,588,597,429 字节**；两新闻集及暂存 parts 未回拉。
操作前本机约 302 GiB 可用，逐文件 APFS clone 备份原副本；不重算此前约半小时产生的数据，
只做分钟级增量 I/O。回拉后逐文件流式 **SHA256 15/15 与 NAS 一致**，8 集主键无重复、无空键及无效日期。

| 数据集 | 本次检查分区 | 列数 | 检查行数 | 最新日期 |
|---|---|---:|---:|---|
| `cn_cs_st` | 2026 | 2 | 44,619 | 2026-12-03 |
| `cn_risk_style_1d` | 2026 | 12 | 1,150,294 | 2026-12-02 |
| `cn_cs_fin/bs/ALL` | 2025 + 2026 | 198 | 57,863 | info_date 2026-12-02 |
| `cn_cs_fin/is/ALL` | 2025 + 2026 | 132 | 57,863 | info_date 2026-12-02 |
| `cn_cs_fin/cf/ALL` | 2025 + 2026 | 79 | 57,863 | info_date 2026-12-02 |
| `cn_cs_factor_1d/eod_indicator` | 2026 | 44 | 1,150,294 | 2026-12-02 |
| `cn_cs_factor_1d/financial_indicator` | 2026 | 128 | 1,150,294 | 2026-12-02 |
| `cn_cs_factor_1d/income_statement` | 2026 | 3,646 | 1,150,294 | 2026-12-02 |

检查边界：raw align 结构检查通过，README 字段漂移解析属于 best-effort，不能据此声称全字段语义核对。
值检查只抽每集最多 8 列、最近 5 个有记录的日期，不是全历史/全字段或完整交易日日历验收。
ST 仅有主键，行存在即 True，以每日成员数检查（最近五期 194 / 193 / 193 / 193 / 192），
不对不存在的数值列计算非空率。三表为稀疏披露事件，通用资产数检查的“环比下降 87.5%”保留为 WARN，
不是全市场覆盖率下降的证据，不据此补数；ST 轻微下降告警也已保留。

本地 **104 项离线测试通过**，覆盖流式逐值等价、schema 漂移、同末日回看、分窗失败停步、
缺主键/缺交易日/全空窗口拒写与旧文件保留、严格批次错误/配额接力，以及调度退出码。
测试仅用合成数据，不登录 RQData；临时脚本在根 `tests/`，不提交。

### 12.2 已完成：最小代码部署与回退证据

12-03 14:24 部署三份 Python：`update_all.py / pipeline.py / fetcher.py`，并修复现有 shell 退出码透传。
NAS `config.yaml` 已与本机一致，仅核验 SHA256，未重复覆盖；没有重跑取数、安装依赖、修改 settings 凭据，
也没有修改 service/timer（部署前后两个 unit 的 SHA256 一致）。

- NAS 备份：`/volume2/market/aqh_worker/logs/ricequant/deploy_acceptance_20261203_142445/`，含原文件、hash 清单、dry-run/import 日志。
- 本地证据：`logs/runs/rq_nas_acceptance_20261203/` 的 `before_pull.json / before_pull/ / pull.log / acceptance.json / quality.log / deployment.json / deployment.log`。
- 已验证：三份 Python 在 NAS Python 3.11 上 AST 与模块导入通过；shell `bash -n` 和模拟退出码 0/1/37 通过；部署字节哈希一致；限定 4 目录的 dry-run 展开全部 8 集，无 SKIP/UNSUPPORTED。
- 尚未验证：新严格批次及新增保护在真实夜间 API 返回上的表现、完整轮次资源峰值。NAS 无 pytest，未把本地 104 项测试冒称为 NAS 全部执行。

回退代码可从该备份逐文件原子恢复到原位，先确认 service 已停止；不要恢复数据或改定时器。
日志为本地排障产物，不入 git，未来可能清理；长期操作规范以本文和提交代码为准。

### 12.3 待完成：首次正式夜间日更

已安排本机一次性验收：**2026-12-04 00:30 北京时间**，任务名“米筐 NAS 首次夜间日更验收”，
任务 ID `b74087d9-9d36-4b02-a4ed-8ccdcbe1b7b2`，独立会话报告。本机需保持开机、联网并能 SSH 到 NAS。
这是本机验收任务，不是 NAS 拉取 timer 的变更；建立任务不等于验收已通过。

验收须逐项检查当晚 service 与 8 集日志、日期和最新有效值，再备份、排除新闻/parts 回拉并对账。
财报无新披露不要求日期强行推进。若服务仍运行，报告待完成，不重跑取数；若失败，保存证据，
不自动扩大范围、修历史空日或修改代码/数据。**在这次验收完成前，原任务只能标为“代码收尾及白天验收完成，夜间验收待完成”。**
