# Feature 深度学习离线张量包契约与防泄露规范

> 本参考文档随 `feature` skill 一并分发，提炼自深度学习量化训练工程实践，不依赖任何外部项目文档。

---

## 1. 离线特征打包与模型训练彻底解耦

将「查数、特征计算、跨源对齐」与「GPU/CPU 模型训练」完全分离：离线阶段一次性输出固定轴标准特征包，训练器只做只读加载，不在训练循环内查库或拼表。

### 支持的双落盘形态

| 形态 | 适用场景 | 目录结构 |
|---|---|---|
| **列式特征面板 (`parquet_panel`)** | 树模型（LightGBM/XGBoost/CatBoost）、线性/截面因子研究 | `data.parquet`（宽表 `date × symbol` 或 `MultiIndex(date, symbol) × features`，Footer 内嵌 `b"matrix_manifest"`）+ `_manifest.json` + `README.md` |
| **离线张量包 (`numpy_tensor_pack`)** | PyTorch 深度学习（时序 / 截面 / 图神经网络） | 连续 `float32` `.npy` 数组（如 `X.npy` 形状 `[T, N, F]`、可选 `y.npy` / `valid_mask.npy`）+ `dates.npy` + Wind `symbols.npy` + `feature_names.json` + `_manifest.json` + `README.md` |

---

## 2. 最大化适用性原则与动态 Pool 掩码叠加

1. **默认全市场全历史构建**：
   - A 股特征默认覆盖**全 A**，其他市场默认覆盖该市场全集；时间轴覆盖上游可用全历史。
   - **不要为单个股票池（如沪深 300 / 中证 500）重复拷贝打包离线特征包**。
2. **消费时动态叠加 `pool_mask`**：
   - 通过 `FeatureReader(root).load_tensor_pack(name, mmap=True, start=..., end=..., pool_mask=pool_path)` 读取时，引擎会自动按 `(dates, symbols)`（统一 Wind 代码风格）对齐生成 `(T, N)` 布尔 `pack.pool_mask`。
   - 训练与推理均通过同一份 `pool_mask` 控制当日样本准入、损失计算与截面标准化集合，保持训练/推理/回测三端口径 100% 一致。
3. **允许特例收窄的唯一边界**：
   - 仅当特征值**强依赖特定截面域**（如域内行业市值中性化、域内截面图邻接边权），或全市场高频 3D 张量体量过大（如 > 50 GB）时，允许按子域落盘；此时必须在 `FeatureContract` 中**同时声明 `constraints` 与 `narrowed_reason`**（未写理由将被代码硬门拦截）。

---

## 3. 数值精度、复权与防未来泄露红线

1. **默认 `float32` 保精度**：量化截面收益与特征信号量级较小，离线张量默认存顺序连续 `float32`；不通过降精度（fp16/bf16）压缩特征包。
2. **严禁存前复权（`adj_mode="forward"`）**：前复权价格随未来分红派息持续漂移，破坏历史可复现性；价格派生特征必须基于**稳定后复权（`backward`）**或**名义价 + 独立复权因子**。
3. **严禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）**：缺失值统一保留 `NaN`（或配显式有效掩码），将缺失填补策略留给具体训练器在训练期决定。
4. **严禁在离线包内全样本拟合统计量**：
   - 离线包只保存**未做训练期标准化**的原始特征值；
   - 截面/时序标准化（如训练段中位数与 `1.4826 × MAD` 缩放、截断 `[-3, +3]`）必须在每个滚动训练窗口内**仅用训练段且满足 `pool_mask == True` 的样本逐列拟合**，并将拟合参数随模型权重持久化，推理期严禁重拟合。
5. **特征与未来标签分离**：特征严格仅依赖 T 日及以前可见信息；若配套保存标签，须显式声明标签持有期与交易执行口径（如 T+1 收盘至 T+1+H 收盘）。
6. **高频时间戳锚点明确**：分钟/高频特征必须在 `_manifest.json#contract` 明确 `calendar`、`tz`（如 `Asia/Shanghai`）与 `bar_anchor`（bar 起点 vs 终点，是否含集合竞价），避免高低频拼接错位引入前视。

---

## 4. 大张量落盘与零拷贝读取要点

- **写入端（防分布式文件系统挂死）**：在共享存储（PolarFS / NFS）上**严禁跨步随机写大 `memmap`**；须在主机内存拼装连续数组（`np.ascontiguousarray`）后通过 `save_feature()` 一次性顺序落盘。
- **读取端**：`FeatureReader.load_tensor_pack(..., mmap=True)` 默认走 `np.load(..., mmap_mode="r")` 只读内存映射，支持按时间分块搬运至单卡显存或多卡时间分片显存池。
- **落盘后必检**：核对 `_manifest.json#extra.quality` 中的 `inf_count == 0`、`all_nan_col_count == 0`、缺失率 `null_rate` 合理以及 `dates` 单调递增。
