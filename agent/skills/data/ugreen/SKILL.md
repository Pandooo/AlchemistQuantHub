---
name: ugreen
description: 绿联 NAS (UGREEN DXP2800, 内网私有云) 数据池接入与运维工具。NAS 上的 market 共享是常驻内网数据池 (12TB), 存 level2 原始归档与其衍生因子 parquet; 经 SMB 挂载 + symlink 以 raw 源形态接入 .data。含内网可达性诊断 (识破代理隧道假阳性)、幂等复链、launchd 自动自愈。触发词：/auto-data:ugreen、绿联、NAS、内网数据池、level2 数据池。插件：auto-data
argument-hint: [doctor | connect | status | ls <path> | ensure]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "本机处于 NAS 所在局域网 (默认 192.168.31.0/24); 不在内网时本 skill 只能给诊断结论, 无法取数"
  - "SMB 凭据: config/settings.yaml 的 data_sources.ugreen, 或 macOS Keychain (Finder 挂载过即已存入)"
  - "ugreen_nas.py 为纯 stdlib 单文件, 除 pyyaml 外无第三方依赖"
produces:
  - ".data/raw/derived (本地实体目录, rsync 自 <挂载点>/derived; level2 衍生因子 parquet, 正式 raw 源)"
  - ".data/raw/ugreen → <挂载点>/derived (symlink, 2026-09-16 起仅为过渡保留; 新代码用 .data/raw/derived)"
  - ".data/raw/level2_xianyu → <挂载点>/level2_xianyu (symlink; 7z 原始归档, 不直接转 matrix)"
  - ".data/static → <挂载点>/shennan/static (symlink; MAC 静态图片资源, 2026-09-18 起本地不留副本)"
  - "logs/ugreen_autolink.log (launchd 自动复链日志)"
---

# /auto-data:ugreen — 绿联 NAS 内网数据池

## 核心理念

**NAS 是内网数据池, 不是数据源 API。** 它在项目里的角色等价于 gild 的 Oracle 落地库:
上游归档不可直接消费, 加工后的 parquet 才是 raw 层事实。

```
level2 归档/*.7z  (6GB/日)  ──[就近加工作业]──→  NAS derived/*.parquet (100MB/日)
     ↑ 不进 matrix                                          │ rsync sync
     └ .data/raw/level2_xianyu (symlink, 留 NAS)            ↓
                                             .data/raw/derived (本地实体, 正式 raw 源)
                                                   └→ BaseMatrix 类 → .data/matrix/
```

### ★ 两种接入形态, 按「有多重 / 要不要反复随机读」分 (2026-09-16 用户裁定)

| | level2 原始归档 | derived 衍生 parquet |
|---|---|---|
| 体量 | 近 5 TB (6 GB/日 的 7z) | 636 GB |
| 读法 | 加工作业顺序读一遍 | 因子/回测**反复随机读** |
| 落点 | **留 NAS**, symlink 直挂 | **搬到本地** `.data/raw/derived` |
| 理由 | 搬回来既放不下也没意义 | 过 SMB 每次都过网, 本地盘快一个量级 |

`.data/raw/ugreen` 这个 symlink **暂时保留**, 让老消费端不必立刻改路径;
**新代码一律用 `.data/raw/derived`**。以后所有 NAS 衍生数据都按同样方式落本地。

**第三类: 静态资源 `shennan/static/` 也走 symlink** (2026-09-18 用户裁定) — 44.4 GB / 9.1 万文件,
Web 回放按需单文件读, 不做批量随机读, 故整体留 NAS, 本地不留副本。写入 (mkt importer 安装新图)
也因此变成过 SMB 写, 明显慢于本地盘, 这是已接受的代价。

## 池结构 (2026-09-09 实测)

SMB 共享 `market` (12TB, 已用 4.4TB):

| 池内路径 | 形态 | 单日体积 | 用途 |
|---|---|---|---|
| `level2_xianyu/<YYYY>/<月目录>/<YYYYMMDD>.7z` | 7z 归档 | **5.4–6.2 GB** | level2 逐笔原始, 2017–2026 |
| `derived/<factor_name>/<YYYYMMDD>.parquet` | parquet | **87–111 MB** | level2 衍生因子 |
| `derived/<factor_name>/<YYYYMMDD>.qc.json` | JSON | KB | 每日加工质检 (行数/配对率/耗时) |
| `shennan/static/{software,http,inline,base64,manifests}/` | 图片/二进制 | 44.4 GB 全量 | MAC 静态图片资源 (9.1 万文件), 生产端见 `/auto-data:mkt` |

**池内实况 (2026-09-16 实测)** — `derived/` 共 4 个数据集 / 7,567 文件 / **636 GB**:

| 数据集 | 文件数 | 体积 |
|---|---|---|
| `cn_eq_stock_l2_unknow_cancel_pair` | 3,023 | **589 GB** (占 99%) |
| `cn_eq_stock_l2_unknow_cancel_intsec` | 1,514 | 2.3 GB |
| `cn_eq_stock_l2_unknow_cancel_sessrhythm` | 1,511 | 580 MB |
| `cn_eq_stock_l2_unknow_order_daily` | 1,512 | 339 MB |

> 上一版这里写的 `derived/wind_l2_cancel_pair/` (2017 上半年 146 天) **已不在池中**,
> 2026-09-16 全池实查没有这个目录。

**实测吞吐**: rsync daemon **36–48 MB/s**, SMB 挂载点 **3.4 MB/s** (2026-09-16 同批实测)。
据此: derived 全量 636 GB 走 daemon ~3.5 小时 (一次性), 之后只同步增量;
level2 近 5 TB 无论哪条通道都不值得搬, 留在 NAS。

## 命令

```bash
S=agent/skills/data/ugreen/scripts/ugreen_nas.py

.venv/bin/python3 $S doctor          # 四层诊断 (--json 机读, --quick 跳过 HTTP/SFTP)
.venv/bin/python3 $S connect         # 幂等接入: 发现/挂载 + 对齐 symlink
.venv/bin/python3 $S ensure          # 静默幂等复链 (已在线时 0.09s, 零网络探测)
.venv/bin/python3 $S status          # 一行简报
.venv/bin/python3 $S push <本地目录> <池内路径>   # 推数据上 NAS (rsync, 断点续传)
.venv/bin/python3 $S pull <池内路径> <本地目录>   # 从 NAS 取回 (push 的反向)
.venv/bin/python3 $S sync            # ★ 登记的衍生集合 → 本地实体目录 (derived)
.venv/bin/python3 $S verify <本地目录> <池内路径> # 一致性校验 (文件数/字节/抽样 md5)
.venv/bin/python3 $S level2          # level2 归档全池盘点 (含命名不一致/缺月检测)
.venv/bin/python3 $S level2 20220104 # 按交易日定位 7z 包 (兼容两套月目录命名)
.venv/bin/python3 $S ls derived      # 浏览池内容
.venv/bin/python3 $S shares          # 列 SMB 共享
.venv/bin/python3 $S disconnect [--umount]
.venv/bin/python3 $S keychain        # 凭据存入 Keychain, 之后免密挂载
.venv/bin/python3 $S install-agent   # 装 launchd: 网络变化时自动复链
```

## 🚨 可达性判定铁律 — 不许用 ping / nc

**开着 TUN 代理 (Clash/Surge 等) 时, `ping` 和 `nc` 对内网 IP 全是假阳性。**

2026-09-09 实测: 本机在 192.168.1.x (公司网), NAS 在 192.168.31.127。
`ping` 返回 0.167ms "通", `nc` 报 445/22/9999 三个端口全 "open" ——
实际全是代理伪造: 路由 `interface=utun6 gateway=198.18.0.1` (fake-ip 网段),
代理接受了 TCP 连接却无法转发。真实握手 (`curl --noproxy '*'`) 立刻暴露: `http_code=000`。

判可达只认三种探针 (`doctor` 已实现):

| 探针 | 命令 | 为什么可信 |
|---|---|---|
| SMB | `smbutil view -g //<host>` | 走完整 SMB 协商, 代理转发不了 |
| HTTP | `curl -m 5 --noproxy '*' ...` | **`--noproxy '*'` 必须带** — 环境 `HTTP_PROXY` 会劫持内网请求, `NO_PROXY` 通常只含 localhost |
| SSH | 读 TCP banner, 判是否以 `SSH-` 开头 | 代理假连接 accept 后不吐 banner, 一测即穿 |

另一个坑: **刚切 Wi-Fi 时 ARP 表未填充, 同网段也会报 `No route to host`**。
`doctor` 会先广播 ping 填 ARP 再判定, 手工排查时记得 `ping -c2 192.168.31.255`。

诊断结论枚举:

| verdict | 含义 | 下一步 |
|---|---|---|
| `ONLINE` | 已挂载且可读 | 无需动作 |
| `REACHABLE_NOT_MOUNTED` | 握手 OK, 未挂载 | `connect` |
| `PROXY_HIJACKED` | 路由被隧道接管 | 给代理加 `192.168.31.0/24` 直连规则 |
| `NOT_IN_LAN` | 本机无 192.168.31.x 地址 | 换回内网 Wi-Fi 或 VPN |
| `UNREACHABLE` | 同网段但连不上 | NAS 关机/休眠, 或路由器开了 AP 隔离 |

## 断链自动复链

网络环境变动 (带去公司再带回) 后, SMB 挂载会掉。两层防护:

**① launchd 事件驱动 (后台自愈)** — `install-agent` 安装:

```bash
.venv/bin/python3 agent/skills/data/ugreen/scripts/ugreen_nas.py install-agent
```

监听 `/etc/resolv.conf` 与网络配置 plist 的 `WatchPaths`, **网络一变就触发**复链
(切 Wi-Fi / 插拔网线 / VPN 起落), 无轮询开销; `StartInterval=1800` 只作事件漏触发的兜底。
日志 `logs/ugreen_autolink.log`。卸载: `uninstall-agent`。

**② 消费端惰性检查 (正确性保证)** — 任何要读 NAS 的代码在入口调一次:

```python
import sys
sys.path.insert(0, "agent/skills/data/ugreen/scripts")
from ugreen_nas import ensure_connected

ok, msg = ensure_connected()
if not ok:
    raise RuntimeError(f"绿联 NAS 不可用: {msg}")   # 明确失败, 而不是静默读到空目录
```

已在线时走快路径 (mount 表检查 + 一次 listdir, **0.09s**, 零网络探测), 可以每次调。
单靠 ① 有竞态 (事件未触发就开始读), 单靠 ② 则每次消费都付探测成本 — 两者互补。

`connect` / `ensure` 的幂等逻辑:
1. 扫 `mount` 找 `//*/market` 现有挂载点 — **优先复用 Finder 手动挂的 `/Volumes/market`**, 不重复挂载
2. 挂载点存在但 `listdir` 抛 ENOTCONN/EIO (stale mount) → `umount -f` 后重挂
3. 无挂载 → 真实握手判可达 → 挂到 `~/mnt/ugreen_market` (用户目录, 无需 sudo)
4. 按**实际**挂载点重建 symlink (故 Finder 挂载与脚本挂载两种情况都自洽)

## 凭据

`config/settings.yaml` → `data_sources.ugreen` (该文件已 gitignore)。三种供给方式, 按推荐度:

1. **Keychain 免密 (推荐)** — Finder 挂载过一次即已存入; 或 `keychain` 子命令写入。
   挂载走 `mount_smbfs -N`, 密码**不出现在命令行**, 无 `ps` 泄漏窗口。
2. 环境变量 `AQH__DATA_SOURCES__UGREEN__PASSWORD`
3. `settings.yaml` 里的 `password` 字段 — `connect --password` 才会用它。
   ⚠ 此路径下密码会短暂出现在 `mount_smbfs` 的进程参数里 (`ps` 可见)。

## level2 归档寻址 (两套历史命名 + NFD 陷阱)

池内月目录有**两套命名**, 任何遍历脚本都必须同时支持 —— 已封装, **不要自己拼路径**:

```
level2_xianyu/<YYYY>/<月目录>/<YYYYMMDD>.7z
                    ↑ 2017–2021 两位 "01".."12"  |  2022– 六位 "202201"..
```

```python
import sys; sys.path.insert(0, "agent/skills/data/ugreen/scripts")
from ugreen_nas import level2_archive_path
p = level2_archive_path("20220104")   # 两套命名 + 错名目录 (如 2026/260202) 兜底
```

**NFD 陷阱**: SMB 上中文目录名是 NFD 分解形式, zsh glob 匹配不到中文目录名 (历史上叫 `股票level2`)
(`no matches found`)。经 `.data/raw/level2_xianyu` symlink (路径纯 ASCII) 或 Python pathlib
访问则无碍 —— 这也是这个 symlink 的实用价值之一。

## raw 层文档 (已落地, 池内)

| 文件 | 内容 |
|---|---|
| `.data/raw/derived/README.md` | 源级导航 + **衍生产物落地契约** (加工作业须遵守) |
| `.data/raw/derived/FIELD_INDEX.md` | 字段索引 + **本池没有的字段**清单 |
| `.data/raw/level2_xianyu/README.md` | 归档层说明 + 池状态表 + 待修清单 |

derived 的两份文档在 NAS 与本地各有一份**内容相同**的副本 (`sync` 会把 NAS 的覆盖下来),
所以**要改就改 NAS 那份**, 只改本地会在下次 sync 时被冲掉。
加工作业遍历目录时请按 `*.parquet` 过滤, 别无差别扫。

> 2026-09-16 实查发现两处文档与实际不符, 已修: ① `wind_l2_cancel_pair` 在 NAS 全池
> 已不存在, README/FIELD_INDEX 里那两处是幽灵条目 (FIELD_INDEX 保留字段知识但标死,
> README 那一行删掉); ② `cn_eq_stock_l2_unknow_cancel_sessrhythm` 数据已落地 1511 个
> 日文件但**没有 README**, 缺 4 节文档与 matrix_schema header —— 转 matrix 前必须补。

## 数据搬运 (push / pull / verify)

NAS 同时是**备份池**与**托管拉取的落点**, 两个方向都走这三个命令, 不要散写 rsync。

```bash
S=agent/skills/data/ugreen/scripts/ugreen_nas.py
.venv/bin/python3 $S pull ricequant .data/raw/ricequant                   # 下行 (日常)
.venv/bin/python3 $S push .data/raw/ricequant ricequant                   # 上行
.venv/bin/python3 $S verify .data/raw/ricequant ricequant --sample 30     # 校验
```

### ★ 通道选择: rsync daemon 优先, SMB 挂载点兜底

`--via auto`(默认) 在配了 daemon 密码时走 **873**, 否则回退 SMB 挂载点。
`--via daemon` / `--via smb` 可强制。

**2026-09-16 大批量实测 (derived 同步)**: daemon **36–48 MB/s** vs SMB 挂载点 **3.4 MB/s**,
差 **10 倍以上**。按 SMB 算 636 GB 要 ~48 小时, 走 daemon ~3.5 小时。
所以大批量同步前务必确认 daemon 真的生效了 —— `sync` 在 daemon 不可用时会先告警再退回。

**为什么 daemon 更好**: rsync 的 rolling checksum 增量算法需要**两端各有一个 rsync 进程**协商。
SMB 挂载点模式下远端只是个文件系统、没有 rsync 进程, 这套机制完全失效 ——
只能本地逐个 stat + 整文件比对, 变一点就全量重传。

2026-09-11 同一批 32 文件增量的实测:

| 通道 | 差异扫描 (5006 文件) | 块级复用 | 说明 |
|---|---|---|---|
| SMB 挂载点 | **25 秒** | 0 (机制上不可能) | 远端无 rsync 进程 |
| **rsync daemon** | **6 秒** | **17.5 MB** | 快 4 倍; 实传 314 MB / 21 秒 |

> 复用比例不高 (约 5%) 是因为米筐 parquet 按年分片且每日**整体重写**, 内容变化大,
> rolling checksum 能省的有限 —— 但扫描提速是稳定收益, 且文件越多差距越大。

配置在 `config/settings.yaml` 的 `data_sources.ugreen.rsync`
(module `market` → NAS 的 `/volume2/market`)。密码经 `RSYNC_PASSWORD` 环境变量传给 rsync,
**不落盘、不进 ps 命令行**; 也可用 `AQH__DATA_SOURCES__UGREEN__RSYNC__PASSWORD`。

**⚠ macOS 自带 openrsync** (兼容 rsync 2.6.9), 不认 `--info=progress2` / `--human-readable` /
`--no-perms`, `--dry-run` 只认短选项 `-n`。脚本已用实测通过的最小兼容集
(`-rlt --partial --stats --exclude`), **改参数前先拿小目录验证**。
好消息: openrsync **支持 daemon 协议** (NAS 侧为协议 32, 会协商到 29)。

带宽实测: SMB **写 84 / 读 40 MB/s**; 小文件固定开销 25 ms/个。

米筐委托 NAS 托管的完整方案见
[[../ricequant/references/nas_delegation|米筐委托 NAS 部署方案]]。

## 消费纪律

- **level2 原始 (`.data/raw/level2_xianyu`) 不进 matrix** — 7z 归档, `BaseMatrix` 读不了,
  且 6GB/日 过网不可行。它只是给加工作业的寻址锚点, 加工应**在 NAS 上就近跑**。
- **derived 才是 raw 源** — parquet 按日分区, 走正常 `matrix/<source>/<dataset>.py` 的
  `BaseMatrix` 类转 matrix (P3)。matrix 产物落本地 `.data/matrix/`, 故**建完 matrix 后断网不影响消费**。
- **不上 SQL DB** (2026-09-09 用户裁定): 项目 raw→matrix 入口是 parquet 文件语义, 9 个现有源
  即便上游是 Oracle 也一律先落 parquet; NAS 是 N100 级 CPU, 让计算发生在消费端而非 NAS。
  需要 SQL 表达力时在消费端用 **DuckDB 直接查 parquet**, 零 ETL 零常驻服务。

## P11 豁免说明

CLAUDE.md P11 禁止"symlink 指向项目外目录"。本 skill 的两个 symlink 是**经用户裁定的例外**, 边界:

- 只落在 `.data/raw/` 内 (`.data/` 整体 gitignored, 是数据事实源而非代码)
- 不产生任何 Python import / `sys.path` 依赖 — P11 针对的是代码跨项目引用
- 项目已有先例: `settings.example.yaml` 的 `data_pool.remote` 明确支持"本地/SMB 挂载路径"
- **断链不影响项目可运行性**: symlink dangling 时 `lineage_scan.py` 与
  `state_index summary` 均正常退出 (2026-09-09 实测 EXIT=0), 只有消费该源的代码会失败

## 已知问题

| 问题 | 状态 |
|---|---|
| `股票level2/2026/260202/` 目录名错误 (内含 `20260202.7z`~`20260206.7z`, 应为 `202602`) | 待用户确认后修 |
| SFTP (22) `Connection refused` — NAS 未开 SSH | 需在绿联后台开启; 开启后 rsync over SSH 才可用 |
| `derived/wind_l2_cancel_pair` 2017-01-03 上交所全空 (`qc.json` `sh.orders=0`) | 待查: 数据源缺失还是加工跳过 |
| `.data/raw/ugreen` 尚无 `README.md` / `FIELD_INDEX.md` | 转 matrix 前须补齐 (raw 层规范) |

## 上下游

- **上游**: NAS 上的 level2 加工作业 (产出 `derived/*.parquet`)
- **下游**: `/auto-data:matrix` (写 `matrix/ugreen/*.py` 的 `BaseMatrix` 类转 matrix)
- **同级**: `/auto-data:align` (raw README ↔ parquet 质检), `/auto-data:dq` (质量检查)
