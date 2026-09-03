# weekly r2 × `tmp/abcm_server` 运行时语义对齐报告

> 日期：2026-07-10  
> 结论：**存在重大算法语义差异，weekly r2 权重不可修补复用；启动 `weekly_r3_server_aligned` 干净重训。**  
> 工程性差异（epoch 中继保护、pack 常驻 GPU、epoch 内 torch 化）不计入偏差判定。

## 1. 对拍范围与证据

| 锚点 | 对拍结果 | 判定 |
|---|---:|---|
| weekly 模型参数映射与 forward（alpha / alpha_pred / risk / all_factors） | 四项最大绝对差均 `0.0` | 一致 |
| ABCM loss（total / mse / rsq / orth） | 四项绝对差均 `0.0` | 一致 |
| weekly 单日块图像张量 | 复跑最大绝对差 `2.38e-07`；dataset 自身 mask/y 逐位相同 | 浮点误差内一致 |
| 训练标签 | `rank_cdf(fwd10)` / `rank_cdf(fwd20)`；早停 raw fwd20 | 一致 |
| scaler | `(150,6)` per-position，均值中心 MeanAD±7.5，`<2017-01-01` | 一致 |
| 年度训练/热启 | server 从 2017 冷启动；r2 从 2018 冷启动 | **重大偏差** |
| 训练样本准入 | server 复用主路 mask；r2 使用 weekly dataset mask | **重大偏差** |

对拍对象不仅包含当前源码，也核验了实际生成 r2 checkpoint 的不可变归档包 `rounds/r2/snapshots/abcm_research_r2_20260707.tar.gz`，避免用事后改过的训练器替历史权重背书。

## 2. 重大差异

### 2.1 训练样本域不同

`tmp/abcm_server` 的 weekly/day 路实际训练 mask 不消费 `WeekCrossSectionDataset` 返回的“上市≥2日 / 窗口有效日≥2”结果，而是 `Stage7PathView` 直接复用主路：

```text
finite(y_neu_knn240)
& feat_day_available
```

其中 KNN 相关序列来自显式等价于 `close.ffill().pct_change(fill_method=None)` 的日收益；`feat_day_available` 来自 `[open,high,low,close,volume,turnover]` 六字段逐列 `ffill(limit=5)`、固定参考期标准化、NaN→0 后末日任一维非 0。

r2 已训包使用的是：

```text
finite(rank_cdf_fwd10)
& listed_days >= 2
& weekly_window_valid_days >= 2
```

这会让新股和短历史股票在第 2 个有效日附近进入 r2，而 server 通常要先具备 240 日完整相关历史；停牌/缺失日的准入也因 pad/ffill 语义不同而漂移。差异覆盖大量 stock-day，属于样本分布与优化目标的系统变化，不能通过推理后处理修复。

### 2.2 年度 warm-start 链不同

server 第一服务年为 2017：每个 seed 在 2017 冷启动，2018 读取对应 seed 的 2017 最优权重，之后逐年串联。r2 第一服务年为 2018 且冷启动，因此 2018 以后整条优化轨迹均不同。

## 3. 非重大差异

- epoch 末 `.resume.pt` 原子中继、正式 checkpoint 后删除：只提供中断恢复。
- pack 与逐日采样常驻 GPU、epoch 内 loss/metric 用 torch 累积：只改变执行位置与同步频率。
- KNN availability 的 GPU float32 矩阵乘/TopK：是离线 mask 计算加速；CPU 小样本保留原版 float64/argpartition 对拍路径。availability 仍按同一完整历史、top30 同伴非退化与本股 fwd10 条件计算。
- val 中跨入 serving 年的 raw20 标签置 NaN：这是 SPEC 已声明的平台前视纪律偏离，影响约 9 个验证截面，不是本次新发现。

## 4. r3 处置

`weekly_r3_server_aligned` 执行以下硬门控：

1. 独立 `rounds/r3` pack/checkpoint/result 目录，拒绝读取任何 r2 checkpoint。
2. 2017 固定冷启动；2018 起缺上一年同 seed checkpoint 则响亮失败，禁止中途冷启动。
3. pack 从 2006 起、股票轴以 close 主轴为准；KNN pad 与 feat_day ffill5 口径固化。
4. train / validation / serving mask 分离；serving 只读截至 T 的特征可用性，不读 forward label。
5. checkpoint 与 resume 记录 path、variant、代码 SHA256；漂移时拒绝静默续链。
6. checkpoint/内部 serving 年链固定为 2017–2026，正式 formal 只拼接 2018–2026；最终 gate 拒绝任何 pre-2018 行。

## 5. daily / intraday r2

- `daily_r2_faithful`：30 日拆为 6 个 5 日块，输入 `(N,6,6,5)`；独立 `(30,6)` scaler；共享 ABCM heads/loss/年度调度。
- `intraday30m_r2_faithful`：30 日×8 个半小时 bar，输入 `(N,30,6,8)`；Conv334（k3→k3→k4，shortcut k8）；OHLC/vwap 除前一日分钟末 close，amount 除流通市值；独立混合式 scaler。
- 48 个 canonical 30m slot matrix 的原始缺口已在阿里云个人 overlay 中按 class-first 管线构建并通过 DQ，intraday 真数训练已启动；未使用 `vol30min`、未直读 raw，也未缩短参数。

## 6. 发布边界审计（2026-07-13）

- `model_year=2017` 使用 2006–2015 训练、2016 验证，为 2018 同 seed warm-start 提供权重锚；它是 server-aligned pre-roll，不是正式因子起点。
- `tmp/abcm_server` 默认 OOS 年链确为 2017–2023，因此 2017 checkpoint 必须保留；从 2018 冷启会再次引入 r2 已确认的算法语义差异。
- 复现/评价边界是 `2018-01-01`。审计发现旧 launcher 共用 `YEARS=2017-2026` 给 infer 和 formal，会把整段 2017 拼入正式产物；这是输出 scope bug，不污染 checkpoint，无需重训。
- 处置为 `TRAIN_YEARS=2017-2026` / `FORMAL_YEARS=2018-2026`；2017 serving 仅保留作对拍审计，final gate 必须校验 formal 年份集精确为 2018–2026。

## 7. 最终 verdict

weekly r2 的模型公式是忠实的，但“训练了哪些股票日”和“从哪一年开始串联”不是忠实的。按用户定义，这两项均为算法语义差异，且影响足够大，因此 verdict 为 **MAJOR_DIFFERENCE / CLEAN_RETRAIN_REQUIRED**。
