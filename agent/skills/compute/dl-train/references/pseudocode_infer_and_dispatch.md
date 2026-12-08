# 参考伪代码 3：无状态推理、重叠期对账、集成与安全多任务派发

> 本文件给出训练完成后的**推理交付、逐值对账、多种子集成**以及**多任务安全派发**通用模式。

---

## 1. 无状态推理加载器（只读检查点标准化统计量）

推理或日度增量延伸时，**严禁重新拟合标准化统计量**；必须加载检查点内固化的 `norm`，并且只加载「推理起点 − 回看预热窗口」之后的切片以节省显存：

```python
class InferencePack:
    def __init__(self, pack_dir: Path, ckpt_norm: dict, infer_start: str, infer_end: str,
                 seq_len: int, device: torch.device):
        meta = load_json(pack_dir / "meta.json")
        assert meta.get("complete") is True
        dates = parse_dates(meta["dates"])
        assert str(dates[-1].date()) >= infer_end, "数据包末日尚未覆盖推理截止日"

        # 仅切片 [infer_start - seq_len, end]，极大减少推理显存占用
        first_infer_idx = int(dates.searchsorted(infer_start))
        slice_begin = max(0, first_infer_idx - seq_len)
        self.dates = dates[slice_begin:]
        self.symbols = meta["symbols"]

        host = np.load(pack_dir / "feat.npy", mmap_mode="r")
        self.feat = torch.from_numpy(np.ascontiguousarray(host[slice_begin:], dtype=np.float32)).to(device)

        # 直接套用训练检查点内固化的中位数与缩放因子，绝不重新拟合
        med = torch.tensor(ckpt_norm["feature_median"], dtype=torch.float32, device=device)
        scale = torch.tensor(ckpt_norm["feature_scale"], dtype=torch.float32, device=device)
        assert med.shape[0] == self.feat.shape[-1], "特征维度与检查点不匹配"
        apply_robust_norm_inplace(self.feat, med, scale, clip=ckpt_norm.get("clip", 3.0))
```

---

## 2. 推理落盘、重叠期逐值对账与后置完成标志

核心兜底规则：**先原子写预测数据，再与历史基准做重叠期逐值对账，全部通过后最后写带输入输出哈希的 `.json` 完成标志**。任何上游调度器判断任务是否完成，只认最终 `.json` 标志与产物哈希。

```python
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

@torch.no_grad()
def predict_frame(model: nn.Module, pack, split: str = "test") -> pd.DataFrame:
    model.eval()
    frames = []
    for i in range(len(pack.idx_dev[split])):
        d, s, x, _ = pack.batch(split, i)
        preds = model(x)
        frames.append(pd.DataFrame({
            "date": pack.dates[d],
            "symbol": [pack.symbols[j] for j in s.cpu().numpy()],
            "pred": preds.float().cpu().numpy(),
        }))
    return pd.concat(frames, ignore_index=True)

def verify_overlap(old_pred_path: Path, new_df: pd.DataFrame,
                   repaired_dates: set[pd.Timestamp] = frozenset(),
                   atol: float = 1e-5) -> dict:
    """
    当数据向后延伸或迁移推理环境时，验证新预测在历史重叠区间与旧预测逐值一致。
    若上游某日做过历史缺失修复，将其显式单列记录，其余日期键必须 100% 吻合。
    """
    old = pd.read_parquet(old_pred_path).set_index(["date", "symbol"]).sort_index()
    overlap_end = old.index.get_level_values("date").max()
    sub = new_df[(new_df["date"] <= overlap_end) & (~new_df["date"].isin(repaired_dates))]
    got = sub.set_index(["date", "symbol"]).sort_index()

    assert old.index.is_unique and got.index.equals(old.index), "重叠期 (date, symbol) 键集合不一致"
    assert np.isfinite(got["pred"].to_numpy()).all(), "新预测包含 NaN 或 Inf"
    delta = np.abs(old["pred"].to_numpy() - got["pred"].to_numpy())
    max_diff = float(delta.max())
    assert max_diff <= atol, f"重叠期逐值对账失败: 最大绝对误差 {max_diff:.2e} > {atol}"
    return {
        "overlap_rows": len(old),
        "max_abs_diff": max_diff,
        "repaired_dates_excluded": sorted(str(d.date()) for d in repaired_dates if d <= overlap_end),
    }

def commit_prediction(pred_df: pd.DataFrame, out_parquet: Path,
                      input_hashes: dict[str, str], overlap_report: dict | None) -> None:
    """顺序不可颠倒：数据文件先原子落盘 → 计算输出哈希 → 最后写完成标志 JSON。"""
    tmp = out_parquet.with_name(f".{out_parquet.name}.{os.getpid()}.tmp")
    pred_df.to_parquet(tmp, index=False)
    os.replace(tmp, out_parquet)

    marker = out_parquet.with_suffix(".json")
    atomic_json_save({
        "status": "complete",
        "rows": len(pred_df),
        "start_date": str(pred_df["date"].min().date()),
        "end_date": str(pred_df["date"].max().date()),
        "inputs_sha256": input_hashes,
        "output_sha256": sha256_file(out_parquet),
        "overlap_audit": overlap_report,
    }, marker)
```

---

## 3. 多种子 / 多频率截面秩集成

深度学习受随机初始化影响，单种子波动大；标准做法是固定多组随机种子独立训练，**先在每个交易日内部做截面百分位秩，再等权平均**（屏蔽不同种子或不同频率模型间的量纲与偏度差异）：

```python
def rank_ensemble(pred_files: list[Path], out_parquet: Path) -> pd.DataFrame:
    parts = []
    for k, path in enumerate(pred_files):
        df = pd.read_parquet(path)
        assert not df.duplicated(["date", "symbol"]).any()
        df["r"] = df.groupby("date")["pred"].rank(pct=True)
        parts.append(df.set_index(["date", "symbol"])[["r"]].rename(columns={"r": f"m{k}"}))

    merged = pd.concat(parts, axis=1, join="inner")
    merged["pred"] = merged.mean(axis=1)
    result = merged[["pred"]].reset_index()

    tmp = out_parquet.with_name(f".{out_parquet.name}.{os.getpid()}.tmp")
    result.to_parquet(tmp, index=False)
    os.replace(tmp, out_parquet)
    return result
```

---

## 4. 多任务安全派发模板（适配平台调度与独占多卡机）

> **边界说明**：在多人共享的 GPU 集群上，**卡位分配权归平台中心调度队列**，严禁个人脚本绕过平台队列自行抢卡；本模板仅用于「**在平台分配给你的 `CUDA_VISIBLE_DEVICES` 内部**」或「**个人独占的多卡节点**」中安全串行/并发跑完多个 `(年份, 种子)` 子任务。

核心防护机制：
1. **文件锁防重复派发**：每个子任务持独立 `flock` 锁文件，且重启时以“正式产物三件套（预测 parquet + 完成标志 json + 检查点 pt）齐全”为准跳过已完成任务；
2. **显存预留先扣减**：派发时立即从目标卡可用显存里减去本任务实测稳定预留量，不等 `nvidia-smi` 延迟上报；
3. **每轮最多启动 1 个新任务**：错开多进程同时初始化上卡的显存与 IO 峰值；
4. **优雅退场不杀子进程**：调度器收到终止信号后只停止派发新任务、等待在跑子进程自然结束。

```python
def select_gpus(task_gpus: int, reserve_mib: int, free_mib: dict[int, int],
                running_tasks: list[dict], max_procs_per_gpu: int = 2) -> list[int]:
    """
    在可见卡池中选出空闲显存最多的卡：
    - 多卡任务必须独占整卡（不与任何已有任务共享）；
    - 单卡任务最多允许 max_procs_per_gpu 个进程拼卡，且必须扣除在跑任务的预留量。
    """
    candidates = []
    for gpu_id, reported_free in free_mib.items():
        occupants = [r for r in running_tasks if gpu_id in r["gpus"]]
        if task_gpus > 1 and occupants:
            continue
        if len(occupants) >= max_procs_per_gpu or any(len(r["gpus"]) > 1 for r in occupants):
            continue
        effective_free = reported_free - sum(r["reserve_mib"] for r in occupants)
        if effective_free >= reserve_mib + 1024:  # 额外留 1 GiB 缓冲
            candidates.append((effective_free, gpu_id))

    picked = [g for _, g in sorted(candidates, reverse=True)[:task_gpus]]
    return sorted(picked) if len(picked) == task_gpus else []

def dispatch_loop(task_list: list[dict], lock_dir: Path, poll_sec: int = 30) -> None:
    """
    主循环核心原则：
    - 按产物完整度跳过已完成任务；
    - 每次轮询最多拉起 1 个新子进程（start_new_session=True 脱离终端会话）；
    - 子进程必设 OMP_NUM_THREADS=2~8 与 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True；
    - 捕获 SIGTERM/SIGINT 时仅置 stopping=True，不强杀已运行的子进程。
    """
    stopping = False
    running = {}
    while not stopping or running:
        reap_finished(running)
        if not stopping:
            free_mib = query_visible_gpus_free_mib()
            for task in pending_tasks(task_list, running):
                if is_artifact_complete(task):
                    continue
                selected = select_gpus(task["gpus"], task["reserve_mib"], free_mib, list(running.values()))
                if not selected:
                    continue
                lock_fh = try_flock_nonblocking(lock_dir / f"{task['id']}.lock")
                if lock_fh is None:
                    continue
                env = build_safe_env(cuda_visible=",".join(map(str, selected)), omp_threads=4)
                proc = spawn_detached(task["cmd"], env=env, log_path=task["log_path"], inherit_fd=lock_fh)
                running[task["id"]] = {"proc": proc, "gpus": selected, "reserve_mib": task["reserve_mib"], "lock": lock_fh}
                break  # 每个检查周期最多起 1 个任务，错开上卡峰值
        time.sleep(poll_sec)
```
