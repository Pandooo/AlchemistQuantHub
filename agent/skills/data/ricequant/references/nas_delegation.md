# 米筐数据委托绿联 NAS 维护 — 部署方案

> 目标: 把「每日增量拉取」从本机搬到 NAS, 解决**本机关机/带走就漏更新**的痛点。
> 相关: [[../SKILL|/auto-data:ricequant]] · [[../../ugreen/SKILL|/auto-data:ugreen]]
> 状态: 2026-09-09 立项。历史数据迁移已执行; NAS 侧部署**待 NAS 开启 SSH**。

## 1. 架构 — NAS 负责拉, 本地负责读

```
米筐 API ──[NAS 定时拉取, 无人值守]──→ NAS: /market/ricequant/
                                              │
                                        [ugreen pull 增量]
                                              ↓
                          本地 .data/raw/ricequant/ (真实目录) ──→ matrix ──→ 因子
```

**为什么本地不做 symlink 直挂** (与 level2 池的处理不同):

米筐 raw 是**主力数据源** — matrix 构建与日常研究天天读它, 162 GB / 151 个数据集。
symlink 直挂会导致: ① 每次构建过 SMB (实测读 40 MB/s), ② **断网即全面瘫痪**。
level2 衍生数据是低频消费, 直挂可以接受; 米筐不行。

## 2. NAS 上的目录布局

拉取代码靠 `PROJECT_ROOT = Path(__file__).resolve().parents[5]` 从**脚本自身位置**推断项目根,
所以只要在 NAS 上复刻同样的层级, **代码零改动**即可运行:

```
/market/aqh_worker/                              ← NAS 上的精简工作区 (= PROJECT_ROOT)
├── agent/skills/data/ricequant/scripts/
│   ├── rq_fetcher.py       ← 依赖 pandas / pyarrow / rqdatac
│   ├── rq_quota.py         ← 纯标准库
│   └── update_all.py       ← 批量增量编排入口
├── data/pipeline/base/config.py                 ← ★ 必带, 见下方"坑"
├── config/settings.yaml                         ← license keys (5 账号)
├── .data/raw/ricequant  →  /market/ricequant    ← symlink, 让输出直接落池
└── logs/ricequant/{.quota,.progress}/           ← 配额与断点记账
```

> **★ 坑: `data/pipeline/base/config.py` 必须带上。**
> `rq_quota._load_quota_config()` 用 `try/except: pass` 读它 —— 缺了**不报错**, 但配额限额
> 会静默退回代码里的默认值 (每账号 1 GiB), 主账号的 **20 GiB/天** 授权会被误降成 1 GiB,
> 表现为"拉一会儿就说配额用完了"。

## 3. 部署步骤 (等 NAS 开 SSH 后执行)

```bash
# ① 前置验证 (SSH 开通后第一件事)
ssh <nas_user>@192.168.31.127 'ping -c2 8.8.8.8; curl -sI https://pypi.org | head -1; python3 -V; docker -v'

# ② 建工作区骨架
ssh ... 'mkdir -p /market/aqh_worker/{agent/skills/data/ricequant/scripts,data/pipeline/base,config,logs/ricequant,.data/raw}'
ssh ... 'ln -sfn /market/ricequant /market/aqh_worker/.data/raw/ricequant'

# ③ 传代码 (走已挂载的 SMB, 不需要 scp)
cp agent/skills/data/ricequant/scripts/{rq_fetcher,rq_quota,update_all}.py \
   /Volumes/market/aqh_worker/agent/skills/data/ricequant/scripts/
cp data/pipeline/base/config.py /Volumes/market/aqh_worker/data/pipeline/base/
cp config/settings.yaml         /Volumes/market/aqh_worker/config/     # 含 license keys

# ④ Python 环境 (docker 更干净, 也可用 NAS 原生 python3 + venv)
ssh ... 'python3 -m venv /market/aqh_worker/.venv && \
         /market/aqh_worker/.venv/bin/pip install pandas pyarrow rqdatac'

# ⑤ 冒烟: 先 dry-run, 不实拉
ssh ... 'cd /market/aqh_worker && .venv/bin/python3 \
         agent/skills/data/ricequant/scripts/update_all.py --dry-run'
```

## 4. 配额协调 (必须先定, 否则会烧穿额度)

配额记在 `logs/ricequant/.quota`, **本机与 NAS 各记各的**。若两边都拉:
同一份数据被拉两次 (双倍流量), 而两边各自以为只用了一半 → 实际早已超限。

**决策: 本机停止拉米筐, 全部委托 NAS。** 本机只做 `ugreen pull` 取回增量。

落实方式:
- 本机若有 crontab 跑 `update_all.py`, 删掉或改为只跑 `ugreen pull`
- `bin/factor_daily_maintenance.sh` 若含米筐拉取步骤, 同步调整

## 5. 定时任务

| 时点 | 位置 | 动作 |
|---|---|---|
| 每交易日 22:30 | NAS | `update_all.py --window 20` 增量拉取 |
| 每交易日 23:10 | 本机 | `ugreen pull ricequant .data/raw/ricequant` 取回增量 |
| 每周一次 | 本机 | `ugreen verify .data/raw/ricequant ricequant` 一致性抽检 |

本机那一步依赖开机。若本机关着, 下次开机补跑即可 —— **NAS 侧的拉取不会漏**, 这正是委托的意义。

## 6. 日常运维命令

```bash
S=agent/skills/data/ugreen/scripts/ugreen_nas.py

# 取回 NAS 上的新数据 (本机日常)
.venv/bin/python3 $S pull ricequant .data/raw/ricequant

# 推本地数据上 NAS (首次迁移 / 补历史)
.venv/bin/python3 $S push .data/raw/ricequant ricequant --bwlimit 50000

# 一致性校验 (文件数 / 总字节 / 抽样 md5)
.venv/bin/python3 $S verify .data/raw/ricequant ricequant --sample 30
```

`push`/`pull` 都用 rsync `--partial`, **中断可续传**, 重跑即可。

> macOS 自带的是 **openrsync** (兼容 rsync 2.6.9), 不认 `--info=progress2` /
> `--human-readable` / `--no-perms`, `--dry-run` 也只认短选项 `-n`。
> 脚本里已用实测通过的最小兼容集, 改参数前先拿小目录验证。

## 7. 实测基线 (2026-09-09)

| 项 | 值 |
|---|---|
| 米筐 raw 规模 | 151 数据集 / 5008 文件 / **162 GiB** (rsync 报 173.9 GB) |
| SMB 写速 | **84 MB/s** (读速仅 40 MB/s, 写有客户端缓冲) |
| 小文件开销 | 25 ms/文件 → 5008 文件约 2 分钟固定成本 |
| 全量迁移耗时 | 限速 50 MB/s 下约 1 小时 |

## 8. 待办

- [ ] **NAS 开启 SSH** ← 阻塞项, Web UI (`http://192.168.31.127:9999`) 里开
- [ ] 验证 NAS 出网 (DNS / PyPI / 米筐服务器) 与硬件规格
- [ ] 按 §3 部署并冒烟
- [ ] 按 §4 停掉本机的米筐拉取
- [ ] 配 §5 定时任务
