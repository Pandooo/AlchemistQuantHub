"""Factor: US_CMM_MA (0.3.0 / r3 主线, 市场 26 + 会计 50 特征) + US_CMM_MKT (市场 26 特征, 同日程对照) + US_SM_12_2 (标准动量对照)
SPEC: factor/panyue/us_cmm_research/SPEC.md (v0.3.0)

Artifact commands:
  --artifact build-pack:END   — 经 exploration/feature_r1.py build-pack 构建训练 pack (skip_score=True)
  --artifact train:VINTAGES   — 经 exploration/train_r1.py train --variant {ma,mkt} 训练批次 checkpoint (skip_score=True)
  --artifact infer:1          — 经 exploration/train_r1.py infer 做 pack 路径诊断推理 (skip_score=True)
  以上命令不在 calc 内隐式执行 (training_mode=inference_only, SPEC.7.4); calc 只加载 checkpoint 推理。

calc 逐 bar (月末 T) 流程 (SPEC.4.2):
  Dependency 窗口 (274 日价格类 + 1260 日 is_active) → factor_r1 纯函数: 形成期收益 / universe / 26 市场特征
  [US_CMM_MA: + 20 个月末 as-of 会计 matrix (preserve_pit_history, 只给 ann ≤ T 的月末行) → 50 个会计特征 (SPEC.3.2b)]
  → 截面排名映射 → 选 label_cutoff ≤ T 的最新批次 5 个 seed → ẑ → softmax 加权 → 5 seed 均值; 非 universe 位置 NaN。
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse

if "factor_r1" not in sys.modules:
    _module_dir = str(Path(__file__).resolve().parent)
    if _module_dir not in sys.path:
        sys.path.insert(0, _module_dir)
import factor_r1 as FM  # noqa: E402

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROUND_DIR = FM.resolve_round_dir(RESEARCH_DIR)          # SPEC.3.5 ROUND_DIR: AQH_FACTOR_ROUND_DIR > 最新轮次 > r1
CKPT_ROOTS = {v: ROUND_DIR / "checkpoints" / f"us_cmm_{v}" for v in FM.VARIANT_CHARS}   # SPEC.3.5 VARIANTS

_MODEL_CACHE: dict[tuple[str, str], list[torch.nn.Module]] = {}
_CUTOFF_CACHE: dict[str, list[pd.Period]] = {}


def _warn(msg: str) -> None:
    warnings.warn(f"[US_CMM] {msg}", RuntimeWarning, stacklevel=3)


def _available_cutoffs(variant: str) -> list[pd.Period]:
    if variant not in _CUTOFF_CACHE:
        cutoffs = []
        root = CKPT_ROOTS[variant]
        if root.is_dir():
            for p in root.glob("vintage_*"):
                c = FM.parse_vintage_dirname(p.name)
                if c is not None and all((p / f"seed_{s}.pt").exists() for s in FM.SEEDS):
                    cutoffs.append(c)
        _CUTOFF_CACHE[variant] = sorted(cutoffs)
    return _CUTOFF_CACHE[variant]


def _load_models(variant: str, cutoff: pd.Period) -> list[torch.nn.Module]:
    key = (variant, str(cutoff))
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    want_chars = list(FM.VARIANT_CHARS[variant])
    models: list[torch.nn.Module] = []
    for seed in FM.SEEDS:
        path = CKPT_ROOTS[variant] / FM.vintage_dirname(cutoff) / f"seed_{seed}.pt"
        obj = torch.load(path, map_location="cpu", weights_only=False)
        man = obj.get("manifest", {})
        if man.get("schema_version") != FM.CHECKPOINT_SCHEMA_VERSION:
            raise ValueError(f"checkpoint schema 不匹配: {path}")
        if man.get("variant") != variant:                                   # SPEC.3.5 VARIANTS 互斥
            raise ValueError(f"checkpoint 变体 {man.get('variant')!r} != {variant!r}: {path}")
        if list(man.get("char_list", [])) != want_chars:
            raise ValueError(f"checkpoint 特征清单与代码不一致: {path}")
        if pd.Period(man["label_cutoff"], freq="M") != cutoff:
            raise ValueError(f"checkpoint label_cutoff {man['label_cutoff']} != 目录 {cutoff}")
        got_norm = (man.get("hyper") or {}).get("label_transform", "zscore")
        if got_norm != FM.TARGET_NORM:                                       # r1 (z-score) 权重互斥
            raise ValueError(f"checkpoint 标签读法 {got_norm!r} != SPEC TARGET_NORM {FM.TARGET_NORM!r}: {path}")
        if man.get("train_start") != FM.TRAIN_START_MONTH:                  # SPEC.3.4 日程互斥 (r1/r2 权重无此字段)
            raise ValueError(f"checkpoint 训练日程 {man.get('train_start')!r} != SPEC TRAIN_START {FM.TRAIN_START_MONTH!r}: {path}")
        model = FM.CMMNet(n_in=len(want_chars))
        model.load_state_dict(obj["state_dict"])
        model.eval()
        models.append(model)
    _MODEL_CACHE[key] = models
    return models


def _window_arrays(data: dict) -> tuple[dict[str, np.ndarray], pd.DatetimeIndex, pd.Index, np.ndarray, pd.DatetimeIndex]:
    """把 Dependency 窗口对齐到 close 的 (dates, columns), 返回 numpy 数组。"""
    close = data[FM.MX_CLOSE]
    cols = close.columns
    dates = pd.DatetimeIndex(close.index)
    arrays = {}
    for name in FM.PRICE_FIELDS:
        df = data[name]
        if name != FM.MX_CLOSE:
            df = df.reindex(index=close.index, columns=cols)
        arrays[name] = df.to_numpy(dtype=np.float64)
    act_df = data[FM.MX_IS_ACTIVE].reindex(columns=cols)
    act_dates = pd.DatetimeIndex(act_df.index)
    return arrays, dates, cols, act_df.to_numpy(dtype=np.float64), act_dates


def _month_block(data: dict) -> dict | None:
    arrays, dates, cols, act, act_dates = _window_arrays(data)
    if len(dates) < FM.PRICE_WINDOW:
        _warn(f"价格窗口不足: {len(dates)} < {FM.PRICE_WINDOW} (T={dates[-1].date() if len(dates) else '?'})")
        return None
    c = arrays[FM.MX_CLOSE][-FM.PRICE_WINDOW:]
    a = arrays[FM.MX_ADJ][-FM.PRICE_WINDOW:]
    T = dates[-1]
    log_ret = np.diff(FM._safe_log(c * a), axis=0)
    r, mask = FM.formation_block(log_ret)
    valid_count = mask.sum(axis=1)
    pool = FM.universe_mask(act, act_dates, T, valid_count, c[-1])
    return {"T": T, "cols": cols, "pool": pool, "r": r, "mask": mask, "log_ret": log_ret,
            "c": c, "a": a, "v": arrays[FM.MX_VOLUME][-FM.PRICE_WINDOW:], "h": arrays[FM.MX_HIGH][-FM.PRICE_WINDOW:],
            "l": arrays[FM.MX_LOW][-FM.PRICE_WINDOW:], "mc": arrays[FM.MX_MARKET_CAP][-FM.PRICE_WINDOW:], "act": act}


def _acc_panels(data: dict, cols: pd.Index) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """preserve_pit_history 依赖 (MultiIndex(ann, biz) × symbols, ann ≤ T) → {键: (月末 dates[ns], values)}。
    月末消费层 ann == biz, 折叠为单层日期轴后与 feature_r1.load_acc_panels 同形 (同一纯函数消费)。"""
    acc = {}
    for key, name in FM.MX_ACC.items():
        df = data.get(name)
        if df is None:
            continue
        if isinstance(df.index, pd.MultiIndex):
            df = df.droplevel("biz_date") if "biz_date" in df.index.names else df.droplevel(-1)
        df = df.reindex(columns=cols)
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
        df = df.sort_index()
        acc[key] = (df.index.values.astype("datetime64[ns]"), df.to_numpy(dtype=np.float64))
    return acc


def _cmm_calc(data: dict, variant: str) -> pd.Series:
    """US_CMM_MKT / US_CMM_MA 共用: universe → 特征 (按变体) → 排名映射 → 批次 5 seed 推理 → 均值。"""
    blk = _month_block(data)
    if blk is None:
        return pd.Series(np.nan, index=data[FM.MX_CLOSE].columns, dtype=np.float64)
    out = pd.Series(np.nan, index=blk["cols"], dtype=np.float64)
    pool = blk["pool"]
    n_pool = int(pool.sum())
    if n_pool < FM.MIN_CROSS_SECTION:
        _warn(f"T={blk['T'].date()} universe 仅 {n_pool} < {FM.MIN_CROSS_SECTION}, 不出信号")
        return out
    cutoff = FM.select_vintage(blk["T"], _available_cutoffs(variant))
    if cutoff is None:
        _warn(f"T={blk['T'].date()} [{variant}] 无 label_cutoff ≤ T 的完整批次 checkpoint (root={CKPT_ROOTS[variant]}), 返回 NaN")
        return out
    try:
        models = _load_models(variant, cutoff)
    except Exception as exc:  # noqa: BLE001
        _warn(f"T={blk['T'].date()} [{variant}] 批次 {cutoff} checkpoint 加载失败: {exc}")
        return out
    market = FM.market_proxy(blk["log_ret"], pool)
    chars = FM.compute_characteristics(blk["c"], blk["a"], blk["v"], blk["h"], blk["l"], blk["mc"], blk["act"],
                                       blk["log_ret"], market)
    if variant == "ma":
        acc = _acc_panels(data, blk["cols"])
        if len(acc) < len(FM.MX_ACC):
            _warn(f"T={blk['T'].date()} 会计面板缺 {len(FM.MX_ACC) - len(acc)} 个, 对应特征按缺失 (→0) 处理")
        acc_chars = FM.compute_accounting_characteristics(acc, blk["T"], blk["mc"][-1])
        chars = np.concatenate([chars, acc_chars], axis=1)
    x = FM.rank_to_unit(chars, pool)
    idx = np.where(pool)[0]
    xt = torch.from_numpy(x[idx])
    rt = torch.from_numpy(blk["r"][idx])
    mt = torch.from_numpy(blk["mask"][idx])
    with torch.no_grad():
        sigs = [FM.cmm_signal(m(xt), rt, mt).numpy() for m in models]
    out.iloc[idx] = np.mean(np.stack(sigs, axis=0), axis=0)
    return out


def _handle_artifacts(request, variant: str):
    cmds = request.commands or {}
    if "build-pack" in cmds:
        return FactorArtifactResponse(skip_score=True, message="pack 构建请运行 exploration/feature_r1.py build-pack (calc 不隐式构建)",
                                      metrics={"end": list(cmds["build-pack"])})
    if "train" in cmds:
        return FactorArtifactResponse(skip_score=True, message=f"训练请运行 exploration/train_r1.py train --variant {variant} (calc 不隐式训练, training_mode=inference_only)",
                                      metrics={"vintages": list(cmds["train"]), "ckpt_root": str(CKPT_ROOTS[variant])})
    if "infer" in cmds:
        return FactorArtifactResponse(skip_score=True, message=f"pack 路径诊断推理请运行 exploration/train_r1.py infer --variant {variant}")
    return None


class Factor(BaseFactor):
    """US_CMM_MKT — 市场特征版 (r1/r2 主线; 0.3.0 起作 US_CMM_MA 的同日程对照, 训练日程随 SPEC.3.4 一起平移)。"""

    factor_code = "US_CMM_MKT"
    factor_name = "特征管理动量(美股·市场特征版)"
    author = "panyue"
    version = "0.3.0"
    category = "momentum"
    market = "US_STOCK"
    frequency = "M"
    description = "公司市场特征经三隐层FFN得标量ẑ, 对过去[22,252]日231个日对数收益做softmax加权得到的动量信号"
    origin = "research_replication"

    dependencies = (
        Dependency(FM.MX_CLOSE, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_ADJ, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_VOLUME, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_HIGH, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_LOW, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_MARKET_CAP, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_IS_ACTIVE, window=FM.ACTIVE_WINDOW),
    )
    masks = ()
    post_processing = ()   # SPEC.7.2.1: 因子层不做截面处理, 评价层 rank_pct

    def handle_artifacts(self, request):
        return _handle_artifacts(request, "mkt")

    def calc(self, data):
        return _cmm_calc(data, "mkt")


class FactorMA(BaseFactor):
    """US_CMM_MA — 0.3.0 / r3 主线: 市场 26 + 会计 50 特征 (SPEC.3.2 + 3.2b), 会计输入为月末 as-of 消费层 (SPEC.5.1)。"""

    factor_code = "US_CMM_MA"
    factor_name = "特征管理动量(美股·市场+会计特征版)"
    author = "panyue"
    version = "0.3.0"
    category = "momentum"
    market = "US_STOCK"
    frequency = "M"
    description = "公司市场与会计特征(26+50)经三隐层FFN得标量ẑ, 对过去[22,252]日231个日对数收益做softmax加权得到的动量信号"
    origin = "research_replication"

    dependencies = (
        Dependency(FM.MX_CLOSE, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_ADJ, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_VOLUME, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_HIGH, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_LOW, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_MARKET_CAP, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_IS_ACTIVE, window=FM.ACTIVE_WINDOW),
        # SPEC.5.1 会计月末 as-of 消费层 (20 个): preserve_pit_history → calc 拿到 ann ≤ T 的全部月末行, 自行取 T / T−3m…T−36m
        Dependency("gild_us_eq_stock_fininfo_1m_total_assets_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_common_equity_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_total_equity_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_receivables_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_inventories_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_total_liabilities_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_current_ratio_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_quick_ratio_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_total_debt_pct_assets_last", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_sales_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_net_income_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_net_income_incl_disc_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_cogs_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_ocf_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_ni_avail_common_ttm", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_sales_q", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_net_income_q", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_bs_age_days", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_is_age_days", window=1, preserve_pit_history=True),
        Dependency("gild_us_eq_stock_fininfo_1m_derived_age_days", window=1, preserve_pit_history=True),
    )
    masks = ()
    post_processing = ()   # SPEC.7.2.1: 因子层不做截面处理, 评价层 rank_pct

    def handle_artifacts(self, request):
        return _handle_artifacts(request, "ma")

    def calc(self, data):
        return _cmm_calc(data, "ma")


class FactorSM(BaseFactor):
    factor_code = "US_SM_12_2"
    factor_name = "标准动量12-2(美股·与CMM同池同窗)"
    author = "panyue"
    version = "0.3.0"
    category = "momentum"
    market = "US_STOCK"
    frequency = "M"
    description = "与US_CMM同universe同形成期的标准动量: 过去[22,252]日有效日对数收益等权均值 (ẑ≡0的CMM)"
    origin = "research_replication"

    dependencies = (
        Dependency(FM.MX_CLOSE, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_ADJ, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_VOLUME, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_HIGH, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_LOW, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_MARKET_CAP, window=FM.PRICE_WINDOW),
        Dependency(FM.MX_IS_ACTIVE, window=FM.ACTIVE_WINDOW),
    )
    masks = ()
    post_processing = ()

    def calc(self, data):
        blk = _month_block(data)
        if blk is None:
            return pd.Series(np.nan, index=data[FM.MX_CLOSE].columns, dtype=np.float64)
        out = pd.Series(np.nan, index=blk["cols"], dtype=np.float64)
        pool = blk["pool"]
        if int(pool.sum()) < FM.MIN_CROSS_SECTION:
            return out
        sm = FM.sm_signal(blk["r"], blk["mask"])
        out.iloc[np.where(pool)[0]] = sm[pool]
        return out
