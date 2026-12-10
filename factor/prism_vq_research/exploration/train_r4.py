"""PRISM-VQ r4: 第二阶段改为对齐多因子模型, 输出特质 α (SPEC.4.15)。框架扩展, 非复现。

每个域一个轮次, 阶段一不重训 (载入该域已有的阶段一 checkpoint), 阶段二每年冷启动:
  r4_hs300  : r2 训练包 (逐日沪深300 成分) + r2 阶段一,          模型年 2016–2026
  r4_csi500 : r3 训练包 ∩ 中证500 月末成分 + r3_csi500 阶段一,   模型年 2016–2026
  r4_tech   : r3 训练包 ∩ 科技月末成分 + r3_tech 阶段一,          模型年 2018–2026 (科技域 2014-02 前只含电子)

损失 L = (1 − R²) + 1 · MSE(α̃, 排序标签) + 0.5 · 隐因子暴露去相关 + 0.01 · aux; 早停只看验证集 1 − R²。
小截面 (当日股票 < 20 × (K + 1)) 的日子不进训练与早停。因子值 = α 对 [1, β_p, β_l] 截面回归的残差 α̃, 5 种子秩均值。
训练包 / 锁 / 训练循环 (断点续训, P14) 复用 train_r2 与 train_r1; 同期先验由六风格日收益在训练包日期轴上算。

用法 (AQH 根目录):
    python .../train_r4.py seed --round r4_csi500 --year 2020 --seed 0 --device cuda:0
    python .../train_r4.py ensemble --round r4_csi500        # 5 个种子齐了的模型年集成 (CPU)
    python .../train_r4.py stitch --round r4_csi500           # 拼接 → preds/h05_l20/style6/oos_ensemble.parquet
回测见 backtest_r4.py (不依赖 torch, 云端 CPU 主机运行)。
    python .../train_r4.py selftest                           # CPU 合成数据自测
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
import train_r2 as R2  # noqa: E402
from prism_vq_factor import (E2EFactorModel, Stage2FactorModel, Stage2GroupModel, alpha_loss, e2e_terms, factor_terms,  # noqa: E402
                             group_mask, group_terms, kmeans_groups, offdiag_corr_sq, project_alpha, project_alpha_group)

T1 = R2.T1
log = T1.log
CONFIG, VARIANT = "h05_l20", "style6"
K_LATENT = int(os.environ.get("PRISM_LATENT_K", "8"))
W_ALPHA, W_DEC, W_AUX = 1.0, 0.5, 0.01            # SPEC.4.15 (用户 1 : 1 : 0.5; aux 同现行)
MIN_N = 20 * (K_LATENT + 1)                         # 小截面门槛
ROUNDS = {
    "r4_hs300": {"pack": "r2", "stage1": "r2", "domain": None, "years": tuple(range(2016, 2027))},
    "r4_csi500": {"pack": "r3", "stage1": "r3_csi500", "domain": "中证500",
                  "years": tuple(range(2016, 2027))},
    "r4_tech": {"pack": "r3", "stage1": "r3_tech", "domain": "科技", "years": tuple(range(2018, 2027))},
}
#: r4b (SPEC.4.16): 沪深300, 码本原型合并成 K 组直接作公共风险因子 (K = 1 即不分组, 只剥风格); α 按验证 IC 早停
R4B_KS = (1, 8, 16, 32, 64)
for _k in R4B_KS:
    ROUNDS[f"r4b_k{_k}"] = {"pack": "r2", "stage1": "r2", "domain": None, "years": tuple(range(2016, 2027)),
                            "mode": "group", "k": _k}
MIN_N_GROUP = 100                                   # r4b 小截面门槛 (沪深300 各日 ≥ 269 只, 只为防异常日)
#: r4c (SPEC.4.19): 沪深300, 单阶段端到端 (无阶段一、无先验), ŷ = α + Σ β·zq, 早停看共性项的 1 − R², 因子值取 α
#: a = β 读个股摘要 (用户原图); b = β 只由状态决定 (对照)
for _v, _bf in (("a", "stock"), ("b", "state")):
    ROUNDS[f"r4c_{_v}"] = {"pack": "r2", "domain": None, "years": tuple(range(2016, 2027)), "mode": "e2e", "beta_from": _bf}
#: r4d (SPEC.4.19 追加行): 与 r4c_b 完全相同, 只把早停指标由共性项 R² 改为验证集 α 的秩 IC
ROUNDS["r4d_b"] = {"pack": "r2", "domain": None, "years": tuple(range(2016, 2027)), "mode": "e2e", "beta_from": "state",
                   "stop_on": "alpha_ic"}
#: r4e (SPEC.4.19 追加行): r4d 上的训练稳定性修正 —— 共性项梯度不回传编码器 / 码本 (detach_common),
#: 学习率调度按 20 轮设计, 峰值三档 (h / m / l); mn = 中间档但不阻断梯度 (对照)
for _v, _lr, _dc in (("h", 1e-4, True), ("m", 3e-5, True), ("l", 1e-5, True), ("mn", 3e-5, False)):
    ROUNDS[f"r4e_{_v}"] = {"pack": "r2", "domain": None, "years": tuple(range(2016, 2027)), "mode": "e2e", "beta_from": "state",
                           "stop_on": "alpha_ic", "detach_common": _dc, "hp": {"lr": _lr, "max_epochs": 20}}
FWD_PRIOR_FILE = ("rounds", "r4", "inputs", "prior_style6_excess.parquet")


def _merge(base: dict, over: dict) -> dict:
    out = json.loads(json.dumps(base))
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_arms(path: Path | None = None) -> list[str]:
    """r5 (SPEC.4.23): 候选版本由配置文件定义 —— 同目录 r5_arms.json (或环境变量 PRISM_R5_ARMS 指定)。
    "_base" 为公共默认, 其余键 = 轮次名 → 覆盖项 (训练包 pack / 超参 hp / 模型选项 model / 损失选项 loss / 额外标签周期 extra_h)。"""
    f = path or Path(os.environ.get("PRISM_R5_ARMS") or Path(__file__).resolve().parent / "r5_arms.json")
    if not f.exists():
        return []
    arms = json.loads(f.read_text(encoding="utf-8"))
    base = arms.pop("_base", {})
    for name, over in arms.items():
        cfg = _merge(base, over)
        cfg["years"] = tuple(cfg.get("years") or range(2016, 2027))
        ROUNDS[name] = cfg
    return list(arms)


R5_ARMS = load_arms()


def proj() -> Path:
    return R2.PROJECT


def rdir(rnd: str, kind: str, year: int | None = None) -> Path:
    p = proj() / "rounds" / rnd / kind / CONFIG / VARIANT
    return p / f"Y{year}" if year is not None else p


def seeds() -> tuple[int, ...]:
    return R2.STAGE2_SEEDS


def fwd_prior_frame(daily: pd.DataFrame, dates: pd.DatetimeIndex, H: int) -> pd.DataFrame:
    """同期先验: F_t = Π_{d=t+2}^{t+H}(1 + r_d) − 1, 与主标签 C_{t+H}/C_{t+1} − 1 同窗 (要求窗口内日收益齐全)。"""
    r = daily.reindex(dates)
    return np.expm1(np.log1p(r).rolling(H - 1, min_periods=H - 1).sum().shift(-H))


def _bar_cuda_devices(names: list[str], model_device: torch.device) -> tuple[torch.device, ...]:
    """只使用显式指定的卡, 不自动占用其他 GPU; CPU 重复设备仅供存储 helper 合成测试。"""
    if not isinstance(names, (list, tuple)) or not names:
        raise ValueError("bar_devices 必须是非空 CUDA 设备列表, 例如 ['cuda:0', 'cuda:1', 'cuda:2']")
    try:
        devices = tuple(torch.device(name) for name in names)
    except (TypeError, ValueError, RuntimeError) as exc:
        raise ValueError(f"bar_devices 含无效设备: {names!r}") from exc
    if model_device.type != "cuda" or any(d.type != "cuda" for d in devices):
        raise ValueError("bar_devices 与模型设备必须全部为 CUDA; 不支持 CPU/host streaming")
    if not torch.cuda.is_available():
        raise ValueError("bar_devices 已配置, 但 CUDA 不可用")
    current = torch.cuda.current_device()
    devices = tuple(torch.device("cuda", current if d.index is None else d.index) for d in devices)
    model_device = torch.device("cuda", current if model_device.index is None else model_device.index)
    if len(set(devices)) != len(devices):
        raise ValueError("bar_devices 中的 CUDA 设备必须 distinct (不能重复)")
    if model_device not in devices:
        raise ValueError(f"bar_devices 必须包含模型主卡 {model_device}")
    if any(d.index >= torch.cuda.device_count() for d in devices):
        raise ValueError(f"bar_devices 超出可见 CUDA 设备范围: {names!r}")
    return devices


class _TimeShardedBars:
    """SPEC.4.42: float32 分钟特征按不重叠时间行常驻多卡, 不拆模型截面。

    只在初始化从 mmap 分块上卡; 拟合逐列汇到主卡, batch 只搬所需窗口。
    devices 可重复 CPU 仅便于合成测试, 正式入口先经 _bar_cuda_devices 校验。
    """

    def __init__(self, host: np.ndarray, fit_mask: torch.Tensor, devices: tuple[torch.device, ...],
                 model_device: torch.device, window: int):
        rows, stocks, self.n_feat = host.shape
        if not devices or rows < len(devices):
            raise ValueError("bar_devices 数量不能超过分钟包时间行数")
        self.device = model_device
        bounds = [(rows * j // len(devices), rows * (j + 1) // len(devices)) for j in range(len(devices))]
        counts = [int(fit_mask[lo:hi].sum()) for lo, hi in bounds]
        self.fit_rows = sum(counts)
        # 保守工作区估计: boolean 取样索引、单列 nanmedian/MAD 工作区, 以及完整截面窗口。
        # 主卡另留 8 GiB 给模型/激活/优化器; 这是预检, 不代替部署端对并发占用的控制。
        batch_bytes = stocks * window * self.n_feat * 4
        main = torch.device("cuda", torch.cuda.current_device()) if model_device == torch.device("cuda") else model_device
        for dev, (lo, hi), count in zip(devices, bounds, counts):
            if dev.type != "cuda":
                continue
            resident = (hi - lo) * stocks * self.n_feat * 4
            workspace = max(48 * self.fit_rows if dev == main else 32 * count,
                            (3 if dev == main else 1) * batch_bytes)
            reserve = (8 if dev == main else 1) * 1024 ** 3
            need = resident + (hi - lo) * stocks + workspace + reserve
            free, _ = torch.cuda.mem_get_info(dev)
            if need > free:
                raise RuntimeError(f"bar_devices {dev} 容量不足: 时间片 [{lo}, {hi}) float32 "
                                   f"{resident / 1024 ** 3:.2f} GiB, 含工作区/余量需 {need / 1024 ** 3:.2f} GiB, "
                                   f"可用 {free / 1024 ** 3:.2f} GiB; 请增加显式分片卡或释放占用, 不降低精度/样本")
        self.shards = []
        masks = []
        for dev, (lo, hi) in zip(devices, bounds):
            values = torch.empty((hi - lo, stocks, self.n_feat), dtype=torch.float32, device=dev)
            for i in range(lo, hi, 256):             # host 临时副本至多 256 行, 不复制整包
                end = min(i + 256, hi)
                values[i - lo:end - lo].copy_(torch.from_numpy(np.array(host[i:end], dtype=np.float32)))
            self.shards.append((lo, hi, values))
            masks.append(fit_mask[lo:hi].to(dev))
        med = torch.empty(self.n_feat, dtype=torch.float32, device=model_device)
        scale = torch.empty_like(med)
        samples = torch.empty((self.fit_rows, 1), dtype=torch.float32, device=model_device)
        for f in range(self.n_feat):
            pos = 0
            for (_, _, values), mask, count in zip(self.shards, masks, counts):
                # 按全局时间/股票顺序复制, 数值集合和顺序与原 bars[:, :, f][fit_mask] 相同。
                samples[pos:pos + count, 0].copy_(values[:, :, f][mask])
                pos += count
            m, s = R2._robust_stats(samples)
            med[f], scale[f] = m[0], s[0]
        del samples, masks
        for _, _, values in self.shards:
            m, s = med.to(values.device), scale.to(values.device)
            for i in range(0, len(values), 256):
                values[i:i + 256].sub_(m).div_(s).clamp_(-3, 3).nan_to_num_(nan=0.0)
        self.med, self.scale = med, scale

    def gather(self, bidx: torch.Tensor, stocks: torch.Tensor) -> torch.Tensor:
        """索引、取窗口和补首根均在 GPU; 返回原股票顺序的完整 [N, L*B, F]。"""
        flat = bidx.reshape(-1)
        out = torch.empty((flat.numel(), self.n_feat), dtype=torch.float32, device=self.device)
        filled = 0
        for lo, hi, values in self.shards:
            pos = ((flat >= lo) & (flat < hi)).nonzero(as_tuple=True)[0]
            if not pos.numel():
                continue
            row = (flat[pos] - lo).to(values.device)
            col = stocks[torch.div(pos, bidx.shape[1], rounding_mode="floor")].to(values.device)
            selected = values[row, col].to(self.device)
            out.index_copy_(0, pos, selected)
            filled += pos.numel()
        if filled != flat.numel():
            raise IndexError("分钟窗口索引超出时间分片范围 (检查 first_idx_bar 与数据覆盖)")
        return out.view(*bidx.shape, self.n_feat)


class GpuPackR4(R2.GpuPackR2):
    """GpuPackR2 + 同期先验; 训练 / 验证剔除小截面日与同期先验缺失日; batch 的标签列 = [前 H 个标签 | 原始主标签 | 同期先验]。"""

    def __init__(self, pack_dir: Path, H: int, L: int, year: int, device: torch.device, daily: pd.DataFrame,
                 min_n: int, train_start: str | None = None, fwd_standardize: bool = False, extra_h: tuple[int, ...] = (),
                 target_h: int | None = None, neutral_file: Path | None = None, stage0: tuple | None = None,
                 head_group: str | None = None, bars_dir: Path | None = None, bar_devices: list[str] | None = None):
        # bars_dir (r7, SPEC.4.29): 日内 K 线特征目录 (build_pack_intraday.py 产物); 给了就用它取代日线特征,
        # 每个样本的输入 = 截至当日收盘的最近 L 个交易日 × 每日 B 根 K 线 (L × B 步)
        # stage0 (r6, SPEC.4.27): 设了 R2.COMPRESS 时给 (阶段零 checkpoint, None), 由父类载入压缩网络并把特征换成压缩后的弱因子
        # head_group (r6 分两路): 压缩前把该组特征 (如 a158) 的标准化值留下, 压缩后拼在弱因子前面 → 特征 = [该组 | 弱因子]
        self._head_group, self._head_cpu, self.n_head = (head_group if stage0 else None), None, 0
        super().__init__(pack_dir, VARIANT, H, L, year, device, train_start, stage0=stage0)
        if device.type == "cuda":
            torch.cuda.empty_cache()                # 压缩后原始特征已释放, 把显存还给显卡 (同卡多进程)
        if self._head_cpu is not None:              # 父类返回、原始特征释放之后再拼, 不抬高上卡时的显存峰值
            self.n_head = self._head_cpu.shape[2]
            self.feat = torch.cat([self._head_cpu.to(device), self.feat], dim=-1)
            self.n_feat, self._head_cpu = self.feat.shape[2], None
            self.norm["stage0"].update({"head_group": head_group, "n_head": self.n_head})
            log(f"Y{year} r6 分两路: 特征 = [{head_group} {self.n_head} 列 | 弱因子 {self.n_feat - self.n_head} 列]")
        self.bars_per_day, self.bar_step = 0, 1
        self._bar_devices, self._bar_shards = bar_devices, None  # 仅显式配置且为日内多根时启用; 日/周线路径不动
        if bars_dir is not None:
            assert stage0 is None, "日内 K 线特征与压缩前端不同时使用"
            self._load_bars(pack_dir, bars_dir, L, year, train_start)
        self.extra_h = tuple(extra_h)
        self.alpha_neutral = False                  # r5b: True 时 batch 末尾多带一列行业编号 (模型内行业去均值用), 由 run_seed 设置
        self.target_h = target_h if target_h not in (None, H - 1) else None
        meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
        cols = meta["priors"][VARIANT].get("columns") or list(daily.columns)
        assert set(cols) <= set(daily.columns), (cols, list(daily.columns))
        fwd = fwd_prior_frame(daily[cols].astype("float64"), self.dates, H)
        self.prior_cols = cols
        arr = fwd.to_numpy()
        self.fwd_prior = torch.from_numpy(np.nan_to_num(arr).astype(np.float32)).to(device)
        fwd_ok = np.isfinite(arr).all(axis=1)
        self.fwd_ok = fwd_ok
        self.skipped = {}
        for split in ("train", "valid"):
            keep = [j for j, (d, s) in enumerate(self.day_index[split]) if len(s) >= min_n and fwd_ok[d]]
            self.skipped[split] = len(self.day_index[split]) - len(keep)
            self.day_index[split] = [self.day_index[split][j] for j in keep]
            self.idx_dev[split] = [self.idx_dev[split][j] for j in keep]
        self.fwd_scale = None
        if fwd_standardize:      # SPEC.4.16: 同期风格收益 ÷ 训练期标准差 (只用训练日), 与截面标准分的收益同为 O(1) 单位
            tr_days = [d for d, _ in self.day_index["train"]]
            self.fwd_scale = arr[tr_days].std(axis=0)
            self.fwd_prior = torch.from_numpy(np.nan_to_num(arr / self.fwd_scale).astype(np.float32)).to(device)
        log(f"Y{year} r4: 小截面 (<{min_n}) 或同期先验缺失剔除 训练 {self.skipped['train']} 日 / 验证 {self.skipped['valid']} 日; "
            f"剩 {len(self.idx_dev['train'])} / {len(self.idx_dev['valid'])} 日"
            + (f"; 同期风格收益标准差 {np.round(self.fwd_scale, 4).tolist()}" if fwd_standardize else ""))

        if self.target_h is not None:
            # r5 换主目标周期: 训练 / 验证日的主标签 (排序标签与原始收益两处) 换成标签下标 target_h (C_{t+target_h+1}/C_{t+1} − 1);
            # 收益窗口越过本段日历末日的日子剔除 (相当于把隔离带加长到 target_h + 1 日), 当日该周期收益缺失的股票剔除。
            # 测试日不动: 预测文件的 ret 列仍是原 5 日主标签, 评估口径不变。
            lab_all = np.load(pack_dir / "labels.npy", mmap_mode="r")
            for split in ("train", "valid"):
                rows, new = self.day_index[split], []
                seg_end = max(d for d, _ in rows) + H - 1
                for d, s_idx in rows:
                    if d + self.target_h > seg_end:
                        continue
                    v = np.asarray(lab_all[d, s_idx, self.target_h], dtype=np.float32)
                    ok = np.isfinite(v)
                    if ok.sum() < min_n:
                        continue
                    s2 = s_idx[ok]
                    st = torch.from_numpy(s2).to(device)
                    r = pd.Series(v[ok].astype(np.float64)).rank(pct=True).to_numpy()
                    self.ranked[d, st, H - 1] = torch.from_numpy(((r - 0.5) * 3.46).astype(np.float32)).to(device)
                    self.raw[d, st, H - 1] = torch.from_numpy(v[ok]).to(device)
                    new.append((d, s2))
                self.day_index[split] = new
                self.idx_dev[split] = [(d, torch.from_numpy(x).to(device)) for d, x in new]
            log(f"Y{year} r5: 主目标换成标签下标 {self.target_h} (未来 {self.target_h + 1} 日); 剩 {len(self.idx_dev['train'])} / {len(self.idx_dev['valid'])} 日")

        self.neutral = None
        if neutral_file is not None:
            # r5b (SPEC.4.24) 行业内排序: 训练 / 验证日的主标签 (排序标签与原始收益两处) 换成 "收益 − 当日样本内同行业均值";
            # 无行业归属的股票剔除。测试日不动: 预测文件的 ret 列仍是原始 5 日收益。
            ind = np.load(neutral_file)
            assert ind.shape == (len(self.dates), len(self.symbols)), (ind.shape, len(self.dates), len(self.symbols))
            self.neutral = ind
            self.ind_dev = torch.from_numpy(np.where(ind >= 0, ind, int(ind.max()) + 1).astype(np.int64)).to(device)   # 无行业归属的单列一组
            lab_all = np.load(pack_dir / "labels.npy", mmap_mode="r")
            hmain = self.target_h if self.target_h is not None else H - 1
            for split in ("train", "valid"):
                new = []
                for d, s_idx in self.day_index[split]:
                    ok = ind[d, s_idx] >= 0
                    if ok.sum() < min_n:
                        continue
                    s2 = s_idx[ok]
                    st = torch.from_numpy(s2).to(device)
                    vn = group_demean_np(np.asarray(lab_all[d, s2, hmain], dtype=np.float64), ind[d, s2])
                    r = pd.Series(vn).rank(pct=True).to_numpy()
                    self.ranked[d, st, H - 1] = torch.from_numpy(((r - 0.5) * 3.46).astype(np.float32)).to(device)
                    self.raw[d, st, H - 1] = torch.from_numpy(vn.astype(np.float32)).to(device)
                    new.append((d, s2))
                self.day_index[split] = new
                self.idx_dev[split] = [(d, torch.from_numpy(x).to(device)) for d, x in new]
            log(f"Y{year} r5b: 主标签换成行业内收益 ({neutral_file.name}); 剩 {len(self.idx_dev['train'])} / {len(self.idx_dev['valid'])} 日")

        if self.extra_h:
            # r5 多周期目标: 标签下标 h (未来 h+1 日收益) 的截面排序标签, 只对训练 / 验证日、当日样本内有值的股票算;
            # 收益窗口越过本段日历末日 (段末 + 隔离带) 的日子置空, 不让长周期标签看到下一段的收益
            lab_all = np.load(pack_dir / "labels.npy", mmap_mode="r")
            ex = np.full((len(self.dates), len(self.symbols), len(self.extra_h)), np.nan, dtype=np.float32)
            for split in ("train", "valid"):
                rows = self.day_index[split]
                if not rows:
                    continue
                seg_end = max(d for d, _ in rows) + H - 1          # 本段日历末日的下标 (5 日标签的隔离带为 H − 1 日之后)
                for d, s_idx in rows:
                    for j, h in enumerate(self.extra_h):
                        if d + h > seg_end:
                            continue
                        v = np.asarray(lab_all[d, s_idx, h], dtype=np.float64)
                        ok = np.isfinite(v)
                        if ok.sum() > 2:
                            if self.neutral is not None:            # 辅助头的目标同样换成行业内收益
                                v = v.copy()
                                v[ok] = group_demean_np(v[ok], self.neutral[d, s_idx[ok]])
                            r = pd.Series(v[ok]).rank(pct=True).to_numpy()
                            ex[d, s_idx[ok], j] = ((r - 0.5) * 3.46).astype(np.float32)
            self.extra_rank = torch.from_numpy(ex).to(device)

    def _stage0(self, pack_dir, tr0, va0, base, fit_mask, year, ckpt, log_path, train) -> None:
        if self._head_group:
            meta = json.loads((pack_dir / "meta.json").read_text(encoding="utf-8"))
            grp = dict(zip(meta["feature_names"], meta["feature_group"]))
            cols = [j for j, n in enumerate(self.features_used) if grp[n] == self._head_group]
            # 该组须全部启用且排在最前 (训练包里 Alpha158 是前 158 列)
            assert cols == list(range(meta["feature_group"].count(self._head_group))) and cols, (self._head_group, len(cols))
            self._head_cpu = self.feat[..., : len(cols)].cpu().contiguous()      # 稳健标准化、截断 ±3、缺失填 0 之后的值; 暂存内存 (独立副本)
        super()._stage0(pack_dir, tr0, va0, base, fit_mask, year, ckpt, log_path, train)

    def _load_bars(self, pack_dir: Path, bars_dir: Path, L: int, year: int, train_start: str | None) -> None:
        """r7: 载入日内 K 线特征 [D × B, S, F], 按与日线相同的口径做稳健标准化 (训练期成分股样本, 各根合并), 取代 self.feat。"""
        dev = self.device
        bm = json.loads((bars_dir / "meta.json").read_text(encoding="utf-8"))
        B = int(bm["bars_per_day"])
        # r8 (SPEC.4.30): 周线表每个交易日一行 (以该日为终点的 step 日 K 线), 序列取同一相位上每隔 step 行的 L 行
        step = int(bm.get("step_days", 1))
        assert B == 1 or step == 1, "多日一根的 K 线表每日只能有一行"
        assert bm["dates"] == [str(d.date()) for d in self.dates] and list(bm["symbols"]) == list(self.symbols), "日内特征与训练包的日期 / 股票轴不一致"
        host = np.load(bars_dir / "feat_bars.npy", mmap_mode="r")
        D, S = len(self.dates), len(self.symbols)
        assert host.shape[:2] == (D * B, S), (host.shape, D, B, S)
        t0 = time.time()
        devices = _bar_cuda_devices(self._bar_devices, dev) if B > 1 and self._bar_devices is not None else None
        del self.feat                                # 日线特征不再使用
        if dev.type == "cuda":
            torch.cuda.empty_cache()
        bars = None if devices else torch.from_numpy(np.array(host, dtype=np.float32)).to(dev)
        # 标准化样本与父类相同: 训练起点 ~ (模型年 − 2) 年末、当日成分 (含训练域限制), 每个交易日的 B 根都算
        member = np.load(pack_dir / "member.npy")
        if R2.TRAIN_DOMAIN:
            member = member & R2.domain_mask(R2.TRAIN_DOMAIN, self.dates, self.symbols)
        start = pd.Timestamp(train_start or R2.TRAIN_START[L])
        fit_days = np.nonzero((self.dates >= start) & (self.dates <= pd.Timestamp(f"{year - 2}-12-31")))[0]
        fit_mask = member.copy()
        fit_mask[: int(fit_days[0])] = False
        fit_mask[int(fit_days[-1]) + 1:] = False
        mask_t = torch.from_numpy(fit_mask).to(dev).repeat_interleave(B, dim=0)
        if devices:
            self._bar_shards = _TimeShardedBars(host, mask_t, devices, dev, L * B)
            med, scale = self._bar_shards.med, self._bar_shards.scale
            self.n_feat, self.bars_per_day = self._bar_shards.n_feat, B
            # 存储布局仅为工程标注, norm['bars'] 的原字段和统计口径保持不变。
            self.norm["bars_storage"] = {"layout": "time_sharded", "dtype": "float32", "model_device": str(dev),
                                         "shards": [{"device": str(v.device), "rows": [lo, hi]}
                                                    for lo, hi, v in self._bar_shards.shards]}
        else:
            med, scale = R2._robust_stats_masked(bars, mask_t)
            for i in range(0, bars.shape[0], 256):       # 原地标准化: 截断 ±3, 缺失填 0
                blk = ((bars[i:i + 256] - med) / scale).clamp_(-3, 3)
                bars[i:i + 256] = torch.nan_to_num(blk, nan=0.0)
            self.feat, self.n_feat, self.bars_per_day = bars, bars.shape[2], B
        self.first_idx_bar = torch.from_numpy(np.load(bars_dir / "first_idx_bar.npy").astype(np.int64)).to(dev)
        self.steps_bar = torch.arange(-L * B + 1, 1, device=dev) * step
        self.bar_step = step
        self.norm["bars"] = {"dir": bars_dir.name, "bars_per_day": B, "fit_rows": int(mask_t.sum()), "feature_median": med.cpu().tolist(),
                             "feature_scale": scale.cpu().tolist(), "code": bm.get("code"), **({"step_days": step} if step > 1 else {})}
        unit = f"每日 {B} 根" if step == 1 else f"每根 {step} 个交易日 (逐日滑动)"
        log(f"Y{year} K 线特征: {bars_dir.name}, {unit}, 序列 {L * B} 步 × {self.n_feat} 个特征; 标准化样本 {self.norm['bars']['fit_rows']} 行; 上卡 {time.time() - t0:.0f}s")

    def batch(self, split: str, i: int):
        if self.bars_per_day:                        # r7: 截至当日末根的最近 L × B 根; 上市不足时补首根 (同日线口径)
            d, s = self.idx_dev[split][i]
            B = self.bars_per_day
            end = d * B + (B - 1)
            raw_idx, first = end + self.steps_bar[None, :], self.first_idx_bar[s][:, None]
            if self.bar_step > 1:                    # r8: 早于首个有行情日的根, 补同一相位上的首根
                bidx = torch.where(raw_idx < first, first + torch.remainder(end - first, self.bar_step), raw_idx)
            else:
                bidx = torch.maximum(raw_idx, first)
            x = self._bar_shards.gather(bidx, s) if self._bar_shards is not None else self.feat[bidx, s[:, None]]
            prior = self.prior[d].unsqueeze(0).expand(len(s), -1)
            lab = (self.ranked if split != "test" else self.raw)[d, s]
        else:
            d, s, x, prior, lab = super().batch(split, i)
        raw = self.raw[d, s, self.H - 1].unsqueeze(1)
        fp = self.fwd_prior[d].unsqueeze(0).expand(len(s), -1)
        cols = [lab[:, : self.H], raw, fp]
        if self.extra_h:
            cols.append(self.extra_rank[d, s] if split != "test" else torch.full((len(s), len(self.extra_h)), float("nan"), device=x.device))
        if self.alpha_neutral:
            cols.append(self.ind_dev[d, s].to(x.dtype).unsqueeze(1))
        return d, s, x, prior, torch.cat(cols, dim=1)


def group_demean_np(v: np.ndarray, g: np.ndarray) -> np.ndarray:
    """v 减去各组 (g 为组编号) 的均值; 只有 1 只股票的组结果为 0。"""
    _, inv = np.unique(g, return_inverse=True)
    return v - (np.bincount(inv, weights=v) / np.bincount(inv))[inv]


def group_demean_t(v: torch.Tensor, g: torch.Tensor) -> torch.Tensor:
    """v ([N] 或 [N, K]) 减去各组 (g: [N] 整数组编号) 的均值。"""
    n = int(g.max()) + 1
    cnt = torch.zeros(n, device=v.device, dtype=v.dtype).index_add_(0, g, torch.ones(len(g), device=v.device, dtype=v.dtype)).clamp_min(1)
    if v.dim() == 1:
        return v - (torch.zeros(n, device=v.device, dtype=v.dtype).index_add_(0, g, v) / cnt)[g]
    return v - (torch.zeros(n, v.shape[1], device=v.device, dtype=v.dtype).index_add_(0, g, v) / cnt.unsqueeze(1))[g]


def _rank_ic(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    ra = a.argsort().argsort().double()
    rb = b.argsort().argsort().double()
    ra, rb = ra - ra.mean(), rb - rb.mean()
    return (ra * rb).sum() / (ra.norm() * rb.norm()).clamp_min(1e-12)


def make_step(H: int, P: int, n_valid: int, diag_path: Path):
    """训练模式返回总损失 (各分项作日志); 验证模式返回 1 − R² (早停只看它), 同时累计 α̃ 的秩 IC 等诊断,
    一轮验证 (n_valid 个日) 结束即写一行诊断。"""
    acc = {"n": 0, "w": 0, "ic": 0.0, "l_a": 0.0, "l_d": 0.0, "r2": 0.0}   # 1 − R² 按股票数加权, 与 T1.fit 的验证值同口径

    def step(model, x, prior, lab):
        y_rank, r, fp = lab[:, H - 1], lab[:, H], lab[0, H + 1: H + 1 + P]
        alpha, bp, bl, aux, _ = model(x, prior)
        l_r2, alpha_t, _ = factor_terms(alpha, bp, bl, r, fp)
        l_a = F.mse_loss(alpha_t, y_rank)
        l_d = offdiag_corr_sq(bl)
        if model.training:
            return l_r2 + W_ALPHA * l_a + W_DEC * l_d + W_AUX * aux, (l_r2, l_a, l_d)
        acc["n"] += 1
        acc["ic"] += float(_rank_ic(alpha_t, r))
        acc["l_a"] += float(l_a)
        acc["l_d"] += float(l_d)
        acc["r2"] += float(l_r2) * len(r)
        acc["w"] += len(r)
        if acc["n"] == n_valid:
            done = len(diag_path.read_text().splitlines()) if diag_path.exists() else 0
            with diag_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"epoch": done + 1, "val_one_minus_r2": acc["r2"] / acc["w"],
                                     "val_alpha_rank_ic": acc["ic"] / n_valid, "val_l_alpha": acc["l_a"] / n_valid,
                                     "val_l_dec": acc["l_d"] / n_valid}) + "\n")
            acc.update(n=0, w=0, ic=0.0, l_a=0.0, l_d=0.0, r2=0.0)
        return l_r2, (l_a, l_d)
    return step


def _zscore(r: torch.Tensor) -> torch.Tensor:
    return (r - r.mean()) / r.std().clamp_min(1e-8)


def make_step_group(H: int, P: int, code_group: torch.Tensor, k: int, n_valid: int, diag_path: Path):
    """r4b (SPEC.4.16)。训练模式返回总损失 = (1 − R²) + α 排序损失 + 0.01 · 专家负载项;
    验证模式返回 −(α̃ 对未来收益的日度秩 IC) (早停看它), 并累计诊断, 一轮验证结束写一行。"""
    acc = {"n": 0, "w": 0, "ic": 0.0, "l_a": 0.0, "r2": 0.0, "r2g": 0.0}

    def step(model, x, prior, lab):
        y_rank, r, fp = lab[:, H - 1], lab[:, H], lab[0, H + 1: H + 1 + P]
        alpha, bp, aux, idx = model(x, prior)
        l_r2, l_r2g, alpha_t, _, m = group_terms(alpha, bp, code_group[idx], k, _zscore(r), fp)
        l_a = F.mse_loss(alpha_t[m], y_rank[m])
        if model.training:
            return l_r2 + W_ALPHA * l_a + W_AUX * aux, (l_r2, l_a, aux)
        ic = _rank_ic(alpha_t[m], r[m])
        w = len(r)                                    # 与 T1.fit 的验证值同口径: 按当日股票数加权
        acc["n"] += 1
        acc["w"] += w
        for key, v in (("ic", ic), ("l_a", l_a), ("r2", l_r2), ("r2g", l_r2g)):
            acc[key] += float(v) * w
        if acc["n"] == n_valid:
            done = len(diag_path.read_text().splitlines()) if diag_path.exists() else 0
            with diag_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"epoch": done + 1, "val_alpha_rank_ic": acc["ic"] / acc["w"],
                                     "val_l_alpha": acc["l_a"] / acc["w"], "val_one_minus_r2": acc["r2"] / acc["w"],
                                     "val_one_minus_r2_groups_only": acc["r2g"] / acc["w"]}) + "\n")
            acc.update(n=0, w=0, ic=0.0, l_a=0.0, r2=0.0, r2g=0.0)
        return (-ic).to(torch.float32), (l_a,)
    return step


@torch.no_grad()
def predict_group(model, gp: GpuPackR4, code_group: torch.Tensor, k: int) -> pd.DataFrame:
    """r4b 测试日: α̃ (落单股票为 NaN) 只用 t 日信息; ε 评估用, 需实现的未来收益与同期风格收益, 缺则 NaN。"""
    model.eval()
    H, P = gp.H, gp.n_prior
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, prior, lab = gp.batch("test", i)
        alpha, bp, _, idx = model(x, prior)
        g = code_group[idx]
        at, m = project_alpha_group(alpha, bp, g, k)
        at = torch.where(m, at, torch.full_like(at, float("nan")))
        r = lab[:, H]
        eps = torch.full_like(r, float("nan"))
        ok = torch.isfinite(r)
        if gp.fwd_ok[d] and int(ok.sum()) >= MIN_N_GROUP:
            _, _, _, e, mm = group_terms(alpha[ok], bp[ok], g[ok], k, _zscore(r[ok]), lab[0, H + 1: H + 1 + P])
            eps[ok] = torch.where(mm, e, torch.full_like(e, float("nan")))
        df = pd.DataFrame({"date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
                           "pred": at.float().cpu().numpy(), "alpha_raw": alpha.float().cpu().numpy(),
                           "ret": r.cpu().numpy(), "eps": eps.float().cpu().numpy(), "g": g.cpu().numpy(),
                           "code": idx.cpu().numpy()})
        for j, c in enumerate(gp.prior_cols):
            df[f"bp_{c}"] = bp[:, j].float().cpu().numpy()
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _pearson(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    a, b = a.double() - a.double().mean(), b.double() - b.double().mean()
    return (a * b).sum() / (a.norm() * b.norm()).clamp_min(1e-12)


def make_step_e2e(H: int, n_valid: int, diag_path: Path, stop_on: str = "r2", loss_cfg: dict | None = None, P: int = 6,
                  alpha_neutral: bool = False):
    """r4c / r4d (SPEC.4.19)。训练模式返回 (1 − R²) + α 排序损失 + 0.5 · corr + 0.01 · 专家负载项 + 量化损失;
    验证模式返回早停指标 —— stop_on="r2": 共性项的 1 − R² (r4c); "alpha_ic": −(α 的日度秩 IC) (r4d) ——
    并累计诊断, 一轮验证结束写一行。"""
    assert stop_on in ("r2", "alpha_ic")
    lc = {"alpha": "mse", "gamma": 2.0, "aux_w": 0.5, **(loss_cfg or {})}      # r5: α 损失的形式与多周期辅助目标的权重
    keys = ("r2", "l_a", "l_c", "ic_a", "ic_c", "ic_y", "ac", "perp", "vq")
    acc = {"n": 0, "w": 0, **{k: 0.0 for k in keys}}

    def step(model, x, prior, lab):
        y_rank, r = lab[:, H - 1], lab[:, H]
        alpha, beta, zq, vq, aux, _, perp = model(x)
        aux_out = model.alpha_aux
        if alpha_neutral:                               # r5b 模型内行业去均值: 参与损失与早停的 α (及辅助头) 先减当日同行业均值
            g_ind = lab[:, -1].long()
            alpha = group_demean_t(alpha, g_ind)
            aux_out = group_demean_t(aux_out, g_ind) if aux_out is not None else None
        l_r2, l_c, common, ac = e2e_terms(alpha, beta, zq, _zscore(r))
        l_a = F.mse_loss(alpha, y_rank)                 # 记录口径始终是均方误差, 便于各版本比较
        if model.training:
            l_main = l_a if lc["alpha"] == "mse" else alpha_loss(alpha, y_rank, lc["alpha"], lc["gamma"])
            l_x, extra = 0.0, lab[:, H + 1 + P: lab.shape[1] - (1 if alpha_neutral else 0)]
            if aux_out is not None and extra.shape[1]:
                for j in range(extra.shape[1]):
                    ok = torch.isfinite(extra[:, j])
                    if int(ok.sum()) > 10:
                        l_x = l_x + alpha_loss(aux_out[ok, j], extra[ok, j], lc["alpha"], lc["gamma"]) / extra.shape[1]
            return l_r2 + W_ALPHA * l_main + lc["aux_w"] * l_x + W_DEC * l_c + W_AUX * aux + vq, (l_r2, l_a, l_c)
        w = len(r)
        acc["n"] += 1
        acc["w"] += w
        ic_a = _rank_ic(alpha, r)
        for key, v in (("r2", l_r2), ("l_a", l_a), ("l_c", l_c), ("ic_a", ic_a), ("ic_c", _rank_ic(common, r)),
                       ("ic_y", _rank_ic(alpha + common, r)), ("ac", ac), ("perp", perp), ("vq", vq)):
            acc[key] += float(v) * w
        if acc["n"] == n_valid:
            done = len(diag_path.read_text().splitlines()) if diag_path.exists() else 0
            with diag_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"epoch": done + 1, "val_one_minus_r2": acc["r2"] / acc["w"], "val_l_alpha": acc["l_a"] / acc["w"],
                                     "val_corr_term": acc["l_c"] / acc["w"], "val_alpha_rank_ic": acc["ic_a"] / acc["w"],
                                     "val_common_rank_ic": acc["ic_c"] / acc["w"], "val_sum_rank_ic": acc["ic_y"] / acc["w"],
                                     "val_alpha_common_corr": acc["ac"] / acc["w"], "val_perplexity": acc["perp"] / acc["w"],
                                     "val_vq": acc["vq"] / acc["w"]}) + "\n")
            acc.update(n=0, w=0, **{k: 0.0 for k in keys})
        return (l_r2 if stop_on == "r2" else -ic_a).to(torch.float32), (l_a, l_c)
    return step


@torch.no_grad()
def predict_e2e(model, gp: GpuPackR4) -> pd.DataFrame:
    """r4c 测试日: pred = α (因子值); common = 共性项 Σ β·zq; comp = α + 共性项 (后两项只作诊断)。全部只用 t 日信息。"""
    model.eval()
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, _, lab = gp.batch("test", i)
        alpha, beta, zq, _, _, idx, _ = model(x)
        common = (beta * zq).sum(dim=1)
        aux_out, raw_alpha = model.alpha_aux, alpha
        if getattr(gp, "alpha_neutral", False):          # r5b: 因子值 = α 减当日同行业均值 (原值另存 pred_raw)
            g_ind = lab[:, -1].long()
            alpha = group_demean_t(alpha, g_ind)
            aux_out = group_demean_t(aux_out, g_ind) if aux_out is not None else None
        df = pd.DataFrame({"date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
                           "pred": alpha.float().cpu().numpy(), "common": common.float().cpu().numpy(),
                           "comp": (alpha + common).float().cpu().numpy(), "ret": lab[:, gp.H].cpu().numpy(),
                           "code": idx.cpu().numpy()})
        if getattr(gp, "alpha_neutral", False):
            df["pred_raw"] = raw_alpha.float().cpu().numpy()
        if aux_out is not None:                          # r5: 其他周期辅助头的输出 (列名 pred_h<标签下标>)
            for j, h in enumerate(getattr(gp, "extra_h", ())):
                df[f"pred_h{h}"] = aux_out[:, j].float().cpu().numpy()
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def code_groups(s1_state: dict, k: int, path: Path) -> np.ndarray:
    """阶段一码本 512 个原型 → K 组; 首个种子算出后落盘, 其余种子直接读 (同一模型年所有种子用同一份分组)。"""
    if path.exists():
        return np.load(path)
    lab = kmeans_groups(s1_state["quantizer.embedding.weight"].detach().cpu().numpy(), k)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp.npy")
    np.save(tmp, lab)
    os.replace(tmp, path)
    return np.load(path)


def _freeze_eval(model) -> None:
    """r4b: 冻结的编码器 / 码本 / RevIN 训练时也用评估模式 —— 训练模式下量化器会重锚低使用率的原型 (改码本向量),
    编码器还有随机丢弃, 都会让分组在训练与推理之间不一致。"""
    for mod in model.frozen_modules():
        mod.eval()


@torch.no_grad()
def predict(model, gp: GpuPackR4) -> pd.DataFrame:
    """测试日: α̃ 只用 t 日信息; ε (残差, 评估用) 需实现的未来收益与同期先验, 缺则为 NaN。"""
    model.eval()
    H, P = gp.H, gp.n_prior
    frames = []
    for i in range(len(gp.idx_dev["test"])):
        d, s, x, prior, lab = gp.batch("test", i)
        alpha, bp, bl, _, _ = model(x, prior)
        at = project_alpha(alpha, bp, bl)
        r = lab[:, H]
        eps = torch.full_like(r, float("nan"))
        ok = torch.isfinite(r)
        if gp.fwd_ok[d] and int(ok.sum()) > 2 * (P + K_LATENT + 1):
            eps[ok] = factor_terms(alpha[ok], bp[ok], bl[ok], r[ok], lab[0, H + 1: H + 1 + P])[2]
        df = pd.DataFrame({"date": gp.dates[d], "symbol": [gp.symbols[j] for j in s.cpu().numpy()],
                           "pred": at.float().cpu().numpy(), "alpha_raw": alpha.float().cpu().numpy(),
                           "ret": r.cpu().numpy(), "eps": eps.float().cpu().numpy()})
        for j, c in enumerate(gp.prior_cols):
            df[f"bp_{c}"] = bp[:, j].float().cpu().numpy()
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _daily_corr(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    def f(x):
        x = x[[a, b]].dropna()
        return x[a].rank().corr(x[b].rank()) if len(x) > 2 else np.nan
    return df.groupby("date")[[a, b]].apply(f).dropna()


def run_seed(rnd: str, year: int, seed: int, device: str) -> int:
    cfg = ROUNDS[rnd]
    H, L = R2.CONFIGS[CONFIG]
    L = int(cfg.get("seq_len", L))                    # r5: 回看窗口可由版本配置覆盖 (目录名仍沿用 h05_l20, 只是存放位置)
    ck, pr, lg = (rdir(rnd, k, year) for k in ("checkpoints", "preds", "logs"))
    for p in (ck, pr, lg):
        p.mkdir(parents=True, exist_ok=True)
    if (pr / f"s{seed}.parquet").exists():
        return 0
    lock = R2._lock(ck / f".lock_s{seed}")
    if lock is None:
        log(f"{rnd}/Y{year}/s{seed} 已有进程在跑, 跳过")
        return R2.LOCK_BUSY
    group, e2e = cfg.get("mode") == "group", cfg.get("mode") == "e2e"
    s1 = None
    if not e2e:
        s1 = proj() / "rounds" / cfg["stage1"] / "checkpoints" / CONFIG / VARIANT / f"Y{year}" / f"stage1_s{R2.STAGE1_SEED}.pt"
        if not s1.exists():
            log(f"{rnd}/Y{year}: 缺阶段一 {s1}")
            return 3
    dev = torch.device(device)
    R2.TRAIN_DOMAIN = cfg["domain"]                    # GpuPackR2 构造时读取
    R2.TEST_IGNORE_PRIOR = bool(cfg.get("test_ignore_prior")) and cfg.get("mode") == "e2e"   # r8 延伸推断: 端到端版不读先验
    daily = pd.read_parquet(proj().joinpath(*FWD_PRIOR_FILE))
    daily.index = pd.to_datetime(daily.index)
    extra_h = tuple(cfg.get("extra_h", ())) if e2e else ()
    stage0 = None
    if e2e and cfg.get("compress"):
        # r6 (SPEC.4.27): 输入先经变种二训练好的压缩网络 (阶段零) 变成弱因子; 特征启用门槛须与训练该压缩网络时一致 (父类会核对)
        R2.COMPRESS, R2.COMPRESS_DIM = cfg["compress"], int(cfg.get("compress_dim", 64))
        for k_, v_ in (cfg.get("env") or {}).items():
            os.environ[k_] = str(v_)
        stage0 = (proj() / "rounds" / cfg["stage0_from"] / "checkpoints" / CONFIG / VARIANT / f"Y{year}" / f"stage0_s{R2.STAGE1_SEED}.pt", None)
        if not stage0[0].exists():
            log(f"{rnd}/Y{year}: 缺阶段零 {stage0[0]}")
            return 3
    gp = GpuPackR4(proj() / "rounds" / cfg["pack"] / "cache" / "pack", H, L, year, dev, daily,
                   MIN_N_GROUP if (group or e2e) else MIN_N, fwd_standardize=group, extra_h=extra_h,
                   stage0=stage0, target_h=cfg.get("target_h") if e2e else None, head_group=cfg.get("keep_group") if e2e else None,
                   bars_dir=(proj() / "rounds" / cfg.get("bars_root", "r7_bars") / cfg["bars"]) if e2e and cfg.get("bars") else None,
                   bar_devices=cfg.get("bar_devices"),
                   neutral_file=(proj() / cfg.get("neutral_file", "rounds/r5/inputs/industry_pack.npy")) if e2e and cfg.get("label_neutral") == "industry" else None)
    an = bool(e2e and cfg.get("alpha_neutral") == "industry")
    assert not an or gp.neutral is not None, "模型内行业去均值需要同时设 label_neutral"
    gp.alpha_neutral = an
    T1.seed_all(seed)
    if e2e:
        assert not cfg.get("keep_group") or gp.n_head > 0, "keep_group 需要同时设 compress"
        Lm = L * max(1, gp.bars_per_day)             # r7: 模型看到的序列长度 = 回看日数 × 每日根数
        m = E2EFactorModel(gp.n_feat, seq_len=Lm, pred_len=Lm, beta_from=cfg["beta_from"], split_at=gp.n_head,
                           detach_common=cfg.get("detach_common", False), n_aux=len(extra_h), **cfg.get("model", {})).to(dev)
    else:
        s1_state = torch.load(s1, map_location=dev, weights_only=False)["model"]
        if group:
            m = Stage2GroupModel(gp.n_feat, gp.n_prior, seq_len=L, pred_len=L).to(dev)
            cg_np = code_groups(s1_state, cfg["k"], ck / "code_groups.npy")
            cg = torch.from_numpy(cg_np).to(dev)
        else:
            m = Stage2FactorModel(gp.n_feat, gp.n_prior, k_latent=K_LATENT, seq_len=L, pred_len=L).to(dev)
        m.load_stage1(s1_state)
    s2 = ck / f"stage2_s{seed}.pt"
    if s2.exists():
        ckpt = torch.load(s2, map_location=dev, weights_only=False)
        m.load_state_dict(ckpt["model"])
        best_epoch = ckpt.get("best_epoch")
    else:
        here = Path(__file__).resolve().parent
        extra = {"round": rnd, "year": year, "seed": seed, "H": H, "L": L, "train_domain": cfg["domain"],
                 **({"mode": "group", "k_groups": cfg["k"], "code_groups": cg_np.tolist(), "min_n": MIN_N_GROUP,
                     "fwd_scale": gp.fwd_scale.tolist(), "weights": {"alpha": W_ALPHA, "aux": W_AUX},
                     "early_stop": "val_alpha_rank_ic"} if group else
                    {"mode": "e2e", "beta_from": cfg["beta_from"], "min_n": MIN_N_GROUP,
                     "detach_common": cfg.get("detach_common", False), "hp": {**T1.HP, **cfg.get("hp", {})},
                     "model_opts": cfg.get("model", {}), "loss_opts": cfg.get("loss", {}), "extra_h": list(extra_h),
                     "target_h": gp.target_h, "n_features": gp.n_feat, "label_neutral": cfg.get("label_neutral"), "alpha_neutral": cfg.get("alpha_neutral"),
                     "compress": cfg.get("compress"), "stage0_from": str(stage0[0].relative_to(proj())) if stage0 else None, "split_at": gp.n_head,
                     "bars": cfg.get("bars"), "bars_per_day": gp.bars_per_day,
                     **({"bars_root": cfg["bars_root"], "bars_step": gp.bar_step} if cfg.get("bars_root") else {}),
                     "early_stop": "val_alpha_rank_ic" if cfg.get("stop_on") == "alpha_ic" else "val_one_minus_r2",
                     "weights": {"alpha": W_ALPHA, "corr": W_DEC, "aux": W_AUX, "vq": 1.0}} if e2e else
                    {"k_latent": K_LATENT, "min_n": MIN_N, "weights": {"alpha": W_ALPHA, "dec": W_DEC, "aux": W_AUX}}),
                 "pack_round": cfg["pack"], "stage1_from": str(s1.relative_to(proj())) if s1 else None, "segments": gp.segments,
                 "skipped_days": gp.skipped, "norm": gp.norm,
                 "code": {k: T1._sha(here / k) for k in ("train_r4.py", "prism_vq_factor.py", "prism_vq_model.py",
                                                          "train_r2.py", "train_r1.py")}}
        diag = lg / f"stage2_s{seed}_diag.jsonl"
        nv = len(gp.idx_dev["valid"])
        step = (make_step_e2e(H, nv, diag, cfg.get("stop_on", "r2"), cfg.get("loss"), gp.n_prior, an) if e2e
                else make_step_group(H, gp.n_prior, cg, cfg["k"], nv, diag) if group
                else make_step(H, gp.n_prior, nv, diag))
        hp_old = dict(T1.HP)
        T1.HP.update(cfg.get("hp", {}))               # 本轮次的学习率 / 最多轮数 (r4e); 训练后恢复
        try:
            st = T1.fit(m, gp, step, stage=f"{rnd}/Y{year}/s{seed}", ckpt=s2, wd=T1.HP["stage2_wd"], schedule="warmup_cosine",
                        log_path=lg / f"stage2_s{seed}.jsonl", extra_ckpt=extra,
                        train_mode_modules=_freeze_eval if group else None)
        finally:
            T1.HP.clear()
            T1.HP.update(hp_old)
        best_epoch = st["best_epoch"]
    df = predict_e2e(m, gp) if e2e else predict_group(m, gp, cg, cfg["k"]) if group else predict(m, gp)
    R2._atomic_parquet(df, pr / f"s{seed}.parquet")
    ic = _daily_corr(df, "pred", "ret")
    info = {"seed": seed, "best_epoch": best_epoch, "rank_ic": float(ic.mean()), "days": int(len(ic))}
    for col, key in (("eps", "resid_rank_ic"),):
        if col in df.columns:
            info[key] = float(_daily_corr(df, "pred", col).mean())
    for col in ("common", "comp"):
        if col in df.columns:
            info[f"{col}_rank_ic"] = float(_daily_corr(df, col, "ret").mean())
    T1.atomic_json(info, pr / f"s{seed}.json")
    log(f"{rnd}/Y{year}/s{seed}: " + " ".join(f"{k} {v:.4f}" for k, v in info.items() if k.endswith("rank_ic")))
    return 0


def ensemble_year(rnd: str, year: int) -> bool:
    """5 个种子齐了才集成: 因子值 = α̃ 截面秩均值; ε 与 β_p 取种子平均 (评估尺子)。"""
    pr = rdir(rnd, "preds", year)
    if (pr / "summary.json").exists():
        return True
    if not all((pr / f"s{s}.parquet").exists() for s in seeds()):
        return False
    parts = [pd.read_parquet(pr / f"s{s}.parquet").set_index(["date", "symbol"]) for s in seeds()]
    rk = [c for c in ("pred", "common", "comp") if c in parts[0].columns]          # 各自 5 种子截面秩均值
    rk += [c for c in parts[0].columns if c.startswith("pred_h")]                 # r5: 其他周期辅助头
    ens = pd.DataFrame({c: pd.concat([p[c].groupby(level="date").rank(pct=True) for p in parts], axis=1).mean(axis=1) for c in rk})
    ens["ret"] = parts[0]["ret"]
    if "eps" in parts[0].columns:
        ens["eps"] = pd.concat([p["eps"] for p in parts], axis=1).mean(axis=1, skipna=False)
    for c in [c for c in parts[0].columns if c.startswith("bp_")]:
        ens[c] = pd.concat([p[c] for p in parts], axis=1).mean(axis=1)
    if "g" in parts[0].columns:                        # r4b: 组别由阶段一决定, 各种子相同
        ens["g"] = parts[0]["g"]
    ens = ens.reset_index()
    R2._atomic_parquet(ens, pr / "ensemble.parquet")
    summ = {"round": rnd, "year": year, "seeds": {f"s{s}": json.loads((pr / f"s{s}.json").read_text()) for s in seeds()},
            "ensemble_rank_ic": float(_daily_corr(ens, "pred", "ret").mean())}
    if "eps" in ens.columns:
        summ["ensemble_resid_rank_ic"] = float(_daily_corr(ens, "pred", "eps").mean())
    for c in rk[1:]:
        summ[f"ensemble_{c}_rank_ic"] = float(_daily_corr(ens, c, "ret").mean())
    T1.atomic_json(summ, pr / "summary.json")
    log(f"{rnd}/Y{year}: 集成 " + " ".join(f"{k[9:]} {v:.4f}" for k, v in summ.items() if k.startswith("ensemble_")))
    return True


def cmd_ensemble(a) -> int:
    done = [y for y in ROUNDS[a.round]["years"] if ensemble_year(a.round, y)]
    log(f"{a.round}: 已集成模型年 {done}")
    return 0 if len(done) == len(ROUNDS[a.round]["years"]) else 1


def cmd_stitch(a) -> int:
    years = ROUNDS[a.round]["years"]
    parts = [pd.read_parquet(rdir(a.round, "preds", y) / "ensemble.parquet") for y in years
             if (rdir(a.round, "preds", y) / "ensemble.parquet").exists()]
    if len(parts) != len(years):
        log(f"{a.round}: 只有 {len(parts)}/{len(years)} 个模型年集成, 不拼接")
        return 1
    df = pd.concat(parts, ignore_index=True).sort_values(["date", "symbol"])
    R2._atomic_parquet(df, rdir(a.round, "preds") / "oos_ensemble.parquet")
    cols = {"rank_ic": _daily_corr(df, "pred", "ret")}
    if "eps" in df.columns:
        cols["resid_rank_ic"] = _daily_corr(df, "pred", "eps")
    for c in ("common", "comp"):
        if c in df.columns:
            cols[f"{c}_rank_ic"] = _daily_corr(df, c, "ret")
    tab = pd.DataFrame({k: v.groupby(v.index.year).mean() for k, v in cols.items()})
    tab.loc["全段"] = [v.mean() for v in cols.values()]
    tab.to_csv(proj() / "rounds" / a.round / "oos_rank_ic.csv", encoding="utf-8")
    print(tab.round(4).to_string())
    return 0


# ---------------------------------------------------------------------------
# 自测 (CPU, 合成训练包)
# ---------------------------------------------------------------------------
def cmd_selftest(a) -> int:
    import tempfile
    from prism_vq_model import Stage1VQVAE
    rng = np.random.default_rng(0)
    D, S, Fdim, P = 700, 200, 158, 6
    tmp = Path(tempfile.mkdtemp(prefix="prism_r4_selftest_"))
    pack = tmp / "rounds" / "pk" / "cache" / "pack"
    pack.mkdir(parents=True)
    dates = pd.bdate_range("2014-01-01", periods=D)
    cols = ["lvd", "micro", "valq", "growth", "nation", "big"]
    feat = rng.normal(5, 3, size=(D, S, Fdim)).astype(np.float32)
    feat[rng.random((D, S, Fdim)) < 0.02] = np.nan
    np.save(pack / "feat_raw.npy", feat)
    lab = rng.normal(0, 0.05, (D, S, 20)).astype(np.float32)
    lab[-25:] = np.nan
    np.save(pack / "labels.npy", lab)
    member = rng.random((D, S)) > 0.02
    small = np.zeros(D, dtype=bool)
    small[150:170] = True                               # 训练期里 20 个小截面日 (约 100 只)
    member[small, :100] = False
    np.save(pack / "member.npy", member)
    np.save(pack / "first_idx.npy", np.zeros(S, dtype=np.int32))
    np.save(pack / "prior_raw_style6_w20.npy", rng.normal(0, 0.02, (D, P)).astype(np.float32))
    (pack / "meta.json").write_text(json.dumps({"dates": [str(d.date()) for d in dates], "symbols": [f"S{i}" for i in range(S)],
                                                "feature_names": [f"f{i}" for i in range(Fdim)],
                                                "feature_group": ["a158"] * 20 + ["lib"] * (Fdim - 20),      # r6 分两路自测: 前 20 列当作保留组
                                                "priors": {"style6": {"last_daily_date": str(dates[-1].date()), "columns": cols}}}))
    daily = pd.DataFrame(rng.normal(0, 0.01, (D, P)), index=dates, columns=cols)
    (tmp / "rounds" / "r4" / "inputs").mkdir(parents=True)
    daily.to_parquet(tmp.joinpath(*FWD_PRIOR_FILE))
    s1dir = tmp / "rounds" / "s1src" / "checkpoints" / CONFIG / VARIANT / "Y2016"
    s1dir.mkdir(parents=True)
    torch.manual_seed(0)
    torch.save({"model": Stage1VQVAE(Fdim, P).state_dict()}, s1dir / f"stage1_s{R2.STAGE1_SEED}.pt")

    # 1) 同期先验与标签同窗: F_t = Π_{t+2..t+5}(1+r) − 1
    fw = fwd_prior_frame(daily, dates, 5)
    t = 100
    assert np.allclose(fw.iloc[t].to_numpy(), np.prod(1 + daily.iloc[t + 2: t + 6].to_numpy(), axis=0) - 1)
    assert fw.iloc[-5:].isna().all().all() and fw.iloc[-6].notna().all()
    # 2) 回归残差与回归量正交
    X = torch.randn(300, 9, dtype=torch.float64)
    X[:, 0] = 1
    from prism_vq_factor import ols_resid
    e, _ = ols_resid(torch.randn(300, dtype=torch.float64), X)
    rel = (X.T @ e).abs() / (X.norm(dim=0) * e.norm())       # 岭项 (1e−6 × 对角均值) 使正交只到相对 1e−6 量级
    assert float(rel.max()) < 1e-6, float(rel.max())

    R2.PROJECT = tmp
    R2.TRAIN_START = {20: "2014-04-01", 60: "2014-04-01"}
    R2.STAGE2_SEEDS = (0, 1)
    T1.HP["max_epochs"] = 2
    ROUNDS["r4_selftest"] = {"pack": "pk", "stage1": "s1src", "domain": None, "years": (2016,)}
    for sd in (0, 1):
        assert run_seed("r4_selftest", 2016, sd, "cpu") == 0
    pr = rdir("r4_selftest", "preds", 2016)
    lg = rdir("r4_selftest", "logs", 2016)
    hist = [json.loads(x) for x in (lg / "stage2_s0.jsonl").read_text().splitlines()]
    diag = [json.loads(x) for x in (lg / "stage2_s0_diag.jsonl").read_text().splitlines()]
    assert len(hist) == 2 and len(diag) == 2 and all(np.isfinite(h["val"]) for h in hist)
    assert all(abs(h["val"] - d["val_one_minus_r2"]) < 1e-5 for h, d in zip(hist, diag)), (hist, diag)   # 早停值 = 1 − R²
    ck = torch.load(rdir("r4_selftest", "checkpoints", 2016) / "stage2_s0.pt", weights_only=False)
    assert ck["skipped_days"]["train"] >= 15 and ck["k_latent"] == 8, ck["skipped_days"]
    df = pd.read_parquet(pr / "s0.parquet")
    # 3) α̃ 与暴露截面正交: 每日均值 ≈ 0, 与各 β_p 的线性相关 ≈ 0
    bpc = [c for c in df.columns if c.startswith("bp_")]
    g = df.groupby("date")
    assert float(g["pred"].mean().abs().max()) < 1e-4
    cmax = max(float(g[["pred", c]].apply(lambda x: abs(np.corrcoef(x["pred"], x[c])[0, 1])).max()) for c in bpc)
    assert cmax < 1e-3, cmax
    assert float(g["eps"].mean().dropna().abs().max()) < 1e-4            # ε 含截距回归, 当日均值 0
    # 4) 无未来信息: 打乱测试期的未来收益与同期先验, α̃ 不变
    H, L = R2.CONFIGS[CONFIG]
    gp = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N)
    m = Stage2FactorModel(gp.n_feat, gp.n_prior, k_latent=K_LATENT, seq_len=L, pred_len=L)
    m.load_state_dict(ck["model"])
    a1 = predict(m, gp)
    te = [d for d, _ in gp.day_index["test"]]
    gp.raw[te] = torch.randn_like(gp.raw[te])
    gp.fwd_prior[te] = torch.randn_like(gp.fwd_prior[te])
    a2 = predict(m, gp)
    assert np.array_equal(a1["pred"].to_numpy(), a2["pred"].to_numpy()) and not np.allclose(a1["eps"].fillna(0), a2["eps"].fillna(0))
    assert np.allclose(a1["pred"].to_numpy(), df["pred"].to_numpy(), atol=1e-5)      # 重新载入与落盘一致
    # 5) 集成 / 拼接 / 幂等
    assert ensemble_year("r4_selftest", 2016)
    assert cmd_stitch(argparse.Namespace(round="r4_selftest")) == 0
    ens = pd.read_parquet(rdir("r4_selftest", "preds") / "oos_ensemble.parquet")
    assert {"pred", "ret", "eps", *bpc} <= set(ens.columns) and ens["pred"].between(0, 1).all()
    t0 = time.time()
    assert run_seed("r4_selftest", 2016, 0, "cpu") == 0 and time.time() - t0 < 5
    # 6) r4b (SPEC.4.16): 码本分组 K = 8 与不分组 K = 1
    s1_E = torch.load(s1dir / f"stage1_s{R2.STAGE1_SEED}.pt", weights_only=False)["model"]["quantizer.embedding.weight"]
    msg = []
    for kk in (8, 1):
        rn = f"r4b_selftest_k{kk}"
        ROUNDS[rn] = {"pack": "pk", "stage1": "s1src", "domain": None, "years": (2016,), "mode": "group", "k": kk}
        for sd in (0, 1):
            assert run_seed(rn, 2016, sd, "cpu") == 0
        lgb, prb, ckb = (rdir(rn, x, 2016) for x in ("logs", "preds", "checkpoints"))
        hb = [json.loads(x) for x in (lgb / "stage2_s0.jsonl").read_text().splitlines()]
        db = [json.loads(x) for x in (lgb / "stage2_s0_diag.jsonl").read_text().splitlines()]
        assert len(hb) == 2 and all(abs(h["val"] + d["val_alpha_rank_ic"]) < 1e-5 for h, d in zip(hb, db)), (hb, db)  # 早停值 = −IC
        assert all(d["val_one_minus_r2"] <= d["val_one_minus_r2_groups_only"] + 0.05 for d in db)
        cgk = np.load(ckb / "code_groups.npy")
        assert cgk.shape == (512,) and cgk.max() == kk - 1 and len(np.unique(cgk)) == kk
        ckk = torch.load(ckb / "stage2_s0.pt", weights_only=False)
        assert torch.equal(ckk["model"]["quantizer.embedding.weight"], s1_E), "训练中码本被改动"
        assert ckk["code_groups"] == cgk.tolist() and ckk["early_stop"] == "val_alpha_rank_ic"
        dk = pd.read_parquet(prb / "s0.parquet")
        size = dk.groupby(["date", "g"])["symbol"].transform("size")
        assert (dk["pred"].isna() == (size < 2)).all()                      # 只有落单股票没有打分
        ok = dk[size >= 2]
        assert float(ok.groupby(["date", "g"])["pred"].mean().abs().max()) < 1e-4      # α̃ 组内均值为 0
        w = ok[["pred", *bpc]] - ok.groupby(["date", "g"])[["pred", *bpc]].transform("mean")
        w["date"] = ok["date"].to_numpy()
        cg_max = max(float(w.groupby("date")[["pred", c]].apply(lambda x: abs(np.corrcoef(x["pred"], x[c])[0, 1])).max())
                     for c in bpc)
        assert cg_max < 1e-3, cg_max                                        # α̃ 与组内去均值后的风格暴露正交
        gpb = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP,
                        fwd_standardize=True)
        mb = Stage2GroupModel(gpb.n_feat, gpb.n_prior, seq_len=L, pred_len=L)
        mb.load_state_dict(ckk["model"])
        cgt = torch.from_numpy(cgk)
        b1 = predict_group(mb, gpb, cgt, kk)
        teb = [d for d, _ in gpb.day_index["test"]]
        gpb.raw[teb] = torch.randn_like(gpb.raw[teb])
        gpb.fwd_prior[teb] = torch.randn_like(gpb.fwd_prior[teb])
        b2 = predict_group(mb, gpb, cgt, kk)
        assert np.array_equal(b1["pred"].to_numpy(), b2["pred"].to_numpy(), equal_nan=True)   # 无未来信息
        assert np.allclose(b1["pred"].to_numpy(), dk["pred"].to_numpy(), atol=1e-5, equal_nan=True)
        assert ensemble_year(rn, 2016) and cmd_stitch(argparse.Namespace(round=rn)) == 0
        eb = pd.read_parquet(rdir(rn, "preds") / "oos_ensemble.parquet")
        assert {"pred", "ret", "eps", "g", *bpc} <= set(eb.columns)
        msg.append(f"K={kk}: 落单 {float((size < 2).mean()):.1%}, 验证 IC {[round(d['val_alpha_rank_ic'], 4) for d in db]}, "
                   f"α̃ 与风格暴露最大相关 {cg_max:.1e}")
    # 7) r4c (SPEC.4.19): 单阶段端到端, 两版 (β 读个股摘要 / β 只由状态决定)
    msg_c = []
    # 共性项梯度阻断 (r4e): 只用解释项反传, 编码器与码本不应有梯度, 生成 β 的网络应有
    torch.manual_seed(0)
    me = E2EFactorModel(Fdim, beta_from="state", detach_common=True)
    ae, be, zqe, *_ = me(torch.randn(60, 20, Fdim))
    e2e_terms(ae.detach(), be, zqe, torch.randn(60))[0].backward()
    assert me.quantizer.embedding.weight.grad is None and me.extract.get_h.weight_ih_l0.grad is None
    assert me.film_beta.weight.grad.abs().sum() > 0 and me.state_proj[0].weight.grad.abs().sum() > 0
    for vv, bf, so, ex in (("a", "stock", "r2", {}), ("b", "state", "r2", {}), ("d", "state", "alpha_ic", {}),
                           ("e", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}}),
                           ("f", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5, "stage2_wd": 1.0}, "extra_h": [9, 19],
                                                       "model": {"dropout": 0.3, "feature_dropout": 0.2}, "loss": {"alpha": "tailw"}}),
                           ("g", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}, "label_neutral": "industry",
                                                       "alpha_neutral": "industry", "target_h": 9, "extra_h": [4]}),
                           ("h", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}, "label_neutral": "industry",
                                                       "target_h": 19, "extra_h": [4, 9], "loss": {"aux_w": 2.0},
                                                       "compress": "sup", "compress_dim": 8, "stage0_from": "s0src"}),
                           ("i", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}, "label_neutral": "industry",
                                                       "target_h": 19, "extra_h": [4, 9], "loss": {"aux_w": 2.0}, "model": {"feature_dropout": 0.2},
                                                       "compress": "sup", "compress_dim": 8, "stage0_from": "s0src", "keep_group": "a158"}),
                           ("j", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}, "label_neutral": "industry",
                                                       "target_h": 19, "extra_h": [4, 9], "loss": {"aux_w": 2.0},
                                                       "model": {"feature_dropout": 0.2, "temporal_all": True},
                                                       "compress": "sup", "compress_dim": 8, "stage0_from": "s0src", "keep_group": "a158"}),
                           ("k", "state", "alpha_ic", {"detach_common": True, "hp": {"lr": 3e-5}, "label_neutral": "industry",
                                                       "target_h": 19, "extra_h": [4, 9], "loss": {"aux_w": 2.0},
                                                       "model": {"feature_dropout": 0.2}, "bars": "st4"})):
        rn = f"r4c_selftest_{vv}"
        if ex.get("bars"):                                  # r7: 合成的日内 K 线特征 (每日 4 根, 12 个特征, 含缺失)
            bdir = tmp / "rounds" / "r7_bars" / ex["bars"]
            pm = json.loads((tmp / "rounds" / "pk" / "cache" / "pack" / "meta.json").read_text())
            Dq, Sq = len(pm["dates"]), len(pm["symbols"])
            rb = np.random.default_rng(11)
            fb = rb.normal(2, 5, size=(Dq * 4, Sq, 12)).astype(np.float32)
            fb[rb.random(fb.shape) < 0.02] = np.nan
            bdir.mkdir(parents=True, exist_ok=True)
            np.save(bdir / "feat_bars.npy", fb)
            np.save(bdir / "first_idx_bar.npy", np.zeros(Sq, dtype=np.int32))
            (bdir / "meta.json").write_text(json.dumps({"dates": pm["dates"], "symbols": pm["symbols"], "bars_per_day": 4}))
        ROUNDS[rn] = {"pack": "pk", "domain": None, "years": (2016,), "mode": "e2e", "beta_from": bf, "stop_on": so, **ex}
        if ex.get("compress"):                              # r6: 先就地训一个阶段零压缩网络 (有监督, 8 维), 落在 s0src 轮次下
            s0f = tmp / "rounds" / "s0src" / "checkpoints" / CONFIG / VARIANT / "Y2016" / f"stage0_s{R2.STAGE1_SEED}.pt"
            s0f.parent.mkdir(parents=True, exist_ok=True)
            R2.COMPRESS, R2.COMPRESS_DIM = "sup", 8
            R2.GpuPackR2(tmp / "rounds" / "pk" / "cache" / "pack", VARIANT, H, L, 2016, torch.device("cpu"), stage0=(s0f, None), train_stage0=True)
            assert s0f.exists()
        indf = tmp / "rounds" / "r5" / "inputs" / "industry_pack.npy"
        if ex.get("label_neutral") and not indf.exists():       # r5b: 合成的行业归属 (前 3 只股票无归属)
            shp = np.load(tmp / "rounds" / "pk" / "cache" / "pack" / "labels.npy", mmap_mode="r").shape[:2]
            ind_syn = np.random.default_rng(7).integers(0, 5, size=shp).astype(np.int16)
            ind_syn[:, :3] = -1
            indf.parent.mkdir(parents=True, exist_ok=True)
            np.save(indf, ind_syn)
        for sd in (0, 1):
            assert run_seed(rn, 2016, sd, "cpu") == 0
        lgc, prc, ckc = (rdir(rn, x, 2016) for x in ("logs", "preds", "checkpoints"))
        hc = [json.loads(x) for x in (lgc / "stage2_s0.jsonl").read_text().splitlines()]
        dc = [json.loads(x) for x in (lgc / "stage2_s0_diag.jsonl").read_text().splitlines()]
        want = (lambda d: d["val_one_minus_r2"]) if so == "r2" else (lambda d: -d["val_alpha_rank_ic"])     # 早停值 = 1 − R² 或 −α IC
        assert len(hc) == 2 and all(abs(h["val"] - want(d)) < 1e-5 for h, d in zip(hc, dc)), (hc, dc)
        ckm = torch.load(ckc / "stage2_s0.pt", weights_only=False)
        assert ckm["early_stop"] == ("val_one_minus_r2" if so == "r2" else "val_alpha_rank_ic") and ckm["stage1_from"] is None
        torch.manual_seed(0)
        init = E2EFactorModel(gp.n_feat, seq_len=L, pred_len=L, beta_from=bf).state_dict()
        assert ckm["hp"]["lr"] == ex.get("hp", {}).get("lr", 1e-4) and ckm["hp"]["max_epochs"] == 2 and T1.HP["lr"] == 1e-4
        assert abs(max(h["lr"] for h in hc) - ckm["hp"]["lr"]) / ckm["hp"]["lr"] < 0.5        # 实际用到的学习率量级
        assert tuple(ckm["model"]["quantizer.embedding.weight"].shape) == (512, 8)
        assert not any(k.startswith(("z_prior_norm", "encoder.", "latent_value_head")) for k in init)       # 无先验、无阶段一模块
        dfc = pd.read_parquet(prc / "s0.parquet")
        assert {"pred", "common", "comp", "ret", "code"} <= set(dfc.columns) and np.isfinite(dfc[["pred", "common"]]).all().all()
        assert np.allclose(dfc["comp"], dfc["pred"] + dfc["common"], atol=1e-5)
        gpc = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP,
                        neutral_file=indf if ex.get("label_neutral") else None, stage0=(s0f, None) if ex.get("compress") else None,
                        head_group=ex.get("keep_group"),
                        bars_dir=(tmp / "rounds" / "r7_bars" / ex["bars"]) if ex.get("bars") else None)
        if ex.get("bars"):                                  # r7: 每个样本 = 截至当日末根的最近 20 日 × 4 根, 取自标准化后的特征表
            assert gpc.bars_per_day == 4 and gpc.n_feat == 12 and ckm["bars_per_day"] == 4 and ckm["n_features"] == 12 and ckm["bars"] == "st4"
            dq, sq = gpc.idx_dev["test"][3]
            xq = gpc.batch("test", 3)[2]
            assert tuple(xq.shape) == (len(sq), L * 4, 12) and float(gpc.feat.abs().max()) <= 3.0
            assert torch.equal(xq[:, -1], gpc.feat[dq * 4 + 3, sq]) and torch.equal(xq[:, 0], gpc.feat[(dq - L + 1) * 4, sq])
            assert torch.equal(xq[:, 5], gpc.feat[(dq - L + 1) * 4 + 5, sq])
            keepq = gpc.feat[(dq + 1) * 4:].clone()         # 改动当日之后的 K 线, 当日输入不变 (无未来信息)
            gpc.feat[(dq + 1) * 4:] += 1.0
            assert torch.equal(gpc.batch("test", 3)[2], xq)
            gpc.feat[(dq + 1) * 4:] = keepq
            fbq = np.load(tmp / "rounds" / "r7_bars" / ex["bars"] / "feat_bars.npy")
            mem = np.load(tmp / "rounds" / "pk" / "cache" / "pack" / "member.npy")
            fd_ = np.nonzero((gpc.dates >= pd.Timestamp(R2.TRAIN_START[L])) & (gpc.dates <= pd.Timestamp("2014-12-31")))[0]
            mk = np.zeros_like(mem)
            mk[fd_[0]: fd_[-1] + 1] = mem[fd_[0]: fd_[-1] + 1]
            v0 = fbq[:, :, 0][np.repeat(mk, 4, axis=0)]
            assert abs(float(np.nanmedian(v0)) - gpc.norm["bars"]["feature_median"][0]) < 1e-5 and gpc.norm["bars"]["fit_rows"] == int(mk.sum()) * 4
            tq, jq = dq * 4 + 2, int(sq[0])                 # 抽一格: 标准化值 = 截断((原值 − 中位数) / 尺度), 缺失为 0
            want = 0.0 if np.isnan(fbq[tq, jq, 0]) else float(np.clip((fbq[tq, jq, 0] - gpc.norm["bars"]["feature_median"][0]) / gpc.norm["bars"]["feature_scale"][0], -3, 3))
            assert abs(float(gpc.feat[tq, jq, 0]) - want) < 1e-4
        if ex.get("compress"):                              # 压缩后模型输入是 8 维弱因子, 取值截断在 ±3
            nh = 20 if ex.get("keep_group") else 0          # 分两路: 前 20 列是保留组的标准化值, 后 8 列是弱因子
            assert gpc.n_head == nh and gpc.n_feat == nh + 8 and ckm["n_features"] == nh + 8 and ckm["split_at"] == nh
            assert ckm["compress"] == "sup" and float(gpc.feat.abs().max()) <= 3.0
            assert tuple(ckm["model"]["revin.affine_weight"].shape)[-1] == 8 if "revin.affine_weight" in ckm["model"] else True
            R2.COMPRESS, R2.COMPRESS_DIM = None, 64
            if nh:
                # 保留组 = 不压缩时同一训练包标准化后的前 20 列; 弱因子列 = 只压缩时 (h 版) 的 8 列
                assert torch.equal(gpc.feat[..., :nh], gp.feat[..., :nh])
                R2.COMPRESS, R2.COMPRESS_DIM = "sup", 8
                gz = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP, stage0=(s0f, None))
                R2.COMPRESS, R2.COMPRESS_DIM = None, 64
                assert gz.n_feat == 8 and torch.equal(gpc.feat[..., nh:], gz.feat)
                n_time = nh + 8 if ex["model"].get("temporal_all") else nh
                assert tuple(ckm["model"]["dim_projection.0.weight"].shape) == (64, n_time)       # 时间序列一路的输入列数
                assert ckm["model"]["extract.get_h.weight_ih_l0"].shape[1] == 8                   # 码本一路只读弱因子
        gpc.alpha_neutral = bool(ex.get("alpha_neutral"))
        if ex.get("alpha_neutral"):                     # 模型内行业去均值: 因子值在每个 (日, 行业) 内均值为 0, 且 = 原值 − 行业均值
            ii = np.load(indf)
            gcol = ii[pd.Index(gpc.dates).get_indexer(dfc["date"]), pd.Index(gpc.symbols).get_indexer(dfc["symbol"])]
            assert "pred_raw" in dfc.columns and float(dfc.groupby([dfc["date"], gcol])["pred"].mean().abs().max()) < 1e-5
            assert np.allclose(dfc["pred"], dfc["pred_raw"] - dfc.groupby([dfc["date"], gcol])["pred_raw"].transform("mean"), atol=1e-5)
            assert ckm["alpha_neutral"] == "industry" and ckm["target_h"] == 9
        Lq = L * max(1, gpc.bars_per_day)
        mc = E2EFactorModel(gpc.n_feat, seq_len=Lq, pred_len=Lq, beta_from=bf, detach_common=ex.get("detach_common", False),
                            n_aux=len(ex.get("extra_h", ())), split_at=gpc.n_head, **ex.get("model", {}))
        gpc.extra_h = tuple(ex.get("extra_h", ()))
        if vv == "f":                           # 换主目标周期: 训练 / 验证日减少、主标签换成 10 日, 测试日的 ret 不变
            gt = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP, target_h=9)
            lab_np = np.load(tmp / "rounds" / "pk" / "cache" / "pack" / "labels.npy")
            assert 0 < len(gpc.idx_dev["train"]) - len(gt.idx_dev["train"]) <= 5 and len(gpc.idx_dev["valid"]) - len(gt.idx_dev["valid"]) == 5
            dt, st_ = gt.idx_dev["train"][3]
            assert np.allclose(gt.batch("train", 3)[4][:, H].numpy(), lab_np[dt, st_.numpy(), 9], atol=1e-6)
            assert torch.equal(gt.batch("test", 0)[4][:, H], gpc.batch("test", 0)[4][:, H])
            assert max(d for d, _ in gt.day_index["valid"]) + 9 + 1 == max(d for d, _ in gpc.day_index["valid"]) + H
        if vv == "f":                           # 行业内排序标签: 训练日各行业内原始标签之和为 0, 排序标签 = 行业内收益的秩; 测试日不变
            rng = np.random.default_rng(3)
            ind_np = rng.integers(0, 6, size=lab_np.shape[:2]).astype(np.int16)
            ind_np[:, :3] = -1
            np.save(tmp / "ind.npy", ind_np)
            gn = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP, extra_h=(9,), neutral_file=tmp / "ind.npy")
            dn, sn = gn.idx_dev["train"][5]
            bn = gn.batch("train", 5)[4]
            rawn, gi = bn[:, H].numpy().astype(np.float64), ind_np[dn, sn.numpy()]
            assert (gi >= 0).all() and max(abs(rawn[gi == q].sum()) for q in np.unique(gi)) < 1e-4
            assert np.allclose(rawn, group_demean_np(lab_np[dn, sn.numpy(), H - 1].astype(np.float64), gi), atol=1e-6)
            assert np.allclose(bn[:, H - 1].numpy(), (pd.Series(rawn).rank(pct=True).to_numpy() - 0.5) * 3.46, atol=1e-5)
            x9 = group_demean_np(lab_np[dn, sn.numpy(), 9].astype(np.float64), gi)
            assert np.allclose(bn[:, -1].numpy(), (pd.Series(x9).rank(pct=True).to_numpy() - 0.5) * 3.46, atol=1e-5)
            st0 = gn.idx_dev["test"][0][1]
            assert torch.equal(gn.batch("test", 0)[4][:, H], gn.raw[gn.idx_dev["test"][0][0], st0, H - 1]) and len(st0) == len(gpc.idx_dev["test"][0][1])
        if vv == "f":                           # 多周期辅助头: 预测里带各周期的列; 权重衰减覆盖生效后恢复
            assert {"pred_h9", "pred_h19"} <= set(dfc.columns) and ckm["hp"]["stage2_wd"] == 1.0 and T1.HP["stage2_wd"] == 1e-5
            gx = GpuPackR4(tmp / "rounds" / "pk" / "cache" / "pack", H, L, 2016, torch.device("cpu"), daily, MIN_N_GROUP, extra_h=(9, 19))
            dl, _ = gx.day_index["train"][-1]
            assert bool(torch.isnan(gx.extra_rank[dl, :, 1]).all()) and bool(torch.isfinite(gx.extra_rank[gx.day_index["train"][0][0], :, 1]).any())
        mc.load_state_dict(ckm["model"])
        if gpc.n_head:              # 分两路: 改动保留组的列不影响原型编号 (码本一路只读弱因子), 但会改变 α; 训练态的随机置零不碰弱因子列
            mc.eval()
            xb = gpc.batch("test", 0)[2]
            xp = xb.clone()
            xp[..., : gpc.n_head] += 1.0
            with torch.no_grad():
                o1, o2 = mc(xb), mc(xp)
            assert torch.equal(o1[5], o2[5]) and torch.equal(o1[2], o2[2]) and not torch.allclose(o1[0], o2[0])
            seen = {}
            hk = mc.extract.register_forward_hook(lambda mod, inp, out: seen.__setitem__("x", inp[0].detach().clone()))
            mc.train()
            with torch.no_grad():
                mc(xb)
            xt = seen["x"]
            mc.eval()
            with torch.no_grad():
                mc(xb)
            hk.remove()
            assert torch.allclose(xt, seen["x"], atol=1e-6)        # 码本一路在训练态与推理态收到同样的输入
        c1 = predict_e2e(mc, gpc)
        tec = [d for d, _ in gpc.day_index["test"]]
        gpc.raw[tec] = torch.randn_like(gpc.raw[tec])
        c2 = predict_e2e(mc, gpc)
        assert np.array_equal(c1[["pred", "common"]].to_numpy(), c2[["pred", "common"]].to_numpy())           # 无未来信息
        assert np.allclose(c1["pred"].to_numpy(), dfc["pred"].to_numpy(), atol=1e-5)
        if bf == "state":            # 同一原型的股票共性项相同
            spread = dfc.groupby(["date", "code"])["common"].agg(lambda v: v.max() - v.min()).max()
            assert float(spread) < 1e-5, float(spread)
        assert ensemble_year(rn, 2016) and cmd_stitch(argparse.Namespace(round=rn)) == 0
        ec = pd.read_parquet(rdir(rn, "preds") / "oos_ensemble.parquet")
        assert {"pred", "common", "comp", "ret"} <= set(ec.columns) and "eps" not in ec.columns
        msg_c.append(f"{vv}: 早停值 {[round(h['val'], 4) for h in hc]}, 每日用到原型 {dfc.groupby('date')['code'].nunique().mean():.0f}")
    log(f"SELFTEST PASS (训练跳过小截面 {ck['skipped_days']}; 早停值 = 验证 1−R² {[round(h['val'], 4) for h in hist]}; "
        f"α̃ 与 β_p 最大相关 {cmax:.1e}; 测试期未来数据扰动后 α̃ 不变; r4b {'; '.join(msg)}, 码本训练中未变; "
        f"r4c {'; '.join(msg_c)})")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("seed")
    p.add_argument("--round", required=True, choices=sorted(ROUNDS))
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--device", default="cuda:0")
    for name in ("ensemble", "stitch"):
        q = sub.add_parser(name)
        q.add_argument("--round", required=True, choices=sorted(ROUNDS))
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd != "selftest":
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
    if a.cmd == "seed":
        return run_seed(a.round, a.year, a.seed, a.device)
    return {"ensemble": cmd_ensemble, "stitch": cmd_stitch, "selftest": cmd_selftest}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
