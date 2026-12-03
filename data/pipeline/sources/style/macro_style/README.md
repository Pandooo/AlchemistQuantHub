# 六风格得分与风格指数 (style / macro_style)

## 用途

把研究 `strategy/panyue/tool/style_index_monitor` 已定版的六个风格 —— 低波红利 `lvd` / 小微 `micro` /
价值 `valq` / 成长 `growth` / 国家 `nation` / 大市值 `big` —— 的**确定性计算**做成独立的数据更新管线:
每月末算一次六风格得分, 按得分建六条风格指数 (成分、期初/期末权重、不扣费与扣费日收益), 落 raw
`.data/raw/style/macro_style/`, 再由 `matrix/style/macro_style.py` 转 matrix。

研究即将归档; 本管线**不依赖研究目录** (不 import、不读文件), 研究目录删掉后仍可运行。

## 定版口径 (事实源 = 研究 SPEC 1.11.0 与其现行生成链; 常量见 `constants.py`)

| 环节 | 口径 | 出处 |
|---|---|---|
| 股票范围 | 全 A, 上市满 120 个交易日、非 ST、信号日不停牌且有成交、流通市值 > 0 | SPEC.3 股票域 |
| 时点 | 每月最后一个交易日出信号, 次月首个交易日收盘换仓 (P13); 只算已走完的月末 | SPEC.3 风格指数 / SPEC.4.45 |
| 特征 | 低波红利 11、小微 6、成长 12、价值 11 个; 方向由经济含义固定; 财务特征按公告日可见、季报近十二个月 | SPEC.4.16 / 4.31–4.32 / 4.50–4.51; SPEC.3 财务口径 |
| 预处理 | 截面中位数 ± 3 倍绝对中位差去极值后标准化 (0/1 特征只标准化) | SPEC.3 去极值 |
| 合成 | 权重 ∝ 过去 36 个月 (第 t−37 … t−2 期) 截面解释力 (平方根市值加权相关的平方), 不足 12 期等权; 有值特征不足 1/3 记缺失; 股票范围内等权标准化, 范围内缺失填 0 | SPEC.4.13 / 4.16 |
| 价值 | 申万银行、非银金融不参与打分 (得分 0) | SPEC.4.30 |
| 国家 | 制造业范围内三项特征各自排序标准化后等权 | SPEC.4.33 |
| 大市值 | Barra 规模暴露等权标准化 | SPEC.4.46 |
| 指数 | 可选池 = 流通市值累计覆盖 97.5%; 池内得分最高 10% (至少 20 只), 流通市值平方根加权 | SPEC.4.47–4.49 |
| 扣费 | 单边千 1.5, 换仓日扣 Σ\|期初权重 − 上期期末漂移权重\| × 千 1.5, 记在新持有段第一天 (首期按单边换手 1 计) | P13; 总课题 SPEC.4.100 |
| 来源接替 | 聚源市值 / Barra / 聚源现金流 / 朝阳永续一致预期停更后, 由米筐同名口径接上 (只在旧来源最后有值日之后) | SPEC.4.45 |

研究里的候选比较、九项判据、锚点、两头分开、作图等非生产逻辑**一律未搬**。

## 数据流

```
matrix (行情 / 估值 / 财报 / 行业 / Barra / 资金流向 / 一致预期) + 标准因子得分 (.data/factor/result/<code>/score.parquet)
  ↓ panel.py    股票范围、换仓日历、40 个特征原始值 (月末 × 股票)
  ↓ scores.py   六风格得分 (float32)
  ↓ index.py    六条风格指数: 成分、期初/期末权重、不扣费/扣费日收益
  ↓ store.py    .data/raw/style/macro_style/{score,index_ret,constituent}/{year}.parquet + _manifest.json (原子写)
  ↓ matrix/style/macro_style.py   14 个 matrix (6 得分 + 2 日收益 + 6 期初权重)
```

## CLI (项目根目录)

```bash
# 全量重算并落地 (已有落地表时拒绝; 覆盖既有历史前请先与用户确认, 再加 --force)
.venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli rebuild [--asof YYYY-MM-DD] [--force]
# 月度增量: 只追加新的已走完月末 (得分 / 成分) 与新交易日 (日收益); 上期成分走完后补期末日与期末权重
.venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli update [--asof YYYY-MM-DD] [--dry-run]
# 核对: 全量重算一遍, 与已落地历史逐项比对; 只报告漂移, 不改写 (有漂移时返回码 1)
.venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli check [--asof YYYY-MM-DD]
# raw_registry 声明 → 统一状态库
.venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli declare --out logs/runs/style_macro_style_registry.yaml
.venv/bin/python3 -m quant_core.state_index registry-import raw logs/runs/style_macro_style_registry.yaml --consume
# raw → matrix (三个类, 14 个产出)
.venv/bin/python3 -m quant_core.matrix build style_cn_eq_stock_macro_style_1m_score_lvd --force
.venv/bin/python3 -m quant_core.matrix build style_cn_eq_index_macro_style_1d_ret_gross --force
.venv/bin/python3 -m quant_core.matrix build style_cn_eq_stock_macro_style_1m_weight_lvd --force
```

- 三个计算命令都是**全量重算** (滚动解释力窗口、按公告日推进的财务表都依赖全部历史), 区别只在落盘:
  `update` 已落地的行一律保留旧文件的值, 只追加新键, 只重写有新增行的年份分区 (往年分区一个字节不动);
  重叠部分若与重算结果有漂移, 只报告、不改写。
- `--asof`: 数据截止日 (含), 复现某一次运行用。缺省 = matrix 里的全部数据。
- 末期持有期未走完时 (例如截止日在月中), 该期成分的 `exit_date` / `weight_end` 为空, 日收益只到截止日;
  持有期走完后的那次 `update` 补上这两列 (前提是重算出的该期成分与期初权重与已落地的逐位一致, 否则拒绝并提示先 `check`)。
- 月度例行: 每月首个交易日收盘后的数据入库后跑 `update`, 再跑上面三条 matrix build。

## 资源

全量重算一次约 10 分钟 (2026-11-30 实测 580 秒, 其中取数与特征 567 秒; 总资产同比按公告日逐月切片约占 2.5 分钟),
常驻内存峰值约 9 GB (macOS 记账的峰值占用约 17 GB)。24GB 机器上不要与其他重算进程并发。落地三张表合计不到 30 MB。

## 与研究的对账 (交付门)

`tests/style_macro_style_recon.py` (不入 git): 六个得分与研究现行 `style_score_*.parquet` 逐元素一致 (float32, 含缺失位置);
不扣费日收益与 `style_index_ret_daily.csv` 逐日差 < 1e-12; 扣费日收益、每期成分、期初 / 期末权重与研究的
`style_index_net.style_books` 一致 (< 1e-12)。2026-11-30 首次落地 (数据截止 2026-11-23, 203 个月末) 结果:
六个得分 0 个格子不同、缺失位置 0 处不同; 不扣费日收益与存档最大差 3.7e-16 (存档 CSV 文本读回的误差), 与研究引擎重算完全相等;
扣费日收益、成分 (203 期 × 6 风格)、期初 / 期末权重与 `style_books` 完全相等。`tests/style_macro_style_update_sim.py` 模拟检验 update 的增量合并逻辑。

## 已知限制

- **月度例行的输入前提 (2026-12-03 实测)**: 月末得分要求截止日至少到换仓日的下一交易日 (截止日 = 换仓日时这一期没有持有期, 不生成);
  且以下输入须先补到月末之后 —— 米筐 ST (`cn_cs_st`)、风险因子 (`cn_risk_style_1d`)、财报三表 (`cn_cs_fin/{bs,is,cf}/ALL`)、
  全量因子库 `eod_indicator` / `financial_indicator` / `income_statement` 三个分类都**不在 NAS 日更范围内**, 要在本机用
  `data/pipeline/sources/ricequant/cli.py update` / `update-all-factors --category` 补, 再追加对应 matrix 与风格用到的标准因子
  (factor_standard `update`)。ST 停更时股票范围会把新戴帽股当作非 ST (ST 不沿用旧值), 务必先补。
- 标准因子增量的截止日取各依赖 matrix 的最后公告日的最小值; 依赖里有极稀疏的财务字段时会卡住 (2026-11-30 那期
  带息负债占比 `idoa` 因「短期应付债券」最后公告 10-27 而停在 10-27, 超出容忍记缺失, 全量重算的历史不会缺)。
- 散户交易占比 (聚源资金流向) 止于 2026-07-06, 预期股息率 (标准因子) 止于 2026-06-02; 超过容忍交易日数后记缺失,
  由其余特征按权重合成 (SPEC.4.45 / 4.51)。来源恢复更新后, 历史上这几个月末的值在 `check` 中会表现为漂移, 是否回填由用户定。
- 季度网格起点 2003-03-31 (早于此的报告期不进入财务特征), 与研究一致。
- 扣费口径首期按单边换手 1 计 (扣 2 × 千 1.5), 照搬 `style_index_net.build_index`; 只影响 2010-01-05 一天。
