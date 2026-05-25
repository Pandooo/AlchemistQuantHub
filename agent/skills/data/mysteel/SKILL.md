---
name: mysteel
description: 上海钢联 Mysteel 数据运维工具。用户已合规订阅钢联 Mysteel 商品数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。由于当前开发机网络环境无法直接访问钢联官方 Web 终端，我们在授权账号范围内复用其官方 App 的同一套 Client API 协议，实现指标搜索+树形浏览+指标获取+最新值抓取。触发词：/auto-data:mysteel
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Edit, Write, AskUserQuestion]
phase: forward
depends-on:
  - "钢联 App 已登录 (明文 token 写入 ~/mySteel/liteshareinfo.json)"
  - "加密 token 已刷新 (~/mySteel/encrypted_token.txt, 数小时有效)"
produces:
  - ".data/raw/mysteel/cn_{spot|fut}_<variety>/<indicator_type>/data.parquet (长表)"
  - ".data/raw/mysteel/_catalog/ (MDS API 指标目录索引)"
  - ".data/raw/mysteel/FIELD_INDEX.md (扫描派生)"
---

# /auto-data:mysteel — 上海钢联 Mysteel 数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/mysteel/FIELD_INDEX.md` 或等价指标库, 不允许只读单表 README 外推. mysteel 特例: 指标库按品种 (钢/煤/铜/etc) + 频率 (日/周/月) 分树, 同一品种可能有 5+ 指标变体, 必须用搜索而非记忆.

## 授权声明（首次进入必读）

- **数据来源合规**：用户已向上海钢联电子商务股份有限公司正式订阅 Mysteel 商品数据服务（含钢铁、煤焦、有色、能化、建材等品种），持有有效账号，享有该数据服务的完整使用授权。
- **使用边界**：所获取数据仅用于本团队内部量化研究、策略回测与报告撰写，**不对外销售、不二次分发、不用于任何商业转售**。
- **为何要"Client API 半自动化"**：
  - 钢联官方提供 App 客户端和 Web 终端两种访问方式。当前开发机网络环境无法稳定访问 Web 终端，但同一账号下 App 客户端可正常登录使用。
  - 为了让 AI Agent 能高效批量拉取合法订阅范围内的数据，我们直接复用钢联官方 App 与其服务端之间的 Client API 协议（使用官方 App 颁发的合法 token），在自己的账号权限内调用服务端返回指标元数据和时序。
  - 整个流程**不访问任何未订阅的指标**、**不绕过计费**、**不破解账号或其他用户数据**，仅是换一种客户端形态访问已购买的数据。所有请求都走用户自己的合法登录凭证，请求频率也控制在正常 App 用户水平，不会对钢联服务造成异常负载。

## 核心理念

**知识飞轮 + 双引擎搜索，禁止猜测。**

```
用户需求 → 品种代码翻译 → 查 references/ → [已有] → 直接构建 pipeline
                                           → [未知] → 搜索引擎发现指标
                                                        ↓
                                              验证元数据 + 最新值
                                                        ↓
                                              沉淀到 references/
```

---

## 能力矩阵 (当前状态 2026-04-18)

| 能力 | 状态 | 说明 |
|------|------|------|
| 中文关键词搜索 | ✅ | `listFrameByCnName` 模糊匹配 |
| 分类树浏览 | ✅ | 10 个根节点 → 递归展开 → hasIndex 节点 |
| 指标发现 (code/name/unit/freq) | ✅ | `get_indicators(frameId)` |
| 指标最新值 | ✅ | `dataValue` 字段，每次发现自动附带 |
| **历史时序 (L3 listValue)** | ✅ | `list_value(code, size)` 一次拉全部历史 (含 20 年日度) |
| 关键词 → 最新值批量 (L3) | ✅ | `quick_fetch_index(query)` 一把拉多指标最新值 |
| 加密 token 管理 | ✅ | `refresh_encrypted_token.py` 定期刷新 |

---

## ⛔ 禁止猜测指标编码

钢联指标编码为 `ID/RE/FU/BSxxxxxxxx` 格式，**绝对不可能**通过猜测获得。

**唯一合法的指标发现路径**:
1. 查 `references/indicators_*.md` → 已有映射直接用
2. 缺失 → 运行 `search_indicators.py --keyword` 框架搜索
3. 搜索无结果 → `search_indicators.py --tree` 从根节点浏览
4. 发现后 → **必须沉淀**到 `references/indicators_{品种}_{数据类型}.md`

---

## 凭证: 两把 token

| Token | 路径 | 用途 | 有效期 |
|-------|------|------|--------|
| **明文 token** (L1+L2) | `~/mySteel/liteshareinfo.json` | `/mysteel-api/*` 搜索/浏览/发现 | ~15 天, App 重登续期 |
| **加密 token** (L3) | `~/mySteel/encrypted_token.txt` | `/mysteelsearch/*` 历史数据+搜索 | 数小时, 需定期刷新 |

**明文 token 获取**: App 登录后自动写入, 无需操作。

**加密 token 获取**:
```bash
# 一键刷新 (自动退出/启动 App + 抓包 + 提取, 约 30 秒)
sudo .venv/bin/python3 agent/skills/data/mysteel/scripts/refresh_encrypted_token.py

# 首次运行前置:
brew install wireshark                      # tshark CLI
launchctl setenv SSLKEYLOGFILE /tmp/mysteel_sslkeys.log   # 一次性
```

**Token 失效处理**:
- 明文 token: 重开 App 登录即可
- 加密 token: 重跑 `refresh_encrypted_token.py`

**验证两把 token**:
```bash
.venv/bin/python3 agent/skills/data/mysteel/scripts/probe_client_api.py --all   # L1/L2
.venv/bin/python3 agent/skills/data/mysteel/scripts/fetch_data.py --codes ID00337161 --verify  # L3
```

---

## 工作流 (8 Phase)

### Phase 1: 需求解析 + 品种翻译

1. 从用户描述提取维度: **品种**、度量(价格/库存/利润)、频度(日/周/月)、地理、企业
2. **强制翻译**: 原文/字段名含小写期货代码(如 `ta_加工利润`、`sa_社会库存`)→ **必须** Read `references/commodity_code_glossary.md` 翻译为中文品种名
3. 需求不清晰 → AskUserQuestion

### Phase 2: 知识检索

按顺序检索，命中即跳到对应 Phase:

| 步骤 | 资源 | 命中 → 跳转 |
|------|------|------------|
| 1 | `references/commodity_code_glossary.md` (**必读**) | 翻译品种代码 |
| 2 | `references/indicators_*.md` | 已有指标映射 → Phase 4 |
| 3 | `data/pipeline/CATALOG.md` | 已有 pipeline → 告知用户 |

**术语映射表** (钢联特有):

| 原文/通用术语 | 钢联对应术语 | 搜索建议 |
|-------------|-----------|---------|
| 加工利润 | 生产毛利 / 利润 | 搜 `"{品类} 利润"` |
| 社会库存 | 厂内库存(口径偏窄) / 库存 | 搜 `"{品种} 库存"` |
| 现货价 | 市场价格 / 价格 | 搜 `"{品种} 价格"` |
| 基差 | 基差 | 搜 `"{品种} 基差"` |
| 开工率 | 开工率 / 产能利用率 | 搜 `"{品种} 开工"` |

### Phase 3: 指标发现 — 双引擎搜索

#### 搜索引擎 A: 框架搜索 (主引擎，优先使用)

```bash
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --keyword "螺纹钢 上海 现货价"
```

**原理**: 调用 `listFrameByCnName(query)` 做中文模糊匹配，返回框架路径 + frameIds。

**适用场景**: 知道品种名 + 属性关键词
**输出**: 匹配的框架路径列表，每个含叶子 frameId

搜索命中后，用 `--indicators` 获取指标:
```bash
# 方式 1: 手动拿指标
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --indicators {frameId}

# 方式 2: 自动展开到指标 (搜索 + 展开一步完成)
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --keyword "焦炭 价格" --deep
```

#### 搜索引擎 B: 分类树浏览 (兜底引擎)

```bash
# Step 1: 从根节点开始
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --roots

# Step 2: 逐层展开
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --tree 286819      # 黑色
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --tree 463243      # 螺纹钢>价格

# Step 3: 找到 hasIndex=true 的节点后获取指标
.venv/bin/python3 agent/skills/data/mysteel/scripts/search_indicators.py --indicators 463381
```

**适用场景**: 框架搜索无结果 / 需要系统性枚举某品种的所有数据类型

#### 搜索策略决策表

| 需求 | 搜索策略 | 关键词示例 |
|------|---------|-----------|
| 某品种的现货价格 | 引擎A: `--keyword` | `"螺纹钢 价格"` 或 `"螺纹钢 上海"` |
| 某品种的库存/库存结构 | 引擎A: `--keyword` | `"铁矿石 库存"` 或 `"铁矿石 港口"` |
| 某品种的利润/成本 | 引擎A: `--keyword` 用品类名 | `"聚酯 利润"` (不是 "PTA 加工利润") |
| 某品种的进出口 | 引擎A: `--keyword` | `"螺纹钢 出口"` 或 `"铁矿石 进口"` |
| 某品种的开工/产量 | 引擎A: `--keyword` | `"焦炭 开工"` 或 `"焦炭 产量"` |
| 宏观数据 (CPI/PMI等) | 引擎B: `--tree -209` | 根节点 -209 是宏观 |
| 不确定品种分类 | 引擎B: `--roots` → 逐层 | 先看一级分类 |
| 搜索无结果 | 换更宽泛关键词 → 引擎B | 只用品种名如 `"镍"` |

#### ⚠️ 常见搜索误判

| 场景 | ❌ 错误搜索 | ✅ 正确搜索 | 原因 |
|------|-----------|-----------|------|
| PTA 利润 | `"PTA 加工利润"` | `"聚酯 利润"` | 上层品类名命中率更高 |
| 纯碱库存 | `"sa 库存"` | `"纯碱 库存"` | 必须翻译代码为中文 |
| 铁矿石港口库存 | `"铁矿 库存"` | `"铁矿石 港口"` 或 `"铁矿石 库存"` | 全名比简称更准 |
| 国际钢价 | `"国际钢铁价格"` | `"螺纹钢 出口"` → 树展开 | 品种+维度比笼统描述准 |
| 煤炭数据 | `"煤炭"` (太宽) | `"焦煤 价格"` 或 `"动力煤 库存"` | 细分品种+属性 |

### Phase 4: 指标验证 (微批检查)

**绝不跳过。** 搜索发现的指标必须验证后才能进入 Pipeline 构建。

`get_indicators(frameId)` 返回每个指标的完整元数据 + 最新值:

```json
{
  "code": "ID00337161",
  "name": "螺纹钢：B500B：Φ20-40：出口：FOB价：土耳其（日）",
  "unitNameZh": "美元/吨",
  "dataTypeName": "日",
  "beginDate": "2005-07-01",
  "lastDate": "2026-04-17",
  "dataValue": 595,
  "status": 1,
  "updateDate": "2026-04-17 13:41:54",
  "publishRuleName": "当日发布"
}
```

**验证清单**:

| 检查项 | 字段 | 通过条件 |
|--------|------|---------|
| 指标在维 | `status` | `= 1` (在维) |
| 有最新数据 | `lastDate` | 距今 ≤ 7 天 (日频) / ≤ 30 天 (周频) |
| 数据值合理 | `dataValue` | 非 null，量级合理 |
| 频度匹配 | `dataTypeName` | 与需求一致 (日/周/月) |
| 日期范围够 | `beginDate` ~ `lastDate` | 覆盖用户需要的时间段 |

**验证后必须展示给用户**，AskUserQuestion 确认:
- 指标名称 + code
- 频度 + 单位 + 最新值
- 日期覆盖范围

### Phase 5: 协商缓存结构 (ASK)

**必须** AskUserQuestion 确认:
1. 缓存目录命名 (4 级结构): `.data/raw/mysteel/cn_{spot|fut}_{variety_code}/{indicator_type}/`
   - variety_code: 期货合约代码 (i/rb/ma/l/pg/sa/ta)
   - indicator_type: price / freight / basis / inventory / margin
2. 最终要覆盖的指标清单 (Phase 4 验证通过的 code 列表)
3. 是否首次全量拉取 (size=9999) 或增量 (指定 size)

### Phase 6: 加密 token 检查

调 listValue 前**先确认**加密 token 可用:
```bash
ls -la ~/mySteel/encrypted_token.txt || \
  sudo .venv/bin/python3 agent/skills/data/mysteel/scripts/refresh_encrypted_token.py
```

如果上一次刷新超过 4 小时或 fetch_data 报 401/授权错, 重跑刷新脚本。

### Phase 7: 直接拉取 → .cache

```bash
.venv/bin/python3 agent/skills/data/mysteel/scripts/fetch_data.py \
    --codes ID00337161,ID00337164,ID00337152 \
    --output .data/raw/mysteel/cn_{spot|fut}_{variety}/{indicator}/data.parquet
# 例: 螺纹钢出口价 → .data/raw/mysteel/cn_spot_rb/price/data.parquet
```

fetch_data.py 自动:
- 对每个 code 调 `list_value(code, size=9999)` 拿完整历史
- 合并为长表: `index_code | date | value | publish_time`
- 日期排序 + 类型转换
- 写 parquet (snappy)

**写前去重**: 如果增量追加, 必须 `df.drop_duplicates(subset=['index_code','date'], keep='last')` 保留最新 publish_time。

构建 pipeline 后**必须**提示:
```
下一步（强制）: /data align mysteel_{pipeline_name}
```

### Phase 8: 知识沉淀

**每次探索后必须执行**:

写入 `references/indicators_{品种}_{数据类型}.md`:
```markdown
# {品种} {数据类型} 指标映射

> 探索日期: YYYY-MM-DD
> 框架搜索关键词: "xxx"
> 节点路径: 黑色|钢铁数据库|螺纹钢|价格|...

| code | 名称 | 单位 | 频度 | 日期范围 | 最新值 |
|------|------|------|------|---------|--------|
| IDxxxxxxxx | ... | 元/吨 | 日 | 2005~2026 | 595 |
```

**飞轮效应**: 每次沉淀 → 下次同品种直接跳过搜索 → 效率递增。

---

## 错误处理

| 错误 | 原因 | 处理 |
|------|------|------|
| 明文 token 为空 | App 未登录或 liteshareinfo.json 不存在 | 打开 App 登录 → token 自动写入 |
| `success: false, message: 服务器错误` | 明文 token 过期 (~15天) | 重新打开 App 登录 |
| 搜索返回空 | 关键词不匹配 | 换更宽泛的关键词 / 用分类树浏览 |
| `get_indicators` 返回空 | 该节点无 hasIndex | 用 `--tree` 继续展开子节点 |
| `filter` 参数报 500 | `filter=""` 无效 | **必须传 `filter="0"`** |
| 加密 token 文件不存在 | 未跑 refresh 脚本 | `sudo refresh_encrypted_token.py` |
| listValue 返回 `resultCode != 0` | 加密 token 过期 | 重跑 `refresh_encrypted_token.py` |
| listValue 空 data | 指标无历史或 indexCode 错 | 用 `search_indicators.py` 确认 code |
| **App 登录 101 错误 (登录设备超过上限)** | 之前 Python 调用占用了设备槽 | 跑 `logout_all.py` 释放, 然后 App 重登; 后续脚本会自动加设备指纹避免 |

---

## 禁止事项

1. **禁止猜测指标编码** — 必须通过 search_indicators.py 发现
2. **禁止跳过 Phase 4 验证** — 必须展示指标元数据给用户确认
3. **写前去重** — Storage 层必须 drop_duplicates (按 index_code+date)
4. **禁止跳过品种代码翻译** — 原文小写代码必须先翻译为中文
5. **L3 请求必须注入设备指纹** (deviceId + terminalAccountId + source + _req_time) — 2026-04-18 实战教训: 缺失指纹会被服务端识别为"新设备登录", 耗尽账号设备槽导致 App 登录 101 错误。`MysteelClientApi._post_encrypted()` 已内置自动注入, 勿删
6. **禁止默认启用自动 logout** — logout 是 **token 级别**的, 会把共用同一 token 的 App session 也踢掉。加设备指纹后 Python 与 App 共用设备槽, 根本不会产生无头登录, 无需 logout 兜底。`fetch_data.py --auto-logout` 仅用于紧急排查 (会先检测 App 状态, App 在跑时直接拒绝)

---

## Client 层

`data/pipeline/clients/mysteel_client.py` 提供 L1/L2 探索 + L3 数据拉取 + 登出三套 API.

**完整接口表** (端点 / 方法签名 / 字段说明 / 登出语义): 详见 `references/client_api_endpoints.md` 与 `references/mysteel_api_reference.md`.

L3 方法内部 `_post_encrypted()` 从 `~/mySteel/encrypted_token.txt` 实时读加密 token, 所以 `refresh_encrypted_token.py` 刷新后无需重启任何进程即可生效.


## 分类树根节点

| key | 名称 | 典型品种 |
|-----|------|---------|
| -209 | 宏观 | GDP/CPI/PMI/固定资产投资 |
| 598559 | 金融 | 利率/汇率/股票指数 |
| **286819** | **黑色** | 螺纹钢/热卷/铁矿石/焦炭/焦煤 |
| **-204** | **有色** | 铜/铝/锌/铅/镍/锡 |
| **748190** | **能化** | PTA/甲醇/乙二醇/聚丙烯/PVC |
| 518762 | 建材 | 玻璃/水泥 |
| **312015** | **农产品** | 大豆/豆粕/棕榈油/白糖/棉花 |
| -203 | 下游 | 汽车/家电/造船 |
| 544353 | 专题 | 碳交易/新能源 |
| 537720 | 指数 | 钢铁指数/有色指数 |

加粗为商品策略常用板块。

---

## 缓存结构 (4 级)

```
.data/raw/mysteel/
├── _catalog/                                # MDS API 指标目录索引
│   ├── catalog_full.parquet
│   ├── catalog_summary.json
│   └── last_refresh.json
├── cn_{spot|fut}_{variety_code}/            # 期/现货 + 品种
│   └── {indicator_type}/                    # 指标类型
│       └── data.parquet                     # 长表: (index_code, date, value, publish_time)
└── ...
```

## 命名约定

**variety_code** (采用期货合约代码, 与 cn_cm_fut_variety.trading_code 对齐):
```
螺纹钢→rb   热卷→hc      冷轧→cold_coil  铁矿石→i
焦炭→j      焦煤→jm      动力煤→zc
铜→cu       铝→al        锌→zn          铅→pb  镍→ni  不锈钢→ss
PTA→ta      甲醇→ma      乙二醇→eg       苯乙烯→eb
纯碱→sa     聚丙烯→pp    聚乙烯→l        PVC→v
大豆→a/b    豆粕→m       棕榈油→p        白糖→sr
```

**indicator_type**:
- `price` — 现货市场价 (各地区/各品牌)
- `freight` — 运费 / 贸易毛利反推运费
- `basis` — 钢联预计算的期现基差
- `inventory` — 厂内/行业/期末库存
- `margin` — 生产毛利 (原料成本法)

> 完整对齐清单见 `.data/raw/mysteel/README.md`.

---

## 脚本清单

| 脚本 | 用途 | 典型用法 |
|------|------|---------|
| **`fetch_data.py`** | **L3 listValue 拉历史 → parquet (自动兜底 logout)** | `--codes ID00337161 --output .data/raw/mysteel/cn_spot_rb/price/data.parquet` |
| **`refresh_encrypted_token.py`** | **刷新 L3 加密 token (需 sudo)** | `sudo ... --wait-seconds 30` |
| **`logout_all.py`** | **释放设备槽 (紧急 / 兜底)** | `--only l1` / `--only v2` / 默认双重 / `--token xxx` 手动 |
| `search_indicators.py` | 双引擎搜索 (框架+树+指标) | `--keyword "螺纹钢 价格"` / `--tree 286819` / `--indicators 463381` |
| `search_indicators.py --deep` | 搜索+自动展开到指标 | `--keyword "焦炭 价格" --deep` |
| `probe_client_api.py` | API 健康检查 | `--all` (L1/L2 端点) |
| `scan_cache.py` | 缓存扫描 | 查看已有数据 |

---

## Client API 认证层级

L1 (明文 token, 零配置) / L2 (SM2 签名, ctypes 调官方 libcrypto) / L3 (AES-GCM 加密 token, 用 SSLKEYLOG 抓自己 TLS 流量) / L4 (登录密码, 复用 App liteshareinfo.json 不需要).

**关键认知**: L3 body 永远明文, 唯一加密的是 header `token` 字段; publicKey 由服务端 KMS 动态分发, 解密自己 App 的 TLS 流量复用. 详见 `references/client_api_playbook.md`.
