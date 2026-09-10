#!/usr/bin/env python3
"""abcm_research faithful 图像三路训练器 (weekly / daily / intraday30m)。

可信源 = tmp/abcm_server (已验证复现); 模型/损失/纯函数在 factor_r2.py; 口径要点:
  · 数据: 6 通道 [high,open,low,close,vwap,turnover] — 价格后复权, vwap=(O+H+L+C)/4,
    turnover=成交额/流通市值(circulation_a×未复权close); 价格 ÷ 窗口末日后复权 close;
    per-position (150,6) 均值中心 MeanAD±7.5 winsorize + zscore (anchor < 2017-01-01)
  · 标签: y_mse=rank_cdf(fwd10) / y_rsq=rank_cdf(fwd20) / y_eval=raw fwd20 (早停)
    ★ r5 例外 (SPEC 1.7.0 §3.3A): 三个标签先对 [1|10 CNE5 风格|32 CNE5S 行业] 逐日
      截面取 OLS 残差再走上述通路; KNN240 训练准入门仍吃**原始** fwd10 不变
  · 训练样本域: server literal finite(y_neu_KNN240) & 日频可用性；分钟路再 AND 8 bar 可用性
  · 训练: 10年窗+1年val / warm-start同seed跨年 / Adam 1e-4 每年新建 / clip15 /
    epochs200 / patience20 (无 warmup) / batch=1 截面日 / 逐 epoch shuffle / 全程 fp32
  · 早停: val 平均 L2 平方形 R² on raw fwd20 (逐截面 zscore), val 裁尾 12;
    ★唯一有意偏离 (SPEC §1 r2 立项记录): y_eval 中 label_end 越过 val 年末的样本置
    NaN (可信源残留 ~9 日探入 serving 年, 违平台前视纪律)
  · seeds = (990203, 3407, 1729, 1447, 42)

用法 (远端, 项目根为 cwd):
  python exploration/train_r2.py build-pack --path daily        # matrix → pack (含 scaler, 一次)
  python exploration/train_r2.py train-stage1 --path weekly --round r3 --year 2017 --seed 990203
  python exploration/train_r2.py build-pack --path weekly --round r5      # r5 自建中性化 pack
  python exploration/train_r2.py dag --path weekly --round r5 --years 2017-2026 \
    --max-parallel 1 --gpu-ids 0 --seeds 990203                           # r5 单卡单 seed 年链
  python exploration/train_r2.py dag --path weekly --round r3 --years 2017-2026 \
    --max-parallel 2 --gpu-ids 0,1
  python exploration/train_r2.py infer --path weekly --round r3 --years 2017-2026
  python exploration/train_r2.py formal                                   # 5 seed 等权 formal
  python exploration/train_r2.py selftest                                 # 合成数据校验 (本地)
  python exploration/train_r2.py smoke --max-symbols 300 --max-epochs 2   # 截断真数据冒烟
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import shlex
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import factor_r2 as FM   # noqa: E402


TRAINING_RECIPES = FM.PATH_RECIPES
R3_VARIANTS = {
    "weekly": "weekly_r3_server_aligned",
    "daily": "daily_r3_faithful",
    "intraday": "intraday30m_r3_faithful",
}
R4_VARIANTS = {
    "weekly": "weekly_r4_alpha8_risk8",
    "daily": "daily_r4_alpha8_risk8",
    "intraday": "intraday30m_r4_alpha8_risk8",
}
# R5 = 监督式风险剥离实验 (SPEC 1.7.0 §3.3A): 骨架逐位继承 R3 weekly, 唯一差异是
# y_mse/y_rsq/y_eval 三个标签改用 MSCI CNE5 中性化残差。只支持 weekly 单路。
R5_VARIANTS = {
    "weekly": "weekly_r5_barra_neutral",
}
# R6 = 成长倾斜 (SPEC §3.3B): 只剥「质量(PB-ROE) + 红利(股息率)」两维, 其余暴露全保留
# (含成长与市值)。与 r5「全剥十风格+行业」相对 —— r5 实测剥太多导致可学信号大幅减少。
R6_VARIANTS = {
    "weekly": "weekly_r6_growth_tilt",
}

# train_r2.py 引入 R4 运行时参数化后文件指纹必然变化。R3 已完成 checkpoint
# 仍锚定下列、在本次修改前冻结的双文件指纹；只对 round=r3 的历史产物兼容，
# R4 永远要求当前代码指纹与显式 head 维度，不能借该白名单混入旧权重。
LEGACY_R3_CODE_SHA256 = {
    "train_r2.py": "aa699d5606fe6fa4bbe9aff780ee52162497689ddb0480d376216c17b5fdd589",
    "factor_r2.py": "e43c6665c26a72a58ed480fb54fcf2e35e6ed9b0030a3bab07a6cdd07ff1df27",
}

# R4 Weekly 已在 2026-07-15 用下列训练器版本完成 50 个正式 checkpoint。
# 后续把同一 8/8 口径扩展到 Daily/Intraday 会改变共享训练器指纹；该冻结值只
# 允许既有 Weekly 只读通过，绝不能让新 path 接受旧代码身份。
LEGACY_R4_WEEKLY_CODE_SHA256 = {
    "train_r2.py": "aaaea5ae27efc66b415119497e324edbad6226c3e933a1a666d2dcb622cd9f22",
    "factor_r2.py": "e43c6665c26a72a58ed480fb54fcf2e35e6ed9b0030a3bab07a6cdd07ff1df27",
}

# R4 Daily/Intraday 已在 2026-07-21 用下列训练器版本完成 100 个正式 checkpoint
# (launch r4-di-20260721T003646Z)。随后 legacy weekly 豁免 pack_identity 的改动
# 再次改变了训练器指纹；该冻结值只允许既有 daily/intraday checkpoint 只读通过。
LEGACY_R4_DAILY_INTRADAY_CODE_SHA256 = {
    "train_r2.py": "7489679e6a8b98d8fc55cbaf78c8a10921ca05e97b9358d89d748f4a994896ee",
    "factor_r2.py": "e43c6665c26a72a58ed480fb54fcf2e35e6ed9b0030a3bab07a6cdd07ff1df27",
}


RECIPE = TRAINING_RECIPES["weekly"]
ROUND_NAME = "r2"
ROUND_DIR = Path(os.environ.get("AQH_FACTOR_ROUND_DIR") or (RESEARCH_DIR / "rounds" / "r2"))
VARIANT = RECIPE.variant
PACK_VARIANT = VARIANT
ALPHA_COUNT = FM.N_ALPHA
RISK_COUNT = FM.N_RISK
PACK_PATH = ROUND_DIR / "cache" / f"pack_{VARIANT}.pt"
CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / VARIANT
SERVING_ROOT = ROUND_DIR / "results" / "stage1_serving" / VARIANT
LOG_DIR = ROUND_DIR / "logs"


def configure_runtime(path: str = "weekly", round_name: str = "r2",
                      variant: str | None = None) -> FM.PathRecipe:
    """为单个 CLI 进程选择 path/round；DAG 子进程显式重复选择，杜绝串目录。"""
    global RECIPE, ROUND_NAME, ROUND_DIR, VARIANT, PACK_VARIANT
    global ALPHA_COUNT, RISK_COUNT, PACK_PATH, CKPT_ROOT, SERVING_ROOT, LOG_DIR
    if path not in TRAINING_RECIPES:
        raise ValueError(f"未知 path={path}; 可选 {sorted(TRAINING_RECIPES)}")
    RECIPE = TRAINING_RECIPES[path]
    ROUND_NAME = round_name
    env_round = os.environ.get("AQH_FACTOR_ROUND_DIR")
    ROUND_DIR = Path(env_round) if env_round else RESEARCH_DIR / "rounds" / round_name
    if round_name == "r4":
        canonical_variant = R4_VARIANTS[path]
        if variant is not None and variant != canonical_variant:
            raise ValueError(
                f"r4 variant 必须为 {canonical_variant!r}，收到 {variant!r}"
            )
        VARIANT = canonical_variant
        ALPHA_COUNT, RISK_COUNT = 8, 8
        # 头数不参与 pack 构造。逐 path 复用对应 R3 不可变数据包，确保 R4
        # 与同 path R3 除头维度外没有任何样本/标签/scaler 差异。
        PACK_VARIANT = R3_VARIANTS[path]
        path_override = f"AQH_R4_{path.upper()}_PACK_PATH"
        r4_pack_override = (
            os.environ.get(path_override) or os.environ.get("AQH_R4_PACK_PATH")
        )
        PACK_PATH = (
            Path(r4_pack_override) if r4_pack_override
            else ROUND_DIR.parent / "r3" / "cache" / f"pack_{PACK_VARIANT}.pt"
        )
    elif round_name == "r6":
        if path not in R6_VARIANTS:
            raise ValueError(f"r6 只覆盖 weekly 单路 (SPEC §3.3B), 收到 path={path!r}")
        canonical_variant = R6_VARIANTS[path]
        if variant is not None and variant != canonical_variant:
            raise ValueError(f"r6 variant 必须为 {canonical_variant!r}，收到 {variant!r}")
        VARIANT = canonical_variant
        ALPHA_COUNT, RISK_COUNT = FM.N_ALPHA, FM.N_RISK
        PACK_VARIANT = VARIANT
        PACK_PATH = ROUND_DIR / "cache" / f"pack_{PACK_VARIANT}.pt"
    elif round_name == "r5":
        if path not in R5_VARIANTS:
            raise ValueError(
                f"r5 只覆盖 weekly 单路 (SPEC §3.3A), 收到 path={path!r}"
            )
        canonical_variant = R5_VARIANTS[path]
        if variant is not None and variant != canonical_variant:
            raise ValueError(
                f"r5 variant 必须为 {canonical_variant!r}，收到 {variant!r}"
            )
        VARIANT = canonical_variant
        # 头宽与 R3 一致 (16α+16risk); 标签口径差异使 pack 不可与 R3 共用, 必须自建。
        ALPHA_COUNT, RISK_COUNT = FM.N_ALPHA, FM.N_RISK
        PACK_VARIANT = VARIANT
        PACK_PATH = ROUND_DIR / "cache" / f"pack_{PACK_VARIANT}.pt"
    else:
        VARIANT = variant or (
            R3_VARIANTS[path] if round_name == "r3" else RECIPE.variant
        )
        PACK_VARIANT = VARIANT
        ALPHA_COUNT, RISK_COUNT = FM.N_ALPHA, FM.N_RISK
        PACK_PATH = ROUND_DIR / "cache" / f"pack_{PACK_VARIANT}.pt"
    CKPT_ROOT = ROUND_DIR / "checkpoints" / "stage1" / VARIANT
    SERVING_ROOT = ROUND_DIR / "results" / "stage1_serving" / VARIANT
    LOG_DIR = ROUND_DIR / "logs"
    return RECIPE


def _is_clean_r3_round() -> bool:
    """r3 的三路径都从 2017 冷启，并保持严格的同 seed 年链。"""
    return ROUND_NAME == "r3"


def _is_clean_faithful_round() -> bool:
    """r3/r4/r5/r6 均为 2017 clean-start、同 seed 严格年度链。"""
    return ROUND_NAME in {"r3", "r4", "r5", "r6"}


def _is_r5_round() -> bool:
    """r5 = CNE5 全风格+行业中性化标签轮次 (SPEC §3.3A)。"""
    return ROUND_NAME == "r5"


def _is_r6_round() -> bool:
    """r6 = 成长倾斜轮次 (SPEC §3.3B): 只剥质量(PB-ROE)与红利(股息率)。"""
    return ROUND_NAME == "r6"


def _is_neutralized_round() -> bool:
    return _is_r5_round() or _is_r6_round()

# 依赖 matrix (全部 ricequant 日线域; 宽留存 → 不需要 universe/ST/suspended)
MX_HIGH = "ricequant_cn_eq_stock_quote_1d_high"
MX_OPEN = "ricequant_cn_eq_stock_quote_1d_open"
MX_LOW = "ricequant_cn_eq_stock_quote_1d_low"
MX_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
MX_ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
MX_AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
MX_VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
MX_CIRC = "ricequant_cn_eq_stock_shares_1d_circulation_a"

# R5 标签中性化专用 (SPEC 1.7.0 §3.3A / §5); 只进标签, 不进模型输入张量。
# ★ 逐项字面量, 不用 f-string 生成 —— cloud_deploy 打包器按 AST 字符串常量提取数据
# 载荷集, 计算式命名会让这些 matrix 静默漏传 (featurize SKILL §5.3.2 同类教训)。
MX_CNE5_BETA = "mkt_cn_eq_stock_barra_cne5_1d_beta"
MX_CNE5_MOMENTUM = "mkt_cn_eq_stock_barra_cne5_1d_momentum"
MX_CNE5_SIZE = "mkt_cn_eq_stock_barra_cne5_1d_size"
MX_CNE5_EARNINGS_YIELD = "mkt_cn_eq_stock_barra_cne5_1d_earnings_yield"
MX_CNE5_RESIDUAL_VOLATILITY = "mkt_cn_eq_stock_barra_cne5_1d_residual_volatility"
MX_CNE5_GROWTH = "mkt_cn_eq_stock_barra_cne5_1d_growth"
MX_CNE5_BOOK_TO_PRICE = "mkt_cn_eq_stock_barra_cne5_1d_book_to_price"
MX_CNE5_LEVERAGE = "mkt_cn_eq_stock_barra_cne5_1d_leverage"
MX_CNE5_LIQUIDITY = "mkt_cn_eq_stock_barra_cne5_1d_liquidity"
MX_CNE5_NON_LINEAR_SIZE = "mkt_cn_eq_stock_barra_cne5_1d_non_linear_size"
MX_CNE5_INDUSTRY = "mkt_cn_eq_stock_barra_cne5_1d_industry"
MX_CNE5_DIVIDEND_YIELD = "mkt_cn_eq_stock_barra_cne5_1d_dividend_yield"
# r6 剥离维度: 质量(PB-ROE standard 因子) + 红利(股息率)。PB-ROE 是 factor result 域
# 产物不是 matrix, 按 P3 「result 结构统一可自由读」直接读取。
PB_ROE_RESULT_REL = "value/recon_pb_roe/score.parquet"
# 股息率脏值门限: 供应商全期 110 个点 (0.00063%) 超过 100 (最大 10000), 是不可能的
# 股息率; 超门限一律置缺失, 不参与回归 (matrix 层按纪律不改数值, 在此消费端处理)。
DIVIDEND_YIELD_MAX = 100.0
# 顺序即设计阵列序, 与 SPEC §3.3A 风格表一一对应
MX_CNE5_STYLES = (
    MX_CNE5_BETA, MX_CNE5_MOMENTUM, MX_CNE5_SIZE, MX_CNE5_EARNINGS_YIELD,
    MX_CNE5_RESIDUAL_VOLATILITY, MX_CNE5_GROWTH, MX_CNE5_BOOK_TO_PRICE,
    MX_CNE5_LEVERAGE, MX_CNE5_LIQUIDITY, MX_CNE5_NON_LINEAR_SIZE,
)
CNE5_MATRIX_NAMES = (*MX_CNE5_STYLES, MX_CNE5_INDUSTRY)

INTRADAY_FIELDS = ("high", "open", "low", "close", "amount", "avgprice")
DAILY_MATRIX_NAMES = (
    MX_HIGH, MX_OPEN, MX_LOW, MX_CLOSE, MX_ADJ,
    MX_AMOUNT, MX_VOLUME, MX_CIRC,
)
PREFLIGHT_START = pd.Timestamp("2006-01-04")
PREFLIGHT_THROUGH = pd.Timestamp("2026-01-01")


def _intraday_matrix(field: str, slot: int) -> str:
    return f"ricequant_cn_cs_quote_30m_{field}_slot{slot}"


def _required_matrix_names(path: str) -> tuple[str, ...]:
    if path not in TRAINING_RECIPES:
        raise ValueError(f"未知 path={path}")
    names = list(DAILY_MATRIX_NAMES)
    if _is_r5_round():
        names.extend(CNE5_MATRIX_NAMES)
    if _is_r6_round():
        names.append(MX_CNE5_DIVIDEND_YIELD)
    if path == "intraday":
        names.extend(
            _intraday_matrix(field, slot)
            for field in INTRADAY_FIELDS
            for slot in range(8)
        )
    return tuple(names)

def _log(msg: str) -> None:
    print(f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _legacy_matrix_bounds(path: Path) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    """迁移期旧单文件只读 index 列，避免为 coverage 门控加载宽表。"""
    frame = pd.read_parquet(path, columns=[])
    if isinstance(frame.index, pd.MultiIndex):
        level = "ann_date" if "ann_date" in frame.index.names else frame.index.names[0]
        dates = frame.index.get_level_values(level)
    else:
        dates = frame.index
    dates = pd.to_datetime(dates, errors="coerce")
    dates = dates[~pd.isna(dates)]
    if len(dates) == 0:
        return None, None
    return pd.Timestamp(dates.min()).normalize(), pd.Timestamp(dates.max()).normalize()


def _matrix_storage_bounds(matrix_root: Path, name: str) -> tuple[
        str, pd.Timestamp | None, pd.Timestamp | None, int]:
    """复用 matrix store 的物理布局契约，并逐文件读取 parquet footer。"""
    from quant_core.matrix import store
    import pyarrow.parquet as pq

    partition_dir = store.matrix_dir(matrix_root, name)
    files = store.list_data_files(partition_dir)
    if files:
        # store 负责合法文件名/普通文件/目录优先级；footer read 排除零字节或损坏文件。
        for path in files:
            pq.read_schema(path)
        return (
            "partitioned",
            store.coverage_start(partition_dir),
            store.watermark(partition_dir),
            len(files),
        )

    legacy = matrix_root / f"{name}.parquet"
    if legacy.is_file():
        pq.read_schema(legacy)
        start, end = _legacy_matrix_bounds(legacy)
        return "legacy", start, end, 1
    raise FileNotFoundError(name)


def cmd_data_preflight(args) -> int:
    """消费前强制读取 matrix 元数据；分钟路必须 48/48 canonical slots。"""
    names = _required_matrix_names(RECIPE.path)
    matrix_root = ROOT / ".data" / "matrix"
    require_start = pd.Timestamp(
        getattr(args, "require_start", None) or PREFLIGHT_START
    ).normalize()
    require_through = pd.Timestamp(
        getattr(args, "require_through", None)
        or getattr(args, "end", None)
        or PREFLIGHT_THROUGH
    ).normalize()
    missing_metadata: list[str] = []
    missing_data: list[str] = []
    invalid: list[str] = []
    corrupt: list[str] = []
    short_coverage: list[str] = []
    storage_modes: dict[str, int] = {}
    for name in names:
        md = matrix_root / f"{name}.md"
        if not md.exists():
            missing_metadata.append(name)
        else:
            text = md.read_text(encoding="utf-8")
            if not text.strip() or any(
                f"## {section}." not in text for section in range(1, 5)
            ):
                invalid.append(name)

        try:
            mode, start, end, _ = _matrix_storage_bounds(matrix_root, name)
        except FileNotFoundError:
            missing_data.append(name)
            continue
        except Exception as exc:  # footer/schema 损坏必须 fail-closed
            corrupt.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        storage_modes[mode] = storage_modes.get(mode, 0) + 1
        if start is None or end is None or start > require_start or end < require_through:
            short_coverage.append(
                f"{name}[{start.date() if start is not None else 'None'}→"
                f"{end.date() if end is not None else 'None'}]"
            )

    if missing_metadata or missing_data or invalid or corrupt or short_coverage:
        detail = []
        if missing_metadata:
            detail.append(
                f"缺 metadata {len(missing_metadata)} 个，示例={missing_metadata[:8]}"
            )
        if missing_data:
            detail.append(f"缺 parquet {len(missing_data)} 个，示例={missing_data[:8]}")
        if invalid:
            detail.append(f"metadata 契约不完整 {len(invalid)} 个，示例={invalid[:8]}")
        if corrupt:
            detail.append(f"parquet/footer 损坏 {len(corrupt)} 个，示例={corrupt[:3]}")
        if short_coverage:
            detail.append(
                f"覆盖不足 {len(short_coverage)} 个，要求 <= {require_start.date()} "
                f"且 >= {require_through.date()}，示例={short_coverage[:5]}"
            )
        raise FileNotFoundError(
            f"{RECIPE.path} data-preflight 失败: {'; '.join(detail)}。"
            "禁止用替代 matrix、直读 raw 或缩参数绕过。"
        )
    intraday_count = len(names) - len(DAILY_MATRIX_NAMES)
    _log(
        f"data-preflight: path={RECIPE.path} metadata={len(names)}/{len(names)}"
        f" data={len(names)}/{len(names)} coverage={require_start.date()}→"
        f"{require_through.date()} modes={storage_modes}"
        + (f" (intraday slots={intraday_count}/48)" if RECIPE.path == "intraday" else "")
    )
    return 0


# ══════════════════════════════════════════════════════════════════════════
# Pack 构建 (matrix → 原始字段面板 + 标签 + scaler)
# ══════════════════════════════════════════════════════════════════════════

def _load_wide(name: str) -> pd.DataFrame:
    """MatrixAdapter 读全历史 → wide [date × symbol] (双索引取 ann_date 层去重)。"""
    from quant_core.data.adapter import MatrixAdapter
    df = MatrixAdapter(ROOT / ".data" / "matrix").get_matrix(name)
    if isinstance(df.index, pd.MultiIndex):
        idx = pd.to_datetime(df.index.get_level_values(0))
        df = df.copy()
        df.index = idx
        df = df[~df.index.duplicated(keep="last")]
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def _forward_returns(close_adj: np.ndarray, horizon: int) -> np.ndarray:
    """T+1 到 T+1+horizon 的 forward return，镜像 server compute_forward_returns。"""
    T, N = close_adj.shape
    out = np.full((T, N), np.nan, dtype=np.float64)
    if T <= horizon + 1:
        return out
    num = close_adj[horizon + 1:]
    den = close_adj[1: T - horizon]
    with np.errstate(invalid="ignore", divide="ignore"):
        out[: T - horizon - 1] = num / den - 1.0
    return out


def _load_r6_exposures(dates: pd.DatetimeIndex, syms: list[str]) -> tuple[np.ndarray, dict]:
    """r6 剥离维度: [质量(PB-ROE), 红利(股息率)] → (T, N, 2)。

    · PB-ROE 取 standard factor result (`.data/factor/result/value/recon_pb_roe`),
      是**月频**截面 (月末), 按月末值前向填充到每个交易日; 填充上限 63 个交易日
      (约 3 个月) —— 超过即视为失效置缺失, 避免末端用陈旧值 (该 standard 分数
      当前只到 2026-03-31, 训练标签止于 2025 年底故不受影响)。
    · 股息率取 CNE5 同源 matrix, 超过 DIVIDEND_YIELD_MAX 的供应商脏值置缺失。
    """
    from quant_core.runtime import paths

    pb_path = paths.factor_result_root() / PB_ROE_RESULT_REL
    if not pb_path.exists():
        raise FileNotFoundError(f"r6 需要 PB-ROE standard 分数, 未找到: {pb_path}")
    pb = pd.read_parquet(pb_path)
    if isinstance(pb.index, pd.MultiIndex):
        pb = pb.copy()
        pb.index = pb.index.get_level_values(0)
        pb = pb[~pb.index.duplicated(keep="last")]
    pb.index = pd.to_datetime(pb.index).normalize()
    pb = pb.sort_index().reindex(columns=syms)
    pb_daily = pb.reindex(index=pb.index.union(dates)).ffill(limit=63).reindex(index=dates)
    n_pb = int(pb_daily.notna().sum(axis=1).median())
    _log(f"r6 质量维 PB-ROE: 源 {len(pb)} 个月末截面 → 日频 ffill(≤63日), "
         f"逐日非空中位 {n_pb}")

    dy = _load_wide(MX_CNE5_DIVIDEND_YIELD).reindex(index=dates, columns=syms)
    dirty = int((dy > DIVIDEND_YIELD_MAX).sum().sum())
    dy = dy.mask(dy > DIVIDEND_YIELD_MAX)
    n_dy = int(dy.notna().sum(axis=1).median())
    _log(f"r6 红利维 股息率: 剔除 >{DIVIDEND_YIELD_MAX:.0f} 的脏值 {dirty} 个, "
         f"逐日非空中位 {n_dy}")

    # ★ 暴露先做逐日截面秩变换再进回归 (2026-09-09 实测必需)。
    # OLS 只保证 Pearson 正交, 不保证秩正交; 而因子评价用的是秩 (IC/分层)。红利维是
    # 零膨胀右偏分布 (28.6% 为 0 即不分红, 中位 0.49 而 99 分位 6.65), 直接用原值回归
    # 时残差与股息率的秩相关仍有 +0.038、与 PB-ROE 有 +0.068, 剥不干净甚至符号翻转。
    # 秩变换后分布均匀, 线性回归才能在秩层面有效剥离 (CNE5 十风格本身已是标准化暴露,
    # 所以 r5 无此问题)。代价: 丢失量级信息 (股息率 10% 与 1% 压成排名差), 对"不暴露于
    # 红利"这一目标可接受。
    expo = np.stack([
        FM.rank_cdf(pb_daily.to_numpy(dtype=np.float64)).astype(np.float64),
        FM.rank_cdf(dy.to_numpy(dtype=np.float64)).astype(np.float64),
    ], axis=2)
    prov = {
        "quality": f"factor_result:{PB_ROE_RESULT_REL} (月频 ffill<=63 交易日)",
        "dividend": MX_CNE5_DIVIDEND_YIELD,
        "dividend_dirty_dropped": dirty,
        "industry_in_design": False,
        "exposure_transform": "逐日截面 rank_cdf (秩正交所必需)",
        "note": "只剥质量与红利; 成长/市值/动量等暴露全部保留 (SPEC §3.3B)",
    }
    return expo, prov


def _cne5_design_matrix(expo_t: np.ndarray, industry_t: np.ndarray | None,
                        industry_codes: np.ndarray | None) -> np.ndarray:
    """单日设计阵 `[1 | 连续暴露 | (可选) 行业哑变量]`。

    r5 (§3.3A): 暴露 = CNE5 十风格, 带 32 行业哑变量。
    r6 (§3.3B): 暴露 = [质量(PB-ROE), 红利(股息率)], **不带**行业 —— 本轮目标是暴露
                成长, 而成长股天然集中在少数行业, 剥行业会连带削掉要保留的成长暴露。

    截距与行业哑变量满秩共线 (哑变量按行求和恒为 1) — 不做 drop-one, 由
    lstsq 最小范数解吸收; 拟合值与残差对该共线唯一。
    """
    n = expo_t.shape[0]
    blocks = [np.ones((n, 1)), expo_t]
    if industry_t is not None and industry_codes is not None:
        blocks.append((industry_t[:, None] == industry_codes[None, :]).astype(np.float64))
    return np.concatenate(blocks, axis=1)


def _cne5_neutralize(labels: dict[str, np.ndarray], styles: np.ndarray,
                     industry: np.ndarray | None,
                     fit_mask: np.ndarray) -> dict[str, np.ndarray]:
    """逐交易日截面把标签对 CNE5 风险空间取 OLS 残差 (SPEC 1.7.0 §3.3A)。

    Parameters
    ----------
    labels : 标签名 → (T, N) 原始标签 (NaN 表示无标签)
    styles : (T, N, 10) CNE5 风格暴露, 取信号日 t 当日值
    industry : (T, N) CNE5S 行业编号
    fit_mask : (T, N) bool —— **回归拟合域, 必须等于训练准入域**

    ★ 拟合域必须与训练准入域一致 (2026-09-08 修正)。OLS 残差只在**拟合样本内**
    与自变量正交; 若在比训练域更宽的样本上拟合, 被排除的那批样本会主导风险因子
    系数, 减掉后网络真正看到的残差反而获得一个大的反向暴露。实测 2017-02-15:
    在「有暴露+有标签」的 3,109 只上拟合、训练只吃 2,813 只时, 被排除的 296 只
    次新/停牌股 (fwd20 均值 +24.6%, 市值暴露 −1.79) 把市值系数从 +0.0042 拽到
    −0.0178 (符号相反), 训练样本上残差与市值的秩相关由原始标签的 −0.027 恶化到
    **+0.405**; 改在训练域拟合后为 +0.002。

    Returns
    -------
    残差字典 (仅 fit_mask 且标签有效处有值, 其余 NaN)

    单日可用样本 < MIN_CROSS_SECTION 时整日残差置 NaN (与 rank_cdf /
    eval_rsquare 的最小截面纪律一致)。
    """
    if industry is not None:
        finite_ind = np.isfinite(industry)
        industry_codes = np.unique(industry[finite_ind]).astype(np.float64)
        if industry_codes.size == 0:
            raise ValueError("行业编号全缺, 无法构造哑变量")
        n_ind = int(industry_codes.size)
    else:
        industry_codes = None
        n_ind = 0
    _log(f"标签中性化: {styles.shape[2]} 个连续暴露 + {n_ind} 行业哑变量 + 截距 "
         f"= {1 + styles.shape[2] + n_ind} 列; "
         f"拟合域 = 训练准入域 ({int(fit_mask.sum()):,} 个样本)")

    names = list(labels)
    resid = {name: np.full_like(labels[name], np.nan, dtype=np.float64)
             for name in names}
    n_days = n_skipped = 0
    for t in range(styles.shape[0]):
        fit_t = fit_mask[t]
        if not fit_t.any():
            continue
        # 逐标签的有效行不同 (fwd10 与 fwd20 末端截断长度不同), 但设计阵共享。
        for name in names:
            m = fit_t & np.isfinite(labels[name][t])
            k = int(m.sum())
            if k < FM.MIN_CROSS_SECTION:
                n_skipped += 1
                continue
            design = _cne5_design_matrix(
                styles[t, m],
                industry[t, m] if industry is not None else None,
                industry_codes,
            )
            y = labels[name][t, m].astype(np.float64)
            beta, *_ = np.linalg.lstsq(design, y, rcond=None)
            resid[name][t, m] = y - design @ beta
        n_days += 1
    _log(f"CNE5 中性化完成: {n_days} 个交易日, 截面不足跳过 {n_skipped} 个 (日×标签)")
    return resid


def _server_daily_returns(close_adj: np.ndarray) -> np.ndarray:
    """显式复刻 pandas ``close.pct_change()`` 的历史 pad 语义。"""
    # 原版 pandas 默认 fill_method='pad'；显式拆成 ffill + no-fill，避免 pandas 版本漂移。
    return pd.DataFrame(close_adj).ffill().pct_change(fill_method=None) \
        .to_numpy(dtype=np.float64)


def _server_feat_day_availability(daily_raw: np.ndarray,
                                  dates: np.ndarray,
                                  ref_end: str = FM.REF_END) -> np.ndarray:
    """复刻 ``preprocess_features(...).feat_day`` 的末日可用性。

    六字段逐列 ``ffill(limit=5)``，用 pre-2017 全量样本拟合 per-field
    MeanAD±7.5 与 zscore，NaN→0 后任一维非 0 即主路可用。这里只返回
    mask，不保存 NN 不消费的 day 向量。
    """
    if daily_raw.ndim != 3:
        raise ValueError(f"daily_raw 应为 (T,N,F)，收到 {daily_raw.shape}")
    T, N, F = daily_raw.shape
    dates = np.asarray(dates)
    if dates.shape != (T,):
        raise ValueError(f"dates shape {dates.shape} != {(T,)}")
    ref = dates < np.datetime64(ref_end)
    available = np.zeros((T, N), dtype=bool)
    for f in range(F):
        slab = pd.DataFrame(daily_raw[:, :, f]).ffill(limit=5) \
            .to_numpy(dtype=np.float64)
        slab[~np.isfinite(slab)] = np.nan
        slab[np.abs(slab) > 3.0e38] = np.nan
        vals = slab[ref]
        vals = vals[~np.isnan(vals)]
        if len(vals) >= 100:
            mean_c = float(np.mean(vals))
            mad = max(float(np.mean(np.abs(vals - mean_c))), 1e-8)
            lo, hi = mean_c - FM.MAD_MULT * mad, mean_c + FM.MAD_MULT * mad
            kept = vals[(vals >= lo) & (vals <= hi)]
            mu = float(np.mean(kept)) if len(kept) else 0.0
            std = max(float(np.std(kept)), 1e-8) if len(kept) else 1.0
            slab = (np.clip(slab, lo, hi) - mu) / std
        available |= np.nan_to_num(
            slab, nan=0.0, posinf=0.0, neginf=0.0) != 0.0
    return available


def _server_knn240_availability(close_adj: np.ndarray, fwd10: np.ndarray,
                                feat_day_available: np.ndarray,
                                device_name: str = "auto",
                                allow_cpu_large: bool = False,
                                corr_window: int = 240,
                                top_k: int = 30) -> np.ndarray:
    """复刻 `finite(y_neu_knn240)`，只保留 NN 实际消费的 availability。

    server 的 y_neu 数值不进入 Stage-1 loss，但 top30 同伴 fwd10 的非退化性参与
    非空判定，所以不能用简单 listed-days 门槛替代。CUDA 路用同一数学的 float32
    矩阵乘/TopK；CPU 路只供小样本 selftest，防误在本机对全市场跑数十小时。
    """
    T, N = close_adj.shape
    daily_ret = _server_daily_returns(close_adj)
    out = np.zeros((T, N), dtype=bool)

    if device_name == "auto":
        device_name = "cuda" if torch.cuda.is_available() else "cpu"
    device = torch.device(device_name)
    if device.type == "cpu" and N > 1000 and not allow_cpu_large:
        raise RuntimeError(
            f"KNN240 exact mask 为 {T}×{N} 全市场任务，CPU 路被围栏阻止；"
            "请在 CUDA 机器 build-pack，或仅对小截面显式 --allow-cpu-knn"
        )

    _log(f"计算 server literal KNN240 availability: T={T} N={N} device={device}")
    if device.type == "cuda":
        r = torch.from_numpy(np.ascontiguousarray(daily_ret, dtype=np.float32)).to(device)
        fwd = torch.from_numpy(np.ascontiguousarray(fwd10, dtype=np.float32)).to(device)
        result = torch.zeros((T, N), dtype=torch.bool, device=device)
        for t in range(corr_window, T):
            win = r[t - corr_window:t]
            col_valid = torch.isfinite(win).all(dim=0)
            idx = torch.nonzero(col_valid, as_tuple=False).squeeze(1)
            if idx.numel() < top_k + 1:
                continue
            w = win[:, idx]
            wc = w - w.mean(dim=0, keepdim=True)
            wn = wc / torch.clamp(wc.std(dim=0, unbiased=False, keepdim=True), min=1e-12)
            corr = (wn.transpose(0, 1) @ wn) / float(corr_window)
            corr.fill_diagonal_(float("-inf"))
            nbr = torch.topk(corr, k=top_k, dim=1, largest=True, sorted=False).indices
            fm = fwd[t, idx]
            peer = fm[nbr]
            finite = torch.isfinite(peer)
            count = finite.sum(dim=1)
            safe = torch.where(finite, peer, torch.zeros_like(peer))
            mu = safe.sum(dim=1) / torch.clamp(count, min=1)
            var = torch.where(finite, (peer - mu[:, None]) ** 2,
                              torch.zeros_like(peer)).sum(dim=1) / torch.clamp(count, min=1)
            ok = torch.isfinite(fm) & (torch.sqrt(var) > 1e-12)
            result[t, idx[ok]] = True
            if t % 100 == 0:
                _log(f"KNN240 {t}/{T}: history_ok={idx.numel()} mask={int(ok.sum())}")
        out = result.cpu().numpy()
    else:
        for t in range(corr_window, T):
            win = daily_ret[t - corr_window:t].astype(np.float64)
            idx = np.where(np.isfinite(win).all(axis=0))[0]
            if len(idx) < top_k + 1:
                continue
            w = win[:, idx]
            wc = w - w.mean(axis=0, keepdims=True)
            wn = wc / np.maximum(wc.std(axis=0, keepdims=True), 1e-12)
            corr = (wn.T @ wn) / corr_window
            np.fill_diagonal(corr, -np.inf)
            nbr = np.argpartition(-corr, top_k, axis=1)[:, :top_k]
            fm = fwd10[t, idx]
            peer = fm[nbr]
            with np.errstate(invalid="ignore"):
                sd = np.nanstd(peer, axis=1)
            ok = np.isfinite(fm) & (sd > 1e-12)
            out[t, idx[ok]] = True
    out &= feat_day_available.astype(bool)
    _log(f"KNN240 availability 完成: {int(out.sum())} 个 stock-day")
    return out


def cmd_knn_parity(args) -> int:
    """真数据小切片上比较 server float64/argpartition 与 CUDA 加速 availability。"""
    cmd_data_preflight(args)
    if not torch.cuda.is_available():
        raise RuntimeError("knn-parity 必须在 CUDA 机器运行")
    close = _load_wide(MX_CLOSE)
    adj = _load_wide(MX_ADJ).reindex(index=close.index, columns=close.columns)
    end = pd.Timestamp(args.end)
    dates = close.index[close.index <= end][-args.days:]
    c = close.reindex(index=dates).to_numpy(dtype=np.float64)
    a = adj.reindex(index=dates).to_numpy(dtype=np.float64)
    c_adj = c * a
    coverage = np.isfinite(c_adj).sum(axis=0)
    keep = np.argsort(-coverage)[: args.max_symbols]
    c_adj = c_adj[:, keep]
    fwd10 = _forward_returns(c_adj, FM.SHORT_HORIZON)
    gate = np.ones_like(c_adj, dtype=bool)
    kwargs = dict(corr_window=args.corr_window, top_k=args.top_k)
    cpu = _server_knn240_availability(
        c_adj, fwd10, gate, device_name="cpu", allow_cpu_large=True, **kwargs)
    gpu = _server_knn240_availability(
        c_adj, fwd10, gate, device_name="cuda", allow_cpu_large=True, **kwargs)
    mismatch = int(np.count_nonzero(cpu != gpu))
    total = int(cpu.size)
    _log(f"KNN parity: window={dates[0].date()}→{dates[-1].date()} "
         f"shape={cpu.shape} mismatch={mismatch}/{total}")
    if mismatch:
        raise AssertionError(
            f"CUDA KNN availability 与 server float64 路不一致: {mismatch}/{total}"
        )
    return 0


def _load_intraday_bars(dates: pd.DatetimeIndex, syms: list[str]) -> np.ndarray:
    """48 个 canonical slot matrix → (T,N,6,8) raw bars；缺任一项即响亮失败。"""
    names = [_intraday_matrix(field, slot)
             for field in INTRADAY_FIELDS for slot in range(8)]
    missing = [name for name in names
               if not (ROOT / ".data" / "matrix" / f"{name}.md").exists()]
    if missing:
        raise FileNotFoundError(
            "intraday faithful build-pack 缺 48-slot matrix，禁止用 vol30 替代；"
            f"缺 {len(missing)}/{len(names)} 个，示例: {missing[:6]}。"
            "请先走 /auto-data:matrix class-base 构建 + align/dq。"
        )
    out = np.full((len(dates), len(syms), 6, 8), np.nan, dtype=np.float32)
    # server 通道顺序 [high,open,low,close,amount,vwap]；matrix 字段 avgprice → vwap。
    for ci, field in enumerate(INTRADAY_FIELDS):
        for slot in range(8):
            df = _load_wide(_intraday_matrix(field, slot))
            out[:, :, ci, slot] = df.reindex(
                index=dates, columns=syms).to_numpy(dtype=np.float32)
    return out


def cmd_build_pack(args) -> int:
    # r5 必须自建 pack: 标签口径改变使其与 R3 pack 语义不同, 且训练器指纹已变。
    if ROUND_NAME == "r4":
        raise RuntimeError(
            f"r4/{RECIPE.path} 必须复用对应 R3 path pack，"
            "禁止重建或覆盖数据包；"
            f"期望路径: {PACK_PATH}"
        )
    cmd_data_preflight(args)
    _log(f"build-pack → {PACK_PATH}")
    high = _load_wide(MX_HIGH)
    open_ = _load_wide(MX_OPEN)
    low = _load_wide(MX_LOW)
    close = _load_wide(MX_CLOSE)
    adj = _load_wide(MX_ADJ)
    amount = _load_wide(MX_AMOUNT)
    volume = _load_wide(MX_VOLUME)
    circ = _load_wide(MX_CIRC)

    # literal server: data_start=2006，股票轴以 close 主轴为准，其他字段 reindex 留 NaN。
    dates = close.index[close.index >= pd.Timestamp("2006-01-01")]
    if args.end:
        dates = dates[dates <= pd.Timestamp(args.end)]
    syms = list(close.columns)
    if args.max_symbols:
        syms = syms[: args.max_symbols]
    _log(f"面板: {len(dates)} 日 × {len(syms)} 股 ({dates[0].date()} → {dates[-1].date()})")

    def _al(df: pd.DataFrame) -> np.ndarray:
        return df.reindex(index=dates, columns=syms).to_numpy(dtype=np.float64)

    h, o, l, c = _al(high), _al(open_), _al(low), _al(close)
    a = _al(adj)
    amt, vol = _al(amount), _al(volume)
    # circulation_a 单位为股；×未复权 close = 流通市值。
    cir = circ.reindex(columns=syms).reindex(index=dates.union(circ.index)) \
        .sort_index().ffill().reindex(index=dates).to_numpy(dtype=np.float64)

    # 后复权价格 (分子分母同源 adj → 归一/收益自洽)
    h_adj, o_adj, l_adj, c_adj = h * a, o * a, l * a, c * a
    vwap4_adj = (o_adj + h_adj + l_adj + c_adj) / 4.0     # 可信源 week vwap 口径
    # turnover = 成交额 / 流通市值 (流通股本 × 未复权 close); 非正分母 → NaN
    float_mv = cir * c
    with np.errstate(invalid="ignore", divide="ignore"):
        turnover = np.where(float_mv > 0, amt / float_mv, np.nan)

    fields = np.stack([h_adj, o_adj, l_adj, c_adj, vwap4_adj, turnover], axis=2) \
        .astype(np.float32)

    fwd10 = _forward_returns(c_adj, FM.SHORT_HORIZON)
    fwd20 = _forward_returns(c_adj, FM.LONG_HORIZON)
    label_10, label_20 = fwd10, fwd20     # r1–r4: 标签即原始收益 (SPEC §3.1)

    dates_np = dates.to_numpy(dtype="datetime64[ns]")
    # server base mask 的 feat_day availability；实际 y_neu mask 不消费 listed_days。
    daily_raw = np.stack([o_adj, h_adj, l_adj, c_adj, vol, turnover], axis=2)
    feat_day_available = _server_feat_day_availability(daily_raw, dates_np)
    # ★ 训练准入门必须先于标签中性化算出 —— 中性化的回归拟合域要与它对齐。
    #   这里喂的是**原始** fwd10 (server literal 语义: 判同伴 fwd10 横截面非退化),
    #   与标签口径无关, 任何轮次都不得改喂残差。
    base_train_mask = _server_knn240_availability(
        c_adj, fwd10, feat_day_available,
        device_name=args.knn_device,
        allow_cpu_large=args.allow_cpu_knn,
    )

    cne5_provenance: dict[str, object] = {}
    if _is_neutralized_round():
        # 标签先对风险空间取残差, 再走原有 rank_cdf / 早停通路。设计阵取信号日 t 当日
        # 暴露 —— 标签是 t+1 起的未来收益, 故不构成前视。
        #   r5 (§3.3A): 剥 10 CNE5 风格 + 32 行业 (全剥, 实测削弱模型)
        #   r6 (§3.3B): 只剥 质量(PB-ROE) + 红利(股息率), 不含行业, 成长/市值全保留
        if _is_r5_round():
            styles = np.stack(
                [_load_wide(name).reindex(index=dates, columns=syms)
                 .to_numpy(dtype=np.float64) for name in MX_CNE5_STYLES],
                axis=2,
            )
            industry = _load_wide(MX_CNE5_INDUSTRY) \
                .reindex(index=dates, columns=syms).to_numpy(dtype=np.float64)
            extra_prov: dict[str, object] = {
                "styles": list(MX_CNE5_STYLES), "industry": MX_CNE5_INDUSTRY,
            }
            cne5_available = np.isfinite(styles).all(axis=2) & np.isfinite(industry)
        else:
            styles, extra_prov = _load_r6_exposures(dates, syms)
            industry = None
            cne5_available = np.isfinite(styles).all(axis=2)

        # ★ 拟合域 == 训练准入域 (2026-09-08 修正)。见 _cne5_neutralize docstring:
        #   在更宽的样本上拟合会把风险因子系数交给网络永远看不到的次新/停牌股主导,
        #   反向给训练残差注入市值倾斜 (实测秩相关 −0.027 → +0.405)。
        before = int(base_train_mask.sum())
        fit_mask = base_train_mask & cne5_available
        after = int(fit_mask.sum())
        _log(f"训练准入 AND 剥离维暴露: {before:,} → {after:,} "
             f"(剔除 {before - after:,} = {1 - after / max(before, 1):.4%})")

        if _is_r6_round():
            # ★ r6 用**秩空间回归**: 先 rank_cdf 再取残差 (与 r5 的先残差后秩变换相反)。
            # 依据 (2026-09-09 三个探针日实测): r6 的两个剥离维分布偏斜, 按 r5 顺序做完
            # 残差仍与质量/红利有 +0.025~+0.067 的秩相关、2024 年甚至从 -0.141 过度校正
            # 到 +0.067; 改在秩空间回归后压到 ±0.008, 而成长暴露保留不变。因子评价用的
            # 就是秩 (IC/分层), 所以秩正交才是本轮要达成的目标。
            src = {"fwd10": FM.rank_cdf(fwd10).astype(np.float64),
                   "fwd20": FM.rank_cdf(fwd20).astype(np.float64)}
        else:
            src = {"fwd10": fwd10, "fwd20": fwd20}
        resid = _cne5_neutralize(src, styles, industry, fit_mask)
        del styles
        cne5_provenance = {
            **extra_prov,
            "design": ("[1 | 10 style | industry one-hot]" if _is_r5_round()
                       else "[1 | PB-ROE | dividend_yield]") + ", lstsq 最小范数解",
            "order": ("rank_cdf_then_residual" if _is_r6_round() else "residual_then_rank_cdf"),
            "fit_domain": "base_train_mask & exposure_available (== 训练准入域)",
            "exposure_lag_days": 0,
            "fit_samples": after,
        }
        # ★ 只替换标签, 不动 fwd10 本体 —— 上面的 KNN240 准入门已用原始收益算完。
        label_10, label_20 = resid["fwd10"], resid["fwd20"]
        base_train_mask = fit_mask

    if _is_r6_round():
        # 秩变换已在中性化之前完成, 此处不再重复; 早停同样用秩空间残差
        # (eval_rsquare 内部会逐截面 zscore, 对分布形状不敏感)。
        y_mse = label_10.astype(np.float32)
        y_rsq = label_20.astype(np.float32)
        y_eval = label_20.astype(np.float32)
    else:
        y_mse = FM.rank_cdf(label_10)
        y_rsq = FM.rank_cdf(label_20)
        y_eval = label_20.astype(np.float32)              # raw, 保留 NaN (勿填 0)

    payload = {
        "path": RECIPE.path,
        "variant": PACK_VARIANT,
        "dates": dates_np,
        "symbols": np.array(syms),
        "close_adj": c_adj.astype(np.float32),
        "y_mse": y_mse,
        "y_rsq": y_rsq,
        "y_eval": y_eval,
        "base_train_mask": base_train_mask,
        "feat_day_available": feat_day_available,
    }

    if RECIPE.kind == "daily_blocks":
        _log(f"拟合 {RECIPE.path} scaler (lookback={RECIPE.lookback}, pre-2017, 流式三遍)…")
        scaler = FM.image_norm_stats_full(
            fields, c_adj.astype(np.float32), dates_np,
            recipe=RECIPE.path, lookback=RECIPE.lookback, log_every=200,
        )
        payload.update({
            "fields": fields,
            "scaler": scaler,
            # literal server week/day 不 AND image dataset 自身 mask；serving 仅用截至 T 特征。
            "feature_eligibility": feat_day_available,
        })
    else:
        bars_raw = _load_intraday_bars(dates, syms)
        prev_close = FM.minute_prev_close(bars_raw)
        bars_rel = FM.normalize_intraday(bars_raw, prev_close, float_mv.astype(np.float32))
        _log("拟合 intraday scaler ((30,6,8) hybrid MAD, pre-2017)…")
        scaler = FM.intraday_norm_stats_full(bars_rel, dates_np, log_every=5)
        minute_available = np.isfinite(bars_rel[:, :, 3, :]).all(axis=2) \
            & (bars_rel[:, :, 3, :] != 0).all(axis=2)
        payload.update({
            "bars_rel": bars_rel.astype(np.float32),
            "scaler": scaler,
            "minute_available": minute_available,
            "base_train_mask": base_train_mask & minute_available,
            "feature_eligibility": feat_day_available & minute_available,
        })

    PACK_PATH.parent.mkdir(parents=True, exist_ok=True)
    matrices = [MX_HIGH, MX_OPEN, MX_LOW, MX_CLOSE, MX_ADJ,
                MX_AMOUNT, MX_VOLUME, MX_CIRC]
    if _is_r5_round():
        matrices.extend(CNE5_MATRIX_NAMES)
    if _is_r6_round():
        matrices.append(MX_CNE5_DIVIDEND_YIELD)
    if RECIPE.kind == "intraday":
        matrices.extend(
            _intraday_matrix(field, slot)
            for field in INTRADAY_FIELDS for slot in range(8)
        )
    payload["provenance"] = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "code_sha256": _code_sha256(),
        "recipe": (
            f"abcm_server literal {RECIPE.path}: KNN240 availability + daily feature gate; "
            + ("CNE5-neutralized rank_cdf(10/20), CNE5-neutralized raw20 eval, "
               "pre-2017 path scaler (SPEC 1.7.0 §3.3A)"
               if _is_neutralized_round() else
               "rank_cdf(10/20), raw20 eval, pre-2017 path scaler")
        ),
        "matrices": matrices,
        **({"cne5_neutralization": cne5_provenance} if cne5_provenance else {}),
        "mask_recipe": (
            "finite(y_neu_knn240) & feat_day_available"
            + (" & finite(neutralize_exposure)" if _is_neutralized_round() else "")
            + "; intraday additionally minute_close_8bar"
        ),
    }
    # 内容身份不包含 pack_identity 自身，避免递归；新包把完整关键数组与
    # provenance 的确定性摘要内嵌，旧 R3 包则在 load_pack 时按同一算法补算。
    payload["pack_identity"] = _pack_content_identity(payload)
    # intraday bars_rel 超过 4 GiB；pickle protocol 2 无法表达单个超大
    # NumPy bytes 对象。protocol 4 只改变落盘编码，不改变数组/训练语义。
    # 同时使用原子替换，避免序列化失败留下一个被 launcher 误判为可用的半包。
    _atomic_torch_save(payload, PACK_PATH, pickle_protocol=4)
    input_shape = payload.get("fields", payload.get("bars_rel")).shape
    _log(f"pack 完成: path={RECIPE.path} input={input_shape} scaler={payload['scaler'].shape} → {PACK_PATH}")
    return 0


def load_pack() -> dict:
    if not PACK_PATH.exists():
        raise FileNotFoundError(f"pack 不存在, 先跑 build-pack: {PACK_PATH}")
    pack = torch.load(PACK_PATH, map_location="cpu", weights_only=False)
    if pack.get("path", "weekly") != RECIPE.path:
        raise ValueError(f"pack path={pack.get('path')} 与运行 path={RECIPE.path} 不一致: {PACK_PATH}")
    if pack.get("variant") != PACK_VARIANT:
        raise ValueError(
            f"pack variant={pack.get('variant')} 与期望数据 variant="
            f"{PACK_VARIANT} 不一致"
        )
    if (_is_clean_faithful_round()
            and not _pack_code_sha256_matches(
                pack.get("provenance", {}).get("code_sha256"))):
        raise ValueError(
            f"{ROUND_NAME} pack 代码指纹漂移，不得静默复用: {PACK_PATH}"
        )
    required = {"base_train_mask", "feature_eligibility"}
    missing = required - set(pack)
    if missing:
        raise ValueError(
            f"旧 pack 缺 server literal mask {sorted(missing)}，不得用于 "
            f"{ROUND_NAME}；请重新 build-pack"
        )
    content_identity = _pack_content_identity(pack)
    embedded_identity = pack.get("pack_identity")
    if embedded_identity is not None:
        if not isinstance(embedded_identity, dict):
            raise ValueError(f"pack 内嵌身份必须为 dict: {PACK_PATH}")
        if embedded_identity.get("schema") != PACK_CONTENT_IDENTITY_SCHEMA:
            raise ValueError(
                f"pack 内嵌身份不是完整 v2，拒绝静默接受: {PACK_PATH}; "
                f"schema={embedded_identity.get('schema')!r}"
            )
        if embedded_identity != content_identity:
            raise ValueError(
                f"pack 内嵌身份与关键内容不一致，疑似被修改: {PACK_PATH}"
            )
        identity_origin = "embedded-v2"
    else:
        # 已完成的物理 R3 pack 可能早于 identity 字段；这里不信任缺失字段，
        # 而是对所有训练数组现场重算 v2，并把来源写进后续 artifact 身份。
        identity_origin = "computed-from-pack-content"
        _log(f"pack 无内嵌 identity；已现场完整重算 v2: {PACK_PATH}")
    pack["_pack_identity"] = _runtime_pack_identity(
        content_identity, PACK_PATH, content_identity_origin=identity_origin,
    )
    return pack


def cmd_verify_pack(args) -> int:
    """只读加载并验证运行时 pack 身份，供 R4 复用 R3 数据包门禁。"""
    pack = load_pack()
    dates = np.asarray(pack.get("dates", []))
    symbols = np.asarray(pack.get("symbols", []))
    if dates.ndim != 1 or symbols.ndim != 1 or not len(dates) or not len(symbols):
        raise ValueError(
            f"pack 轴无效: dates={dates.shape}, symbols={symbols.shape}"
        )
    identity = _validated_pack_identity(pack)
    result = {
        "schema": "aqh.abcm.pack_verification.v1",
        "runtime_round": ROUND_NAME,
        "runtime_path": RECIPE.path,
        "runtime_variant": VARIANT,
        "source_variant": PACK_VARIANT,
        "pack_path": str(PACK_PATH.resolve()),
        "pack_identity_sha256": _json_sha256(identity),
        "date_count": int(len(dates)),
        "symbol_count": int(len(symbols)),
    }
    if args.output:
        _atomic_json_save(result, Path(args.output))
    _log(
        f"verify-pack: runtime={ROUND_NAME}/{VARIANT} source={PACK_VARIANT} "
        f"dates={len(dates)} symbols={len(symbols)} path={PACK_PATH} "
        f"pack_identity={result['pack_identity_sha256']}"
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


# ══════════════════════════════════════════════════════════════════════════
# 窗口划分 + 训练
# ══════════════════════════════════════════════════════════════════════════

def _year_of(dates: np.ndarray) -> np.ndarray:
    return dates.astype("datetime64[Y]").astype(int) + 1970


def window_indices(pack: dict, model_year: int) -> tuple[list[int], list[int], np.ndarray]:
    """train = 自然年 [Y−11, Y−2] (10 年); val = Y−1 裁尾 12; 均要求 t ≥ LOOKBACK。

    返回 (train_idx, val_idx, y_eval_val) — y_eval_val 为 val 用 raw fwd20,
    label_end (t+LONG+1) 越过 val 年末的置 NaN (平台前视纪律, SPEC r2 唯一有意偏离)。
    """
    years = _year_of(pack["dates"])
    tr_lo, tr_hi = model_year - 1 - FM.TRAIN_WINDOW_YEARS, model_year - 2
    train_idx = [t for t in range(RECIPE.lookback, len(years))
                 if tr_lo <= years[t] <= tr_hi]
    val_all = [t for t in range(RECIPE.lookback, len(years)) if years[t] == model_year - 1]
    if len(val_all) <= FM.VAL_TAIL_TRIM_DAYS:
        raise ValueError(f"val 年 {model_year-1} 截面不足: {len(val_all)}")
    val_idx = val_all[: -FM.VAL_TAIL_TRIM_DAYS]           # = 可信源 valid_dates[:-12]
    if not train_idx:
        raise ValueError(f"train 窗 [{tr_lo},{tr_hi}] 无样本 (数据起点不足)")

    y_eval = pack["y_eval"].copy()
    val_year_last_t = val_all[-1]                          # val 年最后一个交易日索引
    for t in val_idx:
        if t + FM.LONG_HORIZON + 1 > val_year_last_t:      # label_end 探入 serving 年
            y_eval[t, :] = np.nan
    return train_idx, val_idx, y_eval


def _ckpt_path(year: int, seed: int) -> Path:
    return CKPT_ROOT / str(year) / f"seed_{seed}.pt"


def _resume_path(year: int, seed: int) -> Path:
    ckpt = _ckpt_path(year, seed)
    return ckpt.with_name(ckpt.stem + ".resume.pt")


def _atomic_json_save(payload: object, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _atomic_torch_save(
        payload: dict, path: Path, *, pickle_protocol: int | None = None) -> None:
    """Lakebase 安全写：完整 tmp 文件落盘后再原子替换正式路径。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        save_kwargs = (
            {"pickle_protocol": pickle_protocol}
            if pickle_protocol is not None else {}
        )
        torch.save(payload, tmp, **save_kwargs)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _save_resume(
    path: Path, model, opt, epoch: int, best_state, best_r2: float,
    best_epoch: int, patience: int, *, model_year: int, seed: int,
    warm_start: str, resumed_from_epoch: int | None,
    epoch_telemetry: list[dict], pack_identity: dict[str, object] | None,
) -> None:
    """ep 级中继（原子写）：保存优化器、早停、原始年度血缘与性能遥测。"""
    if _is_clean_faithful_round() and pack_identity is None:
        raise ValueError(f"{ROUND_NAME} resume 禁止缺 v2 pack_identity")
    _atomic_torch_save({
        "model": model.state_dict(), "opt": opt.state_dict(), "epoch": int(epoch),
        "best_state": best_state, "best_r2": float(best_r2),
        "best_epoch": int(best_epoch), "patience": int(patience),
        "path": RECIPE.path, "variant": VARIANT,
        "model_year": int(model_year), "seed": int(seed),
        "warm_start": str(warm_start),
        "resumed_from_epoch": (
            int(resumed_from_epoch) if resumed_from_epoch is not None else None
        ),
        "epoch_telemetry": list(epoch_telemetry),
        "alpha_count": ALPHA_COUNT, "risk_count": RISK_COUNT,
        "code_sha256": _code_sha256(),
        "pack_identity": pack_identity,
    }, path)


class _GpuPack:
    """path-aware pack GPU 常驻副本；mask 与标签显式分离，CPU/GPU 同源。"""

    def __init__(self, pack: dict, device: torch.device,
                 y_eval_override: np.ndarray | None = None):
        self.device = device
        self.close = torch.from_numpy(np.ascontiguousarray(
            pack["close_adj"], dtype=np.float32)).to(device)
        self.y_mse = torch.from_numpy(np.ascontiguousarray(
            pack["y_mse"], dtype=np.float32)).to(device)
        self.y_rsq = torch.from_numpy(np.ascontiguousarray(
            pack["y_rsq"], dtype=np.float32)).to(device)
        y_eval = y_eval_override if y_eval_override is not None else pack["y_eval"]
        self.y_eval = torch.from_numpy(np.ascontiguousarray(
            y_eval, dtype=np.float32)).to(device)
        self.base_mask = torch.from_numpy(pack["base_train_mask"].astype(bool)).to(device)
        self.feature_mask = torch.from_numpy(
            pack["feature_eligibility"].astype(bool)).to(device)
        sc = torch.from_numpy(np.ascontiguousarray(pack["scaler"], dtype=np.float32))
        if RECIPE.kind == "daily_blocks":
            self.fields = torch.from_numpy(np.ascontiguousarray(
                pack["fields"], dtype=np.float32)).to(device)
            sc = sc.reshape(4, RECIPE.sequence_steps, RECIPE.group_size,
                            RECIPE.in_channels).permute(0, 1, 3, 2)
        else:
            self.bars_rel = torch.from_numpy(np.ascontiguousarray(
                pack["bars_rel"], dtype=np.float32)).to(device)
        self.lo = sc[0][None].to(device)
        self.hi = sc[1][None].to(device)
        self.mean = sc[2][None].to(device)
        self.std = sc[3][None].to(device)


def _batch_gpu(gp: _GpuPack, t: int) -> tuple | None:
    """返回 `(x, train_mask, feature_mask, y_mse, y_rsq, y_eval)`，全在 GPU。"""
    if t < RECIPE.lookback - 1:
        return None
    if RECIPE.kind == "daily_blocks":
        gs, sl = RECIPE.group_size, RECIPE.sequence_steps
        N = gp.fields.shape[1]
        win_base = t - RECIPE.lookback + 1
        win = gp.fields[win_base:t + 1]
        if win.shape[0] < RECIPE.lookback:
            return None
        wlc = gp.close[t]
        inv_close = torch.where(wlc.abs() > 1e-8, 1.0 / wlc,
                                torch.ones_like(wlc))
        x = torch.zeros(N, sl, RECIPE.in_channels, gs,
                        device=gp.device, dtype=torch.float32)
        for g in range(sl):
            g_end = t - g * gs + 1
            g_start = g_end - gs
            out_idx = sl - 1 - g
            data = win[g_start - win_base:g_end - win_base] \
                .permute(1, 2, 0).clone()
            data[:, :5, :] *= inv_close[:, None, None]
            x[:, out_idx] = data
    else:
        seq = gp.bars_rel[t - RECIPE.lookback + 1:t + 1]
        if seq.shape[0] < RECIPE.lookback:
            return None
        x = seq.permute(1, 0, 2, 3).clone()
    x = torch.clamp(x, gp.lo, gp.hi)
    x = (x - gp.mean) / (gp.std + 1e-8)
    x = torch.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    ym_t = torch.nan_to_num(gp.y_mse[t], nan=0.0)
    yr_t = torch.nan_to_num(gp.y_rsq[t], nan=0.0)
    return x, gp.base_mask[t], gp.feature_mask[t], ym_t, yr_t, gp.y_eval[t]


def _eval_rsquare_gpu(alpha: torch.Tensor, risk: torch.Tensor,
                      y: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """GPU 版 eval_rsquare → scalar tensor (留 device)。镜像 numpy 版逐步。"""
    m = mask & torch.isfinite(y)
    if int(m.sum().item()) < FM.MIN_CROSS_SECTION:
        return torch.tensor(float("nan"), device=alpha.device)
    a = alpha[m].to(torch.float64)
    r = risk[m].to(torch.float64)
    yy = y[m].to(torch.float64)
    sy = yy.std()
    yz = (yy - yy.mean()) / (sy + 1e-8) if sy > 1e-8 else yy
    Fb = torch.cat([torch.ones(len(yz), 1, device=alpha.device, dtype=torch.float64),
                    a.mean(dim=1, keepdim=True), r], dim=1)
    beta = torch.linalg.lstsq(Fb, yz.unsqueeze(1)).solution
    y_pred = Fb @ beta
    ss_res = ((yz.unsqueeze(1) - y_pred) ** 2).sum()
    ss_tot = (yz ** 2).sum() + 1e-8
    return 1.0 - ss_res / ss_tot


def _new_model():
    return FM.build_model(
        RECIPE.path,
        alpha_count=ALPHA_COUNT,
        risk_count=RISK_COUNT,
    )


def _code_sha256() -> dict[str, str]:
    paths = [Path(__file__), Path(FM.__file__)]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


PACK_CONTENT_IDENTITY_SCHEMA = "abcm-pack-content-v2"
PACK_RUNTIME_IDENTITY_SCHEMA = "abcm-pack-runtime-v2"
_PACK_HASH_CHUNK_BYTES = 16 * 1024 * 1024


def _json_normalize(value: object) -> object:
    """把身份元数据收敛成可稳定 JSON 序列化的纯 Python 值。"""
    if isinstance(value, dict):
        return {
            str(key): _json_normalize(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_json_normalize(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return _json_normalize(value.item())
    if isinstance(value, bytes):
        return {"__bytes_hex__": value.hex()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"pack identity 含不可序列化类型: {type(value).__name__}")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        _json_normalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _json_sha256(value: object) -> str:
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


def _hash_contiguous_array(array: np.ndarray) -> str:
    """不复制大数组地分块散列 C-contiguous 原始内容。"""
    contiguous = np.ascontiguousarray(array)
    raw = memoryview(contiguous).cast("B")
    digest = hashlib.sha256()
    for start in range(0, len(raw), _PACK_HASH_CHUNK_BYTES):
        digest.update(raw[start:start + _PACK_HASH_CHUNK_BYTES])
    return digest.hexdigest()


def _array_identity(value: object) -> dict[str, object]:
    """完整数组身份：规范 dtype/shape，并散列所有元素而非抽样。"""
    if isinstance(value, torch.Tensor):
        value = value.detach().cpu().numpy()
    array = np.asarray(value)
    descriptor: dict[str, object] = {
        "dtype": str(array.dtype),
        "shape": [int(size) for size in array.shape],
    }
    if array.dtype.kind in {"U", "S", "O"}:
        flattened = [_json_normalize(item) for item in array.reshape(-1).tolist()]
        descriptor["sha256"] = _json_sha256(flattened)
        return descriptor
    if array.dtype.kind in {"M", "m"}:
        unit = "datetime64[ns]" if array.dtype.kind == "M" else "timedelta64[ns]"
        normalized = array.astype(unit).view(np.int64).astype("<i8", copy=False)
        descriptor["canonical_dtype"] = unit
        descriptor["sha256"] = _hash_contiguous_array(normalized)
        return descriptor
    if array.dtype.kind not in {"b", "i", "u", "f", "c"}:
        raise TypeError(f"pack identity 不支持数组 dtype={array.dtype}")
    normalized_dtype = array.dtype.newbyteorder("<")
    normalized = array.astype(normalized_dtype, copy=False)
    descriptor["canonical_dtype"] = normalized_dtype.str
    descriptor["sha256"] = _hash_contiguous_array(normalized)
    return descriptor


def _pack_array_keys(path: str) -> tuple[str, ...]:
    """返回训练/推理实际消费以及构成资格门禁的全部 ndarray。"""
    common = (
        "dates", "symbols", "close_adj", "scaler",
        "y_mse", "y_rsq", "y_eval",
        "base_train_mask", "feature_eligibility", "feat_day_available",
    )
    if path == "intraday":
        return (*common, "bars_rel", "minute_available")
    return (*common, "fields")


def _pack_content_identity(pack: dict) -> dict[str, object]:
    """计算 pack v2 完整身份；刻意忽略身份字段自身以避免递归。"""
    path = str(pack.get("path", ""))
    variant = str(pack.get("variant", ""))
    if path not in TRAINING_RECIPES:
        raise ValueError(f"pack identity path 非法: {path!r}")
    if not variant:
        raise ValueError("pack identity 缺 variant")
    array_keys = _pack_array_keys(path)
    missing = [key for key in array_keys if key not in pack]
    if missing:
        raise ValueError(
            f"pack identity 缺关键数组 {missing}: path={path} variant={variant}"
        )
    provenance = pack.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("pack identity 缺 provenance dict")
    normalized_provenance = _json_normalize(provenance)
    return {
        "schema": PACK_CONTENT_IDENTITY_SCHEMA,
        "path": path,
        "variant": variant,
        "arrays": {
            key: _array_identity(pack[key])
            for key in array_keys
        },
        "provenance": normalized_provenance,
        "provenance_sha256": _json_sha256(normalized_provenance),
        "code_sha256": _json_normalize(provenance.get("code_sha256")),
    }


def _runtime_pack_identity(
        content_identity: dict[str, object], source_path: Path, *,
        content_identity_origin: str = "computed-from-pack-content",
) -> dict[str, object]:
    """绑定 runtime 身份与物理 R3 pack；数组摘要是跨序列化稳定事实源。"""
    resolved = source_path.expanduser().resolve()
    return {
        "schema": PACK_RUNTIME_IDENTITY_SCHEMA,
        "runtime_round": ROUND_NAME,
        "runtime_path": RECIPE.path,
        "runtime_variant": VARIANT,
        "physical_pack_path": str(resolved),
        "physical_pack_path_name": str(content_identity["path"]),
        "physical_pack_variant": str(content_identity["variant"]),
        "content_identity_origin": content_identity_origin,
        "content": _json_normalize(content_identity),
        "content_sha256": _json_sha256(content_identity),
    }


def _validated_pack_identity(pack: dict) -> dict[str, object] | None:
    """取 load_pack 注入的 v2 身份；clean round 任一旁路构造均 fail-closed。"""
    identity = pack.get("_pack_identity")
    if identity is None:
        if _is_clean_faithful_round():
            raise ValueError(
                f"{ROUND_NAME} pack 缺 v2 运行身份；必须经 load_pack 完整验证"
            )
        return None
    if not isinstance(identity, dict):
        raise ValueError("pack _pack_identity 必须为 dict")
    normalized = _json_normalize(identity)
    if (
        normalized.get("schema") != PACK_RUNTIME_IDENTITY_SCHEMA
        or normalized.get("runtime_round") != ROUND_NAME
        or normalized.get("runtime_path") != RECIPE.path
        or normalized.get("runtime_variant") != VARIANT
        or not normalized.get("physical_pack_path")
        or normalized.get("physical_pack_path_name") != RECIPE.path
        or normalized.get("physical_pack_variant") != PACK_VARIANT
        or normalized.get("content_identity_origin") not in {
            "embedded-v2", "computed-from-pack-content",
        }
        or not normalized.get("content_sha256")
        or not isinstance(normalized.get("content"), dict)
    ):
        raise ValueError("pack _pack_identity v2 结构或 runtime/physical 血缘不完整")
    content = normalized["content"]
    if (
        content.get("schema") != PACK_CONTENT_IDENTITY_SCHEMA
        or content.get("path") != RECIPE.path
        or content.get("variant") != PACK_VARIANT
        or set(content.get("arrays", {})) != set(_pack_array_keys(RECIPE.path))
    ):
        raise ValueError("pack _pack_identity v2 content 血缘或数组集合不完整")
    if _json_sha256(normalized["content"]) != normalized["content_sha256"]:
        raise ValueError("pack _pack_identity content 摘要不一致")
    return normalized


def _assert_artifact_pack_identity(
        actual: object, expected: dict[str, object] | None, context: str) -> None:
    """clean round 强制 v2 精确相等；旧/不完整身份不得静默续训。"""
    if _is_clean_faithful_round() and expected is None:
        raise ValueError(f"{context}: {ROUND_NAME} 缺期望 v2 pack_identity")
    if actual is None:
        if _is_clean_faithful_round():
            raise ValueError(f"{context}: {ROUND_NAME} 产物缺 v2 pack_identity")
        return
    if not isinstance(actual, dict):
        raise ValueError(f"{context}: pack_identity 必须为 dict")
    normalized_actual = _json_normalize(actual)
    if normalized_actual.get("schema") != PACK_RUNTIME_IDENTITY_SCHEMA:
        raise ValueError(
            f"{context}: 拒绝旧或不完整 pack_identity schema="
            f"{normalized_actual.get('schema')!r}"
        )
    if expected is not None and normalized_actual != _json_normalize(expected):
        raise ValueError(
            f"{context}: pack_identity 不匹配 "
            f"actual={_json_sha256(normalized_actual)} "
            f"expected={_json_sha256(expected)}"
        )


def _code_sha256_matches(value: object) -> bool:
    """当前代码优先；历史白名单严格绑定 round/path/variant。"""
    if value == _code_sha256():
        return True
    if ROUND_NAME == "r3" and value == LEGACY_R3_CODE_SHA256:
        return True
    if (
        ROUND_NAME == "r4"
        and RECIPE.path == "weekly"
        and VARIANT == R4_VARIANTS["weekly"]
        and value == LEGACY_R4_WEEKLY_CODE_SHA256
    ):
        return True
    return (
        ROUND_NAME == "r4"
        and RECIPE.path in {"daily", "intraday"}
        and VARIANT == R4_VARIANTS[RECIPE.path]
        and value == LEGACY_R4_DAILY_INTRADAY_CODE_SHA256
    )


def _pack_code_sha256_matches(value: object) -> bool:
    """R4 精确复用 R3 pack，故接受当前或冻结的 R3 构包指纹。"""
    if value == _code_sha256():
        return True
    return ROUND_NAME in {"r3", "r4"} and value == LEGACY_R3_CODE_SHA256


def _manifest_head_dims_match(manifest: dict) -> bool:
    """R4 必须显式 8/8；R3 旧 16/16 manifest 可无维度字段。"""
    alpha = manifest.get("alpha_count")
    risk = manifest.get("risk_count")
    if alpha is None or risk is None:
        return ROUND_NAME != "r4" and (ALPHA_COUNT, RISK_COUNT) == (
            FM.N_ALPHA, FM.N_RISK)
    try:
        return (int(alpha), int(risk)) == (ALPHA_COUNT, RISK_COUNT)
    except (TypeError, ValueError):
        return False


def _is_legacy_r4_weekly_manifest(manifest: dict) -> bool:
    """只识别扩展三路前已经完成的 R4 Weekly 冻结 checkpoint。"""
    return (
        ROUND_NAME == "r4"
        and RECIPE.path == "weekly"
        and VARIANT == R4_VARIANTS["weekly"]
        and manifest.get("code_sha256") == LEGACY_R4_WEEKLY_CODE_SHA256
    )


def _runtime_identity(
        model_year: int, seed: int) -> tuple[str, str, int, int, int, int]:
    return (
        RECIPE.path, VARIANT, int(model_year), int(seed),
        ALPHA_COUNT, RISK_COUNT,
    )


def train_one(pack: dict, model_year: int, seed: int, device: torch.device,
              max_epochs: int = FM.MAX_EPOCHS, max_train_days: int = 0,
              log_prefix: str = "") -> dict:
    """单 (year, seed) 训练 = 可信源 _train_abcm 循环。返回结果摘要 dict。"""
    pack_identity = _validated_pack_identity(pack)
    out_path = _ckpt_path(model_year, seed)
    if out_path.exists():
        existing = torch.load(out_path, map_location="cpu", weights_only=False)
        manifest = existing.get("manifest", {})
        identity = (
            manifest.get("path"), manifest.get("variant"),
            manifest.get("model_year"), manifest.get("seed"),
            manifest.get("alpha_count", FM.N_ALPHA if ROUND_NAME != "r4" else None),
            manifest.get("risk_count", FM.N_RISK if ROUND_NAME != "r4" else None),
        )
        if identity != _runtime_identity(model_year, seed):
            raise ValueError(
                f"checkpoint 身份不匹配，拒绝跳过: {out_path}; manifest={manifest}"
            )
        if (_is_clean_faithful_round()
                and not _code_sha256_matches(manifest.get("code_sha256"))):
            raise ValueError(
                f"{ROUND_NAME} checkpoint 代码指纹漂移，拒绝混链: {out_path}"
            )
        _assert_artifact_pack_identity(
            manifest.get("pack_identity"), pack_identity,
            f"checkpoint {out_path}",
        )
        _log(f"{log_prefix}checkpoint 已存在, 跳过: {out_path}")
        return {"skipped": True}
    out_path.parent.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(seed)
    np.random.seed(seed % (2 ** 31))
    random.seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False

    train_idx, val_idx, y_eval = window_indices(pack, model_year)
    if max_train_days:
        train_idx = train_idx[-max_train_days:]
    _log(f"{log_prefix}Y={model_year} seed={seed}: train={len(train_idx)}日 "
         f"val={len(val_idx)}日 (裁尾{FM.VAL_TAIL_TRIM_DAYS})")

    model = _new_model().to(device).float()
    optimizer = torch.optim.Adam(model.parameters(), lr=FM.LEARNING_RATE)

    # ep 级中继优先于 warm-start (已含热启+已训状态)
    resume_p = _resume_path(model_year, seed)
    start_epoch, best_r2, best_epoch, patience = 1, -float("inf"), 0, 0
    best_state = None
    warm_tag = None
    resumed_from_epoch: int | None = None
    epoch_telemetry: list[dict] = []
    if resume_p.exists():
        try:
            rc = torch.load(resume_p, map_location=device, weights_only=False)
            resume_identity = (
                rc.get("path"), rc.get("variant"),
                rc.get("model_year"), rc.get("seed"),
                rc.get("alpha_count", FM.N_ALPHA if ROUND_NAME != "r4" else None),
                rc.get("risk_count", FM.N_RISK if ROUND_NAME != "r4" else None),
            )
            if resume_identity != _runtime_identity(model_year, seed):
                raise ValueError(
                    "resume path/variant/year/seed/head dims 与当前运行不一致"
                )
            if not _code_sha256_matches(rc.get("code_sha256")):
                raise ValueError("resume code_sha256 与当前运行不一致")
            _assert_artifact_pack_identity(
                rc.get("pack_identity"), pack_identity,
                f"resume {resume_p}",
            )
            model.load_state_dict(rc["model"]); optimizer.load_state_dict(rc["opt"])
            start_epoch = int(rc["epoch"]) + 1
            best_state = rc.get("best_state"); best_r2 = float(rc.get("best_r2", -float("inf")))
            best_epoch = int(rc.get("best_epoch", 0)); patience = int(rc.get("patience", 0))
            resumed_from_epoch = int(rc["epoch"])
            warm_tag = str(rc.get("warm_start", ""))
            expected_warm_prefix = (
                "cold-start@2017" if model_year == 2017
                else f"warm-start←seed_{seed}.pt("
            )
            if (
                warm_tag != expected_warm_prefix
                if model_year == 2017
                else not warm_tag.startswith(expected_warm_prefix)
            ):
                raise ValueError(f"resume 原始 warm-start 血缘非法: {warm_tag!r}")
            raw_telemetry = rc.get("epoch_telemetry", [])
            if not isinstance(raw_telemetry, list):
                raise ValueError("resume epoch_telemetry 必须为 list")
            epoch_telemetry = [dict(item) for item in raw_telemetry]
            _log(f"{log_prefix}resume ← {resume_p.name} from ep{rc['epoch']} "
                 f"lineage={warm_tag} "
                 f"(best_R2={best_r2:.4f}@ep{best_epoch} pat={patience})")
        except Exception as e:
            if _is_clean_faithful_round():
                raise RuntimeError(
                    f"{ROUND_NAME} resume 加载失败，保留文件并 fail-closed；"
                    f"需人工审计后再处理: {resume_p} ({e})"
                ) from e
            _log(f"{log_prefix}resume load FAILED ({e}); fallback warm-start; rm {resume_p.name}")
            resume_p.unlink(missing_ok=True)
            start_epoch, best_r2, best_epoch, patience = 1, -float("inf"), 0, 0
            best_state = None
            resumed_from_epoch = None
            epoch_telemetry = []
    is_clean_round = _is_clean_faithful_round()
    if start_epoch == 1:
        prev = _ckpt_path(model_year - 1, seed)
        if is_clean_round and model_year == 2017:
            # clean round 从 server 首个 serving 年冷启动；即使误落 2016 也禁止读取。
            warm_tag = "cold-start@2017"
            _log(
                f"{log_prefix}{ROUND_NAME} 2017 clean cold-start "
                "(不读取任何其他 round/2016 checkpoint)"
            )
        elif prev.exists():
            prev_payload = torch.load(prev, map_location="cpu", weights_only=False)
            prev_sd = prev_payload["state_dict"]
            if is_clean_round:
                prev_manifest = prev_payload.get("manifest", {})
                prev_identity = (
                    prev_manifest.get("path"), prev_manifest.get("variant"),
                    prev_manifest.get("model_year"), prev_manifest.get("seed"),
                    prev_manifest.get(
                        "alpha_count", FM.N_ALPHA if ROUND_NAME != "r4" else None),
                    prev_manifest.get(
                        "risk_count", FM.N_RISK if ROUND_NAME != "r4" else None),
                )
                if prev_identity != _runtime_identity(model_year - 1, seed):
                    raise ValueError(
                        f"上一年 checkpoint 身份不匹配，拒绝 warm-start: "
                        f"{prev}; manifest={prev_manifest}"
                    )
                if not _code_sha256_matches(prev_manifest.get("code_sha256")):
                    raise ValueError(f"上一年 checkpoint 代码指纹漂移: {prev}")
                _assert_artifact_pack_identity(
                    prev_manifest.get("pack_identity"), pack_identity,
                    f"上一年 checkpoint {prev}",
                )
                model.load_state_dict(prev_sd, strict=True)
                matched_count = len(prev_sd)
            else:
                cur = model.state_dict()
                matched = {k: v for k, v in prev_sd.items()
                           if k in cur and cur[k].shape == v.shape}
                model.load_state_dict(matched, strict=False)
                matched_count = len(matched)
            warm_tag = f"warm-start←{prev.name}({matched_count}t)"
            _log(f"{log_prefix}warm-start ← {prev.name} ({matched_count} tensors)")
        elif is_clean_round and model_year > 2017:
            raise FileNotFoundError(
                f"{ROUND_NAME} 年度链禁止冷启动 {model_year}: "
                f"缺上一年同 seed checkpoint {prev}"
            )
    if warm_tag is None:
        raise RuntimeError(
            f"Y={model_year} seed={seed} 未建立 cold/warm-start 血缘"
        )

    # GPU 全调度 (对齐 r1): pack 常驻 GPU, 无 per-step host→device 传输
    use_gpu = (device.type == "cuda")
    gp = _GpuPack(pack, device, y_eval_override=y_eval) if use_gpu else None
    device_telemetry: dict[str, object] = {
        "device": str(device),
        "physical_gpu_index": os.environ.get("AQH_PHYSICAL_GPU_INDEX"),
        "execution_plane": os.environ.get("AQH_EXECUTION_PLANE"),
        "launch_id": os.environ.get("AQH_R4_LAUNCH_ID"),
        "hostname": os.uname().nodename,
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "torch": torch.__version__,
            "torch_cuda": torch.version.cuda,
            "torch_cudnn": torch.backends.cudnn.version(),
            "cudnn_deterministic": bool(torch.backends.cudnn.deterministic),
            "cudnn_benchmark": bool(torch.backends.cudnn.benchmark),
            "cuda_matmul_allow_tf32": bool(
                torch.backends.cuda.matmul.allow_tf32
            ),
            "cudnn_allow_tf32": bool(torch.backends.cudnn.allow_tf32),
        },
    }
    if use_gpu:
        props = torch.cuda.get_device_properties(device)
        device_telemetry.update({
            "device_name": props.name,
            "device_total_memory_bytes": int(props.total_memory),
            "device_capability": list(torch.cuda.get_device_capability(device)),
        })
        torch.cuda.reset_peak_memory_stats(device)
    if not use_gpu:
        close = pack["close_adj"]
        fields = pack.get("fields")
        bars_rel = pack.get("bars_rel")
        y_mse, y_rsq = pack["y_mse"], pack["y_rsq"]
        base_mask = pack["base_train_mask"]
        feature_mask = pack["feature_eligibility"]
        scaler = pack["scaler"]
        from concurrent.futures import ThreadPoolExecutor
        n_pf = int(os.environ.get("AQH_R2_PREFETCH_THREADS", "3"))

    def _run_epoch(indices: list[int], train: bool) -> tuple[float, float, int]:
        model.train() if train else model.eval()
        if use_gpu:
            tot_loss = torch.zeros((), device=device)
            n_days = 0
            val_scores = torch.zeros((), device=device)
            val_cnt = torch.zeros((), device=device)
            for t in indices:
                b = _batch_gpu(gp, t)
                if b is None:
                    continue
                x, train_mask, _, ym, yr, ye = b
                mask = train_mask if train else (train_mask & torch.isfinite(ye))
                if int(mask.sum().item()) < FM.MIN_CROSS_SECTION:
                    continue
                if train:
                    outputs = model(x)
                    losses = FM.abcm_loss(outputs, mask, ym, yr)
                    losses["total"].backward()
                    gnorm = torch.nn.utils.clip_grad_norm_(model.parameters(), FM.GRAD_CLIP)
                    if torch.isfinite(gnorm):
                        optimizer.step()
                    optimizer.zero_grad()
                    tot_loss += losses["total"].detach()
                else:
                    with torch.no_grad():
                        outputs = model(x)
                    v = _eval_rsquare_gpu(outputs["alpha"], outputs["risk"], ye, mask)
                    fin = torch.isfinite(v)
                    val_scores = val_scores + torch.where(fin, v, torch.zeros_like(v))
                    val_cnt = val_cnt + fin.float()
                n_days += 1
            avg_loss = float(tot_loss.cpu()) / max(n_days, 1)
            if train:
                return avg_loss, float("nan"), n_days
            c = float(val_cnt.cpu())
            return (
                avg_loss,
                float((val_scores / val_cnt).cpu()) if c > 0 else float("nan"),
                n_days,
            )

        # CPU fallback (selftest / 无 GPU)
        total_loss, n_days = 0.0, 0
        val_results = []
        pool = ThreadPoolExecutor(max_workers=n_pf) if n_pf > 0 else None
        futs: dict[int, object] = {}
        LOOKAHEAD = max(2 * n_pf, 4)

        def _sample(t: int):
            if RECIPE.kind == "daily_blocks":
                x, _ = FM.build_image_sample(
                    fields, close, t, scaler, y_mse,
                    recipe=RECIPE.path,
                )
                return x
            x, _ = FM.build_intraday_sample(bars_rel, t, scaler, y_mse)
            return x

        def _sched(j):
            if pool is not None and j < len(indices) and j not in futs:
                futs[j] = pool.submit(_sample, indices[j])
        for j in range(min(LOOKAHEAD, len(indices))):
            _sched(j)
        try:
            for step, t in enumerate(indices):
                if pool is not None:
                    x_np = futs.pop(step).result()
                    _sched(step + LOOKAHEAD)
                else:
                    x_np = _sample(t)
                mask_np = base_mask[t].copy()
                if not train:
                    mask_np &= np.isfinite(y_eval[t])
                if mask_np.sum() < FM.MIN_CROSS_SECTION:
                    continue
                x = torch.from_numpy(x_np).to(device, non_blocking=True)
                mask = torch.from_numpy(mask_np).to(device, non_blocking=True)
                ym = torch.from_numpy(np.nan_to_num(y_mse[t], nan=0.0)).to(device)
                yr = torch.from_numpy(np.nan_to_num(y_rsq[t], nan=0.0)).to(device)
                if train:
                    outputs = model(x)
                    losses = FM.abcm_loss(outputs, mask, ym, yr)
                    losses["total"].backward()
                    gnorm = torch.nn.utils.clip_grad_norm_(model.parameters(), FM.GRAD_CLIP)
                    if torch.isfinite(gnorm):
                        optimizer.step()
                    optimizer.zero_grad()
                    total_loss += float(losses["total"].item())
                else:
                    with torch.no_grad():
                        outputs = model(x)
                    losses = FM.abcm_loss(outputs, mask, ym, yr)
                    total_loss += float(losses["total"].item())
                    val_results.append((
                        outputs["alpha"].detach().float().cpu().numpy(),
                        outputs["risk"].detach().float().cpu().numpy(),
                        y_eval[t], mask_np))
                n_days += 1
        finally:
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)
        avg_loss = total_loss / max(n_days, 1)
        if train:
            return avg_loss, float("nan"), n_days
        r2s = [FM.eval_rsquare(a, r, yy, m) for (a, r, yy, m) in val_results]
        r2s = [v for v in r2s if not np.isnan(v)]
        return (
            avg_loss,
            float(np.mean(r2s)) if r2s else float("nan"),
            n_days,
        )

    for epoch in range(start_epoch, max_epochs + 1):
        ep_idx = np.random.permutation(train_idx).tolist()  # 与 server set_seed + shuffle=True 同型
        if use_gpu:
            torch.cuda.synchronize(device)
        train_started = time.perf_counter()
        t_loss, _, train_days = _run_epoch(ep_idx, train=True)
        if use_gpu:
            torch.cuda.synchronize(device)
        train_seconds = time.perf_counter() - train_started
        val_started = time.perf_counter()
        v_loss, v_r2, val_days = _run_epoch(val_idx, train=False)
        if use_gpu:
            torch.cuda.synchronize(device)
        val_seconds = time.perf_counter() - val_started
        epoch_seconds = train_seconds + val_seconds
        if not np.isnan(v_r2) and v_r2 > best_r2:
            best_r2, best_epoch, patience = v_r2, epoch, 0
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
        else:
            patience += 1
        telemetry_row = {
            "round": ROUND_NAME,
            "path": RECIPE.path,
            "variant": VARIANT,
            "model_year": int(model_year),
            "seed": int(seed),
            "epoch": int(epoch),
            "train_seconds": float(train_seconds),
            "val_seconds": float(val_seconds),
            "epoch_seconds": float(epoch_seconds),
            "train_days": int(train_days),
            "val_days": int(val_days),
            "train_days_per_second": (
                float(train_days / train_seconds) if train_seconds > 0 else None
            ),
            "cuda_peak_memory_allocated_bytes": (
                int(torch.cuda.max_memory_allocated(device)) if use_gpu else 0
            ),
            "cuda_peak_memory_reserved_bytes": (
                int(torch.cuda.max_memory_reserved(device)) if use_gpu else 0
            ),
            **device_telemetry,
        }
        epoch_telemetry.append(telemetry_row)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        telemetry_path = (
            LOG_DIR / f"telemetry_{VARIANT}_Y{model_year}_seed{seed}.jsonl"
        )
        with telemetry_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(telemetry_row, ensure_ascii=False) + "\n")
        _log(f"{log_prefix}Y={model_year} s={seed} ep={epoch}/{max_epochs} "
             f"train_loss={t_loss:.4f} val_R2={v_r2:.4f} "
             f"best@{best_epoch}({best_r2:.4f}) patience={patience} "
             f"time={epoch_seconds:.1f}s train_days/s="
             f"{telemetry_row['train_days_per_second']:.2f}")
        _save_resume(resume_p, model, optimizer, epoch,
                     best_state, best_r2, best_epoch, patience,
                     model_year=model_year, seed=seed, warm_start=warm_tag,
                     resumed_from_epoch=resumed_from_epoch,
                     epoch_telemetry=epoch_telemetry,
                     pack_identity=pack_identity)
        if patience >= FM.EARLY_STOP_PATIENCE:             # 无 warmup (忠实)
            _log(f"{log_prefix}早停 @ep{epoch}")
            break

    if best_state is None or not np.isfinite(best_r2) or best_epoch < 1:
        raise RuntimeError(
            f"Y={model_year} seed={seed} 未产生有效 val checkpoint "
            f"(best_r2={best_r2}, best_epoch={best_epoch}); 保留 resume，不写正式权重"
        )
    model.load_state_dict(best_state)
    dates = pack["dates"]
    years = _year_of(dates)
    val_year_dates = dates[years == model_year - 1]
    _atomic_torch_save({
        "state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
        "manifest": {
            "variant": VARIANT, "path": RECIPE.path,
            "model_year": model_year, "seed": seed,
            "alpha_count": ALPHA_COUNT, "risk_count": RISK_COUNT,
            "best_val_r2": best_r2, "best_epoch": best_epoch,
            "warm_start": warm_tag,
            "resumed_from_epoch": resumed_from_epoch,
            "train_asof": str(pd.Timestamp(val_year_dates[-1]).date()),
            "label_cutoff": str(pd.Timestamp(val_year_dates[-1]).date()),
            "serving_start": f"{model_year}-01-01",
            "serving_end": f"{model_year}-12-31",
            "eligibility_policy": "server literal: finite(y_neu_knn240) & feat_day_available"
                                  + (" & minute_close_8bar" if RECIPE.kind == "intraday" else ""),
            "symbol_universe_asof": str(pd.Timestamp(val_year_dates[-1]).date()),
            "scaler_path": f"{PACK_PATH}#scaler",
            "recipe": f"faithful abcm_server {RECIPE.path}: alpha{ALPHA_COUNT}+risk{RISK_COUNT}, "
                      f"rank_cdf(10/20) train, raw20 L2-R2 earlystop, "
                      f"MeanAD{FM.MAD_MULT} scaler<2017, 10y window, fp32, no-warmup patience{FM.EARLY_STOP_PATIENCE}",
            "code_sha256": _code_sha256(),
            "pack_identity": pack_identity,
            "telemetry": {
                **device_telemetry,
                "epoch_count": len(epoch_telemetry),
                "epoch_seconds": [
                    float(item["epoch_seconds"]) for item in epoch_telemetry
                ],
                "median_epoch_seconds_excluding_first": float(np.median([
                    item["epoch_seconds"] for item in (
                        epoch_telemetry[1:] if len(epoch_telemetry) > 1
                        else epoch_telemetry
                    )
                ])),
                "cuda_peak_memory_allocated_bytes": (
                    int(torch.cuda.max_memory_allocated(device)) if use_gpu else 0
                ),
                "cuda_peak_memory_reserved_bytes": (
                    int(torch.cuda.max_memory_reserved(device)) if use_gpu else 0
                ),
            },
        },
    }, out_path)
    resume_p.unlink(missing_ok=True)                       # 年份训完: 清 ep 中继 (下年走正常 warm-start)
    _log(f"{log_prefix}保存 {out_path} (best_val_R2={best_r2:.4f} @ep{best_epoch})")
    return {"best_val_r2": best_r2, "best_epoch": best_epoch}


def _verify_checkpoints(
        years: list[int], seeds: list[int], require_no_resume: bool = True,
        expected_pack_identity: dict[str, object] | None = None) -> int:
    """Fail-closed 验证年度链；返回通过的正式 checkpoint 数。"""
    if _is_clean_faithful_round() and expected_pack_identity is None:
        raise ValueError(
            f"{ROUND_NAME} checkpoint 验证必须提供当前 v2 pack_identity"
        )
    errors: list[str] = []
    required_manifest = {
        "variant", "path", "model_year", "seed", "best_val_r2", "best_epoch",
        "warm_start", "train_asof", "label_cutoff", "serving_start", "serving_end",
        "eligibility_policy", "recipe", "code_sha256",
    }
    expected_state = _new_model().state_dict()
    valid = 0
    for year in years:
        for seed in seeds:
            path = _ckpt_path(year, seed)
            resume = _resume_path(year, seed)
            if require_no_resume and resume.exists():
                errors.append(f"残留 resume: {resume}")
            if not path.exists():
                errors.append(f"缺 checkpoint: {path}")
                continue
            try:
                payload = torch.load(path, map_location="cpu", weights_only=False)
            except Exception as exc:
                errors.append(f"checkpoint 不可读: {path} ({exc})")
                continue
            manifest = payload.get("manifest", {})
            required = set(required_manifest)
            legacy_r4_weekly = _is_legacy_r4_weekly_manifest(manifest)
            if _is_clean_faithful_round():
                # 已冻结的 legacy R4 weekly checkpoint 早于 v2 pack 身份机制,
                # 其防伪由 weekly_frozen gate 的 sha/mtime 锚定承担,
                # 与 symbol_universe_asof/scaler_path/telemetry 一并豁免。
                if not legacy_r4_weekly:
                    required.add("pack_identity")
                if ROUND_NAME != "r4" or not legacy_r4_weekly:
                    required.update({"symbol_universe_asof", "scaler_path", "telemetry"})
            missing = required - set(manifest)
            if missing:
                errors.append(f"manifest 缺字段 {sorted(missing)}: {path}")
                continue
            identity = (
                manifest.get("path"), manifest.get("variant"),
                manifest.get("model_year"), manifest.get("seed"),
            )
            if identity != (RECIPE.path, VARIANT, year, seed):
                errors.append(f"manifest 身份不匹配 {identity}: {path}")
                continue
            if not _manifest_head_dims_match(manifest):
                errors.append(
                    f"head 维度不匹配: {path}; "
                    f"actual={(manifest.get('alpha_count'), manifest.get('risk_count'))} "
                    f"expected={(ALPHA_COUNT, RISK_COUNT)}"
                )
                continue
            if not _code_sha256_matches(manifest.get("code_sha256")):
                errors.append(f"代码指纹不匹配: {path}")
                continue
            try:
                if not legacy_r4_weekly:
                    _assert_artifact_pack_identity(
                        manifest.get("pack_identity"), expected_pack_identity,
                        f"checkpoint {path}",
                    )
            except ValueError as exc:
                errors.append(str(exc))
                continue
            try:
                train_asof = pd.Timestamp(manifest["train_asof"])
                label_cutoff = pd.Timestamp(manifest["label_cutoff"])
            except Exception as exc:
                errors.append(f"PIT 日期不可解析: {path} ({exc})")
                continue
            if label_cutoff > train_asof:
                errors.append(
                    f"label_cutoff 越过 train_asof: {path}; "
                    f"{label_cutoff.date()} > {train_asof.date()}"
                )
                continue
            try:
                best_r2 = float(manifest["best_val_r2"])
                best_epoch = int(manifest["best_epoch"])
            except (TypeError, ValueError) as exc:
                errors.append(f"best 指标不可解析: {path} ({exc})")
                continue
            if not np.isfinite(best_r2) or best_epoch < 1:
                errors.append(f"best 指标无效 R2={best_r2} epoch={best_epoch}: {path}")
                continue
            warm = str(manifest.get("warm_start"))
            if year == 2017 and warm != "cold-start@2017":
                errors.append(f"2017 非 clean cold-start ({warm}): {path}")
                continue
            if year > 2017 and not warm.startswith(f"warm-start←seed_{seed}.pt("):
                errors.append(f"{year} 未承接上一年同 seed ({warm}): {path}")
                continue
            state = payload.get("state_dict")
            if not isinstance(state, dict) or not state:
                errors.append(f"state_dict 缺失/为空: {path}")
                continue
            if set(state) != set(expected_state):
                errors.append(f"state_dict key 集合与 8/8 runtime 不匹配: {path}")
                continue
            shape_mismatch = [
                key for key in expected_state
                if not isinstance(state[key], torch.Tensor)
                or tuple(state[key].shape) != tuple(expected_state[key].shape)
            ]
            if shape_mismatch:
                errors.append(
                    f"state_dict tensor shape 与 runtime 不匹配: {path}; "
                    f"示例={shape_mismatch[:5]}"
                )
                continue
            dtype_mismatch = [
                key for key in expected_state
                if state[key].dtype != expected_state[key].dtype
            ]
            if dtype_mismatch:
                errors.append(
                    f"state_dict tensor dtype 与固定 FP32 runtime 不匹配: {path}; "
                    f"示例={dtype_mismatch[:5]}"
                )
                continue
            valid += 1
    if errors:
        preview = "\n".join(f"  - {item}" for item in errors[:30])
        extra = f"\n  ... 另有 {len(errors) - 30} 项" if len(errors) > 30 else ""
        raise RuntimeError(f"checkpoint 完整性验证失败 ({len(errors)} 项):\n{preview}{extra}")
    return valid


def cmd_verify(args) -> int:
    years = _parse_years(args.years)
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else list(FM.SEEDS)
    pack_identity = (
        _validated_pack_identity(load_pack())
        if _is_clean_faithful_round() else None
    )
    valid = _verify_checkpoints(
        years, seeds, require_no_resume=not args.allow_resume,
        expected_pack_identity=pack_identity,
    )
    _log(
        f"verify: {RECIPE.path}/{VARIANT} {valid}/{len(years) * len(seeds)} "
        "checkpoint 全部通过"
    )
    return 0


# ══════════════════════════════════════════════════════════════════════════
# serving 推理 (score + runtime alpha/risk 弱因子导出) + formal 等权
# ══════════════════════════════════════════════════════════════════════════

def _expected_serving_axes(
        pack: dict, year: int) -> tuple[list[int], pd.DatetimeIndex, pd.Index]:
    """复用 infer 的精确日/股票轴口径，供写出与完整性门共同消费。"""
    dates = np.asarray(pack["dates"])
    symbols = pd.Index(np.asarray(pack["symbols"]))
    feature_mask = np.asarray(pack["feature_eligibility"], dtype=bool)
    expected_shape = (len(dates), len(symbols))
    if dates.ndim != 1 or symbols.ndim != 1:
        raise ValueError(
            f"serving pack 轴必须为一维: dates={dates.shape}, symbols={symbols.shape}"
        )
    if feature_mask.shape != expected_shape:
        raise ValueError(
            "serving feature_eligibility shape 不匹配: "
            f"{feature_mask.shape} != {expected_shape}"
        )
    if symbols.empty or symbols.has_duplicates:
        raise ValueError("serving pack 股票轴为空或含重复 symbol")

    years = _year_of(dates)
    positions = [
        t for t in range(RECIPE.lookback, len(dates))
        if years[t] == year and feature_mask[t].sum() >= FM.MIN_CROSS_SECTION
    ]
    index = pd.DatetimeIndex(dates[positions])
    if index.empty:
        raise RuntimeError(f"serving {year}: pack 中无满足特征门槛的截面")
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError(f"serving {year}: pack 日期轴重复或非递增")
    return positions, index, symbols


def _read_validate_serving_score(
        year: int, seed: int, expected_index: pd.DatetimeIndex,
        expected_columns: pd.Index,
        expected_finite_mask: np.ndarray) -> pd.DataFrame:
    """真读单个 score parquet，并拒绝任何日期/shape/股票轴漂移。"""
    path = SERVING_ROOT / str(year) / f"seed_{seed}_score.parquet"
    if not path.exists() or path.stat().st_size == 0:
        raise FileNotFoundError(f"score 缺失/为空: {path}")
    try:
        score = pd.read_parquet(path)
    except Exception as exc:
        raise ValueError(f"score parquet 不可读: {path} ({exc})") from exc
    if score.empty or score.shape[1] == 0:
        raise ValueError(f"score 内容为空: {path} shape={score.shape}")
    if not isinstance(score.index, pd.DatetimeIndex):
        raise ValueError(f"score 日期轴不是 DatetimeIndex: {path}")
    if score.index.has_duplicates or not score.index.is_monotonic_increasing:
        raise ValueError(f"score 日期轴重复或非递增: {path}")
    if score.columns.has_duplicates:
        raise ValueError(f"score 股票轴含重复 symbol: {path}")
    if not bool((score.index.year == year).all()):
        raise ValueError(f"score 年份轴不属于目录 year={year}: {path}")
    expected_shape = (len(expected_index), len(expected_columns))
    if score.shape != expected_shape:
        raise ValueError(
            f"score shape 不匹配: {path} {score.shape} != {expected_shape}"
        )
    if not score.index.equals(expected_index):
        raise ValueError(f"score 日期轴与 pack 精确轴不匹配: {path}")
    if not score.columns.equals(expected_columns):
        raise ValueError(f"score 股票轴与 pack 精确轴不匹配: {path}")
    if expected_finite_mask.shape != score.shape:
        raise ValueError(
            "score expected finite mask shape 不匹配: "
            f"{expected_finite_mask.shape} != {score.shape}"
        )
    score_values = score.to_numpy()
    if np.isinf(score_values).any():
        raise ValueError(f"score 含 ±inf: {path}")
    if not np.array_equal(np.isfinite(score_values), expected_finite_mask):
        raise ValueError(f"score finite 位置与 pack serving mask 不匹配: {path}")
    return score


def _read_validate_serving_pair(
        year: int, seed: int, expected_index: pd.DatetimeIndex,
        expected_columns: pd.Index,
        expected_finite_mask: np.ndarray) -> pd.DataFrame:
    """验证 score 与 weak 的身份、三维 shape 及日期/股票轴逐位一致。"""
    score = _read_validate_serving_score(
        year, seed, expected_index, expected_columns, expected_finite_mask)
    weak_p = SERVING_ROOT / str(year) / f"seed_{seed}_weak.npz"
    if not weak_p.exists() or weak_p.stat().st_size == 0:
        raise FileNotFoundError(f"weak 缺失/为空: {weak_p}")
    try:
        with np.load(weak_p, allow_pickle=False) as weak:
            required = {
                "weak", "dates", "symbols", "alpha_dim", "risk_dim",
                "variant", "path", "seed", "year",
            }
            missing = required - set(weak.files)
            if missing:
                raise ValueError(f"缺字段 {sorted(missing)}")
            identity = (
                str(weak["path"].item()), str(weak["variant"].item()),
                int(weak["year"].item()), int(weak["seed"].item()),
            )
            expected_identity = (RECIPE.path, VARIANT, year, seed)
            if identity != expected_identity:
                raise ValueError(
                    f"身份不匹配 {identity} != {expected_identity}"
                )
            alpha_dim = int(weak["alpha_dim"].item())
            risk_dim = int(weak["risk_dim"].item())
            if (alpha_dim, risk_dim) != (ALPHA_COUNT, RISK_COUNT):
                raise ValueError(
                    "因子维度不匹配: "
                    f"{(alpha_dim, risk_dim)} != {(ALPHA_COUNT, RISK_COUNT)}"
                )
            weak_values = np.asarray(weak["weak"])
            expected_weak_shape = score.shape + (ALPHA_COUNT + RISK_COUNT,)
            if weak_values.shape != expected_weak_shape:
                raise ValueError(
                    f"weak shape 不匹配: {weak_values.shape} != {expected_weak_shape}"
                )
            if np.isinf(weak_values).any():
                raise ValueError("weak 含 ±inf")
            expected_weak_finite = np.broadcast_to(
                expected_finite_mask[:, :, None], weak_values.shape)
            if not np.array_equal(np.isfinite(weak_values), expected_weak_finite):
                raise ValueError("weak finite 位置与 pack serving mask 不匹配")
            weak_dates = np.asarray(weak["dates"]).astype(str)
            expected_dates = expected_index.strftime("%Y%m%d").to_numpy()
            if weak_dates.ndim != 1 or not np.array_equal(
                    weak_dates, expected_dates):
                raise ValueError("weak dates 与 score/pack 日期轴不匹配")
            weak_symbols = pd.Index(np.asarray(weak["symbols"]).astype(str))
            expected_symbols = pd.Index(expected_columns.astype(str))
            if not weak_symbols.equals(expected_symbols):
                raise ValueError("weak symbols 与 score/pack 股票轴不匹配")
            alpha_mean = weak_values[:, :, :ALPHA_COUNT].mean(axis=2)
            try:
                np.testing.assert_allclose(
                    score.to_numpy(), alpha_mean,
                    rtol=1e-5, atol=1e-6, equal_nan=True,
                )
            except AssertionError as exc:
                raise ValueError(
                    "score 与 weak alpha_mean 数值不匹配"
                ) from exc
    except Exception as exc:
        if isinstance(exc, (FileNotFoundError, ValueError)):
            raise
        raise ValueError(f"weak 不可读: {weak_p} ({exc})") from exc
    return score


def _assert_exact_frame(actual: pd.DataFrame, expected: pd.DataFrame,
                        context: str) -> None:
    """readback 必须连轴顺序、dtype、数值与 NaN 位置都精确一致。"""
    try:
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
    except AssertionError as exc:
        raise RuntimeError(f"{context} readback 不一致: {exc}") from exc


def cmd_infer(args) -> int:
    requested_years = _parse_years(args.years)
    requested_seeds = (
        [int(seed) for seed in args.seeds.split(",")]
        if getattr(args, "seeds", None) else list(FM.SEEDS)
    )
    unknown_seeds = sorted(set(requested_seeds) - set(FM.SEEDS))
    if unknown_seeds or len(set(requested_seeds)) != len(requested_seeds):
        raise ValueError(
            f"infer --seeds 必须是 canonical seed 的无重复子集；"
            f"收到 {requested_seeds}, unknown={unknown_seeds}"
        )
    pack = load_pack()
    if _is_clean_faithful_round():
        _verify_checkpoints(
            requested_years, requested_seeds, require_no_resume=True,
            expected_pack_identity=_validated_pack_identity(pack),
        )
    device = _device(args)
    dates, syms = pack["dates"], pack["symbols"]
    use_gpu = (device.type == "cuda")
    gp = _GpuPack(pack, device) if use_gpu else None
    if not use_gpu:
        fields, bars_rel = pack.get("fields"), pack.get("bars_rel")
        close, scaler = pack["close_adj"], pack["scaler"]
        serving_mask = pack["feature_eligibility"]
        dummy_y = np.zeros_like(pack["y_mse"])
    for year in requested_years:
        t_list, expected_index, expected_columns = _expected_serving_axes(pack, year)
        for seed in requested_seeds:
            ck = _ckpt_path(year, seed)
            if not ck.exists():
                raise FileNotFoundError(f"infer 缺 checkpoint: {ck}")
            out_dir = SERVING_ROOT / str(year)
            score_p = out_dir / f"seed_{seed}_score.parquet"
            weak_p = out_dir / f"seed_{seed}_weak.npz"
            if score_p.exists() and weak_p.exists():
                _log(f"SKIP {year}/s{seed}: 已存在")
                continue
            model = _new_model().to(device).float()
            model.load_state_dict(torch.load(ck, map_location="cpu",
                                             weights_only=False)["state_dict"])
            model.eval()
            rows_s, rows_w, idx_d = [], [], []
            for t in t_list:
                if use_gpu:
                    b = _batch_gpu(gp, t)
                    if b is None:
                        continue
                    x, _, feature_mask, _, _, _ = b
                    mask_np = feature_mask.cpu().numpy()
                    if mask_np.sum() < FM.MIN_CROSS_SECTION:
                        continue
                    with torch.no_grad():
                        out = model(x)
                    sc = out["alpha_pred"].cpu().numpy().astype(np.float32)
                    wk = out["all_factors"].cpu().numpy().astype(np.float32)
                else:
                    if RECIPE.kind == "daily_blocks":
                        x_np, _ = FM.build_image_sample(
                            fields, close, t, scaler, dummy_y,
                            recipe=RECIPE.path,
                        )
                    else:
                        x_np, _ = FM.build_intraday_sample(
                            bars_rel, t, scaler, dummy_y)
                    mask_np = serving_mask[t]
                    if mask_np.sum() < FM.MIN_CROSS_SECTION:
                        continue
                    with torch.no_grad():
                        out = model(torch.from_numpy(x_np).to(device))
                    sc = out["alpha_pred"].cpu().numpy().astype(np.float32)
                    wk = out["all_factors"].cpu().numpy().astype(np.float32)
                sc[~mask_np] = np.nan
                wk[~mask_np] = np.nan
                rows_s.append(sc)
                rows_w.append(wk.reshape(-1))
                idx_d.append(pd.Timestamp(dates[t]))
            if not rows_s:
                raise RuntimeError(f"infer {year}/s{seed}: 无满足 serving 特征门槛的截面")
            actual_index = pd.DatetimeIndex(idx_d)
            if not actual_index.equals(expected_index):
                raise RuntimeError(
                    f"infer {year}/s{seed}: 实际日期轴与 serving 精确轴不一致"
                )
            if not pd.Index(syms).equals(expected_columns):
                raise RuntimeError(
                    f"infer {year}/s{seed}: 实际股票轴与 serving 精确轴不一致"
                )
            out_dir.mkdir(parents=True, exist_ok=True)
            score_tmp = score_p.with_name(f"{score_p.name}.tmp.{os.getpid()}")
            weak_tmp = weak_p.with_name(f"{weak_p.name}.tmp.{os.getpid()}")
            try:
                pd.DataFrame(np.vstack(rows_s), index=idx_d, columns=syms) \
                    .to_parquet(score_tmp)
                # weak = (D, N, alpha+risk) npz 自描述；R3=32，R4=16。
                nweak = ALPHA_COUNT + RISK_COUNT
                weak_arr = np.stack(rows_w).reshape(len(idx_d), len(syms), nweak)
                with open(weak_tmp, "wb") as f:
                    np.savez_compressed(
                        f, weak=weak_arr.astype(np.float32),
                        dates=np.array([d.strftime("%Y%m%d") for d in idx_d]),
                        symbols=syms, alpha_dim=ALPHA_COUNT, risk_dim=RISK_COUNT,
                        variant=VARIANT, path=RECIPE.path, seed=seed, year=year)
                os.replace(score_tmp, score_p)
                os.replace(weak_tmp, weak_p)
            finally:
                score_tmp.unlink(missing_ok=True)
                weak_tmp.unlink(missing_ok=True)
            _log(f"infer {year}/s{seed}: {len(idx_d)} 日 → {score_p.name}, {weak_p.name}")
    return 0


def cmd_formal(args) -> int:
    """5 seed alpha_pred 等权 → formal parquet (与 r1/v3 对比口径)。"""
    requested_years = _parse_years(args.years)
    if ROUND_NAME == "r4" and any(year < 2018 for year in requested_years):
        raise ValueError(
            f"{ROUND_NAME} formal 只允许 2018–2026；2017 仅作 warm-start pre-roll"
        )
    pack = load_pack()
    frames: list[pd.DataFrame] = []
    expected_indices: list[pd.DatetimeIndex] = []
    formal_columns: pd.Index | None = None
    for year in requested_years:
        positions, expected_index, expected_columns = _expected_serving_axes(pack, year)
        expected_finite_mask = np.asarray(
            pack["feature_eligibility"], dtype=bool)[positions]
        if formal_columns is None:
            formal_columns = expected_columns
        elif not formal_columns.equals(expected_columns):
            raise RuntimeError(f"formal {year}: pack 股票轴跨年漂移")
        seeds_df = []
        for seed in FM.SEEDS:
            score = _read_validate_serving_score(
                year, seed, expected_index, expected_columns,
                expected_finite_mask)
            if seeds_df and (
                    not score.index.equals(seeds_df[0].index)
                    or not score.columns.equals(seeds_df[0].columns)):
                raise RuntimeError(
                    f"formal {year}: seed={seed} 与首个 seed 轴不一致，拒绝标签并集"
                )
            seeds_df.append(score)
        if len(seeds_df) != len(FM.SEEDS):
            raise RuntimeError(f"formal {year}: seed 数 {len(seeds_df)} != {len(FM.SEEDS)}")
        year_formal = seeds_df[0].copy()
        for score in seeds_df[1:]:
            year_formal = year_formal + score
        frames.append(year_formal / len(seeds_df))
        expected_indices.append(expected_index)
    if not frames:
        _log("无 serving 产物")
        return 1
    formal = pd.concat(frames).sort_index()
    expected_formal_index = expected_indices[0]
    for index in expected_indices[1:]:
        expected_formal_index = expected_formal_index.append(index)
    expected_formal_index = expected_formal_index.sort_values()
    if expected_formal_index.has_duplicates:
        raise RuntimeError("formal 请求年份的 serving 日期轴发生重叠")
    if not formal.index.equals(expected_formal_index):
        raise RuntimeError("formal 日期轴不等于各年度 serving 精确轴拼接")
    if formal_columns is None or not formal.columns.equals(formal_columns):
        raise RuntimeError("formal 股票轴不等于 serving 精确股票轴")
    result_dir = "stage1_formal" if ROUND_NAME == "r4" else "stage2_tree_subset"
    out = ROUND_DIR / "results" / result_dir / f"formal_{VARIANT}_factor.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.name}.tmp.{os.getpid()}")
    try:
        formal.to_parquet(tmp)
        _assert_exact_frame(pd.read_parquet(tmp), formal, f"formal temp {out}")
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    _assert_exact_frame(pd.read_parquet(out), formal, f"formal final {out}")
    _log(f"formal: {formal.shape} → {out}")
    return 0


def cmd_verify_serving(args) -> int:
    """验证每个 year/seed 的 score + weak 双产物均存在且自描述一致。"""
    years = _parse_years(args.years)
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else list(FM.SEEDS)
    pack = load_pack()
    errors: list[str] = []
    valid = 0
    for year in years:
        try:
            positions, expected_index, expected_columns = _expected_serving_axes(
                pack, year)
            expected_finite_mask = np.asarray(
                pack["feature_eligibility"], dtype=bool)[positions]
        except Exception as exc:
            errors.append(f"{year} 无法建立 serving 精确轴 ({exc})")
            continue
        first_score: pd.DataFrame | None = None
        for seed in seeds:
            try:
                score = _read_validate_serving_pair(
                    year, seed, expected_index, expected_columns,
                    expected_finite_mask)
                if first_score is None:
                    first_score = score
                elif (not score.index.equals(first_score.index)
                      or not score.columns.equals(first_score.columns)):
                    raise ValueError("同年 seed 间 score 轴不一致")
            except Exception as exc:
                errors.append(f"{year}/seed={seed} serving 不匹配 ({exc})")
                continue
            valid += 2
    if errors:
        preview = "\n".join(f"  - {item}" for item in errors[:30])
        extra = f"\n  ... 另有 {len(errors) - 30} 项" if len(errors) > 30 else ""
        raise RuntimeError(f"serving 完整性验证失败 ({len(errors)} 项):\n{preview}{extra}")
    _log(f"verify-serving: {RECIPE.path}/{VARIANT} {valid} 个文件全部通过")
    return 0


# ══════════════════════════════════════════════════════════════════════════
# dag / smoke / selftest
# ══════════════════════════════════════════════════════════════════════════

def _device(args) -> torch.device:
    if getattr(args, "device", None):
        return torch.device(args.device)
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def _parse_years(spec: str) -> list[int]:
    if "-" in spec:
        a, b = spec.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(y) for y in spec.split(",")]


def cmd_train_stage1(args) -> int:
    if not os.environ.get("AQH_R2_ALLOW_TRAINING") and not args.allow_local:
        _log("本地正式训练被禁止 (设 AQH_R2_ALLOW_TRAINING=1 或 --allow-local)")
        return 2
    pack = load_pack()
    train_one(pack, args.year, args.seed, _device(args),
              max_epochs=args.max_epochs, max_train_days=args.max_train_days)
    return 0


def _parse_gpu_ids(spec: str | None) -> list[int]:
    if not spec:
        return []
    ids = [int(part.strip()) for part in spec.split(",") if part.strip()]
    if not ids or any(gpu_id < 0 for gpu_id in ids):
        raise ValueError(f"--gpu-ids 必须是非负整数列表，收到 {spec!r}")
    if len(set(ids)) != len(ids):
        raise ValueError(f"--gpu-ids 不允许重复，收到 {spec!r}")
    return ids


def cmd_dag(args) -> int:
    """seed 链并行；显式 GPU affinity 时每张卡同一时刻最多一条链。"""
    years = _parse_years(args.years)
    seeds = [int(s) for s in args.seeds.split(",")] if args.seeds else list(FM.SEEDS)
    if years != list(range(years[0], years[-1] + 1)):
        raise ValueError(f"warm-start 年链必须连续升序，收到 {years}")
    if _is_clean_faithful_round():
        first_prev_exists = all(_ckpt_path(years[0] - 1, s).exists() for s in seeds)
        if years[0] != 2017 and not first_prev_exists:
            raise ValueError(
                f"{ROUND_NAME} {RECIPE.path} 必须从 2017 clean cold-start，或已有完整 "
                f"{years[0]-1} 年 checkpoint 链"
            )
    if args.max_parallel < 1:
        raise ValueError("--max-parallel 必须 >= 1")
    gpu_ids = _parse_gpu_ids(getattr(args, "gpu_ids", None))
    if gpu_ids and args.max_parallel > len(gpu_ids):
        raise ValueError(
            f"max_parallel={args.max_parallel} 超过显式 GPU 数 {len(gpu_ids)}；"
            "禁止同卡静默超卖"
        )
    if gpu_ids and args.device not in (None, "cuda", "cuda:0"):
        raise ValueError("使用 --gpu-ids 时不要再指定物理 --device；子进程统一使用可见卡 cuda:0")

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    active_slots: list[int | None] = (
        list(gpu_ids[:args.max_parallel]) if gpu_ids else [None] * args.max_parallel
    )
    free_slots = list(active_slots)
    procs: dict[int, tuple[subprocess.Popen, object, int | None]] = {}
    queue = list(seeds)
    fails: list[str] = []
    run_id = time.strftime("%Y%m%dT%H%M%S")
    schedule_path = LOG_DIR / f"dag_{VARIANT}_schedule.jsonl"

    def _schedule_event(event: str, **payload) -> None:
        row = {
            "run_id": run_id,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "event": event,
            "round": ROUND_NAME,
            "path": RECIPE.path,
            "variant": VARIANT,
            **payload,
        }
        with open(schedule_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _chain_cmd(seed: int, child_device: str | None) -> list[str]:
        # && 链: 任一年失败即中断该 seed 链 (warm-start 完整性; 勿用 ";")
        common = (
            f" --path {shlex.quote(RECIPE.path)}"
            f" --round {shlex.quote(ROUND_NAME)}"
            f" --variant {shlex.quote(VARIANT)}"
        )
        script = " && ".join(
            f"{shlex.quote(py)} {shlex.quote(str(Path(__file__).resolve()))} "
            f"train-stage1{common} --year {y} --seed {seed}"
            + (f" --device {shlex.quote(child_device)}" if child_device else "")
            for y in years)
        return ["bash", "-lc", script]

    base_env = dict(os.environ, AQH_R2_ALLOW_TRAINING="1")
    _schedule_event(
        "dag_start", years=years, seeds=seeds, gpu_ids=gpu_ids,
        max_parallel=args.max_parallel,
    )
    try:
        while queue or procs:
            while queue and free_slots:
                seed = queue.pop(0)
                gpu_id = free_slots.pop(0)
                child_env = dict(base_env)
                child_device = args.device
                if gpu_id is not None:
                    child_env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
                    child_env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
                    child_env["AQH_PHYSICAL_GPU_INDEX"] = str(gpu_id)
                    child_device = "cuda:0"
                gpu_tag = f"gpu{gpu_id}" if gpu_id is not None else "auto"
                logf = open(LOG_DIR / f"dag_{VARIANT}_seed{seed}_{gpu_tag}.log", "a")
                proc = subprocess.Popen(
                    _chain_cmd(seed, child_device), stdout=logf,
                    stderr=subprocess.STDOUT, env=child_env,
                )
                procs[seed] = (proc, logf, gpu_id)
                _schedule_event("seed_start", seed=seed, gpu_id=gpu_id, pid=proc.pid)
                _log(
                    f"dag: 启动 seed={seed} 链 ({years[0]}→{years[-1]}) "
                    f"gpu={gpu_id if gpu_id is not None else 'auto'} pid={proc.pid}"
                )
            for seed, (proc, logf, gpu_id) in list(procs.items()):
                if proc.poll() is not None:
                    logf.close()
                    if proc.returncode != 0:
                        fails.append(f"seed{seed}@gpu{gpu_id} rc={proc.returncode}")
                    _schedule_event(
                        "seed_end", seed=seed, gpu_id=gpu_id, returncode=proc.returncode,
                    )
                    _log(
                        f"dag: seed={seed} 链结束 gpu="
                        f"{gpu_id if gpu_id is not None else 'auto'} rc={proc.returncode}"
                    )
                    free_slots.append(gpu_id)
                    del procs[seed]
            if queue or procs:
                time.sleep(10)
    except BaseException:
        for seed, (proc, logf, gpu_id) in procs.items():
            if proc.poll() is None:
                proc.terminate()
            logf.close()
            _schedule_event("seed_interrupted", seed=seed, gpu_id=gpu_id, pid=proc.pid)
        raise
    _schedule_event("dag_end", failures=fails)
    _log(f"dag 完成; 失败: {fails or '无'}")
    return 1 if fails else 0


def cmd_smoke(args) -> int:
    """截断真数据端到端冒烟 (本地/远端均可): 小截面 + 少 epoch, 验证全链路可跑。

    checkpoint 落独立 smoke 目录, 不污染正式树 (dag 不会误跳过)。"""
    global CKPT_ROOT
    CKPT_ROOT = ROUND_DIR / "checkpoints_smoke" / VARIANT
    pack = load_pack()
    if args.max_symbols and len(pack["symbols"]) > args.max_symbols:
        n = args.max_symbols
        for k in (
            "fields", "bars_rel", "close_adj", "y_mse", "y_rsq", "y_eval",
            "base_train_mask", "feature_eligibility", "feat_day_available", "minute_available",
        ):
            if k in pack:
                pack[k] = pack[k][:, :n, ...]
        pack["symbols"] = pack["symbols"][:n]
    year = args.year or (2017 if _is_clean_faithful_round()
                         else int(_year_of(pack["dates"]).max()))
    res = train_one(pack, year, FM.SEEDS[0], _device(args),
                    max_epochs=args.max_epochs, max_train_days=args.max_train_days,
                    log_prefix="[smoke] ")
    _log(f"smoke 完成: {res}")
    return 0


def cmd_selftest(args) -> int:
    test_path = ROOT / "tests" / "test_abcm_r2_paths.py"
    return subprocess.call([sys.executable, "-m", "pytest", "-q", str(test_path)])


def cmd_device_probe(args) -> int:
    """无产物真算子探针：Conv/GRU/ASTGNN/loss/backward/optimizer 全走目标卡。"""
    device = _device(args)
    if device.type != "cuda":
        raise RuntimeError("device-probe 必须显式运行在 CUDA 设备")
    torch.manual_seed(20260720)
    torch.cuda.manual_seed_all(20260720)
    n_symbols = max(FM.MIN_CROSS_SECTION + 8, 96)
    x = torch.randn(
        n_symbols, RECIPE.sequence_steps, RECIPE.in_channels, RECIPE.width,
        device=device, dtype=torch.float32,
    )
    mask = torch.ones(n_symbols, device=device, dtype=torch.bool)
    y_mse = torch.randn(n_symbols, device=device, dtype=torch.float32)
    y_rsq = torch.randn(n_symbols, device=device, dtype=torch.float32)
    model = _new_model().to(device).float().train()
    optimizer = torch.optim.Adam(model.parameters(), lr=FM.LEARNING_RATE)
    optimizer.zero_grad(set_to_none=True)
    output = model(x)
    losses = FM.abcm_loss(output, mask, y_mse, y_rsq)
    if not torch.isfinite(losses["total"]):
        raise RuntimeError("device-probe forward/loss 非有限")
    losses["total"].backward()
    if not all(
        parameter.grad is None or bool(torch.isfinite(parameter.grad).all())
        for parameter in model.parameters()
    ):
        raise RuntimeError("device-probe backward gradient 非有限")
    optimizer.step()
    torch.cuda.synchronize(device)
    props = torch.cuda.get_device_properties(device)
    _log(
        "device-probe PASS: "
        f"path={RECIPE.path} variant={VARIANT} device={device} "
        f"name={props.name!r} capability={torch.cuda.get_device_capability(device)} "
        f"heads={ALPHA_COUNT}/{RISK_COUNT} dtype=fp32"
    )
    return 0


def cmd_checkpoint_probe(args) -> int:
    """跨运行时门禁：真读 checkpoint，并走一次 pack/GPU/FP64 验证路径。"""
    device = _device(args)
    if device.type != "cuda":
        raise RuntimeError("checkpoint-probe 必须显式运行在 CUDA 设备")
    years = _parse_years(args.years)
    seeds = [int(s) for s in args.seeds.split(",")]
    if len(years) != 1 or not seeds:
        raise ValueError("checkpoint-probe 必须指定单个 year 与至少一个 seed")
    pack = load_pack()
    pack_identity = _validated_pack_identity(pack)
    _verify_checkpoints(
        years,
        seeds,
        require_no_resume=True,
        expected_pack_identity=pack_identity,
    )
    year = years[0]
    _, val_idx, y_eval = window_indices(pack, year)
    gp = _GpuPack(pack, device, y_eval_override=y_eval)
    candidate_batches: list[tuple] = []
    for t in reversed(val_idx):
        batch = _batch_gpu(gp, t)
        if batch is None:
            continue
        _, train_mask, _, _, _, target = batch
        if int((train_mask & torch.isfinite(target)).sum().item()) < FM.MIN_CROSS_SECTION:
            continue
        candidate_batches.append(batch)
        if len(candidate_batches) >= 3:
            break
    if not candidate_batches:
        raise RuntimeError(f"checkpoint-probe {year}: 无有效 validation 截面")

    results: list[dict[str, object]] = []
    for seed in seeds:
        checkpoint = _ckpt_path(year, seed)
        payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
        model = _new_model().to(device).float()
        model.load_state_dict(payload["state_dict"], strict=True)
        model.eval()
        observed_r2: float | None = None
        for batch in candidate_batches:
            x, train_mask, _, _, _, target = batch
            mask = train_mask & torch.isfinite(target)
            with torch.no_grad():
                output = model(x)
                r2 = _eval_rsquare_gpu(
                    output["alpha"], output["risk"], target, mask,
                )
            if bool(torch.isfinite(r2).item()):
                observed_r2 = float(r2.item())
                break
        if observed_r2 is None:
            raise RuntimeError(
                f"checkpoint-probe {year}/seed={seed}: FP64 validation R² 非有限"
            )
        results.append({"seed": seed, "validation_r2": observed_r2})
        del model, payload
    torch.cuda.synchronize(device)
    _log(
        "checkpoint-probe PASS: "
        f"path={RECIPE.path} variant={VARIANT} year={year} "
        f"seeds={seeds} device={device} results={results}"
    )
    return 0


def _add_runtime_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--path", choices=sorted(TRAINING_RECIPES), default="weekly")
    parser.add_argument("--round", default="r2", dest="round_name")
    parser.add_argument("--variant", default=None)


def main() -> int:
    ap = argparse.ArgumentParser(description="abcm_research faithful weekly/daily/intraday trainer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("data-preflight")
    _add_runtime_args(p)
    p.add_argument("--require-start", default=str(PREFLIGHT_START.date()))
    p.add_argument("--require-through", default=str(PREFLIGHT_THROUGH.date()))
    p.set_defaults(fn=cmd_data_preflight)

    p = sub.add_parser("knn-parity")
    _add_runtime_args(p)
    p.add_argument("--end", default="2016-12-30")
    p.add_argument("--days", type=int, default=520)
    p.add_argument("--max-symbols", type=int, default=300)
    p.add_argument("--corr-window", type=int, default=240)
    p.add_argument("--top-k", type=int, default=30)
    p.set_defaults(fn=cmd_knn_parity)

    p = sub.add_parser("build-pack")
    _add_runtime_args(p)
    p.add_argument("--end", default=None)
    p.add_argument("--max-symbols", type=int, default=0)
    p.add_argument("--knn-device", default="auto", choices=("auto", "cpu", "cuda"))
    p.add_argument("--allow-cpu-knn", action="store_true")
    p.set_defaults(fn=cmd_build_pack)

    p = sub.add_parser("verify-pack")
    _add_runtime_args(p)
    p.add_argument("--output", default="")
    p.set_defaults(fn=cmd_verify_pack)

    p = sub.add_parser("train-stage1")
    _add_runtime_args(p)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--max-epochs", type=int, default=FM.MAX_EPOCHS)
    p.add_argument("--max-train-days", type=int, default=0)
    p.add_argument("--device", default=None)
    p.add_argument("--allow-local", action="store_true")
    p.set_defaults(fn=cmd_train_stage1)

    p = sub.add_parser("dag")
    _add_runtime_args(p)
    p.add_argument("--years", default="2017-2026")
    p.add_argument("--seeds", default=None)
    p.add_argument("--max-parallel", type=int, default=2)
    p.add_argument("--device", default=None)
    p.add_argument(
        "--gpu-ids", default=None,
        help="逗号分隔的物理 GPU ID；每个子进程通过 CUDA_VISIBLE_DEVICES 独占一张卡",
    )
    p.set_defaults(fn=cmd_dag)

    p = sub.add_parser("verify")
    _add_runtime_args(p)
    p.add_argument("--years", default="2017-2026")
    p.add_argument("--seeds", default=None)
    p.add_argument("--allow-resume", action="store_true")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("infer")
    _add_runtime_args(p)
    p.add_argument("--years", default="2017-2026")
    p.add_argument(
        "--seeds", default=None,
        help="逗号分隔的 canonical seed 子集；用于跨卡并行推理，默认全部五 seed",
    )
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_infer)

    p = sub.add_parser("formal")
    _add_runtime_args(p)
    p.add_argument("--years", default="2018-2026")
    p.set_defaults(fn=cmd_formal)

    p = sub.add_parser("verify-serving")
    _add_runtime_args(p)
    p.add_argument("--years", default="2017-2026")
    p.add_argument("--seeds", default=None)
    p.set_defaults(fn=cmd_verify_serving)

    p = sub.add_parser("smoke")
    _add_runtime_args(p)
    p.add_argument("--year", type=int, default=None)
    p.add_argument("--max-symbols", type=int, default=300)
    p.add_argument("--max-epochs", type=int, default=2)
    p.add_argument("--max-train-days", type=int, default=60)
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_smoke)

    p = sub.add_parser("selftest")
    _add_runtime_args(p)
    p.set_defaults(fn=cmd_selftest)

    p = sub.add_parser("device-probe")
    _add_runtime_args(p)
    p.add_argument("--device", default="cuda:0")
    p.set_defaults(fn=cmd_device_probe)

    p = sub.add_parser("checkpoint-probe")
    _add_runtime_args(p)
    p.add_argument("--years", default="2017")
    p.add_argument("--seeds", required=True)
    p.add_argument("--device", default=None)
    p.set_defaults(fn=cmd_checkpoint_probe)

    args = ap.parse_args()
    configure_runtime(args.path, args.round_name, args.variant)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
