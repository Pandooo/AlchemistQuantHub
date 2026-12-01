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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import train_r1 as T1  # noqa: E402
from prism_vq_model import Stage1VQVAE, Stage2Predictor  # noqa: E402

PROJECT = Path(os.environ.get("PRISM_R2_PROJECT") or Path(__file__).resolve().parents[1])   # 覆盖仅供自测
ROUND = os.environ.get("PRISM_ROUND", "r2")       # r3 全 A 重训复用本训练器 (SPEC.4.7), 子进程继承环境变量
PACK_ROUND = os.environ.get("PRISM_PACK_ROUND", ROUND)   # 训练包所在轮次 (r3_cold 共用 r3 的包, SPEC.4.9)
#: 分域训练 (SPEC.4.10): 设了域名时, 训练包的成分掩码再与该研究域月末成分 (沿用到下一个月末) 取交集
TRAIN_DOMAIN = os.environ.get("PRISM_TRAIN_DOMAIN") or None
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
                 train_start: str | None = None):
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
        last_ok = self.dates[min(int(self.dates.searchsorted(prior_last, side="right")), D - 1)]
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
        # 必须是可写副本: CPU 上 .to(device) 不复制, 下面的原地标准化会写进只读 mmap
        feat = torch.from_numpy(np.array(np.load(pack_dir / "feat_raw.npy", mmap_mode="r"), dtype=np.float32)).to(device)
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
                     "prior_median": pmed.tolist(), "prior_scale": pscale.tolist(), "fit_rows": int(fit_mask.sum())}
        log(f"Y{year} {variant} H{H} L{L}{' 域 ' + TRAIN_DOMAIN if TRAIN_DOMAIN else ''}: 训练 {self.segments['train']} ({len(tr)} 日) 验证 {self.segments['valid']} "
            f"测试 {self.segments['test']}; 标准化样本 {self.norm['fit_rows']} 行; 上卡 {time.time() - t0:.0f}s")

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
            "train_domain": TRAIN_DOMAIN,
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
    gp = GpuPackR2(round_dir().parent / pack_round / "cache" / "pack", variant, H, L, year, dev)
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
    gp = GpuPackR2(round_dir().parent / pack_round / "cache" / "pack", variant, H, L, year, dev)
    T1.seed_all(seed)
    m2 = Stage2Predictor(gp.n_feat, gp.n_prior, seq_len=L, pred_len=L).to(dev)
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
                    wd=T1.HP["stage2_wd"], schedule="warmup_cosine", log_path=lg / f"stage2_s{seed}.jsonl",
                    extra_ckpt={**_extra(gp, config, variant, year, H, L, src), "seed": seed}, train_mode_modules=None)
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
    log(f"SELFTEST PASS (阶段一轮次记录 {hist}; 双调度器 OK, 状态文件主机 {hosts}; 热启动链 2016→2017 OK, "
        f"2017 种子 0 首轮验证损失 {first17['val']:.4f})")

    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("year", "stage1", "seed"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True, choices=sorted(CONFIGS))
        p.add_argument("--variant", required=True, choices=VARIANTS)
        p.add_argument("--year", type=int, required=True)
        p.add_argument("--device", default="cuda:0")
        if name == "seed":
            p.add_argument("--seed", type=int, required=True)
    for name in ("schedule", "stitch"):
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
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd != "selftest":
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
    if a.cmd == "year":
        return run_year(a.config, a.variant, a.year, a.device)
    if a.cmd == "stage1":
        return run_stage1(a.config, a.variant, a.year, a.device)
    if a.cmd == "seed":
        return run_seed(a.config, a.variant, a.year, a.seed, a.device)
    return {"schedule": cmd_schedule, "stitch": cmd_stitch, "selftest": cmd_selftest}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
