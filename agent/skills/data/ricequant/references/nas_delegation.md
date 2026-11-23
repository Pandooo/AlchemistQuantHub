# 米筐数据委托绿联 NAS 维护 — 部署实录

> 目标: 把「每日增量拉取」从本机搬到 NAS, 解决**本机关机/带走就漏更新**的痛点。
> 相关: [[../SKILL|/auto-data:ricequant]] · [[../../ugreen/SKILL|/auto-data:ugreen]]
> 状态: **2026-09-10 已部署并端到端验证通过**; 仅剩 linger 一步需 root (见 §7)。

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

## 7. ⚠ 唯一未完成项: 开启 linger

`Linger=no` 时, **SSH 断开后 user session 结束, timer 随之停止**。必须开:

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
    --exclude cn_news_smartag --exclude cn_cs_news_sentiment   # 取回 NAS 拉到的新数据 (新闻两集本地不留, 见下)
.venv/bin/python3 $S verify .data/raw/ricequant ricequant --sample 30
```

默认走 **rsync daemon (873)**, 比 SMB 挂载点快 4 倍 (差异扫描 6s vs 25s) —— 详见
[[../../ugreen/SKILL|ugreen skill]] 的「通道选择」。2026-09-11 首次 pull 实测:
32 文件增量、传 314 MB、**21 秒**, 校验 0 差异。

建议本机每交易日 23:10 跑一次 pull (依赖本机开机; **NAS 侧的拉取不会漏**, 这正是委托的意义)。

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
