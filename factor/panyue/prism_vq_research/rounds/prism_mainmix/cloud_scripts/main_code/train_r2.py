"""PRISM-VQ r2: 逐年滚动 + 多周期 (SPEC.4.6 / 7.5)。

模型年 Y: 训练 [起点, Y−2 年末] (剔除末尾 H 个交易日)、Y−1 早停 (剔除末尾 H 个交易日)、预测 Y 全年。
每个模型年独立冷启动; 特征与先验的稳健标准化统计量只用该模型年训练期的成分股样本拟合。

一个 `year` 任务 = 阶段一 (种子 42) → 阶段二 5 个种子 (依次) → 当年集成。`schedule` 在多张卡上并行跑任务。
依赖: torch / numpy / pandas (GPU Pod 公共环境)。训练循环、断点续训 (P14) 复用 train_r1.fit。

用法 (AQH 根目录):
    python .../train_r2.py year --config h20_l20 --variant jkp13 --year 2026 --device cuda:0
    python .../train_r2.py schedule --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 3
    python .../train_r2.py stitch
    python .../train_r2.py selftest
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as TF

sys.path.insert(0, str(Path(__file__).resolve().parent))
import train_r1 as T1  # noqa: E402
from prism_vq_model import FeatureCompressor, Stage1VQVAE, Stage2Predictor  # noqa: E402

PROJECT = Path(os.environ.get("PRISM_R2_PROJECT") or Path(__file__).resolve().parents[1])   # 覆盖仅供自测
ROUND = os.environ.get("PRISM_ROUND", "r2")       # r3 全 A 重训复用本训练器 (SPEC.4.7), 子进程继承环境变量
PACK_ROUND = os.environ.get("PRISM_PACK_ROUND", ROUND)   # 训练包所在轮次 (r3_cold 共用 r3 的包, SPEC.4.9)
#: 分域训练 (SPEC.4.10): 设了域名时, 训练包的成分掩码再与该研究域月末成分 (沿用到下一个月末) 取交集
TRAIN_DOMAIN = os.environ.get("PRISM_TRAIN_DOMAIN") or None
#: r8 延伸推断 (SPEC.4.30): 不读先验的模型 (端到端版), 测试期末端不按先验日收益的最后一天截断; 默认关, 其余轮次不变
TEST_IGNORE_PRIOR = False
DOMAINS_FILE = PROJECT / "rounds" / "r3" / "inputs" / "domains_month_end.parquet"
CONFIGS = {  # 预测周期 H, 回看窗口 L (SPEC.4.6)
    "h20_l20": (20, 20),
    "h05_l20": (5, 20),
    "h10_l20": (10, 20),
    "h20_l60": (20, 60),
}
VARIANTS = ("jkp13", "rq10", "style6")
YEARS = tuple(range(2016, 2027))
PRIOR_LAST_YEAR = {"jkp13": 2025}           # JKP 数据止于 2025-12-31
TRAIN_START = {20: "2010-02-02", 60: "2010-04-07"}   # 六风格先验完整首日, 三套统一
STAGE1_SEED, STAGE2_SEEDS = 42, (0, 1, 2, 3, 4)
LOCK_BUSY = 75
WAIT_DEP = 76                                        # 热启动来源 (上一模型年) 未完成, 调度器放回队尾
#: r3 逐年热启动 (SPEC.4.7, 用户 2026-11-30): 第 Y 年阶段一从第 Y−1 年阶段一出发, 阶段二每个种子从同种子第 Y−1 年
#: 出发再换上第 Y 年的阶段一; 训练数据仍是全扩展窗口, 优化器 / 学习率调度 / 早停每年重置; 链首年冷启动。
WARM = os.environ.get("PRISM_WARM_START") == "1"
#: SPEC.4.22 抗过拟合: 阶段二超参覆盖与早停判据 (不设时行为不变)
S2_LR = float(os.environ["PRISM_S2_LR"]) if os.environ.get("PRISM_S2_LR") else None
S2_WD = float(os.environ["PRISM_S2_WD"]) if os.environ.get("PRISM_S2_WD") else None
S2_WARMUP = float(os.environ["PRISM_S2_WARMUP"]) if os.environ.get("PRISM_S2_WARMUP") else None
S2_EARLYSTOP = os.environ.get("PRISM_S2_EARLYSTOP", "loss")
S2_DROPOUT = float(os.environ["PRISM_S2_DROPOUT"]) if os.environ.get("PRISM_S2_DROPOUT") else None
S2_FEATDROP = float(os.environ.get("PRISM_S2_FEATDROP") or 0.0)
#: SPEC.4.26 特征压缩前端 (阶段零): sup = 有监督 (2/5/10/20 日标签截面秩), ae = 去噪自编码; 不设时不压缩
COMPRESS = os.environ.get("PRISM_COMPRESS") or None
COMPRESS_DIM = int(os.environ.get("PRISM_COMPRESS_DIM") or 64)
S0_HORIZONS = (2, 5, 10, 20)        # 标签 RET_hD 的 h (labels.npy 第 h−1 列)
S0_EMBARGO = 20                     # 训练 / 验证段末尾隔离, 不小于最长标签
S0_DAYS_PER_STEP = 4
S0_LR = float(os.environ.get("PRISM_S0_LR") or 1e-3)
S0_WD = float(os.environ.get("PRISM_S0_WD") or 1e-5)
S0_DROP = float(os.environ.get("PRISM_S0_DROP") or 0.1)
#: 训练时输入因子随机遮挡比例 (ae 默认 0.2 = 去噪; sup 默认 0, 调参时可开)
S0_MASK = float(os.environ["PRISM_S0_MASK"]) if os.environ.get("PRISM_S0_MASK") else None
WARM_FIRST = int(os.environ.get("PRISM_WARM_FIRST", "2016"))
if os.environ.get("PRISM_R2_SEEDS"):                 # 以下环境变量仅供自测
    STAGE2_SEEDS = tuple(int(x) for x in os.environ["PRISM_R2_SEEDS"].split(","))
if os.environ.get("PRISM_R2_MAX_EPOCHS"):
    T1.HP["max_epochs"] = int(os.environ["PRISM_R2_MAX_EPOCHS"])
if os.environ.get("PRISM_R2_TRAIN_START"):
    TRAIN_START = {20: os.environ["PRISM_R2_TRAIN_START"], 60: os.environ["PRISM_R2_TRAIN_START"]}
EPS = 1e-12
log = T1.log


def round_dir() -> Path:
    return PROJECT / "rounds" / ROUND


def task_dir(kind: str, config: str, variant: str, year: int) -> Path:
    return round_dir() / kind / config / variant / f"Y{year}"


# ---------------------------------------------------------------------------
# 按模型年标准化的 GPU 常驻训练包
# ---------------------------------------------------------------------------
def domain_mask(name: str, dates: pd.DatetimeIndex, symbols: list[str]) -> np.ndarray:
    """研究域月末成分 → [日期, 股票] 布尔掩码: 每日取不晚于当日的最近一个月末的成分 (与 18 域回测同口径)。"""
    df = pd.read_parquet(DOMAINS_FILE, columns=["date", "symbol", "domain"])
    df = df[df["domain"] == name]
    if df.empty:
        raise ValueError(f"研究域 {name!r} 不在 {DOMAINS_FILE}")
    me = pd.crosstab(pd.to_datetime(df["date"]), df["symbol"]).gt(0).reindex(columns=symbols, fill_value=False)
    pos = me.index.searchsorted(dates, side="right") - 1
    out = np.zeros((len(dates), len(symbols)), dtype=bool)
    out[pos >= 0] = me.to_numpy()[pos[pos >= 0]]
    return out


def _robust_stats(x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Qlib RobustZScoreNorm.fit: 中位数, 1.4826·(MAD + EPS); x [N, F] 含 NaN。"""
    med = torch.nanmedian(x, dim=0).values
    mad = torch.nanmedian((x - med).abs(), dim=0).values
    return med, (mad + EPS) * 1.4826


def _robust_stats_masked(feat: torch.Tensor, mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """同 _robust_stats(feat[mask]), 逐列取样本算 (取值集合相同, 结果逐位一致);
    全 A 训练样本上千万行, 整块取出再排序要几十 GB 显存, 逐列只要几十 MB。"""
    med = torch.empty(feat.shape[2], device=feat.device, dtype=feat.dtype)
    scale = torch.empty_like(med)
    for f in range(feat.shape[2]):
        m, s = _robust_stats(feat[:, :, f][mask].unsqueeze(1))
        med[f], scale[f] = m[0], s[0]
    return med, scale


class GpuPackR2:
    """接口与 train_r1.GpuPack 一致 (idx_dev / batch / device / n_feat / n_prior), 供 train_r1.fit 复用。"""

    def __init__(self, pack_dir: Path, variant: str, H: int, L: int, year: int, device: torch.device,
                 train_start: str | None = None, stage0: tuple[Path, Path | None] | None = None,
                 train_stage0: bool = False):
        """stage0 (SPEC.4.26, 设了 PRISM_COMPRESS 时必给): (阶段零 checkpoint, 日志); train_stage0 = 缺 checkpoint 时就地训练
        (只由阶段一任务做), 否则缺失报错。"""
        meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
        self.device, self.seq_len, self.H = device, L, H
        self.dates = pd.to_datetime(meta["dates"])
        self.symbols = meta["symbols"]
        D = len(self.dates)
        n_aux = max(10, H)
        labels = np.load(pack_dir / "labels.npy")[..., :n_aux]
        member = np.load(pack_dir / "member.npy")
        if TRAIN_DOMAIN:
            member = member & domain_mask(TRAIN_DOMAIN, self.dates, self.symbols)
        first_idx = np.load(pack_dir / "first_idx.npy")
        prior_raw = np.load(pack_dir / f"prior_raw_{variant}_w{L}.npy").astype(np.float64)
        prior_last = pd.Timestamp(meta["priors"][variant]["last_daily_date"])
        start = pd.Timestamp(train_start or TRAIN_START[L])

        def seg(lo, hi, embargo):
            idx = np.nonzero((self.dates >= lo) & (self.dates <= hi))[0]
            return idx[: len(idx) - embargo] if embargo else idx

        tr = seg(start, pd.Timestamp(f"{year - 2}-12-31"), H)
        va = seg(pd.Timestamp(f"{year - 1}-01-01"), pd.Timestamp(f"{year - 1}-12-31"), H)
        last_ok = self.dates[D - 1] if TEST_IGNORE_PRIOR else self.dates[min(int(self.dates.searchsorted(prior_last, side="right")), D - 1)]
        te = seg(pd.Timestamp(f"{year}-01-01"), min(pd.Timestamp(f"{year}-12-31"), last_ok), 0)
        self.segments = {"train": (str(self.dates[tr[0]].date()), str(self.dates[tr[-1]].date())),
                         "valid": (str(self.dates[va[0]].date()), str(self.dates[va[-1]].date())),
                         "test": (str(self.dates[te[0]].date()), str(self.dates[te[-1]].date())) if len(te) else None}

        t = np.arange(D)
        base = member & (t[:, None] >= first_idx[None, :]) & (t[:, None] >= L - 1)
        full = ~np.isnan(labels).any(axis=2)
        ranked = np.full_like(labels, np.nan)
        self.day_index = {}
        for name, days in (("train", tr), ("valid", va), ("test", te)):
            rows = []
            for d in days:
                s_idx = np.nonzero(base[d] & (full[d] if name != "test" else True))[0]
                if len(s_idx) < 2:
                    continue
                if name != "test":
                    r = pd.DataFrame(labels[d, s_idx]).rank(pct=True).to_numpy()
                    ranked[d, s_idx] = ((r - 0.5) * 3.46).astype(np.float32)
                rows.append((int(d), s_idx))
            self.day_index[name] = rows

        # 先验: 训练期日期按当日成分数加权 (Qlib 行复制) 拟合稳健统计量
        fit_days = np.nonzero((self.dates >= start) & (self.dates <= pd.Timestamp(f"{year - 2}-12-31")))[0]
        w = member.sum(1)
        rows = np.repeat(fit_days, w[fit_days])
        pmed = np.nanmedian(prior_raw[rows], axis=0)
        pscale = (np.nanmedian(np.abs(prior_raw[rows] - pmed), axis=0) + EPS) * 1.4826
        prior = np.clip((prior_raw - pmed) / pscale, -3, 3)
        prior[np.isnan(prior)] = 0.0

        t0 = time.time()
        host = np.load(pack_dir / "feat_raw.npy", mmap_mode="r")
        names = meta.get("feature_names") or [f"f{i}" for i in range(host.shape[2])]
        # SPEC.4.20: 逐模型年启用特征 —— 只保留训练期内 "当日至少一只成分股有值" 的天数 ≥ 门槛的特征 (不设时全用);
        # SPEC.4.26: 可按组另设门槛 (PRISM_FEATURE_MIN_DAYS_GROUP=tl:436, 组别取训练包 meta 的 feature_group)
        min_days = int(os.environ.get("PRISM_FEATURE_MIN_DAYS") or 0)
        grp_days = {k: int(v) for k, v in (x.split(":") for x in
                                           (os.environ.get("PRISM_FEATURE_MIN_DAYS_GROUP") or "").split(",") if x)}
        keep = np.arange(host.shape[2])
        if min_days or grp_days:
            groups = meta.get("feature_group") or [""] * host.shape[2]
            assert len(groups) == host.shape[2], "feature_group 与特征数不一致"
            assert not set(grp_days) - set(groups), f"训练包没有这些组: {set(grp_days) - set(groups)}"
            need = np.array([grp_days.get(g, min_days) for g in groups])
            has_days = np.zeros(host.shape[2], dtype=np.int64)
            for i in range(0, len(tr), 64):
                dd = tr[i:i + 64]
                x = np.asarray(host[dd], dtype=np.float32)                     # [c, S, F]
                has_days += ((~np.isnan(x)) & member[dd][:, :, None]).any(axis=1).sum(axis=0)
            keep = np.nonzero(has_days >= need)[0]
            log(f"Y{year} 逐年启用特征: 训练期 {len(tr)} 日, 门槛 {min_days} 日 (分组 {grp_days}) → {len(keep)}/{host.shape[2]} 个; "
                f"未启用 {[names[j] for j in np.setdiff1d(np.arange(host.shape[2]), keep)][:40]}")
        self.features_used = [names[j] for j in keep]
        # 必须是可写副本: CPU 上 .to(device) 不复制, 下面的原地标准化会写进只读 mmap
        arr = np.array(host, dtype=np.float32) if len(keep) == host.shape[2] else np.ascontiguousarray(host[:, :, keep], dtype=np.float32)
        feat = torch.from_numpy(arr).to(device)
        del arr
        fit_mask = torch.from_numpy(member.copy()).to(device)
        fit_mask[: int(fit_days[0])] = False
        fit_mask[int(fit_days[-1]) + 1:] = False
        med, scale = _robust_stats_masked(feat, fit_mask)
        for i in range(0, D, 256):                        # 原地标准化: 截断 ±3, 缺失填 0
            blk = ((feat[i:i + 256] - med) / scale).clamp_(-3, 3)
            feat[i:i + 256] = torch.nan_to_num(blk, nan=0.0)
        self.feat = feat
        self.n_feat, self.n_prior = feat.shape[2], prior.shape[1]
        self.ranked = torch.from_numpy(ranked).to(device)
        self.raw = torch.from_numpy(labels).to(device)
        self.prior = torch.from_numpy(prior.astype(np.float32)).to(device)
        self.first_idx = torch.from_numpy(first_idx.astype(np.int64)).to(device)
        self.steps = torch.arange(-L + 1, 1, device=device)
        self.idx_dev = {k: [(d, torch.from_numpy(s).to(device)) for d, s in v] for k, v in self.day_index.items()}
        self.norm = {"feature_median": med.cpu().tolist(), "feature_scale": scale.cpu().tolist(),
                     "prior_median": pmed.tolist(), "prior_scale": pscale.tolist(), "fit_rows": int(fit_mask.sum()),
                     **({"features_used": self.features_used, "feature_min_days": min_days,
                         "feature_min_days_group": grp_days} if (min_days or grp_days) else {})}
        if COMPRESS:
            assert stage0 is not None, "PRISM_COMPRESS 需要阶段零 checkpoint 路径"
            self._stage0(pack_dir, seg(start, pd.Timestamp(f"{year - 2}-12-31"), S0_EMBARGO),
                         seg(pd.Timestamp(f"{year - 1}-01-01"), pd.Timestamp(f"{year - 1}-12-31"), S0_EMBARGO),
                         base, fit_mask, year, *stage0, train_stage0)
        log(f"Y{year} {variant} H{H} L{L}{' 域 ' + TRAIN_DOMAIN if TRAIN_DOMAIN else ''}: 训练 {self.segments['train']} ({len(tr)} 日) 验证 {self.segments['valid']} "
            f"测试 {self.segments['test']}; 标准化样本 {self.norm['fit_rows']} 行; 上卡 {time.time() - t0:.0f}s")

    def _stage0(self, pack_dir: Path, tr0: np.ndarray, va0: np.ndarray, base: np.ndarray, fit_mask: torch.Tensor,
                year: int, ckpt: Path, log_path: Path | None, train: bool) -> None:
        """SPEC.4.26 阶段零: 训练 (或载入) 特征压缩网络, 把 self.feat [D, S, F] 换成稳健标准化后的 z [D, S, d]。"""
        dev, F_in = self.feat.device, self.feat.shape[2]
        if not ckpt.exists():
            if not train:
                raise RuntimeError(f"缺阶段零 checkpoint {ckpt} (应由阶段一任务先训练)")
            self._train_stage0(pack_dir, tr0, va0, base, year, ckpt, log_path)
        st = torch.load(ckpt, map_location=dev, weights_only=False)
        assert st["mode"] == COMPRESS and st["dim"] == COMPRESS_DIM and st["features_used"] == self.features_used, \
            "阶段零 checkpoint 与当前设定 / 启用特征不一致"
        model = FeatureCompressor(F_in, COMPRESS_DIM, mode=COMPRESS, drop=st.get("drop", 0.1)).to(dev)
        model.load_state_dict(st["model"])
        model.eval()
        D, S = self.feat.shape[:2]
        z = torch.empty((D, S, COMPRESS_DIM), device=dev, dtype=torch.float32)
        with torch.no_grad():
            for i in range(0, D, 64):
                z[i:i + 64] = model.encode(self.feat[i:i + 64])
        del self.feat
        med, scale = _robust_stats_masked(z, fit_mask)
        for i in range(0, D, 256):
            z[i:i + 256] = ((z[i:i + 256] - med) / scale).clamp_(-3, 3)
        self.feat, self.n_feat = z, COMPRESS_DIM
        self.norm["stage0"] = {"mode": COMPRESS, "dim": COMPRESS_DIM, "best_epoch": st["best_epoch"],
                               "z_median": med.cpu().tolist(), "z_scale": scale.cpu().tolist()}
        log(f"Y{year} 阶段零 ({COMPRESS}, {F_in}→{COMPRESS_DIM}) 最佳第 {st['best_epoch']} 轮, 特征已替换为压缩表示")

    def _train_stage0(self, pack_dir: Path, tr0: np.ndarray, va0: np.ndarray, base: np.ndarray, year: int,
                      ckpt: Path, log_path: Path | None) -> None:
        dev, F_in = self.feat.device, self.feat.shape[2]
        lab = np.load(pack_dir / "labels.npy", mmap_mode="r")
        cols = [h - 1 for h in S0_HORIZONS]

        def days(idx):
            out = []
            for d in idx:
                s_idx = np.nonzero(base[d])[0]
                if len(s_idx) < 2:
                    continue
                y = np.asarray(lab[d][s_idx][:, cols], dtype=np.float64)
                r = pd.DataFrame(y).rank(pct=True).to_numpy()            # 缺失保持 NaN, 不参与损失
                out.append((int(d), torch.from_numpy(s_idx).to(dev),
                            torch.from_numpy(((r - 0.5) * 3.46).astype(np.float32)).to(dev)))
            return out
        tr_days, va_days = days(tr0), days(va0)

        def loss_of(model, chunk):
            x = torch.cat([self.feat[d, s] for d, s, _ in chunk])
            z, out = model(x)
            if COMPRESS == "ae":
                return TF.mse_loss(out, x)
            y = torch.cat([t for _, _, t in chunk])
            ok = ~torch.isnan(y)
            return ((out - torch.nan_to_num(y)) ** 2)[ok].mean()

        T1.seed_all(STAGE1_SEED)
        mask = S0_MASK if S0_MASK is not None else (0.2 if COMPRESS == "ae" else 0.0)
        model = FeatureCompressor(F_in, COMPRESS_DIM, mode=COMPRESS, drop=S0_DROP, mask_rate=mask).to(dev)
        opt = torch.optim.AdamW(model.parameters(), lr=S0_LR, weight_decay=S0_WD)
        state = {"epoch": 0, "best": float("inf"), "bad": 0, "best_epoch": 0, "best_state": None}
        resume = ckpt.with_name(ckpt.name + ".resume.pt")
        if resume.exists():                                       # P14: 断点续训
            r = torch.load(resume, map_location=dev, weights_only=False)
            model.load_state_dict(r["model"])
            opt.load_state_dict(r["opt"])
            state = r["state"]
            T1._set_rng_state(r["rng"])
            log(f"Y{year} 阶段零从第 {state['epoch'] + 1} 轮续训")
        while state["epoch"] < T1.HP["max_epochs"] and state["bad"] < T1.HP["patience"]:
            t0 = time.time()
            model.train()
            perm = torch.randperm(len(tr_days)).tolist()
            tot, n = 0.0, 0
            for i in range(0, len(perm), S0_DAYS_PER_STEP):
                loss = loss_of(model, [tr_days[j] for j in perm[i:i + S0_DAYS_PER_STEP]])
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), T1.HP["grad_clip"])
                opt.step()
                tot, n = tot + float(loss.detach()), n + 1
            model.eval()
            with torch.no_grad():
                vl = [float(loss_of(model, va_days[i:i + S0_DAYS_PER_STEP])) for i in range(0, len(va_days), S0_DAYS_PER_STEP)]
            val = float(np.mean(vl))
            state["epoch"] += 1
            if val < state["best"] - T1.HP["min_delta"]:
                state.update(best=val, bad=0, best_epoch=state["epoch"],
                             best_state={k: v.detach().clone() for k, v in model.state_dict().items()})
            else:
                state["bad"] += 1
            rec = {"epoch": state["epoch"], "train": tot / max(n, 1), "val": val, "sec": round(time.time() - t0, 1),
                   "best_epoch": state["best_epoch"]}
            if log_path is not None:
                with open(log_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")
            T1.atomic_torch_save({"model": model.state_dict(), "opt": opt.state_dict(), "state": state,
                                  "rng": T1._rng_state()}, resume)
        val_ic5 = None
        if COMPRESS == "sup" and state["best_state"] is not None:    # 诊断: 最佳轮 5 日标签头在验证期的日度秩 IC
            model.load_state_dict(state["best_state"])
            model.eval()
            ics = []
            with torch.no_grad():
                for d, s_, y in va_days:
                    o = model(self.feat[d, s_])[1][:, S0_HORIZONS.index(5)]
                    ok = ~torch.isnan(y[:, S0_HORIZONS.index(5)])
                    if int(ok.sum()) > 2:
                        a_, b_ = o[ok].argsort().argsort().float(), y[ok, S0_HORIZONS.index(5)].argsort().argsort().float()
                        ics.append(float(torch.corrcoef(torch.stack([a_, b_]))[0, 1]))
            val_ic5 = float(np.nanmean(ics))
        T1.atomic_torch_save({"model": state["best_state"], "best_epoch": state["best_epoch"], "best_val": state["best"],
                              "val_ic5": val_ic5,
                              "epochs": state["epoch"], "mode": COMPRESS, "dim": COMPRESS_DIM, "n_feature": F_in,
                              "features_used": self.features_used, "horizons": list(S0_HORIZONS),
                              "embargo": S0_EMBARGO, "lr": S0_LR, "wd": S0_WD, "drop": S0_DROP, "mask": mask,
                              "train_days": len(tr_days), "valid_days": len(va_days)}, ckpt)
        resume.unlink(missing_ok=True)
        log(f"Y{year} 阶段零训练完成: {state['epoch']} 轮, 最佳第 {state['best_epoch']} 轮 验证 {state['best']:.4f}"
            + (f", 验证期 5 日标签 IC {val_ic5:.4f}" if val_ic5 is not None else ""))

    def batch(self, split: str, i: int):
        d, s = self.idx_dev[split][i]
        didx = torch.maximum(d + self.steps[None, :], self.first_idx[s][:, None])
        x = self.feat[didx, s[:, None]]
        prior = self.prior[d].unsqueeze(0).expand(len(s), -1)
        lab = (self.ranked if split != "test" else self.raw)[d, s]
        return d, s, x, prior, lab


@torch.no_grad()
def predict(model, gp: GpuPackR2) -> pd.DataFrame:
    model.eval()
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, prior, lab = gp.batch("test", i)
        y, _, codes = model(x, prior)
        frames.append(pd.DataFrame({"date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
                                    "pred": y.float().cpu().numpy(), "ret": lab[:, gp.H - 1].cpu().numpy(),
                                    "code": codes.cpu().numpy()}))
    return pd.concat(frames, ignore_index=True)


@torch.no_grad()
def predict_components(model, gp: GpuPackR2) -> pd.DataFrame:
    """同 predict, 另拆出 α / 先验项 / 隐因子项 (SPEC.4.13); pred 由三项按 forward 的顺序相加。"""
    model.eval()
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, prior, lab = gp.batch("test", i)
        alpha, pp, latent, _, _ = model.components(x, prior)
        y = alpha + pp + latent if pp is not None else alpha + latent
        frames.append(pd.DataFrame({"date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
                                    "pred": y.float().cpu().numpy(), "alpha": alpha.float().cpu().numpy(),
                                    "prior": (pp if pp is not None else torch.zeros_like(alpha)).float().cpu().numpy(),
                                    "latent": latent.float().cpu().numpy(), "ret": lab[:, gp.H - 1].cpu().numpy()}))
    return pd.concat(frames, ignore_index=True)


@torch.no_grad()
def val_rank_ic(model, gp: GpuPackR2) -> float:
    """验证集日度 RankIC 均值: 预测的截面秩与验证标签 (已是截面秩) 的相关, 逐日平均 (SPEC.4.22 早停判据)。"""
    model.eval()
    ics = []
    for i in range(len(gp.idx_dev["valid"])):
        _, s, x, prior, lab = gp.batch("valid", i)
        if len(s) < 3:
            continue
        y, _, _ = model(x, prior)
        r = torch.argsort(torch.argsort(y.float())).float()
        t = lab[:, gp.H - 1].float()
        r, t = r - r.mean(), t - t.mean()
        ics.append(float((r * t).sum() / (r.norm() * t.norm() + 1e-12)))
    return float(np.mean(ics)) if ics else float("nan")


def daily_rank_ic(df: pd.DataFrame) -> pd.Series:
    def f(x):
        x = x.dropna()
        return x["pred"].rank().corr(x["ret"].rank()) if len(x) > 2 else np.nan
    return df.groupby("date")[["pred", "ret"]].apply(f).dropna()


def _dirs(config, variant, year):
    ds = [task_dir(k, config, variant, year) for k in ("checkpoints", "preds", "logs")]
    for d in ds:
        d.mkdir(parents=True, exist_ok=True)
    return ds


def _lock(path: Path):
    """同一任务只允许一个进程 (防重复调度写同一 checkpoint); 拿不到返回 None。"""
    fh = open(path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return None
    return fh


def _warm_src(kind: str, config: str, variant: str, year: int, seed: int | None = None) -> Path | None:
    """热启动来源 = 上一模型年同阶段 (阶段二同种子) 的正式 checkpoint (训练结束才写, 存在即完成); 冷启动返回 None。"""
    if not WARM or year <= WARM_FIRST:
        return None
    name = f"stage1_s{STAGE1_SEED}.pt" if kind == "s1" else f"stage2_s{seed}.pt"
    return task_dir("checkpoints", config, variant, year - 1) / name


def _deps_ready(t) -> bool:
    src = _warm_src(t[0], *t[1:4], t[4] if t[0] == "s2" else None)
    if src is not None and not src.exists():
        return False
    return t[0] == "s1" or (task_dir("checkpoints", *t[1:4]) / f"stage1_s{STAGE1_SEED}.pt").exists()


def _extra(gp, config, variant, year, H, L, warm_from: Path | None = None):
    return {"config": config, "variant": variant, "year": year, "H": H, "L": L, "segments": gp.segments,
            "warm_from": str(warm_from.relative_to(round_dir())) if warm_from else None,
            "pack_round": PACK_ROUND,
            "stage2_overrides": {"lr": S2_LR, "wd": S2_WD, "warmup": S2_WARMUP, "earlystop": S2_EARLYSTOP,
                                 **({"dropout": S2_DROPOUT} if S2_DROPOUT is not None else {}),
                                 **({"feature_dropout": S2_FEATDROP} if S2_FEATDROP else {})},
            "train_domain": TRAIN_DOMAIN,
            **({"compress": {"mode": COMPRESS, "dim": COMPRESS_DIM}} if COMPRESS else {}),
            "norm": gp.norm, "code": {k: T1._sha(Path(__file__).resolve().parent / k)
                                      for k in ("train_r2.py", "train_r1.py", "prism_vq_model.py", "build_pack.py")}}


def _atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def stage1_done(config, variant, year) -> bool:
    return (task_dir("checkpoints", config, variant, year) / f"stage1_s{STAGE1_SEED}.pt").exists() \
        or (task_dir("preds", config, variant, year) / "summary.json").exists()


def seed_done(config, variant, year, seed) -> bool:
    return (task_dir("preds", config, variant, year) / f"s{seed}.json").exists()


def run_stage1(config: str, variant: str, year: int, device: str, pack_round: str = PACK_ROUND) -> int:
    """阶段一; 预测年无样本时直接写 summary (skipped)。完成标志 = stage1 checkpoint。"""
    H, L = CONFIGS[config]
    ck, pr, lg = _dirs(config, variant, year)
    if stage1_done(config, variant, year):
        return 0
    src = _warm_src("s1", config, variant, year)
    if src is not None and not src.exists():
        log(f"{config}/{variant}/Y{year}/stage1: 热启动来源未完成 ({src.name} @Y{year - 1}), 稍后再派")
        return WAIT_DEP
    lk = _lock(lg / "stage1.lock")
    if lk is None:
        log(f"{config}/{variant}/Y{year}/stage1 已有进程在跑, 跳过")
        return LOCK_BUSY
    dev = torch.device(device)
    gp = GpuPackR2(round_dir().parent / pack_round / "cache" / "pack", variant, H, L, year, dev,
                   stage0=(ck / f"stage0_s{STAGE1_SEED}.pt", lg / "stage0.jsonl"), train_stage0=True)
    if not gp.idx_dev["test"]:
        log(f"{config}/{variant}/Y{year}: 预测年无样本 (先验或数据不覆盖), 跳过")
        T1.atomic_json({"skipped": "no test samples", "segments": gp.segments}, pr / "summary.json")
        return 0
    T1.seed_all(STAGE1_SEED)
    m1 = Stage1VQVAE(gp.n_feat, gp.n_prior, seq_len=L, initial_T=L // 4, pred_len=max(10, H)).to(dev)
    if src is not None:
        m1.load_state_dict(torch.load(src, map_location=dev, weights_only=False)["model"])
        log(f"{config}/{variant}/Y{year}/stage1: 热启动自 Y{year - 1}")
    T1.fit(m1, gp, T1.stage1_step, stage=f"{config}/{variant}/Y{year}/stage1", ckpt=ck / f"stage1_s{STAGE1_SEED}.pt",
           wd=T1.HP["stage1_wd"], schedule="cosine", log_path=lg / "stage1.jsonl",
           extra_ckpt=_extra(gp, config, variant, year, H, L, src))
    return 0


def run_stage0_only(config: str, variant: str, year: int, device: str, out: Path) -> int:
    """SPEC.4.26 调参小样: 只训阶段零, 产物落 out (不进轮次目录); 设定由 PRISM_COMPRESS / PRISM_S0_* 给出。"""
    H, L = CONFIGS[config]
    out.mkdir(parents=True, exist_ok=True)
    GpuPackR2(round_dir().parent / PACK_ROUND / "cache" / "pack", variant, H, L, year, torch.device(device),
              stage0=(out / f"stage0_s{STAGE1_SEED}.pt", out / "stage0.jsonl"), train_stage0=True)
    return 0


def run_seed(config: str, variant: str, year: int, seed: int, device: str, pack_round: str = PACK_ROUND) -> int:
    """阶段二单个种子 + 预测。完成标志 = preds/s{seed}.json (写在预测文件之后)。"""
    H, L = CONFIGS[config]
    ck, pr, lg = _dirs(config, variant, year)
    if seed_done(config, variant, year, seed):
        return 0
    s1 = ck / f"stage1_s{STAGE1_SEED}.pt"
    if not s1.exists():
        log(f"{config}/{variant}/Y{year}: 缺阶段一 checkpoint, 不能跑种子 {seed}")
        return 2
    src = _warm_src("s2", config, variant, year, seed)
    if src is not None and not src.exists():
        log(f"{config}/{variant}/Y{year}/s{seed}: 热启动来源未完成 ({src.name} @Y{year - 1}), 稍后再派")
        return WAIT_DEP
    lk = _lock(lg / f"seed{seed}.lock")
    if lk is None:
        log(f"{config}/{variant}/Y{year}/s{seed} 已有进程在跑, 跳过")
        return LOCK_BUSY
    dev = torch.device(device)
    gp = GpuPackR2(round_dir().parent / pack_round / "cache" / "pack", variant, H, L, year, dev,
                   stage0=(ck / f"stage0_s{STAGE1_SEED}.pt", None))
    T1.seed_all(seed)
    m2 = Stage2Predictor(gp.n_feat, gp.n_prior, seq_len=L, pred_len=L, feature_dropout=S2_FEATDROP,
                         **({"dropout": S2_DROPOUT} if S2_DROPOUT is not None else {})).to(dev)
    if src is not None:      # 先载入同种子上一年的阶段二, 再用当年阶段一覆盖冻结部分 (编码器 / 码本 / RevIN)
        m2.load_state_dict(torch.load(src, map_location=dev, weights_only=False)["model"])
        log(f"{config}/{variant}/Y{year}/s{seed}: 热启动自 Y{year - 1}")
    m2.load_stage1(torch.load(s1, map_location=dev, weights_only=False)["model"])
    s2 = ck / f"stage2_s{seed}.pt"
    if s2.exists():
        ckpt = torch.load(s2, map_location=dev, weights_only=False)
        m2.load_state_dict(ckpt["model"])
        best_epoch = ckpt.get("best_epoch")
    else:
        st = T1.fit(m2, gp, T1.make_stage2_step(H - 1), stage=f"{config}/{variant}/Y{year}/stage2_s{seed}", ckpt=s2,
                    wd=S2_WD if S2_WD is not None else T1.HP["stage2_wd"], schedule="warmup_cosine",
                    log_path=lg / f"stage2_s{seed}.jsonl",
                    extra_ckpt={**_extra(gp, config, variant, year, H, L, src), "seed": seed}, train_mode_modules=None,
                    lr=S2_LR, warmup_frac=S2_WARMUP, score_fn=val_rank_ic if S2_EARLYSTOP == "ic" else None)
        best_epoch = st["best_epoch"]
    df = predict(m2, gp)
    _atomic_parquet(df, pr / f"s{seed}.parquet")
    ic = daily_rank_ic(df)
    T1.atomic_json({"seed": seed, "best_epoch": best_epoch, "rank_ic": float(ic.mean()), "days": int(len(ic))},
                   pr / f"s{seed}.json")
    log(f"{config}/{variant}/Y{year}/s{seed}: RankIC {float(ic.mean()):.4f}")
    return 0


def ensemble_year(config: str, variant: str, year: int) -> bool:
    """5 个种子都完成后集成, 写 ensemble.parquet 与 summary.json (模型年完成标志)。CPU 即可。"""
    H, L = CONFIGS[config]
    pr = task_dir("preds", config, variant, year)
    if (pr / "summary.json").exists():
        return True
    if not all(seed_done(config, variant, year, s) for s in STAGE2_SEEDS):
        return False
    preds, ret = [], None
    for s in STAGE2_SEEDS:
        df = pd.read_parquet(pr / f"s{s}.parquet").set_index(["date", "symbol"])
        preds.append(df["pred"].groupby(level="date").rank(pct=True).rename(f"s{s}"))
        ret = df["ret"]
    ens = pd.concat(preds, axis=1).mean(axis=1).rename("pred").to_frame()
    ens["ret"] = ret
    ens = ens.reset_index()
    _atomic_parquet(ens, pr / "ensemble.parquet")
    ic = daily_rank_ic(ens)
    seeds = {f"s{s}": json.loads((pr / f"s{s}.json").read_text()) for s in STAGE2_SEEDS}
    T1.atomic_json({"config": config, "variant": variant, "year": year, "H": H, "L": L, "seeds": seeds,
                    "ensemble_rank_ic": float(ic.mean()),
                    "ensemble_rank_icir": float(ic.mean() / ic.std()) if len(ic) > 2 else None}, pr / "summary.json")
    log(f"{config}/{variant}/Y{year}: 集成 RankIC {float(ic.mean()):.4f} 种子 "
        f"{[round(seeds[f's{s}']['rank_ic'], 4) for s in STAGE2_SEEDS]}")
    return True


def run_year(config: str, variant: str, year: int, device: str, pack_round: str = PACK_ROUND) -> int:
    """顺序版 (一个进程跑完一个模型年); 调度器用分阶段任务。"""
    rc = run_stage1(config, variant, year, device, pack_round)
    if rc or (task_dir("preds", config, variant, year) / "summary.json").exists():
        return rc
    for s in STAGE2_SEEDS:
        rc = run_seed(config, variant, year, s, device, pack_round)
        if rc:
            return rc
    ensemble_year(config, variant, year)
    return 0


DECOMP_ITEMS = ("pred", "alpha", "prior", "latent")
DECOMP_DERIVED = {"ex_prior": ("alpha", "latent")}   # SPEC.4.14: 剔除先验项 = α + 隐因子项 (逐种子相加后再集成)
DECOMP_TOL = 1e-5


def _decomp_ensemble(pr: Path) -> pd.DataFrame:
    """由逐种子分解文件构建集成: 每一项 (含派生项) 各自截面百分位秩, 再对种子取平均 (与 ensemble_year 同法)。"""
    keys = (*DECOMP_ITEMS, *DECOMP_DERIVED)
    ranks, ret = {k: [] for k in keys}, None
    for s in STAGE2_SEEDS:
        g = pd.read_parquet(pr / f"decomp_s{s}.parquet").set_index(["date", "symbol"])
        for k, (a, b) in DECOMP_DERIVED.items():
            g[k] = g[a] + g[b]
        for k in keys:
            ranks[k].append(g[k].groupby(level="date").rank(pct=True).rename(f"s{s}"))
        ret = g["ret"]
    ens = pd.DataFrame({k: pd.concat(v, axis=1).mean(axis=1) for k, v in ranks.items()})
    ens["ret"] = ret
    return ens.reset_index()


def decompose_year(config: str, variant: str, year: int, device: str, pack_round: str = PACK_ROUND) -> int:
    """SPEC.4.13: 已存 checkpoint 重新推理, 逐种子拆出 α / 先验项 / 隐因子项, 每项各自 5 种子截面秩均值集成。
    一致性门: 重新推理的 pred 须与已落盘的 s{seed}.parquet 逐值一致 (≤ DECOMP_TOL), 否则返回 2 且不写分解。"""
    H, L = CONFIGS[config]
    ck, pr = task_dir("checkpoints", config, variant, year), task_dir("preds", config, variant, year)
    out = pr / "decomp_ensemble.parquet"
    if out.exists():
        return 0
    s1 = ck / f"stage1_s{STAGE1_SEED}.pt"
    need = [s1, *(ck / f"stage2_s{s}.pt" for s in STAGE2_SEEDS), *(pr / f"s{s}.parquet" for s in STAGE2_SEEDS),
            pr / "ensemble.parquet"]
    miss = [p.name for p in need if not p.exists()]
    if miss:
        log(f"{config}/{variant}/Y{year}: 缺 {miss}, 不能分解")
        return 3
    dev = torch.device(device)
    gp = GpuPackR2(round_dir().parent / pack_round / "cache" / "pack", variant, H, L, year, dev,
                   stage0=(ck / f"stage0_s{STAGE1_SEED}.pt", None))
    stage1 = torch.load(s1, map_location=dev, weights_only=False)["model"]
    check = {}
    for s in STAGE2_SEEDS:
        m2 = Stage2Predictor(gp.n_feat, gp.n_prior, seq_len=L, pred_len=L).to(dev)
        m2.load_stage1(stage1)                                  # 与 run_seed 已有 checkpoint 分支同一载入顺序
        m2.load_state_dict(torch.load(ck / f"stage2_s{s}.pt", map_location=dev, weights_only=False)["model"])
        df = predict_components(m2, gp)
        old = pd.read_parquet(pr / f"s{s}.parquet", columns=["date", "symbol", "pred"])
        j = df[["date", "symbol", "pred"]].merge(old, on=["date", "symbol"], how="outer", suffixes=("", "_old"),
                                                 indicator=True)
        diff = float((j["pred"] - j["pred_old"]).abs().max())
        check[f"s{s}"] = {"rows": len(df), "unmatched": int((j["_merge"] != "both").sum()), "max_abs_diff": diff,
                          "exact_share": float((j["pred"] == j["pred_old"]).mean())}
        if check[f"s{s}"]["unmatched"] or not diff <= DECOMP_TOL:
            T1.atomic_json(check, pr / "decomp_check.json")
            log(f"{config}/{variant}/Y{year}/s{s}: 重新推理与已落盘预测不一致 {check[f's{s}']}, 停止")
            return 2
        _atomic_parquet(df, pr / f"decomp_s{s}.parquet")
        del m2
    ens = _decomp_ensemble(pr)
    j = ens[["date", "symbol", "pred"]].merge(pd.read_parquet(pr / "ensemble.parquet", columns=["date", "symbol", "pred"]),
                                              on=["date", "symbol"], how="outer", suffixes=("", "_old"), indicator=True)
    check["ensemble"] = {"rows": len(ens), "unmatched": int((j["_merge"] != "both").sum()),
                         "max_abs_diff": float((j["pred"] - j["pred_old"]).abs().max())}
    T1.atomic_json(check, pr / "decomp_check.json")
    _atomic_parquet(ens, out)
    log(f"{config}/{variant}/Y{year}: 分解完成, 种子最大差 {max(v['max_abs_diff'] for k, v in check.items() if k != 'ensemble'):.2e}, "
        f"集成最大差 {check['ensemble']['max_abs_diff']:.2e}")
    return 0


# ---------------------------------------------------------------------------
# 调度: 每卡多个槽 (配合 CUDA MPS 让同卡多进程真正并行); 任务 = 阶段一 / 单个种子;
# 阶段一完成后它的 5 个种子插到队首并行; 状态全部从文件重建, 失败自动重试, 重跑即续。
# ---------------------------------------------------------------------------
def task_list(configs, variants, years):
    out = []
    for c in configs:
        for y in years:
            for v in variants:
                if y > PRIOR_LAST_YEAR.get(v, 9999):
                    continue
                out.append((c, v, y))
    return out


def _task_name(t) -> str:
    return f"{t[1]}/{t[2]}/Y{t[3]}/" + ("stage1" if t[0] == "s1" else f"s{t[4]}")


def _task_out(t) -> Path:
    return task_dir("logs", t[1], t[2], t[3]) / ("stage1.out" if t[0] == "s1" else f"seed{t[4]}.out")


def _task_done(t) -> bool:
    return stage1_done(*t[1:4]) if t[0] == "s1" else seed_done(*t[1:5])


def _lock_held(t) -> bool:
    """派任务前先探锁: 别的调度器 (含另一个 Pod; Lakebase 上 flock 跨节点生效, 实测) 在跑就不起子进程。"""
    p = task_dir("logs", t[1], t[2], t[3]) / ("stage1.lock" if t[0] == "s1" else f"seed{t[4]}.lock")
    if not p.exists():
        return False
    lk = _lock(p)
    if lk is None:
        return True
    lk.close()
    return False


def _refresh(queue: list) -> list:
    """去掉已完成任务; 别的调度器做完的阶段一换成它还没完成的种子 (那边中断时这边能接手)。"""
    out, seen = [], set(queue)
    for t in queue:
        if not _task_done(t):
            out.append(t)
        elif t[0] == "s1" and not (task_dir("preds", *t[1:4]) / "summary.json").exists():
            for s in STAGE2_SEEDS:
                u = ("s2", *t[1:4], s)
                if u not in seen and not seed_done(*t[1:4], s):
                    out.append(u)
                    seen.add(u)
    return out


def cmd_schedule(a) -> int:
    years_left = [y for y in task_list(a.configs, a.variants, a.years)
                  if not (task_dir("preds", *y) / "summary.json").exists()]
    if a.reverse:                                       # 两个 Pod 一个正序一个倒序取任务, 在中间会合
        years_left = years_left[::-1]
    queue: list[tuple] = []
    for c, v, y in years_left:
        if stage1_done(c, v, y):
            queue = [("s2", c, v, y, s) for s in STAGE2_SEEDS if not seed_done(c, v, y, s)] + queue
        else:
            queue.append(("s1", c, v, y))
    for c, v, y in years_left:                          # 种子都已完成但没集成的 (上次中断在集成前)
        ensemble_year(c, v, y)
    slots = [str(g) for _ in range(a.slots_per_gpu) for g in a.gpus]     # 交错: 先每卡一个, 任务少时不挤同一张卡
    status = round_dir() / a.status
    running: dict[int, tuple] = {}
    tries: dict[tuple, int] = {}
    idle_since: float | None = None
    done, failed = [], []
    log(f"调度: {len(years_left)} 个模型年未完成, 初始队列 {len(queue)} 个任务, "
        f"{len(slots)} 个槽 ({len(a.gpus)} 卡 × {a.slots_per_gpu}); 热启动 {'开 (链首 ' + str(WARM_FIRST) + ')' if WARM else '关'}")
    env = dict(os.environ)
    while queue or running:
        pick = None
        busy = {r[1] for r in running.values()}
        held: set = set()
        for i, g in enumerate(slots):
            if i in running:
                continue
            pick = None
            for k, t in enumerate(queue):
                if t in busy or t in held or _task_done(t) or not _deps_ready(t):
                    continue
                if _lock_held(t):                       # 别的调度器在跑; 探锁与子进程拿锁之间被抢走时子进程返回 75
                    held.add(t)
                    continue
                pick = k
                break
            if pick is None:
                break
            t = queue.pop(pick)
            out = _task_out(t)
            out.parent.mkdir(parents=True, exist_ok=True)
            fh = open(out, "a")
            dev = "cpu" if g == "cpu" else f"cuda:{g}"
            cmd = [sys.executable, __file__] + (["stage1", "--config", t[1], "--variant", t[2], "--year", str(t[3])]
                                               if t[0] == "s1" else
                                               ["seed", "--config", t[1], "--variant", t[2], "--year", str(t[3]),
                                                "--seed", str(t[4])]) + ["--device", dev]
            running[i] = (subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env), t, time.time(), fh)
            busy.add(t)
        # 队列里只剩别人在跑的任务时: 把已完成的清掉, 其余等
        queue = _refresh(queue)
        time.sleep(a.poll)
        for i in list(running):
            proc, t, t0, fh = running[i]
            if proc.poll() is None:
                continue
            fh.close()
            del running[i]
            mins = round((time.time() - t0) / 60, 1)
            if proc.returncode in (LOCK_BUSY, WAIT_DEP):
                queue.append(t)                         # 别的进程持有该任务的锁 / 热启动来源未完成, 放回队尾, 不计失败
                continue
            if proc.returncode == 0 and (_task_done(t) or t[0] == "s1"):
                done.append({"task": _task_name(t), "minutes": mins})
                c, v, y = t[1:4]
                if t[0] == "s1" and not (task_dir("preds", c, v, y) / "summary.json").exists():
                    queue = [("s2", c, v, y, s) for s in STAGE2_SEEDS if not seed_done(c, v, y, s)] + queue
                if t[0] == "s2":
                    ensemble_year(c, v, y)
                log(f"完成 {_task_name(t)} {mins} 分钟; 队列 {len(queue)} 运行 {len(running)}")
            else:
                tries[t] = tries.get(t, 0) + 1
                if tries[t] <= a.retries:
                    queue.insert(0, t)
                    log(f"失败 {_task_name(t)} rc={proc.returncode}, 第 {tries[t]} 次重试")
                else:
                    failed.append({"task": _task_name(t), "rc": proc.returncode})
                    log(f"放弃 {_task_name(t)} rc={proc.returncode} (已重试 {a.retries} 次)")
        T1.atomic_json({"host": socket.gethostname(), "queue": len(queue), "held_elsewhere": len(held),
                        "running": [_task_name(r[1]) for r in running.values()],
                        "done_count": len(done), "failed": failed, "recent_done": done[-20:],
                        "updated": time.strftime("%Y-%m-%d %H:%M:%S")}, status)
        if not running and queue and pick is None:
            idle_since = idle_since or time.time()
            if WARM and not held and time.time() - idle_since > a.dep_timeout:
                log(f"热启动依赖 {a.dep_timeout:.0f}s 未满足且无任务在跑 (上一年有任务被放弃?), 退出; 剩余 {len(queue)} 个")
                failed.extend({"task": _task_name(t), "rc": WAIT_DEP} for t in queue)
                break
            time.sleep(30)                              # 剩余任务都在别的进程里跑, 等它们
        else:
            idle_since = None
    log(f"调度结束: 完成 {len(done)}, 放弃 {len(failed)}")
    return 1 if failed else 0


def cmd_stitch(a) -> int:
    rows = []
    for c in a.configs:
        for v in a.variants:
            parts = []
            for y in a.years:
                p = task_dir("preds", c, v, y) / "ensemble.parquet"
                if p.exists():
                    parts.append(pd.read_parquet(p))
            if not parts:
                continue
            df = pd.concat(parts, ignore_index=True).sort_values(["date", "symbol"])
            out = round_dir() / "preds" / c / v / "oos_ensemble.parquet"
            df.to_parquet(out, index=False)
            ic = daily_rank_ic(df)
            by = ic.groupby(ic.index.year).mean()
            rows.append({"config": c, "variant": v, "start": str(df["date"].min().date()),
                         "end": str(df["date"].max().date()), "rank_ic": float(ic.mean()),
                         "rank_icir": float(ic.mean() / ic.std()), **{str(k): float(x) for k, x in by.items()}})
    tab = pd.DataFrame(rows)
    tab.to_csv(round_dir() / "oos_rank_ic.csv", index=False)
    print(tab.round(4).to_string(index=False))
    return 0


def _daily_rank_corr(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    def f(x):
        x = x[[a, b]].dropna()
        return x[a].rank().corr(x[b].rank()) if len(x) > 2 else np.nan
    return df.groupby("date")[[a, b]].apply(f).dropna()


def cmd_stitch_decomp(a) -> int:
    """SPEC.4.13/4.14: 拼接各模型年的分解集成 → oos_decomp_ensemble.parquet; 写分项 RankIC 与和 pred 的截面秩相关。
    --rebuild: 先用已有逐种子分解文件重建各模型年集成 (增加派生项时用, 不重新推理; 一致性记录沿用)。"""
    rows = []
    for c in a.configs:
        for v in a.variants:
            parts, checks = [], {}
            for y in a.years:
                p = task_dir("preds", c, v, y) / "decomp_ensemble.parquet"
                if a.rebuild and p.exists():
                    _atomic_parquet(_decomp_ensemble(p.parent), p)
                    log(f"{c}/{v}/Y{y}: 分解集成已重建")
                if p.exists():
                    parts.append(pd.read_parquet(p))
                    checks[y] = json.loads((p.parent / "decomp_check.json").read_text())
            if not parts:
                continue
            df = pd.concat(parts, ignore_index=True).sort_values(["date", "symbol"])
            df.to_parquet(round_dir() / "preds" / c / v / "oos_decomp_ensemble.parquet", index=False)
            seed_diff = max(x["max_abs_diff"] for ch in checks.values() for k, x in ch.items() if k != "ensemble")
            ens_diff = max(ch["ensemble"]["max_abs_diff"] for ch in checks.values())
            for k in [x for x in (*DECOMP_ITEMS, *DECOMP_DERIVED) if x in df.columns]:
                ic = _daily_rank_corr(df, k, "ret")
                rc = float(_daily_rank_corr(df, k, "pred").mean()) if k != "pred" else 1.0
                by = ic.groupby(ic.index.year).mean()
                rows.append({"config": c, "variant": v, "item": k, "years": f"{min(checks)}-{max(checks)}",
                             "rank_ic": float(ic.mean()), "rank_icir": float(ic.mean() / ic.std()),
                             "rank_corr_with_pred": rc, "seed_max_diff": seed_diff,
                             "ensemble_max_diff": ens_diff, **{str(y): float(x) for y, x in by.items()}})
    tab = pd.DataFrame(rows)
    tab.to_csv(round_dir() / "oos_decomp_rank_ic.csv", index=False)
    print(tab.round(4).to_string(index=False))
    return 0


def cmd_selftest(a) -> int:
    """CPU 合成训练包: 用真实调度器跑一个模型年 (H=20, L=60, 2 个种子, 每阶段 2 轮), 中途杀掉再续跑, 最后拼接。"""
    import signal
    import tempfile
    rng = np.random.default_rng(0)
    D, S, F, P = 900, 20, 158, 6          # 2014-01 ~ 2017-06: 够 2016 与 2017 两个模型年 (热启动链)
    tmp = Path(tempfile.mkdtemp(prefix="prism_r2_selftest_"))
    pack = tmp / "rounds" / ROUND / "cache" / "pack"
    pack.mkdir(parents=True)
    dates = pd.bdate_range("2014-01-01", periods=D)
    feat = rng.normal(5, 3, size=(D, S, F)).astype(np.float32)
    feat[rng.random((D, S, F)) < 0.02] = np.nan
    np.save(pack / "feat_raw.npy", feat)
    lab = rng.normal(0, 0.05, (D, S, 20)).astype(np.float32)
    lab[-25:] = np.nan
    np.save(pack / "labels.npy", lab)
    np.save(pack / "member.npy", rng.random((D, S)) > 0.2)
    np.save(pack / "first_idx.npy", np.r_[np.zeros(S - 1), [100]].astype(np.int32))
    for w in (20, 60):
        np.save(pack / f"prior_raw_style6_w{w}.npy", rng.normal(0, 0.02, (D, P)).astype(np.float32))
        np.save(pack / f"prior_raw_rq10_w{w}.npy", rng.normal(0, 0.02, (D, 10)).astype(np.float32))
    last = {"last_daily_date": str(dates[-1].date())}
    (pack / "meta.json").write_text(json.dumps({"dates": [str(d.date()) for d in dates],
                                                "symbols": [f"S{i}" for i in range(S)],
                                                "priors": {"style6": last, "rq10": last}}))
    gp = GpuPackR2(pack, "style6", 20, 60, 2016, torch.device("cpu"), train_start="2014-04-01")
    assert gp.segments["train"][1] < "2014-12-31" and gp.segments["valid"][0] == "2015-01-01"
    assert abs(float(gp.feat.median())) < 0.2 and float(gp.feat.abs().max()) <= 3.0
    env = dict(os.environ, PRISM_R2_PROJECT=str(tmp), PRISM_R2_SEEDS="0,1", PRISM_R2_MAX_EPOCHS="3",
               PRISM_R2_TRAIN_START="2014-04-01", OMP_NUM_THREADS="4")
    cmd = [sys.executable, __file__, "schedule", "--configs", "h20_l60", "--variants", "style6", "--years", "2016",
           "--gpus", "cpu", "--slots-per-gpu", "2", "--poll", "1"]
    # 1) 起调度, 等阶段一出现第 2 轮记录后整组杀掉 (模拟断电)
    proc = subprocess.Popen(cmd, env=env, start_new_session=True)
    s1log = tmp / "rounds" / ROUND / "logs" / "h20_l60" / "style6" / "Y2016" / "stage1.jsonl"
    while not (s1log.exists() and len(s1log.read_text().splitlines()) >= 2):
        assert proc.poll() is None, "调度器提前退出"
        time.sleep(1)
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
    resume = tmp / "rounds" / ROUND / "checkpoints" / "h20_l60" / "style6" / "Y2016" / "stage1_s42.pt.resume.pt"
    assert resume.exists(), "中断后应留下断点文件"
    # 2) 原命令重跑: 阶段一从第 3 轮续, 两个种子并行, 集成
    assert subprocess.run(cmd, env=env).returncode == 0
    hist = [json.loads(x)["epoch"] for x in s1log.read_text().splitlines()]
    assert hist[:3] == [1, 2, 3] and not resume.exists(), f"续训轮次不对: {hist}"
    summ = json.loads((tmp / "rounds" / ROUND / "preds" / "h20_l60" / "style6" / "Y2016" / "summary.json").read_text())
    assert set(summ["seeds"]) == {"s0", "s1"}
    # 3) 再跑一次: 全部已完成, 立即结束
    assert subprocess.run(cmd, env=env).returncode == 0
    assert subprocess.run([sys.executable, __file__, "stitch", "--configs", "h20_l60", "--variants", "style6",
                           "--years", "2016"], env=env).returncode == 0
    # 4) 两个调度器同时跑两个新模型年 (模拟两个 Pod: 一个正序一个倒序, 各写各的状态文件):
    #    都正常退出, 两个模型年都集成, 且没有任何阶段一被训两遍
    two = ["--configs", "h20_l20", "h20_l60", "--variants", "rq10", "--years", "2016",
           "--gpus", "cpu", "--slots-per-gpu", "2", "--poll", "1"]
    pa = subprocess.Popen([sys.executable, __file__, "schedule", *two], env=env)
    pb = subprocess.Popen([sys.executable, __file__, "schedule", *two, "--reverse",
                           "--status", "schedule_status_b.json"], env=env)
    assert pa.wait() == 0 and pb.wait() == 0
    for c in ("h20_l20", "h20_l60"):
        assert (tmp / "rounds" / ROUND / "preds" / c / "rq10" / "Y2016" / "summary.json").exists()
        ep = [json.loads(x)["epoch"] for x in
              (tmp / "rounds" / ROUND / "logs" / c / "rq10" / "Y2016" / "stage1.jsonl").read_text().splitlines()]
        assert ep == sorted(set(ep)), f"{c} 阶段一被重复训练: {ep}"
    hosts = {json.loads((tmp / "rounds" / ROUND / f).read_text())["host"]
             for f in ("schedule_status.json", "schedule_status_b.json")}
    # 5) 热启动链 (r3): 2016 冷启动, 2017 阶段一与两个种子都从 2016 同位置出发, 且必须等 2016 完成才开始
    wenv = dict(env, PRISM_WARM_START="1", PRISM_WARM_FIRST="2016")
    assert subprocess.run([sys.executable, __file__, "schedule", "--configs", "h20_l20", "--variants", "style6",
                           "--years", "2016", "2017", "--gpus", "cpu", "--slots-per-gpu", "3", "--poll", "1"],
                          env=wenv).returncode == 0
    ck = tmp / "rounds" / ROUND / "checkpoints" / "h20_l20" / "style6"
    for name in ("stage1_s42.pt", "stage2_s0.pt", "stage2_s1.pt"):
        w16 = torch.load(ck / "Y2016" / name, weights_only=False).get("warm_from")
        w17 = torch.load(ck / "Y2017" / name, weights_only=False).get("warm_from")
        assert w16 is None and w17 == f"checkpoints/h20_l20/style6/Y2016/{name}", (name, w16, w17)
    first17 = json.loads((tmp / "rounds" / ROUND / "logs" / "h20_l20" / "style6" / "Y2017" / "stage2_s0.jsonl")
                         .read_text().splitlines()[0])
    assert (tmp / "rounds" / ROUND / "preds" / "h20_l20" / "style6" / "Y2017" / "summary.json").exists()
    # 6) 分解 (SPEC.4.13): 已完成的模型年重新推理, 一致性门通过, 三项之和 = pred, 集成含四列; 重跑幂等
    dcmd = [sys.executable, __file__, "decompose", "--config", "h20_l60", "--variant", "style6", "--year", "2016",
            "--device", "cpu"]
    assert subprocess.run(dcmd, env=env).returncode == 0
    assert subprocess.run([sys.executable, __file__, "stitch-decomp", "--configs", "h20_l60", "--variants", "style6",
                           "--years", "2016"], env=env).returncode == 0
    pr16 = tmp / "rounds" / ROUND / "preds" / "h20_l60" / "style6"
    chk = json.loads((pr16 / "Y2016" / "decomp_check.json").read_text())
    assert set(chk) == {"s0", "s1", "ensemble"} and all(
        v["unmatched"] == 0 and v["max_abs_diff"] <= DECOMP_TOL for v in chk.values()), chk
    d0 = pd.read_parquet(pr16 / "Y2016" / "decomp_s0.parquet")
    assert np.allclose(d0["alpha"] + d0["prior"] + d0["latent"], d0["pred"], atol=1e-5)
    dens = pd.read_parquet(pr16 / "oos_decomp_ensemble.parquet")
    assert {*DECOMP_ITEMS, *DECOMP_DERIVED} <= set(dens.columns) and dens["ex_prior"].between(0, 1).all()
    assert subprocess.run(dcmd, env=env).returncode == 0
    # 7) --rebuild 由逐种子文件重建集成, 与原集成逐值相同; 派生项 = 逐种子 α + 隐因子项的秩均值
    assert subprocess.run([sys.executable, __file__, "stitch-decomp", "--configs", "h20_l60", "--variants", "style6",
                           "--years", "2016", "--rebuild"], env=env).returncode == 0
    dreb = pd.read_parquet(pr16 / "oos_decomp_ensemble.parquet")
    assert dreb.equals(dens), "重建集成与原集成不一致"
    d1 = pd.read_parquet(pr16 / "Y2016" / "decomp_s1.parquet")
    hand = pd.concat([(x["alpha"] + x["latent"]).groupby(x["date"]).rank(pct=True) for x in (d0, d1)], axis=1).mean(axis=1)
    hand.index = pd.MultiIndex.from_frame(d0[["date", "symbol"]])
    got = dreb.set_index(["date", "symbol"])["ex_prior"].reindex(hand.index)
    assert np.allclose(got, hand), "派生项不等于逐种子 α + 隐因子项的秩均值"
    # 9) 阶段二超参覆盖 + 验证 IC 早停 (SPEC.4.22): 新模型年跑完, 日志带 val_score, checkpoint 记录覆盖值
    ienv = dict(env, PRISM_S2_LR="3e-5", PRISM_S2_WD="1e-2", PRISM_S2_WARMUP="0.1", PRISM_S2_EARLYSTOP="ic",
                PRISM_S2_DROPOUT="0.3", PRISM_S2_FEATDROP="0.2")
    assert subprocess.run([sys.executable, __file__, "year", "--config", "h20_l20", "--variant", "rq10", "--year", "2017",
                           "--device", "cpu"], env=ienv).returncode == 0
    lg17 = tmp / "rounds" / ROUND / "logs" / "h20_l20" / "rq10" / "Y2017" / "stage2_s0.jsonl"
    recs = [json.loads(x) for x in lg17.read_text().splitlines()]
    assert all("val_score" in r and np.isfinite(r["val_score"]) for r in recs), recs[:2]
    ck17 = torch.load(tmp / "rounds" / ROUND / "checkpoints" / "h20_l20" / "rq10" / "Y2017" / "stage2_s0.pt", weights_only=False)
    assert ck17["stage2_overrides"] == {"lr": 3e-5, "wd": 1e-2, "warmup": 0.1, "earlystop": "ic", "dropout": 0.3,
                                        "feature_dropout": 0.2}, ck17["stage2_overrides"]
    # 特征级随机置零: 训练态按 (样本, 特征) 整列置零且 20 日一致, 评估态原样
    m_fd = Stage2Predictor(158, 6, seq_len=20, pred_len=20, feature_dropout=0.5)
    cap, orig = {}, m_fd.dliner

    class _Cap(torch.nn.Module):
        def forward(self, x):
            cap["x"] = x
            return orig(x)
    m_fd.dliner = _Cap()
    xx, pr = torch.ones(4, 20, 158), torch.zeros(4, 6)
    with torch.no_grad():
        m_fd.train()
        m_fd.components(xx, pr)
        z = cap["x"] == 0
        assert z.any() and bool((z.all(dim=1) == z.any(dim=1)).all()), "特征置零应整列一致"
        assert torch.allclose(cap["x"][~z], torch.full_like(cap["x"][~z], 2.0)), "保留列应按 1/(1−p) 放大"
        m_fd.eval()
        m_fd.components(xx, pr)
        assert torch.equal(cap["x"], xx), "评估态不应置零"
    best_ep = max(range(len(recs)), key=lambda i: recs[i]["val_score"]) + 1
    assert ck17["best_epoch"] == best_ep, (ck17["best_epoch"], best_ep)
    # 8) 逐模型年启用特征 (SPEC.4.20): 特征 0 在 2015-06 之前全缺 → Y2016 (训练止于 2014) 不启用, Y2017 (训练含 2015 下半年) 启用
    fr = np.load(pack / "feat_raw.npy")
    fr[dates < pd.Timestamp("2015-06-01"), :, 0] = np.nan
    np.save(pack / "feat_raw.npy", fr)
    os.environ["PRISM_FEATURE_MIN_DAYS"] = "100"
    try:
        g16 = GpuPackR2(pack, "style6", 20, 60, 2016, torch.device("cpu"), train_start="2014-04-01")
        g17 = GpuPackR2(pack, "style6", 20, 60, 2017, torch.device("cpu"), train_start="2014-04-01")
    finally:
        del os.environ["PRISM_FEATURE_MIN_DAYS"]
    assert g16.n_feat == F - 1 and g17.n_feat == F, (g16.n_feat, g17.n_feat)
    assert g16.norm["features_used"][0] == "f1" and g17.norm["features_used"][0] == "f0"
    # 10) 按组启用门槛 (SPEC.4.26): f0/f1 记为 tl 组且门槛极高 → 两个都不启用; 其余组门槛 1 日照常
    mp = json.loads((pack / "meta.json").read_text())
    mp["feature_names"] = [f"f{i}" for i in range(F)]
    mp["feature_group"] = ["tl" if i < 2 else "a158" for i in range(F)]
    (pack / "meta.json").write_text(json.dumps(mp))
    os.environ.update(PRISM_FEATURE_MIN_DAYS="1", PRISM_FEATURE_MIN_DAYS_GROUP="tl:100000")
    try:
        gg = GpuPackR2(pack, "style6", 20, 60, 2017, torch.device("cpu"), train_start="2014-04-01")
    finally:
        del os.environ["PRISM_FEATURE_MIN_DAYS"], os.environ["PRISM_FEATURE_MIN_DAYS_GROUP"]
    assert gg.n_feat == F - 2 and gg.norm["features_used"][:2] == ["f2", "f3"], gg.norm["features_used"][:3]
    # 11) 阶段零 (SPEC.4.26): 训练中断后续训轮次连续; 载入 checkpoint 得到的压缩特征与训练当次逐位一致; 标准化后 d 维
    globals().update(COMPRESS="ae", COMPRESS_DIM=8)
    s0dir = tmp / "s0test"
    s0dir.mkdir()
    ck0, lg0 = s0dir / "stage0_s42.pt", s0dir / "stage0.jsonl"
    real_save, hp_old = T1.atomic_torch_save, T1.HP["max_epochs"]

    def _crash_on_final(obj, path):
        if Path(path) == ck0:
            raise RuntimeError("模拟中断")
        real_save(obj, path)
    try:
        T1.atomic_torch_save, T1.HP["max_epochs"] = _crash_on_final, 2
        try:
            GpuPackR2(pack, "style6", 20, 20, 2017, torch.device("cpu"), train_start="2014-04-01",
                      stage0=(ck0, lg0), train_stage0=True)
            raise AssertionError("应在保存最终 checkpoint 时中断")
        except RuntimeError as e:
            assert "模拟中断" in str(e)
        assert (s0dir / "stage0_s42.pt.resume.pt").exists() and not ck0.exists()
        T1.atomic_torch_save, T1.HP["max_epochs"] = real_save, 4
        ga = GpuPackR2(pack, "style6", 20, 20, 2017, torch.device("cpu"), train_start="2014-04-01",
                       stage0=(ck0, lg0), train_stage0=True)
        gb = GpuPackR2(pack, "style6", 20, 20, 2017, torch.device("cpu"), train_start="2014-04-01", stage0=(ck0, None))
    finally:
        T1.atomic_torch_save, T1.HP["max_epochs"] = real_save, hp_old
        globals().update(COMPRESS=None, COMPRESS_DIM=64)
    ep0 = [json.loads(x)["epoch"] for x in lg0.read_text().splitlines()]
    assert ep0 == list(range(1, len(ep0) + 1)) and len(ep0) >= 3, f"阶段零续训轮次不对: {ep0}"
    assert not (s0dir / "stage0_s42.pt.resume.pt").exists()
    assert ga.n_feat == 8 and ga.feat.shape[2] == 8 and torch.equal(ga.feat, gb.feat), "载入与训练当次压缩特征不一致"
    assert float(ga.feat.abs().max()) <= 3.0 and ga.norm["stage0"]["mode"] == "ae"
    # 12) 两种目标各跑一个完整模型年 (阶段一任务训练阶段零, 阶段二载入), 产物带压缩设定
    for cfg, mode in (("h10_l20", "sup"), ("h05_l20", "ae")):
        cenv = dict(env, PRISM_COMPRESS=mode, PRISM_COMPRESS_DIM="8")
        assert subprocess.run([sys.executable, __file__, "year", "--config", cfg, "--variant", "style6", "--year", "2016",
                               "--device", "cpu"], env=cenv).returncode == 0, mode
        ckd = tmp / "rounds" / ROUND / "checkpoints" / cfg / "style6" / "Y2016"
        s0 = torch.load(ckd / "stage0_s42.pt", weights_only=False)
        s1c = torch.load(ckd / "stage1_s42.pt", weights_only=False)
        s2c = torch.load(ckd / "stage2_s0.pt", weights_only=False)
        assert s0["mode"] == mode and s1c["compress"] == {"mode": mode, "dim": 8} == s2c["compress"]
        assert s1c["model"]["revin.affine_weight"].shape[0] == 8, "阶段一应在压缩后的 8 维上训练"
        assert (tmp / "rounds" / ROUND / "preds" / cfg / "style6" / "Y2016" / "summary.json").exists()
        assert (tmp / "rounds" / ROUND / "logs" / cfg / "style6" / "Y2016" / "stage0.jsonl").exists()
    # 13) 调参小样命令: 超参覆盖写入 checkpoint, 有监督版记录验证期 5 日 IC
    penv = dict(env, PRISM_COMPRESS="sup", PRISM_COMPRESS_DIM="8", PRISM_S0_LR="1e-4", PRISM_S0_WD="0.5",
                PRISM_S0_DROP="0.3", PRISM_S0_MASK="0.2")
    assert subprocess.run([sys.executable, __file__, "stage0", "--config", "h05_l20", "--variant", "style6", "--year", "2016",
                           "--device", "cpu", "--out", str(tmp / "probe")], env=penv).returncode == 0
    pk = torch.load(tmp / "probe" / "stage0_s42.pt", weights_only=False)
    assert (pk["lr"], pk["wd"], pk["drop"], pk["mask"]) == (1e-4, 0.5, 0.3, 0.2) and np.isfinite(pk["val_ic5"]), pk["val_ic5"]
    log(f"SELFTEST PASS (阶段一轮次记录 {hist}; 双调度器 OK, 状态文件主机 {hosts}; 热启动链 2016→2017 OK, "
        f"2017 种子 0 首轮验证损失 {first17['val']:.4f}; 分解一致性 种子最大差 "
        f"{max(chk[k]['max_abs_diff'] for k in ('s0', 's1')):.1e})")

    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("year", "stage1", "seed", "decompose", "stage0"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True, choices=sorted(CONFIGS))
        p.add_argument("--variant", required=True, choices=VARIANTS)
        p.add_argument("--year", type=int, required=True)
        p.add_argument("--device", default="cuda:0")
        if name == "seed":
            p.add_argument("--seed", type=int, required=True)
        if name == "stage0":
            p.add_argument("--out", type=Path, required=True, help="调参小样产物目录 (SPEC.4.26)")
    for name in ("schedule", "stitch", "stitch-decomp"):
        q = sub.add_parser(name)
        q.add_argument("--configs", nargs="+", default=list(CONFIGS))
        q.add_argument("--variants", nargs="+", default=list(VARIANTS))
        q.add_argument("--years", type=int, nargs="+", default=list(YEARS))
        if name == "schedule":
            q.add_argument("--gpus", nargs="+", required=True, help="卡号; 'cpu' 用于自测")
            q.add_argument("--slots-per-gpu", type=int, default=4)
            q.add_argument("--retries", type=int, default=2)
            q.add_argument("--poll", type=float, default=15.0)
            q.add_argument("--reverse", action="store_true", help="倒序取模型年 (第二个 Pod 用)")
            q.add_argument("--status", default="schedule_status.json", help="状态文件名 (每个调度器一个)")
            q.add_argument("--dep-timeout", type=float, default=1800.0,
                           help="热启动: 无任务在跑且依赖持续未满足超过该秒数则退出 (防止上一年失败后空转)")
        if name == "stitch-decomp":
            q.add_argument("--rebuild", action="store_true", help="先由逐种子分解文件重建各模型年集成 (SPEC.4.14)")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd != "selftest":
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
    if a.cmd == "year":
        return run_year(a.config, a.variant, a.year, a.device)
    if a.cmd == "stage0":
        return run_stage0_only(a.config, a.variant, a.year, a.device, a.out)
    if a.cmd == "stage1":
        return run_stage1(a.config, a.variant, a.year, a.device)
    if a.cmd == "seed":
        return run_seed(a.config, a.variant, a.year, a.seed, a.device)
    if a.cmd == "decompose":
        return decompose_year(a.config, a.variant, a.year, a.device)
    return {"schedule": cmd_schedule, "stitch": cmd_stitch, "stitch-decomp": cmd_stitch_decomp,
            "selftest": cmd_selftest}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
