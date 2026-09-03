from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path


FACTOR_CODE = "COMMODITY_GRU_INTRADAY15M"
FACTOR_NAME = "商品期货15m动态日内GRU截面因子"
VERSION = "0.3.0-ablation"
AUTHOR = "panyue"


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return default if value == "" else int(value)


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name, "").strip()
    return default if value == "" else float(value)


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return default if value == "" else value


LOOKBACK_DAYS = 30
BAR_SIZE_MINUTES = 15
HORIZON_DAYS = _env_int("AQH_COMMODITY_GRU_HORIZON_DAYS", 10)
TRAIN_WINDOW_YEARS = 10
VALID_RATIO = 0.10
INFER_START_YEAR = 2020
INFER_END_YEAR = 2025
TRAIN_ASOF_START_YEAR = INFER_START_YEAR - 1
TRAIN_ASOF_END_YEAR = INFER_END_YEAR - 1
MAD_K = _env_float("AQH_COMMODITY_GRU_MAD_K", 7.0)

BASE_FEATURE_NAMES = (
    "open_rel",
    "high_rel",
    "low_rel",
    "close_rel",
    "avg_rel",
    "log_volume",
    "log_open_interest",
    "roll_spread_next_maturity_15m",
    "roll_spread_next_maturity_valid",
    "roll_spread_oi2_15m",
    "roll_spread_oi2_valid",
    "main_changed",
)

FEATURE_SETS = {
    "full": BASE_FEATURE_NAMES,
    "full_no_switch": tuple(name for name in BASE_FEATURE_NAMES if name != "main_changed"),
    "no_spread": (
        "open_rel",
        "high_rel",
        "low_rel",
        "close_rel",
        "avg_rel",
        "log_volume",
        "log_open_interest",
        "main_changed",
    ),
    "price_volume_oi": (
        "open_rel",
        "high_rel",
        "low_rel",
        "close_rel",
        "avg_rel",
        "log_volume",
        "log_open_interest",
    ),
    "spread_next_only": (
        "open_rel",
        "high_rel",
        "low_rel",
        "close_rel",
        "avg_rel",
        "log_volume",
        "log_open_interest",
        "roll_spread_next_maturity_15m",
        "roll_spread_next_maturity_valid",
        "main_changed",
    ),
    "spread_oi2_only": (
        "open_rel",
        "high_rel",
        "low_rel",
        "close_rel",
        "avg_rel",
        "log_volume",
        "log_open_interest",
        "roll_spread_oi2_15m",
        "roll_spread_oi2_valid",
        "main_changed",
    ),
    "full_plus_micro": BASE_FEATURE_NAMES
    + (
        "hl_range",
        "bar_return",
        "avg_close_gap",
        "volume_oi_ratio",
    ),
}

FEATURE_SET = _env_str("AQH_COMMODITY_GRU_FEATURE_SET", "full").lower()
if FEATURE_SET not in FEATURE_SETS:
    raise ValueError(f"unsupported AQH_COMMODITY_GRU_FEATURE_SET={FEATURE_SET}; choices={sorted(FEATURE_SETS)}")

FEATURE_NAMES = FEATURE_SETS[FEATURE_SET]
D_IN = len(FEATURE_NAMES)
BINARY_FEATURE_INDICES = tuple(
    idx for idx, name in enumerate(FEATURE_NAMES) if name.endswith("_valid") or name == "main_changed"
)

COMMODITY_EXCHANGES = {"XDCE", "XSGE", "XZCE", "XINE", "GFEX"}
RAW_COLUMNS = (
    "dt",
    "trading_date",
    "contract_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "total_turnover",
    "avg",
    "open_interest",
)

DEFAULT_SEEDS = (0, 1, 2, 3, 4)
DEFAULT_MAX_EPOCHS = 80
DEFAULT_PATIENCE = 8
LEARNING_RATE = 1e-3
GRAD_CLIP_NORM = 5.0

CHECKPOINT_VERSION = _env_int("AQH_COMMODITY_GRU_CHECKPOINT_VERSION", 3)
ALPHA_HEADS = _env_int("AQH_COMMODITY_GRU_ALPHA_HEADS", 3)
RISK_HEADS = _env_int("AQH_COMMODITY_GRU_RISK_HEADS", 3)
RISK_R2_LOSS_WEIGHT = 1.0
ORTH_LOSS_WEIGHT = 0.5
RANKIC_LOSS_WEIGHT = 1.0
SOFT_RANK_TAU = 0.1
EARLY_STOP_METRIC = "val_rankic"


def project_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def round_dir(round_name: str = "r1") -> Path:
    return project_dir() / "rounds" / round_name


def pack_path(round_name: str = "r1") -> Path:
    return round_dir(round_name) / "packs" / "commodity_intraday15m_pack.npz"


def pack_meta_path(round_name: str = "r1") -> Path:
    return round_dir(round_name) / "packs" / "commodity_intraday15m_pack_meta.json"


def checkpoint_path(asof_year: int, seed: int, round_name: str = "r1") -> Path:
    return round_dir(round_name) / "checkpoints" / "stage1" / str(int(asof_year)) / f"seed_{int(seed)}.pt"


def resume_path(asof_year: int, seed: int, round_name: str = "r1") -> Path:
    ckpt = checkpoint_path(asof_year, seed, round_name)
    return ckpt.with_name(ckpt.stem + ".resume.pt")


def score_path(infer_year: int, round_name: str = "r1") -> Path:
    return round_dir(round_name) / "results" / f"score_{int(infer_year)}.parquet"


@dataclass(frozen=True)
class TrainTask:
    asof_year: int
    train_start: str
    train_end: str
    train_window_years: int = TRAIN_WINDOW_YEARS
    valid_split: str = "time_ordered_9_1"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class InferTask:
    infer_year: int
    checkpoint_asof_year: int
    infer_start: str
    infer_end: str

    def to_dict(self) -> dict:
        return asdict(self)


def train_task(asof_year: int) -> TrainTask:
    asof_year = int(asof_year)
    if asof_year < TRAIN_ASOF_START_YEAR or asof_year > TRAIN_ASOF_END_YEAR:
        raise ValueError(
            f"asof_year 只允许 {TRAIN_ASOF_START_YEAR}-{TRAIN_ASOF_END_YEAR}; "
            f"收到 {asof_year}. 2025 asof checkpoint 对应 2026 推理，本项目不训练。"
        )
    train_start_year = asof_year - TRAIN_WINDOW_YEARS + 1
    return TrainTask(
        asof_year=asof_year,
        train_start=f"{train_start_year}-01-01",
        train_end=f"{asof_year}-12-31",
    )


def infer_task(infer_year: int) -> InferTask:
    infer_year = int(infer_year)
    if infer_year < INFER_START_YEAR or infer_year > INFER_END_YEAR:
        raise ValueError(
            f"infer_year 只允许 {INFER_START_YEAR}-{INFER_END_YEAR}; "
            f"收到 {infer_year}."
        )
    return InferTask(
        infer_year=infer_year,
        checkpoint_asof_year=infer_year - 1,
        infer_start=f"{infer_year}-01-01",
        infer_end=f"{infer_year}-12-31",
    )


def _parse_year_range(value: str | int | None, *, default: tuple[int, int]) -> list[int]:
    if value is None or str(value).strip() == "":
        return list(range(default[0], default[1] + 1))
    text = str(value).strip()
    years: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            years.extend(range(int(left), int(right) + 1))
        else:
            years.append(int(part))
    return sorted(set(years))


def parse_years(value: str | int | None, *, default: tuple[int, int] = (INFER_START_YEAR, INFER_END_YEAR)) -> list[int]:
    out = _parse_year_range(value, default=default)
    for year in out:
        infer_task(year)
    return out


def parse_asof_years(
    value: str | int | None,
    *,
    default: tuple[int, int] = (TRAIN_ASOF_START_YEAR, TRAIN_ASOF_END_YEAR),
) -> list[int]:
    out = _parse_year_range(value, default=default)
    for year in out:
        train_task(year)
    return out


def schedule(years: str | int | None = None) -> dict[str, list[dict]]:
    infer_years = parse_years(years)
    train_asof_years = sorted({infer_task(year).checkpoint_asof_year for year in infer_years})
    return {
        "train_tasks": [train_task(year).to_dict() for year in train_asof_years],
        "infer_tasks": [infer_task(year).to_dict() for year in infer_years],
    }
