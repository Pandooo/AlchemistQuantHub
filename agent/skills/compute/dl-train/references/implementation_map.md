# 参考实现索引

路径相对 `factor/panyue/prism_vq_research/exploration/`。写新训练器时按这张表读对应段落, 不必通读全文。

## train_r1.py — 日线包与通用训练循环

| 内容 | 位置 |
|---|---|
| 超参数表 `HP` (序列长度、学习率、最大轮次、早停、梯度裁剪、预热比例) | `HP = dict(...)` |
| `seed_all` | 固定 Python、NumPy、PyTorch、CUDA 随机种子 |
| `atomic_torch_save` / `atomic_json` | 临时文件 + `os.replace` |
| `code_fingerprint` | 训练、模型、构建包三个文件的 SHA-256, 写进检查点 |
| `GpuPack.__init__` | 读包、成员与标签规则、训练/验证/测试分段、整包上卡 |
| `GpuPack.batch` | 显存内取窗口 `[N, T, F]` |
| `warmup_cosine_lambda` | 线性预热 + 余弦衰减 |
| `_rng_state` / `_set_rng_state` | 四种随机数状态; 恢复前 `.cpu()` |
| `fit` | 训练循环、验证、早停、每轮断点、正式检查点、删断点 |
| `predict` | 测试段预测, 返回 DataFrame |
| `if __name__ == "__main__"` 前的自测 | 合成数据、小轮次、断点续训一致性断言 |

## train_r2.py — 池与年份

| 内容 | 位置 |
|---|---|
| `domain_mask` | 月末成分表 → 每日成员掩码 |
| `_robust_stats` | 中位数与 `1.4826 × (MAD + EPS)` |
| `GpuPackR2` | 在日线包上叠加标准化统计量 |
| `run_seed` | 单个 (轮次, 年份, 种子) 任务的入口: 预测已存在则跳过, 检查点存在只预测 |
| `ensemble_year` | 五个种子截面秩后等权平均 |

## train_r4.py — 分钟线特征

| 内容 | 位置 |
|---|---|
| `load_arms` | 轮次配置 (基础配置合并各轮次覆盖项) |
| `_bar_cuda_devices` | 分片卡列表校验 |
| `_TimeShardedBars` | 按时间行分片常驻多卡、容量预检、逐列标准化、`gather` 取窗口 |
| `GpuPackR4` | 分钟线包, 复用 `train_r2.GpuPackR2` |
| `predict_e2e` | 端到端模型的预测 |
| `run_seed` | 单个任务的入口, 训练循环调用 `T1.fit` |

## 调度与启动

| 内容 | 位置 |
|---|---|
| 多卡派发规则 `choose` | `logs/runs/prism_mainmix_20261203/mix_scheduler_v2.py` |
| 按池放行的推理调度 | `logs/runs/prism_mainmix_20261203/latest_scheduler_v4.py` |
| 带重试与 MPS 的启动脚本 | `factor/panyue/prism_vq_research/rounds/r5/deployment/run_r5.sh` |
| 推理与重叠对账 | `logs/runs/prism_mainmix_20261203/infer_latest_v3.py` (`check_overlap`) |
