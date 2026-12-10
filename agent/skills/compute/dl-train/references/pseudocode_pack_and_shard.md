# 参考伪代码 1：离线数据包、单卡常驻与超大特征多卡分片

> 本文件提供**项目无关**的通用设计模板。编写具体模型的 `train_*.py` 时，按需裁剪字段与张量维度即可，核心不变式（零主机往返取样、逐列稳健标准化、分片前显存预检）请保持完整。

---

## 1. 离线特征与标签包契约（磁盘布局）

训练前离线生成固定轴数组，训练器只读包、不在训练循环里查表或做 pandas 拼接：

```text
<pack_dir>/
├── meta.json           # dates (长度 D), symbols (长度 S), feature_names (长度 F),
│                       # label_horizons (长度 H), universe_matrix, universe_rules
│                       # (exclude_suspended/exclude_st/min_listing_days_calendar>=365/label_masked_to_member),
│                       # build_time, source_hashes, complete: true
├── feat.npy            # float32, shape = [D, S, F]（原始特征，未做训练期标准化）
├── labels.npy          # float32, shape = [D, S, H]（原始未来收益；~member 格强制为 NaN）
├── member.npy          # bool,    shape = [D, S]（标准股票池掩码：非停牌 & 非ST & 上市满365自然日，由独立 universe matrix 注入）
├── first_idx.npy       # int32,   shape = [S]（每只标的首次出现有效行情的日期下标）
└── [可选] bars/        # 日内高频或固定步长 K 线扩展包（例如每日 B 根）
    ├── meta.json       # 须与主包 dates / symbols 逐项完全一致；含 bars_per_day=B, step_days
    ├── feat_bars.npy   # float32, shape = [D * B, S, F_bar]
    └── first_idx_bar.npy # int32, shape = [S]
```

---

## 2. 逐列稳健标准化（防显存爆炸）

对全市场多年样本（上千万行）直接做 `feat[mask]` 整块提取再求中位数，峰值显存可达数十 GB；改按特征列逐列计算，数值结果逐位等价，峰值显存降至数十 MB：

```python
EPS = 1e-6

def robust_stats_1d(col_values: Tensor) -> tuple[Tensor, Tensor]:
    """col_values: shape [N_valid]，可含 NaN。返回 (中位数, 1.4826 * (MAD + EPS))。"""
    med = torch.nanmedian(col_values)
    mad = torch.nanmedian((col_values - med).abs())
    return med, (mad + EPS) * 1.4826

def fit_robust_stats_columnwise(feat: Tensor, fit_mask: Tensor) -> tuple[Tensor, Tensor]:
    """
    feat:     [T_total, S, F]（已在 GPU）
    fit_mask: [T_total, S] bool（仅限训练段且满足成员掩码）
    """
    n_feat = feat.shape[-1]
    med = torch.empty(n_feat, device=feat.device, dtype=feat.dtype)
    scale = torch.empty_like(med)
    for f in range(n_feat):
        m, s = robust_stats_1d(feat[:, :, f][fit_mask])
        med[f], scale[f] = m, s
    return med, scale

def apply_robust_norm_inplace(feat: Tensor, med: Tensor, scale: Tensor,
                              clip: float = 3.0, chunk_rows: int = 256) -> None:
    """分块原地标准化，避免整张大张量产生双份显存副本。"""
    for lo in range(0, feat.shape[0], chunk_rows):
        hi = min(lo + chunk_rows, feat.shape[0])
        block = ((feat[lo:hi] - med) / scale).clamp_(-clip, clip)
        feat[lo:hi] = torch.nan_to_num(block, nan=0.0)
```

---

## 3. 单卡全常驻数据加载器（`GpuDatasetPack`）

适用于整个特征与标签立方体可放入单张 GPU 显存（扣去模型、激活与优化器余量后）的场景：

```python
class GpuDatasetPack:
    """
    目标：初始化时一次性上卡；训练与验证循环内只做 GPU 张量索引，零 CPU/GPU 搬运。
    """
    def __init__(self, pack_dir: Path, seq_len: int, split_cfg: dict, device: torch.device):
        meta = load_json(pack_dir / "meta.json")
        assert meta.get("complete") is True, "离线数据包未完整落盘"
        # 标准股票池硬门禁：停牌 + ST + 上市满 365 自然日 + 标签按成员掩码隔离
        ur = meta.get("universe_rules", {})
        assert int(ur.get("min_listing_days_calendar", 0)) >= 365, f"未满足上市满365自然日约束: {ur}"
        assert ur.get("exclude_st") is True and ur.get("exclude_suspended") is True, f"缺少停牌/ST约束: {ur}"
        assert ur.get("label_masked_to_member") is True, f"标签未按标准股票池掩码隔离: {ur}"
        self.dates = parse_dates(meta["dates"])
        self.symbols = meta["symbols"]
        self.seq_len = seq_len
        self.device = device

        # 1. 只读内存映射读取磁盘数组
        feat_host = np.load(pack_dir / "feat.npy", mmap_mode="r")
        labels_host = np.load(pack_dir / "labels.npy")
        member = np.load(pack_dir / "member.npy")
        first_idx = np.load(pack_dir / "first_idx.npy")
        assert not np.isfinite(labels_host[~member]).any(), "非标准股票池格内存在有限标签值"

        # 2. 统一样本准入规则（训练与推理必须复用同一规则）
        #    有效历史 + 足够回看窗口 + 当日成员；训练/验证段额外剔除标签缺失样本
        D = len(self.dates)
        day_axis = np.arange(D)[:, None]
        base_valid = member & (day_axis >= first_idx[None, :]) & (day_axis >= seq_len - 1)
        label_valid = ~np.isnan(labels_host).any(axis=-1)

        # 3. 切分 train / valid / test，并仅在训练与验证段构造截面排序标签；测试段保留原始收益
        ranked_labels = np.full_like(labels_host, np.nan)
        self.idx_dev = {}
        for split in ("train", "valid", "test"):
            day_mask = build_date_mask(self.dates, split_cfg[split])
            pairs = []
            for d in np.flatnonzero(day_mask):
                sel = base_valid[d] & (label_valid[d] if split != "test" else True)
                s_idx = np.flatnonzero(sel)
                if len(s_idx) < split_cfg.get("min_cross_section", 2):
                    continue
                if split != "test":
                    # 截面百分位秩缩放至近单位方差，防止异常收益主导梯度
                    pct = cross_section_rank_pct(labels_host[d, s_idx])
                    ranked_labels[d, s_idx] = ((pct - 0.5) * 3.46).astype(np.float32)
                pairs.append((int(d), torch.as_tensor(s_idx, dtype=torch.long, device=device)))
            self.idx_dev[split] = pairs

        # 4. 整包一次性上卡
        self.feat = torch.from_numpy(np.ascontiguousarray(feat_host, dtype=np.float32)).to(device)
        self.labels_train = torch.from_numpy(ranked_labels).to(device)
        self.labels_raw = torch.from_numpy(labels_host.astype(np.float32)).to(device)
        self.first_idx = torch.as_tensor(first_idx, dtype=torch.long, device=device)
        self.steps = torch.arange(-seq_len + 1, 1, dtype=torch.long, device=device)

        # 5. 仅在训练期拟合标准化统计量，随后全段原地应用；统计量保存进 norm 供检查点落盘
        fit_mask = build_train_fit_mask(self.dates, base_valid, split_cfg["train"])
        med, scale = fit_robust_stats_columnwise(self.feat, torch.as_tensor(fit_mask, device=device))
        apply_robust_norm_inplace(self.feat, med, scale)
        self.norm = {
            "feature_median": med.cpu().tolist(),
            "feature_scale": scale.cpu().tolist(),
            "clip": 3.0,
        }

    def batch(self, split: str, i: int):
        """返回一个交易日的全截面窗口张量：x [N, seq_len, F], y [N, H]。全程在 GPU 执行。"""
        d, s = self.idx_dev[split][i]
        # 若标的上市天数不足 seq_len，用其首个有效交易日特征向前补齐，避免越界或串到其他标的
        didx = torch.maximum(d + self.steps[None, :], self.first_idx[s][:, None])
        x = self.feat[didx, s[:, None]]
        y = (self.labels_train if split != "test" else self.labels_raw)[d, s]
        return d, s, x, y
```

---

## 4. 超大特征多卡时间分片显存池（`TimeShardedFeatureStore`）

**适用场景**：
- 特征立方体（如全市场日内高频 `float32` 特征）超过单张 GPU 显存上限（例如 120+ GiB > 72 GiB）；
- 同时模型为**全截面联合建模**（截面内股票互相做注意力/图卷积），不能按股票拆批做数据并行（DDP）；
- 策略要求保持 `float32` 精度、完整样本与完整回看窗口，不靠降精度/截样本换显存。

**核心架构**：「**1 张主卡算模型 + N 张卡按不重叠时间行拼显存仓库**」。初始化分块上卡，训练时只把当前交易日所需窗口搬到主卡。

```python
def validate_shard_devices(device_names: list[str], model_device: torch.device) -> tuple[torch.device, ...]:
    """强校验分片卡清单：必须全部是互不重复的可见 CUDA 卡，且必须包含模型主卡。"""
    assert device_names, "分片设备列表不能为空"
    devices = tuple(torch.device(name) for name in device_names)
    assert model_device.type == "cuda" and all(d.type == "cuda" for d in devices)
    assert len(set(devices)) == len(devices), "分片卡不能重复"
    assert model_device in devices, "分片卡清单必须包含模型主卡"
    assert all(d.index < torch.cuda.device_count() for d in devices), "设备编号超出可见范围"
    return devices


class TimeShardedFeatureStore:
    """
    将 [T_total, S, F] 超大 float32 特征按不重叠时间区间 [lo, hi) 均分常驻多张 GPU。
    """
    def __init__(self, host_mmap: np.ndarray, fit_mask: Tensor,
                 devices: tuple[torch.device, ...], model_device: torch.device,
                 window_len: int, main_reserve_gib: float = 8.0, worker_reserve_gib: float = 1.0):
        total_rows, n_stocks, self.n_feat = host_mmap.shape
        n_dev = len(devices)
        self.model_device = model_device

        # 1. 按时间行均匀切分不重叠边界
        bounds = [(total_rows * j // n_dev, total_rows * (j + 1) // n_dev) for j in range(n_dev)]
        counts = [int(fit_mask[lo:hi].sum()) for lo, hi in bounds]
        total_fit = sum(counts)

        # 2. 上卡前逐卡显存容量预检（容量不足立刻明确报错，避免中途 OOM）
        batch_bytes = n_stocks * window_len * self.n_feat * 4
        for dev, (lo, hi), cnt in zip(devices, bounds, counts):
            resident_bytes = (hi - lo) * n_stocks * self.n_feat * 4
            workspace_bytes = max(
                48 * total_fit if dev == model_device else 32 * cnt,
                (3 if dev == model_device else 1) * batch_bytes,
            )
            reserve_bytes = int((main_reserve_gib if dev == model_device else worker_reserve_gib) * (1024 ** 3))
            need = resident_bytes + (hi - lo) * n_stocks + workspace_bytes + reserve_bytes
            free, _ = torch.cuda.mem_get_info(dev)
            if need > free:
                raise RuntimeError(
                    f"分片卡 {dev} 显存不足: 常驻需 {resident_bytes/1024**3:.2f} GiB, "
                    f"含工作区与余量共需 {need/1024**3:.2f} GiB, 当前仅剩 {free/1024**3:.2f} GiB; "
                    f"请增加分片卡数或释放占用"
                )

        # 3. 分块从 mmap 搬运上卡（主机内存中至多只留 256 行临时副本，不爆主机 RAM）
        self.shards = []
        shard_masks = []
        for dev, (lo, hi) in zip(devices, bounds):
            buf = torch.empty((hi - lo, n_stocks, self.n_feat), dtype=torch.float32, device=dev)
            for i in range(lo, hi, 256):
                end = min(i + 256, hi)
                buf[i - lo:end - lo].copy_(torch.from_numpy(np.array(host_mmap[i:end], dtype=np.float32)))
            self.shards.append((lo, hi, buf))
            shard_masks.append(fit_mask[lo:hi].to(dev))

        # 4. 逐列汇总至主卡计算全局一致的稳健统计量，再广播回各分片原地标准化
        med = torch.empty(self.n_feat, dtype=torch.float32, device=model_device)
        scale = torch.empty_like(med)
        col_buf = torch.empty(total_fit, dtype=torch.float32, device=model_device)
        for f in range(self.n_feat):
            pos = 0
            for (_, _, buf), smask, cnt in zip(self.shards, shard_masks, counts):
                col_buf[pos:pos + cnt].copy_(buf[:, :, f][smask])
                pos += cnt
            med[f], scale[f] = robust_stats_1d(col_buf)
        del col_buf, shard_masks

        for _, _, buf in self.shards:
            m_dev, s_dev = med.to(buf.device), scale.to(buf.device)
            apply_robust_norm_inplace(buf, m_dev, s_dev)
        self.med, self.scale = med, scale

    def gather(self, time_idx: Tensor, stock_idx: Tensor) -> Tensor:
        """
        time_idx:  [N_stocks, W]（目标时间行下标，已做首行补齐）
        stock_idx: [N_stocks]
        返回：在 model_device 上的 [N_stocks, W, F] 完整窗口张量。
        """
        flat = time_idx.reshape(-1)
        out = torch.empty((flat.numel(), self.n_feat), dtype=torch.float32, device=self.model_device)
        window_w = time_idx.shape[1]
        filled = 0
        for lo, hi, buf in self.shards:
            pos = ((flat >= lo) & (flat < hi)).nonzero(as_tuple=True)[0]
            if not pos.numel():
                continue
            row = (flat[pos] - lo).to(buf.device)
            col = stock_idx[torch.div(pos, window_w, rounding_mode="floor")].to(buf.device)
            out.index_copy_(0, pos, buf[row, col].to(self.model_device))
            filled += pos.numel()
        if filled != flat.numel():
            raise IndexError("时间窗口索引超出分片范围，请检查边界与首行索引")
        return out.view(*time_idx.shape, self.n_feat)
```

> **选型权衡提醒**：时间分片让非主卡仅充当高速显存仓库（副卡算力利用率通常只有 0%–10%）。在多人共享集群中，若单节点拥有大主机内存（如 512 GB–1 TB+）且模型单步计算耗时大于 PCIe 搬运耗时，可先对比测试「**主机锁页内存（`pin_memory=True`）+ 独立 CUDA Stream 异步预取下一交易日窗口**」方案：若拷贝耗时可被计算完全掩盖，单卡即可跑完原本需 3 卡的任务，集群吞吐提升数倍。
