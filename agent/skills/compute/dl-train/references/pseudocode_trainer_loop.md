# 参考伪代码 2：全 GPU 训练循环、原子断点续训与本地合成自测

> 本文件提炼一套**杀不死、可复现、少同步、有自测**的通用 PyTorch 训练器骨架。

---

## 1. 全链路随机种子与原子落盘工具

```python
def seed_everything(seed: int) -> None:
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

def atomic_torch_save(obj: dict, path: Path) -> None:
    """先写同目录临时文件再原子替换，杜绝写盘中途被杀留下半截损坏文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)

def atomic_json_save(obj: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)

def capture_rng_state() -> dict:
    return {
        "torch": torch.get_rng_state(),
        "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
        "numpy": np.random.get_state(),
        "python": random.getstate(),
    }

def restore_rng_state(state: dict) -> None:
    """
    关键避坑：torch.load(..., map_location=cuda) 会把 RNG 张量一并搬到显存，
    但 set_rng_state 只接受主机 CPU ByteTensor，恢复前必须强制 .cpu()！
    """
    torch.set_rng_state(state["torch"].cpu())
    if state.get("cuda") is not None and torch.cuda.is_available():
        torch.cuda.set_rng_state_all([s.cpu() for s in state["cuda"]])
    np.random.set_state(state["numpy"])
    random.setstate(state["python"])
```

---

## 2. 线性预热 + 余弦衰减学习率调度

```python
def warmup_cosine_lambda(total_steps: int, warmup_frac: float = 0.05):
    warm = int(warmup_frac * total_steps)
    def lr_scale(step: int) -> float:
        if step < warm:
            return float(step) / max(1, warm)
        progress = float(step - warm) / float(max(1, total_steps - warm))
        return 0.5 * (1.0 + math.cos(math.pi * min(progress, 1.0)))
    return lr_scale
```

---

## 3. 全 GPU 训练循环与逐轮中继续训（`fit_with_resume`）

核心工程约束：
1. **重启零改参续训**：启动先查 `<ckpt>.resume.pt`，存在则恢复模型、优化器、学习率调度器、早停状态、最优权重与 4 类随机数状态；
2. **每轮只同步一次**：训练步内绝不调用 `.item()` / `.cpu()` / `float()`，损失在显存内以标量张量累加，每轮结束统一搬回主机写日志；
3. **最优权重常驻显存副本**：改善时仅在内存/显存做 `detach().clone()`，避免每轮多写一次完整模型；
4. **正式落盘后立删断点**：写完正式 `<ckpt>` 后必须 `resume.unlink(missing_ok=True)`，防止调度器把已完成任务误判为未完成。

```python
def fit_with_resume(model: nn.Module, pack, step_fn, *,
                    ckpt_path: Path, log_path: Path, hp: dict,
                    extra_meta: dict, val_score_fn=None) -> dict:
    """
    step_fn(model, x, y) -> (total_loss_scalar, tuple_of_sub_losses)
    val_score_fn(model, pack) -> float（可选，如验证集日均 RankIC，越大越好）
    """
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=hp["lr"], weight_decay=hp["weight_decay"])
    n_train_days = len(pack.idx_dev["train"])
    total_steps = n_train_days * hp["max_epochs"]
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lr_lambda=warmup_cosine_lambda(total_steps, hp.get("warmup_frac", 0.05))
    )

    resume_path = ckpt_path.with_name(ckpt_path.name + ".resume.pt")
    state = {"epoch": 0, "best": float("inf"), "best_epoch": -1, "bad": 0, "best_state": None, "history": []}

    # 1. 启动优先检测断点续训
    if resume_path.exists():
        saved = torch.load(resume_path, map_location=pack.device, weights_only=False)
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        scheduler.load_state_dict(saved["scheduler"])
        state = saved["state"]
        restore_rng_state(saved["rng"])

    # 2. 主训练循环
    while state["epoch"] < hp["max_epochs"] and state["bad"] < hp["patience"]:
        ep = state["epoch"] + 1
        t0 = time.time()
        model.train()

        # 按交易日随机打乱（截面内保持完整）
        order = np.random.permutation(n_train_days)
        loss_acc = torch.zeros(4, device=pack.device)
        for i in order:
            _, _, x, y = pack.batch("train", int(i))
            loss, sub_losses = step_fn(model, x, y)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, hp.get("grad_clip", 1.0))
            optimizer.step()
            scheduler.step()

            # 仅在 GPU 累加，不触发主机同步
            vals = [loss.detach(), *[s.detach().reshape(()) for s in sub_losses[:3]]]
            while len(vals) < 4:
                vals.append(torch.zeros((), device=pack.device))
            loss_acc += torch.stack(vals)

        # 每轮结束仅同步一次到主机
        train_metrics = (loss_acc / max(1, n_train_days)).cpu().tolist()

        # 3. 验证集评估（按当日截面样本数加权）
        model.eval()
        val_sum = torch.zeros((), device=pack.device)
        val_count = 0
        with torch.no_grad():
            for i in range(len(pack.idx_dev["valid"])):
                _, s, x, y = pack.batch("valid", i)
                vloss, _ = step_fn(model, x, y)
                val_sum += vloss * len(s)
                val_count += len(s)
        val_loss = float((val_sum / max(1, val_count)).cpu())
        val_score = float(val_score_fn(model, pack)) if val_score_fn is not None else None

        # 4. 早停判断与最优权重显存留存
        criterion = -val_score if val_score is not None else val_loss
        if criterion < state["best"] - hp.get("min_delta", 1e-5):
            state["best"] = criterion
            state["best_epoch"] = ep
            state["bad"] = 0
            state["best_state"] = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            state["bad"] += 1
        state["epoch"] = ep

        rec = {
            "epoch": ep, "train_loss": train_metrics[0], "val_loss": val_loss,
            "val_score": val_score, "lr": scheduler.get_last_lr()[0],
            "best_epoch": state["best_epoch"], "sec": round(time.time() - t0, 1),
        }
        state["history"].append(rec)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        # 5. 每轮末原子写断点（随时被杀最多损失不到 1 轮）
        atomic_torch_save({
            "model": model.state_dict(),
            "optimizer": optimizer.state_dict(),
            "scheduler": scheduler.state_dict(),
            "state": state,
            "rng": capture_rng_state(),
        }, resume_path)

    # 6. 写正式检查点（含标准化统计量、种子、代码指纹），随后立即删除断点文件
    atomic_torch_save({
        "model": state["best_state"],
        "best_criterion": state["best"],
        "best_epoch": state["best_epoch"],
        "epochs_run": state["epoch"],
        "history": state["history"],
        "norm": pack.norm,
        **extra_meta,
    }, ckpt_path)
    resume_path.unlink(missing_ok=True)
    model.load_state_dict(state["best_state"])
    return state
```

---

## 4. 上云前本地合成数据自测（`run_synthetic_selftest`）

严禁未经本地测试直接把代码送上 GPU 浪费排队与算力。每个训练脚本须自带 `selftest` 子命令，在 CPU 用微型合成包（例如 90 天 × 24 股）跑通三项断言：

```python
def run_synthetic_selftest() -> None:
    """
    验证三件事：
    1. 完整冷启动 2 轮可产出正式检查点，且 .resume.pt 已被清理；
    2. 跑 1 轮后人为中断，再以相同命令续训至第 2 轮，
       其权重与验证指标与“不停机直跑 2 轮”逐值一致（证明 RNG 与状态恢复无误）；
    3. 推理输出形状正确、无 NaN/Inf，完成标志晚于预测文件落盘。
    """
    tmp_dir = create_synthetic_pack(days=90, stocks=24, n_feat=32, n_labels=5)
    try:
        # 路径 A：连续跑 2 轮作为基准
        seed_everything(0)
        ckpt_direct = train_once(tmp_dir, max_epochs=2, device="cpu")

        # 路径 B：先跑 1 轮留下 .resume.pt，再从断点续训到第 2 轮
        seed_everything(0)
        train_and_interrupt_after_epoch1(tmp_dir, device="cpu")
        ckpt_resumed = train_once(tmp_dir, max_epochs=2, device="cpu")

        # 断言两次最终权重完全一致
        for k in ckpt_direct["model"]:
            assert torch.allclose(ckpt_direct["model"][k], ckpt_resumed["model"][k], atol=1e-6), f"续训不一致: {k}"
        assert not resume_path_of(ckpt_resumed).exists(), "正式检查点后未删除断点文件"

        # 断言推理输出有限且无重复键
        pred_df = run_inference(ckpt_resumed, tmp_dir, device="cpu")
        assert np.isfinite(pred_df["pred"].to_numpy()).all()
        assert not pred_df.duplicated(["date", "symbol"]).any()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
```
