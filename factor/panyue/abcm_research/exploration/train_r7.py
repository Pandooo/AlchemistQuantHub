#!/usr/bin/env python3
"""r7/r8/r9 三架构训练器 —— ASTGNNModel / StyleNetNeo6_Conv / StyleNetNeo2。

    python train_r7.py train --arch astgnn        --round r7 --years 2017-2026 --seeds 990203
    python train_r7.py train --arch stylenet_neo6 --round r8 ...
    python train_r7.py train --arch stylenet_neo2 --round r9 ...
    python train_r7.py infer --arch ... --round ... --years 2018-2026 --seeds ...

为什么不复用 train_r2.py: 那个文件的 RECIPE / VARIANT / ROUND_NAME 是模块级全局,
与 r2–r6 的块图像口径绑死; 三个新架构吃的是 [N,150,6] 原始序列而非 (N,30,6,5) 块图像,
损失/早停/标签也各不相同。硬塞进去要改十几处全局分支, 不如自包含。

数据来源 (三轮共用, 不重建 pack):
  · 特征/掩码/scaler/close ← r6 pack (KNN240 准入门吃原始 fwd10, 不受标签中性化影响)
  · 标签 ← derive_labels_r7.py 的 labels_raw_weekly.npz (原始口径, 非 CNE5 残差)

P14 两项工程强制 (源码三条线都没有, 属补强不属复现偏差):
  · ep 级中继: 每 epoch 末原子写 .resume.pt (model+optim+早停状态), 中断即续
  · GPU 常驻: fields/labels/scaler 一次性 to(device), per-step 全 torch 算子
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r7 as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
RESEARCH = ROOT / "factor/panyue/abcm_research"
PACK = RESEARCH / "rounds/r6/cache/pack_weekly_r6_growth_tilt.pt"
LABELS = RESEARCH / "rounds/r7/cache/labels_raw_weekly.npz"

LOOKBACK = 150          # 三条线 weekly 均为 T=150
IN_CHANNELS = 6
MIN_CROSS_SECTION = 50  # 单日可训练股票数下限
MAX_EPOCHS = 200
PATIENCE = 20
LEARNING_RATE = 1e-4
TRAIN_YEARS = 10        # 训练 10 年 + 验证 1 年 (三条线一致)


class ArchSpec:
    """每个架构的配方差异集中在这里, 训练循环本身是共用的。"""

    def __init__(self, key: str, variant: str, model_kw: dict,
                 train_label: str, eval_label: str, eval_metric: str,
                 val_tail_trim: int, grad_clip: float,
                 lambda_orth: float, lambda_reg: float, lambda_r2: float):
        self.key = key
        self.variant = variant
        self.model_kw = model_kw
        self.train_label = train_label      # 训练目标标签名
        self.eval_label = eval_label        # 早停目标标签名
        self.eval_metric = eval_metric      # rank_ic | spearman | r2_beta
        self.val_tail_trim = val_tail_trim
        self.grad_clip = grad_clip
        self.lambda_orth = lambda_orth
        self.lambda_reg = lambda_reg        # λ/γ 一致性 (StyleNet only)
        self.lambda_r2 = lambda_r2          # R² 项 (Neo6 only)


ARCHS: dict[str, ArchSpec] = {
    # r7 ASTGNN: 训练 ret_10day_neutral + 截面 z; 早停 RankIC(10日超额); 裁尾 12; clip 3
    #   损失只有 2 项 (MSE + 正交), R²/换手项在源码里被硬写成 tensor(0)
    "astgnn": ArchSpec(
        key="astgnn", variant="weekly_r7_astgnn",
        model_kw=dict(input_dim=6, num_alpha_factors=32, num_risk_factors=32,
                      rnn_hidden_dim=64, rnn_layers=2, bidirectional=True, dropout=0.1),
        train_label="y_neu", eval_label="y_ex10", eval_metric="rank_ic",
        val_tail_trim=12, grad_clip=3.0,
        lambda_orth=0.5, lambda_reg=0.0, lambda_r2=0.0),
    # r8 StyleNet Neo6_Conv: 4 项损失; 早停 −R²(20日超额 ~ [1,16 beta]); 裁尾 21; clip 3
    "stylenet_neo6": ArchSpec(
        key="stylenet_neo6", variant="weekly_r8_stylenet_neo6",
        model_kw=dict(input_dim=6, num_alpha_factors=16, hidden_dim=64, num_factors=16,
                      rnn_layers=2, bidirectional=True, resnet_out_channels=16,
                      weekly_steps=5),
        train_label="y_rank10", eval_label="y_ex20", eval_metric="r2_beta",
        val_tail_trim=21, grad_clip=3.0,
        lambda_orth=0.5, lambda_reg=0.5, lambda_r2=1.0),
    # r9 StyleNet Neo2: 3 项损失 (无 R²); 早停 −Spearman(10日超额); 裁尾 12; clip 3
    #   [推定] λ_reg=0.5 与训练标签 rank_cdf 两项源码无直证, 见 SPEC 偏差表
    "stylenet_neo2": ArchSpec(
        key="stylenet_neo2", variant="weekly_r9_stylenet_neo2",
        model_kw=dict(input_dim=6, num_alpha_factors=16, hidden_dim=64, num_factors=16,
                      rnn_layers=2, bidirectional=True),
        train_label="y_rank10", eval_label="y_ex10", eval_metric="spearman",
        val_tail_trim=12, grad_clip=3.0,
        lambda_orth=0.5, lambda_reg=0.5, lambda_r2=0.0),
}


def _log(msg: str) -> None:
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


class GpuData:
    """pack + 标签的 GPU 常驻副本 (P14)。"""

    def __init__(self, device: torch.device, spec: ArchSpec):
        _log(f"载入 pack: {PACK}")
        pack = torch.load(PACK, map_location="cpu", weights_only=False)
        self.dates = pd.DatetimeIndex(pack["dates"])
        self.symbols = np.asarray(pack["symbols"])
        self.device = device

        self.fields = torch.from_numpy(np.ascontiguousarray(
            pack["fields"], dtype=np.float32)).to(device)          # (T,N,6)
        self.close = torch.from_numpy(np.ascontiguousarray(
            pack["close_adj"], dtype=np.float32)).to(device)
        self.base_mask = torch.from_numpy(
            pack["base_train_mask"].astype(bool)).to(device)
        self.feat_mask = torch.from_numpy(
            pack["feature_eligibility"].astype(bool)).to(device)
        # scaler 原始形状 (4,150,6) 就是位置级, 序列路径直接用, 无需 reshape
        sc = torch.from_numpy(np.ascontiguousarray(pack["scaler"], dtype=np.float32))
        self.lo, self.hi = sc[0][None].to(device), sc[1][None].to(device)
        self.mean, self.std = sc[2][None].to(device), sc[3][None].to(device)

        _log(f"载入标签: {LABELS}")
        z = np.load(LABELS, allow_pickle=True)
        lab_dates = pd.to_datetime(pd.Index(z["dates"]), format="%Y%m%d")
        if not lab_dates.equals(self.dates):
            raise SystemExit("[FAIL] 标签日期轴与 pack 不一致")
        if not np.array_equal(np.asarray(z["symbols"]), self.symbols):
            raise SystemExit("[FAIL] 标签股票轴与 pack 不一致")
        self.y_train = torch.from_numpy(np.ascontiguousarray(
            z[spec.train_label], dtype=np.float32)).to(device)
        self.y_eval = torch.from_numpy(np.ascontiguousarray(
            z[spec.eval_label], dtype=np.float32)).to(device)
        _log(f"  训练标签 {spec.train_label} / 早停标签 {spec.eval_label}")

    def batch(self, t: int) -> tuple | None:
        """构造 [N,150,6] 原始序列 (非块图像) + 掩码 + 标签, 全在 GPU。"""
        if t < LOOKBACK - 1:
            return None
        win = self.fields[t - LOOKBACK + 1:t + 1]                  # (150,N,6)
        if win.shape[0] < LOOKBACK:
            return None
        wlc = self.close[t]
        # ★ 价格 5 通道 ÷ 窗口末日后复权 close; 写除法不写乘倒数
        #   (见记忆 scaler-degenerate-position-trap: float32 乘倒数半个 ULP 会造伪特征)
        x = win.permute(1, 0, 2).clone()                           # (N,150,6)
        safe = torch.where(wlc.abs() > 1e-8, wlc, torch.ones_like(wlc))
        x[:, :, :5] = x[:, :, :5] / safe[:, None, None]
        x = torch.clamp(x, self.lo, self.hi)
        x = (x - self.mean) / (self.std + 1e-8)
        x = torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
        return x, self.base_mask[t], self.feat_mask[t], self.y_train[t], self.y_eval[t]


def _cs_z(v: torch.Tensor, eps: float = 1e-8) -> torch.Tensor:
    s = v.std()
    return (v - v.mean()) / s if s > eps else v - v.mean()


def _orth_penalty(factors: torch.Tensor, coef: float) -> torch.Tensor:
    """★ 忠实照抄源码: 相关阵**含对角**、除 N 而非 N−1、系数乘在项内。

    后果是惩罚有恒定地板 ≈ coef·K/K² = coef/K, 且对角元实际是 (N−1)/N 而非严格 1
    (因为 std 用无偏而归一化除 N)。ResnetABCM 那版是扣对角后的 Frobenius 范数,
    两边日志数值口径不同, 不可直接比。
    """
    n = factors.shape[0]
    centered = factors - factors.mean(dim=0, keepdim=True)
    std = factors.std(dim=0, keepdim=True, unbiased=True) + 1e-8
    z = centered / std
    corr = torch.mm(z.transpose(0, 1), z) / n
    return coef * (corr * corr).mean()


def _r2_on_beta(all_factors: torch.Tensor, y: torch.Tensor,
                n_alpha: int, l1: bool) -> torch.Tensor:
    """R² 项: 只用 beta 列 (alpha 列不进) 对 y 做 OLS。

    train 用 L1 口径 sum|y−ŷ|/sum|y|; eval 用平方口径 1−SSE/SST。
    源码 `combined_factors = all_factors[:, 16:]` —— alpha_sum 是 dead code。
    """
    # ★ float32 而非 float64: MPS 不支持 double, 而本地冒烟必须走与云端 CUDA **同一条**
    #   代码路径 —— 若只在 MPS 上绕开, 本地验过的就不是云端要跑的那个。
    #   设计阵只有 17 列 (1 + 16 beta), 条件数有限, float32 的 pinv 足够。
    beta = all_factors[:, n_alpha:].float()
    yy = _cs_z(y.float())
    ones = torch.ones(beta.shape[0], 1, device=beta.device, dtype=torch.float32)
    design = torch.cat([ones, beta], dim=1)
    coef = torch.linalg.pinv(design) @ yy.unsqueeze(1)
    pred = (design @ coef).squeeze(1)
    if l1:
        return (yy - pred).abs().sum() / (yy.abs().sum() + 1e-8)
    return 1.0 - ((yy - pred) ** 2).sum() / ((yy ** 2).sum() + 1e-8)


def _spearman(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    ra = a.argsort().argsort().float()      # float32: 见 _r2_on_beta 的同款理由
    rb = b.argsort().argsort().float()
    ra = ra - ra.mean()
    rb = rb - rb.mean()
    denom = ra.norm() * rb.norm()
    return (ra @ rb) / denom if denom > 0 else torch.tensor(0.0, device=a.device)


def compute_loss(spec: ArchSpec, model, x, y, mask) -> torch.Tensor:
    """按架构分派训练损失。

    ★ 只把 mask 内的样本喂给模型, 不是喂全截面再筛。两个理由:
      1. **正确性**: StyleNet 的 λ = Σ(ReLU(f_λ(h))·r)/Σ(ReLU(f_λ(h))) 是截面聚合,
         标签里一个 NaN 就污染整个 λ → 损失全 NaN。冒烟时表现为 loss=0.0000
         (全被 isfinite 跳过, cnt=0) 且验证值逐 epoch 不变。
      2. **忠实度**: 原版在数据加载阶段就 `df[df[LABEL].notna()]` 过滤, 模型看到的
         截面就是当日有标签的股票 —— 模型内部的截面 zscore / softmax / 图邻接
         都应在这个集合上算, 而不是含 NaN 的全体。
    """
    xm, ym = x[mask], y[mask]
    if spec.key == "astgnn":
        af = model(xm)                                 # [n_valid, 32]
        yt = _cs_z(ym)
        # ★ 源码事实: MSE 用 32 头的**裸均值**, 不重新截面标准化 (那两行被明确注释)。
        #   后果: 32 个头各自单位方差, 取均值后方差被压到约 1/√32, 而目标是单位方差 →
        #   MSE 同时逼方向和逼幅度, 逼幅度只能靠让各头互相靠拢, 与正交惩罚正面对抗。
        #   ResnetABCM 的对应行是活的。这是两条线训练动力学的根本分歧, 不得擅自打开。
        alpha_mean = af.mean(dim=1, keepdim=True)
        mse = F.mse_loss(alpha_mean, yt.unsqueeze(1))
        return mse + _orth_penalty(af, spec.lambda_orth)

    # ── StyleNet 两代 ──
    yt = _cs_z(ym)
    alpha_pred, lam, gam, af = model(xm, ym.unsqueeze(1))
    ap = alpha_pred.squeeze(-1)
    total = F.mse_loss(ap, yt)
    if spec.lambda_reg > 0:
        total = total + spec.lambda_reg * F.mse_loss(gam.reshape(-1), lam.reshape(-1))
    total = total + _orth_penalty(af, spec.lambda_orth)
    return total


def eval_metric(spec: ArchSpec, model, x, y_eval, mask) -> float:
    """按架构分派早停指标 (越大越好)。"""
    with torch.no_grad():
        xm = x[mask]                                   # 同 compute_loss: 只喂有效截面
        if spec.key == "astgnn":
            af = model(xm)
            pred = af.mean(dim=1)
            all_factors = af
        else:
            out = model(xm)
            pred = out[0].squeeze(-1)
            all_factors = out[1]
        y = y_eval[mask]
        ok = torch.isfinite(y) & torch.isfinite(pred)
        if int(ok.sum()) < MIN_CROSS_SECTION:
            return float("nan")
        pred, y = pred[ok], y[ok]
        all_factors = all_factors[ok]
        if spec.eval_metric in ("rank_ic", "spearman"):
            return float(_spearman(pred, y))
        # r2_beta: 用 16 个 beta 列回归 20 日超额收益
        return float(_r2_on_beta(all_factors, y, spec.model_kw["num_alpha_factors"],
                                 l1=False))


def window_indices(gd: GpuData, model_year: int, spec: ArchSpec):
    """训练 [Y−11, Y−2] 十年 + 验证 Y−1 整年 (尾裁 val_tail_trim)。"""
    yrs = gd.dates.year
    tr = np.where((yrs >= model_year - TRAIN_YEARS - 1) & (yrs <= model_year - 2))[0]
    va = np.where(yrs == model_year - 1)[0]
    if len(va) > spec.val_tail_trim:
        va = va[:-spec.val_tail_trim]
    tr = tr[tr >= LOOKBACK - 1]
    va = va[va >= LOOKBACK - 1]
    return tr, va


def _ckpt_path(round_dir: Path, spec: ArchSpec, year: int, seed: int) -> Path:
    return round_dir / "checkpoints/stage1" / spec.variant / str(year) / f"seed_{seed}.pt"


def _code_sha() -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(M.__file__))}


def train_year(gd: GpuData, spec: ArchSpec, round_dir: Path, model_year: int,
               seed: int, device: torch.device, warm_from: Path | None,
               max_train_days: int = 0, max_epochs: int = MAX_EPOCHS) -> dict:
    out_path = _ckpt_path(round_dir, spec, model_year, seed)
    if out_path.exists():
        _log(f"  Y={model_year} checkpoint 已存在, 跳过")
        return {"skipped": True}
    out_path.parent.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(seed)
    np.random.seed(seed % (2 ** 31))
    random.seed(seed)
    if device.type == "cuda":
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False

    tr_idx, va_idx = window_indices(gd, model_year, spec)
    if max_train_days:
        tr_idx = tr_idx[-max_train_days:]
    _log(f"  Y={model_year} seed={seed}: train={len(tr_idx)}日 val={len(va_idx)}日 "
         f"(裁尾{spec.val_tail_trim})")

    model = M.ARCHS[spec.key](**spec.model_kw).to(device).float()
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

    start_ep, best, best_ep, patience = 1, -float("inf"), 0, 0
    resume_p = out_path.with_name(out_path.stem + ".resume.pt")
    if resume_p.exists():                                  # ★ P14 ep 级中继优先于 warm-start
        rc = torch.load(resume_p, map_location=device, weights_only=False)
        if rc.get("code_sha256") != _code_sha():
            raise SystemExit(f"resume 代码指纹漂移, 拒绝混链: {resume_p}")
        model.load_state_dict(rc["model"])
        optimizer.load_state_dict(rc["optim"])
        start_ep, best, best_ep, patience = (
            int(rc["epoch"]) + 1, float(rc["best"]), int(rc["best_epoch"]),
            int(rc["patience"]))
        _log(f"  resume ← ep{rc['epoch']} best={best:.4f}@{best_ep}")
    elif warm_from is not None and warm_from.exists():      # 跨年 warm-start
        wc = torch.load(warm_from, map_location=device, weights_only=False)
        model.load_state_dict(wc["model"])
        _log(f"  warm-start ← {warm_from.parent.name}")

    best_state = None
    for ep in range(start_ep, max_epochs + 1):
        model.train()
        order = np.random.permutation(tr_idx)               # 按日打乱, 截面内不动
        tot, cnt = 0.0, 0
        for t in order:
            b = gd.batch(int(t))
            if b is None:
                continue
            x, bm, fm, y, _ = b
            mask = bm & fm & torch.isfinite(y)
            if int(mask.sum()) < MIN_CROSS_SECTION:
                continue
            optimizer.zero_grad(set_to_none=True)
            loss = compute_loss(spec, model, x, y, mask)
            if not torch.isfinite(loss):
                continue
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), spec.grad_clip)
            optimizer.step()
            tot += float(loss.detach())
            cnt += 1

        model.eval()
        scores = []
        for t in va_idx:
            b = gd.batch(int(t))
            if b is None:
                continue
            x, bm, fm, _, ye = b
            mask = bm & fm
            if int(mask.sum()) < MIN_CROSS_SECTION:
                continue
            s = eval_metric(spec, model, x, ye, mask)
            if np.isfinite(s):
                scores.append(s)
        val = float(np.mean(scores)) if scores else float("nan")

        improved = np.isfinite(val) and val > best
        if improved:
            best, best_ep, patience = val, ep, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            patience += 1
        _log(f"  Y={model_year} s={seed} ep={ep}/{max_epochs} "
             f"loss={tot / max(cnt,1):.4f} val_{spec.eval_metric}={val:.4f} "
             f"best@{best_ep}({best:.4f}) patience={patience}")

        tmp = resume_p.with_suffix(".tmp")                   # 原子写
        torch.save({"model": model.state_dict(), "optim": optimizer.state_dict(),
                    "epoch": ep, "best": best, "best_epoch": best_ep,
                    "patience": patience, "code_sha256": _code_sha()}, tmp)
        os.replace(tmp, resume_p)

        if patience >= PATIENCE:
            _log(f"  早停于 ep{ep} (best@{best_ep})")
            break

    if best_state is None:
        best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    torch.save({"model": best_state, "manifest": {
        "arch": spec.key, "variant": spec.variant, "model_year": model_year,
        "seed": seed, "best_epoch": best_ep, "best_metric": best,
        "eval_metric": spec.eval_metric, "code_sha256": _code_sha(),
    }}, out_path)
    resume_p.unlink(missing_ok=True)
    _log(f"  ✓ Y={model_year} 完成: best {spec.eval_metric}={best:.4f}@ep{best_ep}")
    return {"best": best, "best_epoch": best_ep}


def cmd_train(args) -> int:
    spec = ARCHS[args.arch]
    device = torch.device(args.device)
    round_dir = RESEARCH / "rounds" / args.round
    a, b = (int(v) for v in args.years.split("-"))
    years = list(range(a, b + 1))
    gd = GpuData(device, spec)
    for seed in (int(s) for s in args.seeds.split(",")):
        warm = None
        for y in years:
            r = train_year(gd, spec, round_dir, y, seed, device, warm,
                           max_train_days=args.max_train_days,
                           max_epochs=args.max_epochs)
            warm = _ckpt_path(round_dir, spec, y, seed)
            if r.get("skipped"):
                continue
    return 0


def cmd_infer(args) -> int:
    spec = ARCHS[args.arch]
    device = torch.device(args.device)
    round_dir = RESEARCH / "rounds" / args.round
    a, b = (int(v) for v in args.years.split("-"))
    gd = GpuData(device, spec)
    for seed in (int(s) for s in args.seeds.split(",")):
        for year in range(a, b + 1):
            ck = _ckpt_path(round_dir, spec, year, seed)
            if not ck.exists():
                _log(f"[warn] 缺 checkpoint: {ck}")
                continue
            model = M.ARCHS[spec.key](**spec.model_kw).to(device).float()
            model.load_state_dict(torch.load(ck, map_location=device,
                                             weights_only=False)["model"])
            model.eval()
            idx = np.where(gd.dates.year == year)[0]
            idx = idx[idx >= LOOKBACK - 1]
            rows, weak_rows, used = [], [], []
            for t in idx:
                bt = gd.batch(int(t))
                if bt is None:
                    continue
                x, bm, fm, _, _ = bt
                mask = fm                                   # 推理只受特征可用性约束
                if int(mask.sum()) < MIN_CROSS_SECTION:
                    continue
                # ★ 与训练同源: 只喂有效截面, 再 scatter 回全股票轴
                #   (模型内部的截面 zscore / softmax / 图邻接都必须在同一集合上算)
                with torch.no_grad():
                    xm = x[mask]
                    if spec.key == "astgnn":
                        af = model(xm)
                        sc = af.mean(dim=1)
                        sc = (sc - sc.mean()) / (sc.std() + 1e-8)
                        weak_m = af
                    else:
                        out = model(xm)
                        sc = out[0].squeeze(-1)
                        weak_m = out[1]
                n_all = x.shape[0]
                s = np.full(n_all, np.nan, dtype=np.float32)
                mnp = mask.cpu().numpy()
                s[mnp] = sc.detach().cpu().numpy()
                w = np.full((n_all, weak_m.shape[1]), np.nan, dtype=np.float32)
                w[mnp] = weak_m.detach().cpu().numpy()
                rows.append(s)
                weak_rows.append(w)
                used.append(gd.dates[t])
            if not rows:
                _log(f"[warn] {year} 无可推理日")
                continue
            out_dir = round_dir / "results/stage1_serving" / spec.variant / str(year)
            out_dir.mkdir(parents=True, exist_ok=True)
            df = pd.DataFrame(np.vstack(rows), index=pd.DatetimeIndex(used),
                              columns=gd.symbols).astype("float32")
            df.index.name = "date"
            df.to_parquet(out_dir / f"seed_{seed}_score.parquet")
            np.savez_compressed(
                out_dir / f"seed_{seed}_weak.npz",
                weak=np.stack(weak_rows), symbols=gd.symbols,
                dates=pd.DatetimeIndex(used).strftime("%Y%m%d").to_numpy(),
                arch=spec.key, variant=spec.variant, seed=seed, year=year)
            _log(f"  ✓ {year} seed={seed}: {df.shape[0]} 日 × "
                 f"{int(df.notna().sum(axis=1).median())} 股(中位)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("train", cmd_train), ("infer", cmd_infer)):
        p = sub.add_parser(name)
        p.add_argument("--arch", required=True, choices=sorted(ARCHS))
        p.add_argument("--round", required=True)
        p.add_argument("--years", required=True)
        p.add_argument("--seeds", default="990203")
        p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
        p.add_argument("--max-train-days", type=int, default=0, help="冒烟用: 截断训练日数")
        p.add_argument("--max-epochs", type=int, default=MAX_EPOCHS)
        p.set_defaults(func=fn)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
