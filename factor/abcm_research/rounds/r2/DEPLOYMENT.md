# abcm_research r2 (weekly_r2_faithful) — aliyuncs 部署说明

> 历史包: `snapshots/abcm_research_r2_20260707.tar.gz`; 生成 2026-07-07, selftest 9/9 通过。
> 该 tar 是不可变的当轮源码快照，其内部仍保留当时的 `cloud_deploy/` 路径；当前启动入口为 `deployment/run.sh`。
> 口径事实源: 项目内 `SPEC.md` §1 r2 立项记录 + `rounds/r1/ABCM_SERVER_DIFF.md` §3 + `rounds/r2/_metadata.json`。

## 1 落位

集群当前统一使用 Lakebase 根 `/lakebase`：ECS 与 GPU Pod 的个人工作区均为
`/lakebase/panyue/aqh`，个人数据 overlay 为 `/lakebase/panyue/aqh-data`
（工作区 `.data` 软链接到该目录）。历史 `/lakebasedata` 别名已退役。

```bash
cd /lakebase/panyue/aqh
tar xzf factor/panyue/abcm_research/rounds/r2/snapshots/abcm_research_r2_20260707.tar.gz
```

## 2 前置检查 (跑链前必做, 逐条)

```bash
cd /lakebase/panyue/aqh
# ① python 环境: torch (GPU 版) / pandas / pyarrow / scipy / quant_core
.venv/bin/python3 -c "import torch, pandas, pyarrow, scipy; print(torch.__version__, torch.cuda.is_available())"
.venv/bin/python3 -c "from quant_core.data.adapter import MatrixAdapter; print('quant_core OK')"
# ② 依赖 matrix 存在 + 水位 (须覆盖 2005 → 最新):
#    ricequant_cn_eq_stock_quote_1d_{high,open,low,close,adj_factor,total_turnover}
#    ricequant_cn_eq_stock_shares_1d_circulation_a
#    ricequant_cn_cs_basicinfo_listed_date
.venv/bin/python3 - <<'EOF'
from quant_core.data.adapter import MatrixAdapter
ad = MatrixAdapter()
for m in ["ricequant_cn_eq_stock_quote_1d_high","ricequant_cn_eq_stock_quote_1d_open",
          "ricequant_cn_eq_stock_quote_1d_low","ricequant_cn_eq_stock_quote_1d_close",
          "ricequant_cn_eq_stock_quote_1d_adj_factor","ricequant_cn_eq_stock_quote_1d_total_turnover",
          "ricequant_cn_eq_stock_shares_1d_circulation_a","ricequant_cn_cs_basicinfo_listed_date"]:
    df = ad.get_matrix(m)
    print(f"{m}: {df.index.get_level_values(0).min()} → {df.index.get_level_values(0).max()} × {df.shape[1]}")
EOF
# ③ 磁盘: pack ~1.2GB + checkpoints ~50MB + serving ~2GB (weak npz 压缩)
```

任一 matrix 缺失/水位不足 → **停, 不改参数** (P13): 回本地走 `/auto-data:ricequant` 补数据后重同步池。

## 3 启动

```bash
# 一键链 (selftest → build-pack → smoke → dag → infer → formal); 参数 = max-parallel
setsid nohup bash factor/panyue/abcm_research/rounds/r2/deployment/run.sh 2 \
  > factor/panyue/abcm_research/rounds/r2/logs/master.log 2>&1 &
```

- **max-parallel**: 每进程 = 1 条 seed 链 (年份串行 warm-start)。显存占用小 (GRU30 步, N~5400 截面), 瓶颈在 CPU 样本构造 — 建议 = min(卡数×2, 5); 每进程另设 `AQH_R2_PREFETCH_THREADS` (默认 3) 控 CPU。⚠️ 每子进程独立载入 ~1.2GB pack: max-parallel=5 时纯 pack 峰值内存 ~6GB, 加样本构造缓冲建议预留 ≥16GB RAM。
- **规模**: 8 年 × 5 seed = 40 模型; 单模型典型 30-60 epoch 早停。
- **断点续训**: checkpoint 存在即跳过 (幂等); 重跑直接再执行 `deployment/run.sh`。
- **运行态**: pid/lock/exitcode/日志只在实际执行时产生，完成后不作持久研究产物。

## 4 回收 (训练完拉回本地)

```
rounds/r2/results/stage2_tree_subset/formal_weekly_r2_faithful_factor.parquet   # 终端因子 (5 seed 等权)
rounds/r2/results/stage1_serving/weekly_r2_faithful/{year}/seed_{s}_score.parquet
rounds/r2/results/stage1_serving/weekly_r2_faithful/{year}/seed_{s}_weak.npz    # 16α+16risk (r5 树聚合备用)
rounds/r2/checkpoints/stage1/weekly_r2_faithful/                                # 40 个 .pt (md5 校验)
```

本地判定: `exploration/backtest_r1.py` targets 加 `"r2_faithful"` 行 → seq150 基线 / r2 / v3 三方月度+周度 G20 对比 (GROSS 口径注明)。

## 5 口径速查 (与 r1 的全部差异 = ABCM_SERVER_DIFF §2; 摘要)

| 维度 | r2 忠实口径 |
|---|---|
| 输入 | (N,30,6,5) 块图像; [high,open,low,close,vwap4,turnover]; 价格÷窗口末日后复权 close |
| vwap / turnover | (O+H+L+C)/4 后复权 / 成交额÷流通市值 |
| scaler | per-position (150,6) **均值中心 MeanAD**±7.5 winsorize + zscore, anchor <2017, 完整窗过滤 |
| 模型 | 块级 ResNet (无BN/ELU/valid/k335/kaiming) → biGRU(64×2) out[:,-1] 128 直连 → 16α (FC+截面zscore) + 16risk (risk空间 ASTGNN+截面zscore); GRU 正交 init / 头 xavier 零偏 |
| 损失 | MSE(zscore(rank_cdf10)) + L1 相对残差 R²(zscore(rank_cdf20)) + 0.5·orth(全32含对角) |
| 早停 | val 平均 **L2 平方形 R² on raw fwd20**; patience 20 无 warmup; val=Y−1 裁尾 12 |
| 训练 | 10 年窗 / warm-start / Adam 1e-4 / clip15 / batch=1 截面日 / 逐 epoch shuffle / **fp32** / seeds [990203,3407,1729,1447,42] |
| 样本 | 宽留存: 上市≥2日 + 窗口有效≥2日, 不剔 ST/停牌; 截面<30 跳日 |
| 唯一有意偏离 | val 早停目标越年末 9 截面置 NaN (平台前视纪律, SPEC §1 记录) |
