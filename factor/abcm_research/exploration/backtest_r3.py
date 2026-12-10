"""ABCM r3 统一回测编排：native/fair 双视图，对比 V3 与 r2 weekly。

本文件只消费两类合规输入：

1. r3/r2 的研究 score parquet；
2. 已标准化入池的 V3 score
   ``.data/factor/result/other/remote_hy_scores_v3/score.parquet``。

行情、上市天数、ST、停牌与可交易状态一律经 :class:`MatrixAdapter`
读取。脚本不会读取 raw，也不会把 V3 的历史 raw 副本当作对比锚。

评价分为三个互不混称的视图：

``native``
    每个候选使用自己的有限值域，再叠加相同 P13 市场过滤。
``fair_all_candidates``
    7 个正式核心候选逐格有限值交集；三方主表使用这一张固定
    mask。单 seed 与 per-path tree diagnostic 不参与正式股票池。
``fair_r3_v3_long``
    除 r2 外 6 个正式核心候选的逐格有限值交集，不受 r2
    较短水位截断。

fair 视图内所有候选必须复用同一持久化 mask，并通过等权基准 NAV
内容 SHA 一致性门控。该门控只验证评价口径一致，不包含任何胜负阈值。

典型用法（正式产物齐备后）：

``python factor/panyue/abcm_research/exploration/backtest_r3.py``

可分阶段恢复：

``python .../backtest_r3.py --stage inventory --stage masks``
``python .../backtest_r3.py --stage backtest --skip-existing``
``python .../backtest_r3.py --stage compare``

Stage-2 后处理器可用 ``--score-manifest`` 注入双树及 per-path 诊断。
manifest 接受 ``{"candidates": [...]}``、候选列表或 ``label -> path``
映射；每个条目可使用 ``path``、``score_path``、``parts`` 或 ``paths``。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import shutil
import sys
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.data.rqalpha_bridge.cost import SINGLE_SIDE_COST  # noqa: E402
from quant_core.factor.backtest import (  # noqa: E402
    FactorScoreBacktestParams,
    run_score_backtest,
)
from quant_core.factor.rqalpha_group_backtest import (  # noqa: E402
    LISTED_DATE_MAPPING,
    STOCK_FIELDS,
    EqualWeightSingleFlight,
)
from quant_core.matrix import MatrixAdapter, MatrixPreloadBundle  # noqa: E402

RESEARCH_ROOT = PROJECT_ROOT / "factor/panyue/abcm_research"
R3_ROUND = RESEARCH_ROOT / "rounds/r3"
R2_ROUND = RESEARCH_ROOT / "rounds/r2"
OUTPUT_ROOT = R3_ROUND / "results/source_tree_compare_v3_r2"
POSTPROCESS_MANIFEST_NAME = "postprocess_manifest.json"
BACKTEST_MANIFEST_NAME = "backtest_manifest.json"
V3_CANONICAL = (
    PROJECT_ROOT
    / ".data/factor/result/other/remote_hy_scores_v3/score.parquet"
)
R2_CANONICAL = (
    R2_ROUND
    / "results/stage2_tree_subset/formal_weekly_r2_faithful_factor.parquet"
)

PUBLICATION_START = pd.Timestamp("2018-01-01")
MIN_FAIR_STOCKS = 30
MIN_LISTING_DAYS = 365
SEEDS = (990203, 3407, 1729, 1447, 42)
FORMAL_YEARS = tuple(range(2018, 2027))

PATH_VARIANTS: dict[str, str] = {
    "weekly": "weekly_r3_server_aligned",
    "daily": "daily_r3_faithful",
    "intraday": "intraday30m_r3_faithful",
}
TREE_VARIANTS = ("server_single_tree", "huayuan_long_ensemble")
BASELINE_LABELS = ("v3", "r2_weekly")
FORMAL_BACKTEST_CANDIDATE_LABELS = (
    "stage1_weekly_ensemble",
    "stage1_daily_ensemble",
    "stage1_intraday_ensemble",
    "server_single_tree_combined",
    "huayuan_long_ensemble_combined",
    *BASELINE_LABELS,
)

CLOSE_FIELD = "ricequant_cn_eq_stock_quote_1d_close"
ADJ_FACTOR_FIELD = "ricequant_cn_eq_stock_quote_1d_adj_factor"
ALL_MARKET_FIELD = "ricequant_cn_eq_stock_universe_1d_all_market_member"
LISTED_DATE_FIELD = "ricequant_cn_cs_basicinfo_listed_date"
ST_FIELD = "ricequant_cn_cs_st"
SUSPENDED_FIELD = "ricequant_cn_eq_stock_quote_1d_suspended"
R3_MATRIX_PRELOAD_NAMES = tuple(
    sorted(
        {
            # r3 的正式回测固定使用 BacktestConstraints.optimistic()；因此
            # prev_close（仅 derived price-limit 消费）在旧磁盘路径从未被读取。
            # 不把不存在且未消费的可选映射升级成 strict preload 硬依赖。
            *(
                matrix_name
                for field_name, matrix_name in STOCK_FIELDS.items()
                if field_name != "prev_close"
            ),
            str(LISTED_DATE_MAPPING["matrix_name"]),
            ALL_MARKET_FIELD,
            ST_FIELD,
            SUSPENDED_FIELD,
        }
    )
)

BACKTEST_OUTPUT_ITEMS = (
    "summary",
    "summary_by_year",
    "group_nav",
    "long_nav",
    "long_short_returns",
    "ic_series",
    "coverage",
    "drawdown",
    "group_summary",
    "long_method_summary",
)
BACKTEST_REQUIRED_FILES = (
    "_SUCCESS.json",
    "params.json",
    "warnings.json",
    "summary.parquet",
    "summary_by_year.parquet",
    "group_nav.parquet",
    "long_nav.parquet",
    "long_short_returns.parquet",
    "ic_series.parquet",
    "coverage.parquet",
    "drawdown.parquet",
    "group_summary.parquet",
    "long_method_summary.parquet",
)
BACKTEST_MODES = ("monthly", "weekly")
FAIR_ALL_VIEW = "fair_all_candidates"
FAIR_LONG_VIEW = "fair_r3_v3_long"
NATIVE_VIEW = "native"


@dataclass(frozen=True)
class CandidateSpec:
    """一个可回测 score 候选及其构造血缘。"""

    label: str
    family: str
    role: str
    paths: tuple[Path, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_baseline(self) -> bool:
        return self.label in BASELINE_LABELS

    @property
    def is_r3(self) -> bool:
        return not self.is_baseline

    @property
    def missing_paths(self) -> tuple[Path, ...]:
        expected = self.metadata.get("expected_paths")
        if expected:
            return tuple(Path(path) for path in expected if not Path(path).exists())
        return tuple(path for path in self.paths if not path.exists())

    @property
    def is_complete(self) -> bool:
        return bool(self.paths) and not self.missing_paths and all(
            path.exists() for path in self.paths
        )


@dataclass(frozen=True)
class MarketData:
    """一次加载、供 mask 与当前回测引擎共同复用的 matrix 面板。"""

    close: pd.DataFrame
    adj_factor: pd.DataFrame
    all_market: pd.DataFrame
    tradeable: pd.DataFrame
    listed_days: pd.DataFrame
    st: pd.DataFrame
    suspended: pd.DataFrame

    def data_loader(self, field_name: str) -> pd.DataFrame:
        mapping = {
            CLOSE_FIELD: self.close,
            ADJ_FACTOR_FIELD: self.adj_factor,
            ALL_MARKET_FIELD: self.all_market,
            LISTED_DATE_FIELD: self.listed_days,
            ST_FIELD: self.st,
            SUSPENDED_FIELD: self.suspended,
        }
        if field_name not in mapping:
            raise KeyError(f"未预载 matrix: {field_name}")
        return mapping[field_name]


@dataclass
class R3MatrixPreload:
    """Coordinator-owned local mmap bundle and its spawn-safe descriptor."""

    bundle: MatrixPreloadBundle
    spec: dict[str, Any]

    @property
    def manifest_sha256(self) -> str:
        return sha256_file(self.bundle.root / "manifest.json")

    def cleanup(self) -> None:
        self.bundle.cleanup()


def _matrix_preload_source_identity(
    adapter: MatrixAdapter,
    matrix_name: str,
) -> dict[str, Any]:
    metadata = adapter.inspect(matrix_name, warn_stale=False)
    return {
        "matrix_name": matrix_name,
        "parquet_path": metadata.get("parquet_path"),
        "rows": int(metadata.get("rows", 0)),
        "cols": int(metadata.get("cols", 0)),
        "size_bytes": int(metadata.get("size_bytes", 0)),
        "mtime": float(metadata.get("mtime", 0.0)),
        "n_data_files": int(
            metadata.get("n_data_files", metadata.get("n_day_files", 1))
        ),
    }


def _normalize_preload_frame(matrix_name: str, frame: pd.DataFrame) -> pd.DataFrame:
    """Convert the static IPO snapshot to fixed-width datetime if necessary."""
    if matrix_name != LISTED_DATE_FIELD or not any(
        pd.api.types.is_object_dtype(dtype) for dtype in frame.dtypes
    ):
        return frame
    converted = frame.apply(pd.to_datetime, errors="coerce")
    if not all(np.issubdtype(dtype, np.datetime64) for dtype in converted.dtypes):
        raise RuntimeError("listed_date preload 无法无损转换为 datetime64")
    return converted


def _select_preload_parent(
    requested: str | Path | None,
    *,
    required_bytes: int,
) -> Path:
    candidates = [Path(requested)] if requested is not None else [Path("/dev/shm"), Path("/tmp")]
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(candidate).free
        except OSError:
            continue
        if free >= max(required_bytes * 2, required_bytes + 512 * 1024**2):
            return candidate
    raise RuntimeError(
        f"本机 preload 空间不足: required={required_bytes} bytes, candidates={candidates}"
    )


def build_r3_matrix_preload(
    *,
    matrix_root: str | Path,
    preload_parent: str | Path | None = None,
) -> R3MatrixPreload:
    """Read every physical dependency once and publish a local mmap bundle."""
    adapter = MatrixAdapter(matrix_root=matrix_root, code_style="wind")
    frames: dict[str, pd.DataFrame] = {}
    frame_source_identities: dict[str, dict[str, Any]] = {}
    frame_semantics: dict[str, dict[str, Any]] = {}
    for position, matrix_name in enumerate(R3_MATRIX_PRELOAD_NAMES, start=1):
        before = _matrix_preload_source_identity(adapter, matrix_name)
        before_semantics = adapter.semantic_metadata(
            matrix_name,
            warn_stale=False,
        ).to_dict()
        print(
            f"[r3-backtest] preload source {position}/{len(R3_MATRIX_PRELOAD_NAMES)} "
            f"{matrix_name}",
            flush=True,
        )
        frame = adapter.load_frame(
            matrix_name,
            warn_stale=False,
            translate_output=False,
        )
        frame = _normalize_preload_frame(matrix_name, frame)
        after = _matrix_preload_source_identity(adapter, matrix_name)
        after_semantics = adapter.semantic_metadata(
            matrix_name,
            warn_stale=False,
        ).to_dict()
        if before != after or before_semantics != after_semantics:
            raise RuntimeError(
                f"matrix 在 preload 读取期间漂移: {matrix_name}; "
                f"before={before}, after={after}, "
                f"before_semantics={before_semantics}, "
                f"after_semantics={after_semantics}"
            )
        after["dtypes"] = [str(dtype) for dtype in frame.dtypes.unique()]
        after["preload_normalization"] = (
            "listed_date_to_datetime64" if matrix_name == LISTED_DATE_FIELD else None
        )
        frames[matrix_name] = frame
        frame_source_identities[matrix_name] = after
        frame_semantics[matrix_name] = after_semantics

    required_bytes = int(
        sum(frame.memory_usage(index=True, deep=True).sum() for frame in frames.values())
    )
    parent = _select_preload_parent(preload_parent, required_bytes=required_bytes)
    root = parent / f"aqh-r3-matrix-preload-{os.getpid()}-{uuid.uuid4().hex}"
    identity = {
        "schema_version": 2,
        "matrix_root": str(Path(matrix_root).resolve()),
        "matrix_names": list(R3_MATRIX_PRELOAD_NAMES),
        "frame_source_identities_sha256": json_content_sha256(
            frame_source_identities
        ),
        "frame_semantics_sha256": json_content_sha256(frame_semantics),
    }
    bundle = MatrixPreloadBundle.build(
        root,
        frames,
        identity=identity,
        frame_source_identities=frame_source_identities,
        frame_semantics=frame_semantics,
    )
    spec = {
        "root": str(bundle.root),
        "identity": identity,
        "frame_source_identities": frame_source_identities,
        "frame_semantics": frame_semantics,
        "verify_hashes": False,
    }
    print(
        f"[r3-backtest] preload ready root={bundle.root} "
        f"frames={len(frames)} bytes={required_bytes}",
        flush=True,
    )
    return R3MatrixPreload(bundle=bundle, spec=spec)


def expected_candidate_labels() -> tuple[str, ...]:
    """返回 SPEC 1.4.1 的 28 个研究 score 标签，顺序稳定。"""

    labels: list[str] = []
    for path_name in PATH_VARIANTS:
        labels.extend(
            f"stage1_{path_name}_seed_{seed}"
            for seed in SEEDS
        )
    labels.extend(f"stage1_{path_name}_ensemble" for path_name in PATH_VARIANTS)
    labels.extend(f"{tree_variant}_combined" for tree_variant in TREE_VARIANTS)
    for tree_variant in TREE_VARIANTS:
        labels.extend(
            f"{tree_variant}_{path_name}_diagnostic"
            for path_name in PATH_VARIANTS
        )
    labels.extend(BASELINE_LABELS)
    return tuple(labels)


EXPECTED_CANDIDATE_LABELS = expected_candidate_labels()


def formal_backtest_candidate_labels(
    inventory_labels: Sequence[str] | None = None,
) -> tuple[str, ...]:
    """从 score inventory 取正式 core-7，不让 diagnostic 混入重回测。"""

    labels = tuple(
        EXPECTED_CANDIDATE_LABELS if inventory_labels is None else inventory_labels
    )
    if len(labels) != len(set(labels)):
        raise ValueError("score inventory candidate label 重复")
    inventory_set = set(labels)
    return tuple(
        label
        for label in FORMAL_BACKTEST_CANDIDATE_LABELS
        if label in inventory_set
    )


def _formal_candidate_specs(
    candidates: Sequence[CandidateSpec],
) -> list[CandidateSpec]:
    """按固定 core 顺序投影 CandidateSpec，候选库本身仍保留 28 个。"""

    by_label: dict[str, CandidateSpec] = {}
    for candidate in candidates:
        if candidate.label in by_label:
            raise ValueError(f"候选标签重复: {candidate.label}")
        by_label[candidate.label] = candidate
    selected = [
        by_label[label]
        for label in FORMAL_BACKTEST_CANDIDATE_LABELS
        if label in by_label
    ]
    if not selected:
        raise RuntimeError("当前 score inventory 不含任何正式 core 候选")
    return selected


def _normalize_symbol(symbol: Any) -> str:
    value = str(symbol).strip().upper()
    if value.endswith(".SZ"):
        return f"{value[:-3]}.XSHE"
    if value.endswith(".SH"):
        return f"{value[:-3]}.XSHG"
    return value


def _date_level_name(index: pd.MultiIndex) -> str | int:
    names = list(index.names)
    priority = ("trade_dt", "date", "datetime", "ann_date", "biz_date")
    lowered = {str(name).lower(): name for name in names if name is not None}
    for candidate in priority:
        if candidate in lowered:
            return lowered[candidate]
    for name in names:
        if name is not None and "date" in str(name).lower():
            return name
    return 0


def _coerce_datetime_index(values: Any) -> pd.DatetimeIndex:
    raw = pd.Index(values)
    as_text = raw.astype("string").str.strip()
    eight_digit = as_text.str.fullmatch(r"\d{8}").fillna(False)
    if len(raw) and bool(eight_digit.all()):
        parsed = pd.to_datetime(as_text, format="%Y%m%d", errors="coerce")
    else:
        parsed = pd.to_datetime(raw, errors="coerce")
    return pd.DatetimeIndex(parsed)


def normalize_score_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """把 score 归一成 ``DatetimeIndex × order_book_id`` 宽表。"""

    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"score 必须是 DataFrame，实际为 {type(frame).__name__}")
    result = frame.copy()

    # 兼容少量后处理器输出的 long form。
    lower_columns = {str(col).lower(): col for col in result.columns}
    date_col = next(
        (lower_columns[name] for name in ("date", "trade_dt", "datetime") if name in lower_columns),
        None,
    )
    symbol_col = next(
        (lower_columns[name] for name in ("symbol", "order_book_id", "code") if name in lower_columns),
        None,
    )
    score_col = next(
        (lower_columns[name] for name in ("score", "factor", "value") if name in lower_columns),
        None,
    )
    if date_col is not None and symbol_col is not None and score_col is not None:
        result = result.pivot_table(
            index=date_col,
            columns=symbol_col,
            values=score_col,
            aggfunc="last",
        )

    if isinstance(result.index, pd.MultiIndex):
        level = _date_level_name(result.index)
        dates = result.index.get_level_values(level)
        result.index = _coerce_datetime_index(dates)
    else:
        result.index = _coerce_datetime_index(result.index)
    result = result.loc[~result.index.isna()]
    result.index = pd.DatetimeIndex(result.index, name="date")
    result = result.sort_index()
    if result.index.has_duplicates:
        result = result.groupby(level=0, sort=True).last()

    result.columns = [_normalize_symbol(col) for col in result.columns]
    if result.columns.has_duplicates:
        result = result.T.groupby(level=0, sort=True).last().T
    result = result.reindex(sorted(result.columns), axis=1)
    result = result.apply(pd.to_numeric, errors="coerce").astype("float64")
    return result


def load_candidate_score(
    candidate: CandidateSpec,
    *,
    start: str | pd.Timestamp | None = PUBLICATION_START,
    end: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """读取并拼接候选的年度分片，重复日期以后出现的分片为准。"""

    if not candidate.paths:
        raise FileNotFoundError(f"候选 {candidate.label} 没有 score 路径")
    missing = [path for path in candidate.paths if not path.exists()]
    if missing:
        raise FileNotFoundError(
            f"候选 {candidate.label} 缺少 {len(missing)} 个 score 分片: "
            f"{[str(path) for path in missing[:5]]}"
        )
    frames = [normalize_score_frame(pd.read_parquet(path)) for path in candidate.paths]
    result = pd.concat(frames, axis=0, sort=True)
    result = result.sort_index()
    if result.index.has_duplicates:
        result = result.groupby(level=0, sort=True).last()
    if candidate.is_r3 and pd.Timestamp(result.index.min()) < PUBLICATION_START:
        raise RuntimeError(
            f"r3 候选 {candidate.label} 含正式边界前日期 "
            f"{pd.Timestamp(result.index.min()).date()}；禁止先裁剪后掩盖 2017 泄漏"
        )
    if start is not None:
        result = result.loc[result.index >= pd.Timestamp(start)]
    if end is not None:
        result = result.loc[result.index <= pd.Timestamp(end)]
    if result.empty or result.shape[1] == 0:
        raise ValueError(f"候选 {candidate.label} 在请求区间内为空")
    return result


def sha256_file(path: str | Path, *, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def candidate_score_sha256(candidate: CandidateSpec) -> str:
    """聚合所有分片路径与文件 SHA，得到候选输入身份。"""

    digest = hashlib.sha256()
    for path in candidate.paths:
        relative = _display_path(path)
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256_file(path).encode("ascii"))
        digest.update(b"\0")
    return digest.hexdigest()


def frame_content_sha256(frame: pd.DataFrame) -> str:
    """对 frame 的轴和值计算确定性内容 SHA；用于固化 fair mask。"""

    digest = hashlib.sha256()
    digest.update(str(frame.index.dtype).encode("utf-8"))
    digest.update(pd.util.hash_pandas_object(frame.index, index=False).values.tobytes())
    for column in frame.columns:
        encoded = str(column).encode("utf-8")
        digest.update(len(encoded).to_bytes(4, "little"))
        digest.update(encoded)
    if all(pd.api.types.is_bool_dtype(dtype) for dtype in frame.dtypes):
        values = np.ascontiguousarray(frame.to_numpy(dtype=np.uint8, copy=False))
        digest.update(values.tobytes())
    else:
        for column in frame.columns:
            digest.update(
                pd.util.hash_pandas_object(frame[column], index=False).values.tobytes()
            )
    return digest.hexdigest()


def series_content_sha256(series: pd.Series) -> str:
    normalized = pd.Series(series.copy())
    normalized.index = pd.to_datetime(normalized.index)
    normalized = normalized.sort_index().astype("float64")
    digest = hashlib.sha256()
    digest.update(
        pd.util.hash_pandas_object(normalized, index=True).values.tobytes()
    )
    digest.update(str(normalized.name).encode("utf-8"))
    return digest.hexdigest()


def json_content_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def index_content_sha256(index: pd.Index) -> str:
    normalized = pd.Index(index)
    digest = hashlib.sha256()
    digest.update(str(normalized.dtype).encode("utf-8"))
    digest.update(
        pd.util.hash_pandas_object(normalized, index=False).values.tobytes()
    )
    return digest.hexdigest()


def _core_version_payload() -> dict[str, Any]:
    path = PROJECT_ROOT / "quant_core/version/current.yaml"
    text = path.read_text(encoding="utf-8")
    core_version = None
    for line in text.splitlines():
        if line.strip().startswith("core_version:"):
            core_version = line.split(":", 1)[1].strip().strip("'\"")
            break
    if not core_version:
        raise RuntimeError(f"无法从 {path} 读取 core_version")
    return {
        "core_version": core_version,
        "current_yaml_sha256": sha256_file(path),
    }


def runtime_contract_code_paths() -> dict[str, Path]:
    """返回运行身份绑定的源码文件；远端缺任一项即拒绝生成身份。"""

    return {
        "backtest_r3": Path(__file__),
        "factor_backtest": PROJECT_ROOT / "quant_core/factor/backtest.py",
        "rqalpha_group_backtest": (
            PROJECT_ROOT / "quant_core/factor/rqalpha_group_backtest.py"
        ),
        "factor_execute_calendar": PROJECT_ROOT / "quant_core/factor/execute.py",
        "rqalpha_cost": PROJECT_ROOT / "quant_core/data/rqalpha_bridge/cost.py",
        "rqalpha_data_source": (
            PROJECT_ROOT / "quant_core/data/rqalpha_bridge/data_source.py"
        ),
        "rqalpha_bridge_mod": (
            PROJECT_ROOT / "quant_core/data/rqalpha_bridge/mod.py"
        ),
        "rqalpha_runner": PROJECT_ROOT / "quant_core/strategy/rqalpha_runner.py",
        "matrix_query": PROJECT_ROOT / "quant_core/matrix/matrix_query.py",
        "matrix_preload": PROJECT_ROOT / "quant_core/matrix/preload.py",
    }


def runtime_contract_identity() -> dict[str, Any]:
    """当前回测实现、core 版本、费率和日历/基准算法契约身份。"""

    code_paths = runtime_contract_code_paths()
    missing = {
        name: str(path) for name, path in code_paths.items() if not path.is_file()
    }
    if missing:
        raise RuntimeError(f"runtime contract 源码缺失，拒绝回测: {missing}")
    return {
        "core": _core_version_payload(),
        "fee": {
            "single_side_cost": float(SINGLE_SIDE_COST),
            "buy_sell_symmetric": True,
            "stamp_tax_included": True,
            "minimum_commission": None,
        },
        "calendar_contract": {
            "monthly_signal": "exchange_calendar_month_end",
            "weekly_signal": "exchange_calendar_week_end",
            "entry": "next_trade_day_close",
            "calendar_loader": "_load_standard_trading_calendar",
            "injected_loader_fallback": "close_matrix_index",
        },
        "benchmark_contract": {
            "name": "equal_weight",
            "implementation": "independent_rqalpha_full_eligible_pool_run",
            "fallback_allowed": False,
        },
        "code_sha256": {
            name: sha256_file(path) for name, path in code_paths.items()
        },
        "code_paths": {
            name: _display_path(path) for name, path in code_paths.items()
        },
    }


def _matrix_preload_runtime_identity(
    matrix_preload: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """返回可恢复的 preload 身份，不绑定每次运行随机生成的 bundle。

    ``root``、manifest SHA、``bundle_id`` 与 ``created_at`` 都属于临时运输
    生命周期。把它们写入 completion identity 会导致相同 matrix snapshot
    在进程重启后令全部 ``_SUCCESS`` 失效。持久身份只绑定确定性的来源身份
    与逐 frame 来源身份/查询语义 canonical hash；worker 仍会在 attach 时严格
    校验 bundle，临时 mmap transport 不得改变 PIT/event-state/non-PIT 语义。
    """
    if matrix_preload is None:
        return None
    required = {
        "root",
        "identity",
        "frame_source_identities",
        "frame_semantics",
    }
    missing = required - set(matrix_preload)
    if missing:
        raise ValueError(f"matrix_preload 缺字段: {sorted(missing)}")
    identity = matrix_preload["identity"]
    frame_source_identities = matrix_preload["frame_source_identities"]
    frame_semantics = matrix_preload["frame_semantics"]
    if not isinstance(identity, Mapping):
        raise TypeError("matrix_preload.identity 必须是 mapping")
    if not isinstance(frame_source_identities, Mapping):
        raise TypeError("matrix_preload.frame_source_identities 必须是 mapping")
    if not isinstance(frame_semantics, Mapping):
        raise TypeError("matrix_preload.frame_semantics 必须是 mapping")
    return {
        "transport_contract": "local_readonly_mmap_v2",
        "identity": dict(identity),
        "frame_source_identities_sha256": json_content_sha256(
            frame_source_identities
        ),
        "frame_semantics_sha256": json_content_sha256(frame_semantics),
    }


def runtime_execution_identity(
    *,
    base_identity: Mapping[str, Any] | None = None,
    matrix_preload: Mapping[str, Any] | None = None,
    use_running_total_optimization: bool = False,
) -> dict[str, Any]:
    """为单次回测补齐 preload 与逐单优化的显式运行契约。"""
    payload = dict(base_identity or runtime_contract_identity())
    payload["matrix_preload"] = _matrix_preload_runtime_identity(matrix_preload)
    payload["running_total_optimization"] = bool(
        use_running_total_optimization
    )
    return payload


def market_data_identity(market: MarketData) -> dict[str, Any]:
    frames = {
        "close": market.close,
        "adj_factor": market.adj_factor,
        "all_market": market.all_market,
        "tradeable": market.tradeable,
        "listed_days": market.listed_days,
        "st": market.st,
        "suspended": market.suspended,
    }
    return {
        "frame_sha256": {
            name: frame_content_sha256(frame) for name, frame in frames.items()
        },
        "calendar_index_sha256": index_content_sha256(market.close.index),
        "calendar_start": (
            pd.Timestamp(market.close.index.min()).date().isoformat()
            if len(market.close.index)
            else None
        ),
        "calendar_end": (
            pd.Timestamp(market.close.index.max()).date().isoformat()
            if len(market.close.index)
            else None
        ),
    }


def build_run_identity(
    *,
    candidate: CandidateSpec,
    candidate_score_sha256_value: str,
    mask: pd.DataFrame,
    params: FactorScoreBacktestParams,
    market_identity: Mapping[str, Any],
    runtime_identity: Mapping[str, Any],
) -> dict[str, Any]:
    params_payload = params.to_dict()
    benchmark = {
        "benchmark": params.benchmark,
        "benchmark_field": params.benchmark_field,
        "explicit_equal_weight": str(params.benchmark).strip().lower()
        in {"equal_weight", "ew"},
        "universe": params.universe,
    }
    identity = {
        "schema_version": 2,
        "candidate": candidate.label,
        "candidate_score_sha256": candidate_score_sha256_value,
        "mask_sha256": frame_content_sha256(mask.astype(bool)),
        "params": params_payload,
        "params_sha256": json_content_sha256(params_payload),
        "benchmark": benchmark,
        "market": dict(market_identity),
        "runtime": dict(runtime_identity),
    }
    if not benchmark["explicit_equal_weight"]:
        raise RuntimeError("r3 compare 只允许显式 equal_weight benchmark")
    return identity


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path.resolve())


def _default_candidate_specs() -> dict[str, CandidateSpec]:
    """按 postprocess_r3.py 的固定 Stage-1 布局发现 18 个候选与基线。"""

    specs: dict[str, CandidateSpec] = {}
    stage1_root = OUTPUT_ROOT / "stage1"

    for path_name, variant in PATH_VARIANTS.items():
        for seed in SEEDS:
            score_path = stage1_root / path_name / f"seed_{seed}_score.parquet"
            if score_path.exists():
                label = f"stage1_{path_name}_seed_{seed}"
                specs[label] = CandidateSpec(
                    label=label,
                    family="stage1_seed",
                    role="r3",
                    paths=(score_path,),
                    metadata={
                        "path": path_name,
                        "variant": variant,
                        "seed": seed,
                        "layout": "postprocess_r3/stage1",
                    },
                )

        ensemble_path = stage1_root / path_name / "path_ensemble_score.parquet"
        if ensemble_path.exists():
            label = f"stage1_{path_name}_ensemble"
            specs[label] = CandidateSpec(
                label=label,
                family="stage1_path_ensemble",
                role="r3",
                paths=(ensemble_path,),
                metadata={
                    "path": path_name,
                    "variant": variant,
                    "n_seeds": 5,
                    "layout": "postprocess_r3/stage1",
                },
            )

    if V3_CANONICAL.exists():
        specs["v3"] = CandidateSpec(
            label="v3",
            family="standard_baseline",
            role="baseline_v3",
            paths=(V3_CANONICAL,),
            metadata={"canonical": True, "factor_code": "REMOTE_HY_SCORES_V3"},
        )
    if R2_CANONICAL.exists():
        specs["r2_weekly"] = CandidateSpec(
            label="r2_weekly",
            family="research_baseline",
            role="baseline_r2",
            paths=(R2_CANONICAL,),
            metadata={"canonical": True, "variant": "weekly_r2_faithful"},
        )
    return specs


def _tree_candidate_label(mode: Any, candidate: Any) -> str | None:
    tree_mode = str(mode or "").strip().lower()
    candidate_name = str(candidate or "").strip().lower()
    if tree_mode not in TREE_VARIANTS:
        return None
    if candidate_name == "combined":
        return f"{tree_mode}_combined"
    if candidate_name in PATH_VARIANTS:
        return f"{tree_mode}_{candidate_name}_diagnostic"
    return None


def _entry_label(entry: Mapping[str, Any]) -> str | None:
    explicit = entry.get("canonical_label") or entry.get("label") or entry.get("name")
    if explicit:
        text = str(explicit).strip().lower().replace("-", "_")
        aliases = {
            "remote_hy_scores_v3": "v3",
            "r2": "r2_weekly",
            "r2_faithful": "r2_weekly",
            "weekly_r2_faithful": "r2_weekly",
        }
        text = aliases.get(text, text)
        if text in EXPECTED_CANDIDATE_LABELS:
            return text

    tree_variant = (
        entry.get("tree_variant")
        or entry.get("aggregation")
        or entry.get("mode")
    )
    path_name = (
        entry.get("stage1_path")
        or entry.get("path_name")
        or entry.get("candidate")
        or "combined"
    )
    return _tree_candidate_label(tree_variant, path_name)


def _looks_like_manifest_entry(value: Mapping[str, Any]) -> bool:
    path_keys = {
        "path",
        "score_path",
        "score_file",
        "parts",
        "paths",
        "files",
        "output",
        "output_path",
        "factor_path",
        "score",
    }
    return bool(path_keys & set(value))


def _iter_manifest_entries(payload: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(payload, list):
        for item in payload:
            yield from _iter_manifest_entries(item)
        return
    if not isinstance(payload, dict):
        return
    if _looks_like_manifest_entry(payload):
        yield payload
        return
    for container_key in ("candidates", "scores", "artifacts", "outputs"):
        if container_key in payload:
            yield from _iter_manifest_entries(payload[container_key])
    for key, value in payload.items():
        if key in {"candidates", "scores", "artifacts", "outputs", "metadata"}:
            continue
        if isinstance(value, (str, list)):
            yield {"label": key, "paths": value if isinstance(value, list) else [value]}
        elif isinstance(value, dict) and _looks_like_manifest_entry(value):
            entry = dict(value)
            entry.setdefault("label", key)
            yield entry


def _resolve_manifest_path(value: Any, base_dir: Path) -> Path:
    path = Path(str(value)).expanduser()
    if path.is_absolute():
        return path
    if str(path).startswith(".data/") or str(path).startswith("factor/"):
        return PROJECT_ROOT / path
    return base_dir / path


def _entry_paths(entry: Mapping[str, Any], base_dir: Path) -> tuple[Path, ...]:
    raw: Any = None
    for key in (
        "parts",
        "paths",
        "files",
        "score_path",
        "score_file",
        "output_path",
        "factor_path",
        "output",
        "score",
        "path",
    ):
        if key in entry:
            raw = entry[key]
            break
    if raw is None:
        return ()
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    return tuple(_resolve_manifest_path(value, base_dir) for value in values)


def _postprocess_schema_specs(
    payload: Mapping[str, Any],
    manifest_path: Path,
) -> dict[str, CandidateSpec]:
    """解析 postprocess_r3.py 已落地的两种无统一 candidates 表 schema。"""

    result: dict[str, CandidateSpec] = {}
    outputs = payload.get("outputs")
    if isinstance(outputs, Mapping):
        # consolidate_stage1 的 manifest：outputs[path].seeds/ensemble 内
        # 才携带实际 score path，顶层本身没有 path/score_path。
        for path_name in PATH_VARIANTS:
            path_output = outputs.get(path_name)
            if not isinstance(path_output, Mapping):
                continue
            seeds = path_output.get("seeds")
            if isinstance(seeds, Mapping):
                for seed in SEEDS:
                    seed_meta = seeds.get(str(seed), seeds.get(seed))
                    if not isinstance(seed_meta, Mapping) or not seed_meta.get("path"):
                        continue
                    label = f"stage1_{path_name}_seed_{seed}"
                    result[label] = CandidateSpec(
                        label=label,
                        family="stage1_seed_manifest",
                        role="r3",
                        paths=(
                            _resolve_manifest_path(seed_meta["path"], manifest_path.parent),
                        ),
                        metadata={
                            "path": path_name,
                            "seed": seed,
                            "score_sha256": seed_meta.get("sha256"),
                            "manifest": _display_path(manifest_path),
                            "schema": "postprocess_r3.consolidate_stage1",
                        },
                    )
            ensemble_meta = path_output.get("ensemble")
            if isinstance(ensemble_meta, Mapping) and ensemble_meta.get("path"):
                label = f"stage1_{path_name}_ensemble"
                result[label] = CandidateSpec(
                    label=label,
                    family="stage1_path_ensemble_manifest",
                    role="r3",
                    paths=(
                        _resolve_manifest_path(
                            ensemble_meta["path"], manifest_path.parent
                        ),
                    ),
                    metadata={
                        "path": path_name,
                        "score_sha256": ensemble_meta.get("sha256"),
                        "manifest": _display_path(manifest_path),
                        "schema": "postprocess_r3.consolidate_stage1",
                    },
                )

    # aggregate_huayuan 的 candidate manifest 不写 path；契约规定它与
    # formal_score.parquet 同目录。也兼容未来 server 聚合 manifest 复用该 schema。
    label = _tree_candidate_label(payload.get("mode"), payload.get("candidate"))
    if label and payload.get("formal_score_sha256"):
        formal_path_value = payload.get("formal_score_path")
        formal_path = (
            _resolve_manifest_path(formal_path_value, manifest_path.parent)
            if formal_path_value
            else manifest_path.parent / "formal_score.parquet"
        )
        result[label] = CandidateSpec(
            label=label,
            family="stage2_tree_aggregate_manifest",
            role="r3",
            paths=(formal_path,),
            metadata={
                "mode": payload.get("mode"),
                "candidate": payload.get("candidate"),
                "years": payload.get("years"),
                "score_sha256": payload.get("formal_score_sha256"),
                "manifest": _display_path(manifest_path),
                "schema": "postprocess_r3.aggregate_tree",
            },
        )
    return result


def _manifest_candidate_specs(manifest_path: Path) -> dict[str, CandidateSpec]:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"score manifest 顶层必须是 JSON object: {manifest_path}")
    result = _postprocess_schema_specs(payload, manifest_path)
    for entry in _iter_manifest_entries(payload):
        label = _entry_label(entry)
        if label not in EXPECTED_CANDIDATE_LABELS:
            continue
        paths = _entry_paths(entry, manifest_path.parent)
        if not paths:
            continue
        role = "baseline" if label in BASELINE_LABELS else "r3"
        family = str(entry.get("family") or "postprocess_manifest")
        metadata = {
            key: value
            for key, value in entry.items()
            if key
            not in {
                "path",
                "score_path",
                "score_file",
                "parts",
                "paths",
                "files",
                "output",
                "output_path",
                "factor_path",
                "score",
            }
        }
        metadata = {**metadata, "manifest": _display_path(manifest_path)}
        result[label] = CandidateSpec(label, family, role, paths, metadata)
    return result


def _scan_tree_score_specs() -> dict[str, CandidateSpec]:
    """按 postprocess_r3.py 固定目录精确发现 2+6 个双树 score。"""

    result: dict[str, CandidateSpec] = {}
    for tree_mode in TREE_VARIANTS:
        for candidate_name in ("combined", *PATH_VARIANTS):
            score_path = (
                OUTPUT_ROOT / tree_mode / candidate_name / "formal_score.parquet"
            )
            if not score_path.exists():
                continue
            label = _tree_candidate_label(tree_mode, candidate_name)
            assert label is not None
            result[label] = CandidateSpec(
                label=label,
                family=(
                    "stage2_tree_combined"
                    if candidate_name == "combined"
                    else "stage2_tree_path_diagnostic"
                ),
                role="r3",
                paths=(score_path,),
                metadata={
                    "mode": tree_mode,
                    "candidate": candidate_name,
                    "layout": "postprocess_r3/formal_score",
                    "scan_inferred": False,
                },
            )
    return result


def discover_candidates(
    manifest_paths: Sequence[str | Path] = (),
) -> list[CandidateSpec]:
    """按 postprocess 固定布局发现候选，并允许显式 manifest 覆盖。"""

    specs = _default_candidate_specs()
    specs.update(_scan_tree_score_specs())
    default_manifest = OUTPUT_ROOT / POSTPROCESS_MANIFEST_NAME
    if default_manifest.exists():
        specs.update(_manifest_candidate_specs(default_manifest))
    for raw_path in manifest_paths:
        manifest_path = Path(raw_path).expanduser().resolve()
        if not manifest_path.exists():
            raise FileNotFoundError(f"score manifest 不存在: {manifest_path}")
        specs.update(_manifest_candidate_specs(manifest_path))
    order = {label: idx for idx, label in enumerate(EXPECTED_CANDIDATE_LABELS)}
    return sorted(specs.values(), key=lambda spec: order.get(spec.label, len(order)))


def validate_candidate_inventory(
    candidates: Sequence[CandidateSpec],
    *,
    allow_partial: bool,
) -> dict[str, Any]:
    by_label = {candidate.label: candidate for candidate in candidates}
    missing = [label for label in EXPECTED_CANDIDATE_LABELS if label not in by_label]
    incomplete = [
        candidate.label
        for candidate in candidates
        if candidate.label in EXPECTED_CANDIDATE_LABELS and not candidate.is_complete
    ]
    extras = [
        candidate.label
        for candidate in candidates
        if candidate.label not in EXPECTED_CANDIDATE_LABELS
    ]
    status = {
        "expected_count": len(EXPECTED_CANDIDATE_LABELS),
        "present_count": len(by_label),
        "missing_labels": missing,
        "incomplete_labels": incomplete,
        "extra_labels": extras,
        "complete": not missing and not incomplete,
    }
    if not allow_partial and not status["complete"]:
        raise RuntimeError(
            "r3 回测候选未齐，拒绝生成伪完整主表。"
            f"missing={missing}, incomplete={incomplete}；"
            "长流程中间态可显式传 --allow-partial。"
        )
    return status


def _numeric_aligned(
    frame: pd.DataFrame,
    index: pd.Index,
    columns: pd.Index,
) -> pd.DataFrame:
    aligned = frame.reindex(index=index, columns=columns)
    return aligned.apply(pd.to_numeric, errors="coerce").astype("float64")


def _positive_state_mask(
    frame: pd.DataFrame,
    index: pd.Index,
    columns: pd.Index,
) -> pd.DataFrame:
    aligned = frame.reindex(index=index, columns=columns)
    numeric = aligned.apply(pd.to_numeric, errors="coerce")
    result = numeric.fillna(0.0).ne(0.0)
    non_numeric = aligned.notna() & numeric.isna()
    if non_numeric.to_numpy(dtype=np.uint8).any():
        # 正常 matrix 是 numeric/bool；只有确有非数值状态时才承担字符串
        # 归一化成本，避免把 5000 列日频状态表整体复制成 Python string。
        string_true = aligned.where(non_numeric).astype("string").apply(
            lambda col: col.str.strip().str.lower().isin(
                {"true", "t", "yes", "y", "st", "suspended"}
            )
        )
        result |= string_true.fillna(False)
    return result.astype(bool)


def _common_score_axes(
    scores: Mapping[str, pd.DataFrame],
) -> tuple[pd.DatetimeIndex, pd.Index]:
    if not scores:
        raise ValueError("至少需要一个 score 才能构造 mask")
    index: pd.DatetimeIndex | None = None
    columns: pd.Index | None = None
    for frame in scores.values():
        normalized = normalize_score_frame(frame)
        if index is None:
            index = pd.DatetimeIndex(normalized.index)
            columns = pd.Index(normalized.columns)
        else:
            index = index.intersection(normalized.index, sort=False)
            columns = columns.intersection(normalized.columns, sort=False)
    assert index is not None and columns is not None
    return index.sort_values(), pd.Index(sorted(columns))


def build_fair_mask(
    scores: Mapping[str, pd.DataFrame],
    all_market: pd.DataFrame,
    listed_days: pd.DataFrame,
    st: pd.DataFrame,
    suspended: pd.DataFrame,
    tradeable: pd.DataFrame,
    *,
    min_stocks: int = MIN_FAIR_STOCKS,
    min_listing_days: int = MIN_LISTING_DAYS,
) -> pd.DataFrame:
    """构造逐格 fair mask。

    轴首先取所有 score 与三个稠密市场面板（all_market、listed_days、
    tradeable）的日期/股票交集。ST 与 suspended 是稀疏状态表，缺失按
    ``False`` 解释，因此不会用其稀疏轴错误截断样本。
    """

    index, columns = _common_score_axes(scores)
    for frame in (all_market, listed_days, tradeable):
        normalized = normalize_score_frame(frame)
        index = index.intersection(normalized.index, sort=False)
        columns = columns.intersection(normalized.columns, sort=False)
    index = pd.DatetimeIndex(index).sort_values()
    columns = pd.Index(sorted(columns))
    if len(index) == 0 or len(columns) == 0:
        raise ValueError("score 与市场过滤面板没有共同日期/股票")

    mask = pd.DataFrame(True, index=index, columns=columns, dtype=bool)
    for score in scores.values():
        numeric = _numeric_aligned(normalize_score_frame(score), index, columns)
        mask &= pd.DataFrame(
            np.isfinite(numeric.to_numpy()),
            index=index,
            columns=columns,
        )

    market = _numeric_aligned(normalize_score_frame(all_market), index, columns)
    listing = _numeric_aligned(normalize_score_frame(listed_days), index, columns)
    can_trade = _numeric_aligned(normalize_score_frame(tradeable), index, columns)
    mask &= market.gt(0.0) & pd.DataFrame(
        np.isfinite(market.to_numpy()), index=index, columns=columns
    )
    mask &= listing.ge(float(min_listing_days)) & pd.DataFrame(
        np.isfinite(listing.to_numpy()), index=index, columns=columns
    )
    mask &= can_trade.gt(0.0) & pd.DataFrame(
        np.isfinite(can_trade.to_numpy()), index=index, columns=columns
    )
    mask &= ~_positive_state_mask(st, index, columns)
    mask &= ~_positive_state_mask(suspended, index, columns)

    too_small = mask.sum(axis=1) < int(min_stocks)
    if too_small.any():
        mask.loc[too_small, :] = False
    mask.index = pd.DatetimeIndex(mask.index, name="date")
    return mask.astype(bool)


def mask_metadata(mask: pd.DataFrame, *, min_stocks: int = MIN_FAIR_STOCKS) -> dict[str, Any]:
    counts = mask.sum(axis=1).astype(int)
    active = counts >= int(min_stocks)
    return {
        "mask_sha256": frame_content_sha256(mask),
        "n_dates": int(mask.shape[0]),
        "n_symbols": int(mask.shape[1]),
        "eligible_cells": int(mask.to_numpy(dtype=np.uint8).sum()),
        "active_dates": int(active.sum()),
        "cleared_dates_below_min_stocks": int((counts < int(min_stocks)).sum()),
        "min_stocks": int(min_stocks),
        "start": (
            pd.Timestamp(mask.index[active][0]).date().isoformat()
            if active.any()
            else None
        ),
        "end": (
            pd.Timestamp(mask.index[active][-1]).date().isoformat()
            if active.any()
            else None
        ),
    }


def mask_active_interval(
    mask: pd.DataFrame,
    *,
    min_stocks: int = MIN_FAIR_STOCKS,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    active = mask.sum(axis=1) >= int(min_stocks)
    if not active.any():
        raise ValueError(f"mask 没有任何达到 {min_stocks} 只股票的日期")
    dates = pd.DatetimeIndex(mask.index[active])
    return pd.Timestamp(dates.min()), pd.Timestamp(dates.max())


def _range_intersection(
    labels: Sequence[str],
    ranges: Mapping[str, tuple[Any, Any]],
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    if not labels or any(label not in ranges for label in labels):
        return None
    start = max(pd.Timestamp(ranges[label][0]) for label in labels)
    end = min(pd.Timestamp(ranges[label][1]) for label in labels)
    return (start, end) if start <= end else None


def dynamic_comparison_intervals(
    ranges: Mapping[str, tuple[Any, Any]],
) -> dict[str, dict[str, Any]]:
    """按 core 候选实际水位给出三方主交集与 r3-V3 长交集。"""

    r3_labels = [
        label
        for label in FORMAL_BACKTEST_CANDIDATE_LABELS
        if label not in BASELINE_LABELS and label in ranges
    ]
    result: dict[str, dict[str, Any]] = {}
    primary_labels = [*r3_labels, "v3", "r2_weekly"]
    primary = _range_intersection(primary_labels, ranges)
    if primary is not None:
        result["primary_three_party"] = {
            "start": primary[0],
            "end": primary[1],
            "candidates": tuple(primary_labels),
        }
    long_labels = [*r3_labels, "v3"]
    long_interval = _range_intersection(long_labels, ranges)
    if long_interval is not None:
        result["r3_v3_long"] = {
            "start": long_interval[0],
            "end": long_interval[1],
            "candidates": tuple(long_labels),
        }
    return result


def mask_comparison_intervals(
    fair_all: pd.DataFrame,
    fair_long: pd.DataFrame | None,
    *,
    all_candidate_labels: Sequence[str],
    long_candidate_labels: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """以实际 eligible>=30 的 mask 日期计算正式比较区间。"""

    primary_start, primary_end = mask_active_interval(fair_all)
    result: dict[str, dict[str, Any]] = {
        "primary_three_party": {
            "view": FAIR_ALL_VIEW,
            "start": primary_start.date().isoformat(),
            "end": primary_end.date().isoformat(),
            "candidates": list(all_candidate_labels),
            "source": "persisted_mask_active_dates",
        }
    }
    if fair_long is not None:
        long_start, long_end = mask_active_interval(fair_long)
        result["r3_v3_long"] = {
            "view": FAIR_LONG_VIEW,
            "start": long_start.date().isoformat(),
            "end": long_end.date().isoformat(),
            "candidates": list(long_candidate_labels),
            "source": "persisted_mask_active_dates",
        }
    return result


def listed_days_from_dates(
    listed_date: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    columns: Sequence[str],
) -> pd.DataFrame:
    """把静态/稀疏上市日期 matrix 转成日频上市天数。"""

    calendar = pd.DatetimeIndex(pd.to_datetime(calendar), name="date")
    columns_index = pd.Index(columns)
    result = pd.DataFrame(np.nan, index=calendar, columns=columns_index, dtype=float)
    if listed_date.empty:
        return result
    frame = listed_date.reindex(columns=columns_index)
    if len(frame) == 1:
        base = pd.to_datetime(frame.iloc[0], errors="coerce")
        values = np.subtract.outer(
            calendar.values.astype("datetime64[D]").astype("int64"),
            base.values.astype("datetime64[D]").astype("int64"),
        ).astype(float)
        invalid = base.isna().to_numpy()
        values[:, invalid] = np.nan
        return pd.DataFrame(values, index=calendar, columns=columns_index)

    frame = frame.copy()
    frame.index = pd.to_datetime(frame.index)
    frame = frame.reindex(calendar).ffill()
    for date in calendar:
        base = pd.to_datetime(frame.loc[date], errors="coerce")
        result.loc[date] = (pd.Timestamp(date) - base).dt.days.astype(float)
    return result


def derive_tradeable_panel(
    all_market: pd.DataFrame,
    close: pd.DataFrame,
    adj_factor: pd.DataFrame,
) -> pd.DataFrame:
    """逐日构造评价可交易面板，不前填价格也不借用未来日期。

    可交易严格定义为当日属于 all-market 且当日 close、adj_factor
    均为有限值。ST、停牌和上市天数由 :func:`build_fair_mask` 在此基础上
    继续叠加；这里不把状态过滤混入价格可用性身份。
    """

    membership = normalize_score_frame(all_market)
    index = pd.DatetimeIndex(membership.index, name="date")
    columns = pd.Index(membership.columns)
    member_numeric = _numeric_aligned(membership, index, columns)
    close_numeric = _numeric_aligned(
        normalize_score_frame(close), index, columns
    )
    adj_numeric = _numeric_aligned(
        normalize_score_frame(adj_factor), index, columns
    )
    member_finite = pd.DataFrame(
        np.isfinite(member_numeric.to_numpy()), index=index, columns=columns
    )
    close_finite = pd.DataFrame(
        np.isfinite(close_numeric.to_numpy()), index=index, columns=columns
    )
    adj_finite = pd.DataFrame(
        np.isfinite(adj_numeric.to_numpy()), index=index, columns=columns
    )
    return (
        member_finite
        & member_numeric.gt(0.0)
        & close_finite
        & adj_finite
    ).astype(bool)


def load_market_data(
    *,
    matrix_root: str | Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    symbols: Sequence[str],
    preload_bundle: MatrixPreloadBundle | None = None,
) -> MarketData:
    """经 MatrixAdapter 一次性加载回测所需全部市场面板。"""

    adapter = MatrixAdapter(
        matrix_root=matrix_root,
        code_style="ricequant",
        preload_bundle=preload_bundle,
        strict_preload=preload_bundle is not None,
    )
    columns = list(dict.fromkeys(str(symbol) for symbol in symbols))
    start_text = (pd.Timestamp(start) - pd.Timedelta(days=10)).date().isoformat()
    # 月度 20 日评价及 T+1 成交需要水位之后的交易日。
    end_text = (pd.Timestamp(end) + pd.Timedelta(days=60)).date().isoformat()
    common_kwargs = {
        "start": start_text,
        "end": end_text,
        "columns": columns,
        "warn_stale": False,
    }
    close = normalize_score_frame(adapter.get_matrix(CLOSE_FIELD, **common_kwargs))
    adj_factor = normalize_score_frame(
        adapter.get_matrix(ADJ_FACTOR_FIELD, **common_kwargs)
    )
    all_market = normalize_score_frame(
        adapter.get_matrix(ALL_MARKET_FIELD, **common_kwargs)
    )
    st = normalize_score_frame(adapter.get_matrix(ST_FIELD, **common_kwargs))
    suspended = normalize_score_frame(
        adapter.get_matrix(SUSPENDED_FIELD, **common_kwargs)
    )
    listed_date = adapter.get_matrix(
        LISTED_DATE_FIELD,
        columns=columns,
        warn_stale=False,
    )
    listed_days = listed_days_from_dates(listed_date, close.index, columns)
    tradeable = derive_tradeable_panel(all_market, close, adj_factor)
    return MarketData(
        close=close,
        adj_factor=adj_factor,
        all_market=all_market,
        tradeable=tradeable,
        listed_days=listed_days,
        st=st,
        suspended=suspended,
    )


def build_backtest_params(
    mode: str,
    *,
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
) -> FactorScoreBacktestParams:
    """构造 SPEC 1.4.1/P13 的月度或严格周末回测参数。"""

    normalized = str(mode).strip().lower()
    if normalized == "monthly":
        rebalance_mode, rebalance_period = "month_end", 20
    elif normalized == "weekly":
        rebalance_mode, rebalance_period = "week_end", 5
    else:
        raise ValueError("mode 必须为 monthly 或 weekly")
    return FactorScoreBacktestParams(
        rebalance_mode=rebalance_mode,
        rebalance_period=rebalance_period,
        benchmark="equal_weight",
        n_groups=20,
        universe="all_market",
        start=pd.Timestamp(start).date().isoformat(),
        end=pd.Timestamp(end).date().isoformat(),
        entry_lag=1,
        fuzzy_rebalance_start=False,
        direction="high",
        winsorize_sigma=None,
        standardize="rank_pct",
        min_listing_days=MIN_LISTING_DAYS,
        exclude_st=True,
        exclude_suspended=True,
        exclude_untradeable=True,
        close_field=CLOSE_FIELD,
        adj_factor_field=ADJ_FACTOR_FIELD,
        tradeable_field=ALL_MARKET_FIELD,
        st_field=ST_FIELD,
        suspended_field=SUSPENDED_FIELD,
        listed_date_field=LISTED_DATE_FIELD,
        long_methods=("group_top",),
        output_items=BACKTEST_OUTPUT_ITEMS,
        write_processed_score=False,
    )


def benchmark_nav_series(long_nav: pd.DataFrame) -> pd.Series:
    for column in ("benchmark_nav", "group_top_benchmark_nav"):
        if column in long_nav.columns:
            series = long_nav[column]
            series.name = "benchmark_nav"
            return series
    matches = [column for column in long_nav.columns if str(column).endswith("benchmark_nav")]
    if len(matches) == 1:
        series = long_nav[matches[0]]
        series.name = "benchmark_nav"
        return series
    raise KeyError(f"long_nav 缺少唯一 benchmark NAV 列: {list(long_nav.columns)}")


def long_nav_series(long_nav: pd.DataFrame) -> pd.Series:
    for column in ("long_nav", "group_top_long_nav"):
        if column in long_nav.columns:
            series = long_nav[column]
            series.name = "long_nav"
            return series
    matches = [
        column
        for column in long_nav.columns
        if str(column).endswith("long_nav") and "benchmark" not in str(column)
    ]
    if len(matches) == 1:
        series = long_nav[matches[0]]
        series.name = "long_nav"
        return series
    raise KeyError(f"long_nav 缺少唯一多头 NAV 列: {list(long_nav.columns)}")


def verify_shared_benchmark_hash(hashes: Mapping[str, str]) -> str:
    """验证 fair 视图候选的基准 NAV SHA 完全一致。"""

    clean = {str(label): str(value) for label, value in hashes.items() if value}
    if not clean:
        raise ValueError("没有可验证的 benchmark NAV SHA")
    unique = sorted(set(clean.values()))
    if len(unique) != 1:
        detail = ", ".join(f"{label}={value}" for label, value in sorted(clean.items()))
        raise RuntimeError(f"fair benchmark NAV SHA 不一致，拒绝比较: {detail}")
    return unique[0]


def paired_daily_return_ci(
    candidate_nav: pd.Series,
    baseline_nav: pd.Series,
) -> dict[str, Any]:
    """描述性 iid-normal 配对区间；不处理自相关，不作严格统计推断。"""

    candidate = pd.Series(candidate_nav).astype(float).pct_change(fill_method=None)
    baseline = pd.Series(baseline_nav).astype(float).pct_change(fill_method=None)
    paired = pd.concat(
        [candidate.rename("candidate"), baseline.rename("baseline")], axis=1, join="inner"
    ).dropna()
    diff = paired["candidate"] - paired["baseline"]
    n_obs = int(len(diff))
    mean = float(diff.mean()) if n_obs else float("nan")
    if n_obs >= 2:
        standard_error = float(diff.std(ddof=1) / math.sqrt(n_obs))
        lower = mean - 1.96 * standard_error
        upper = mean + 1.96 * standard_error
    else:
        standard_error = lower = upper = float("nan")
    return {
        "method": "descriptive_iid_normal_95",
        "assumption": "daily paired differences treated as iid; autocorrelation not adjusted",
        "descriptive_only": True,
        "strict_inference": False,
        "n": n_obs,
        "mean_daily_return_diff": mean,
        "standard_error": standard_error,
        "ci95_lower": lower,
        "ci95_upper": upper,
        "annualized_mean_diff": mean * 252.0 if np.isfinite(mean) else float("nan"),
    }


def atomic_write_parquet(frame: pd.DataFrame, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp-{uuid.uuid4().hex}")
    try:
        frame.to_parquet(temporary)
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination


def atomic_write_json(payload: Any, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp-{uuid.uuid4().hex}")
    try:
        temporary.write_bytes(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        )
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination


def persist_mask(
    mask: pd.DataFrame,
    path: str | Path,
    *,
    candidate_labels: Sequence[str],
    view: str,
    provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    destination = atomic_write_parquet(mask.astype(bool), path)
    metadata = {
        "schema_version": 1,
        "view": view,
        "candidate_labels": list(candidate_labels),
        "parquet": _display_path(destination),
        "parquet_sha256": sha256_file(destination),
        "provenance": dict(provenance or {}),
        **mask_metadata(mask),
    }
    atomic_write_json(metadata, destination.with_suffix(".manifest.json"))
    return metadata


def _candidate_axes(
    candidates: Sequence[CandidateSpec],
    *,
    end: pd.Timestamp | None,
) -> tuple[pd.DatetimeIndex, pd.Index, dict[str, tuple[pd.Timestamp, pd.Timestamp]]]:
    union_index = pd.DatetimeIndex([])
    union_columns = pd.Index([])
    ranges: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
    for candidate in candidates:
        score = load_candidate_score(candidate, end=end)
        union_index = union_index.union(score.index)
        union_columns = union_columns.union(score.columns)
        ranges[candidate.label] = (pd.Timestamp(score.index.min()), pd.Timestamp(score.index.max()))
    return union_index.sort_values(), pd.Index(sorted(union_columns)), ranges


def _stream_fair_mask(
    candidates: Sequence[CandidateSpec],
    market: MarketData,
    *,
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    # 纯函数 build_fair_mask 适合测试/小面板；正式宽表先做逐候选 AND，
    # 避免同时常驻 7 份 core score。diagnostic 不会传入本函数。
    common_index: pd.DatetimeIndex | None = None
    common_columns: pd.Index | None = None
    for candidate in candidates:
        score = load_candidate_score(candidate, end=end)
        if common_index is None:
            common_index = pd.DatetimeIndex(score.index)
            common_columns = pd.Index(score.columns)
        else:
            common_index = common_index.intersection(score.index, sort=False)
            common_columns = common_columns.intersection(score.columns, sort=False)
    if common_index is None or common_columns is None:
        raise ValueError("fair scope 没有候选")

    for frame in (market.all_market, market.listed_days, market.tradeable):
        common_index = common_index.intersection(frame.index, sort=False)
        common_columns = common_columns.intersection(frame.columns, sort=False)
    common_index = pd.DatetimeIndex(common_index).sort_values()
    common_columns = pd.Index(sorted(common_columns))
    if len(common_index) == 0 or len(common_columns) == 0:
        raise ValueError("fair scope 没有共同日期/股票")

    finite = pd.DataFrame(True, index=common_index, columns=common_columns, dtype=bool)
    for candidate in candidates:
        score = load_candidate_score(candidate, end=end)
        values = _numeric_aligned(score, common_index, common_columns)
        finite &= pd.DataFrame(
            np.isfinite(values.to_numpy()),
            index=common_index,
            columns=common_columns,
        )
    # 复用纯函数的市场过滤语义；以 finite 作为唯一 synthetic score。
    finite_score = finite.astype(float).where(finite)
    return build_fair_mask(
        {"all_candidate_finite_intersection": finite_score},
        market.all_market,
        market.listed_days,
        market.st,
        market.suspended,
        market.tradeable,
    )


def write_inventory(
    candidates: Sequence[CandidateSpec],
    status: Mapping[str, Any],
    *,
    output_root: Path = OUTPUT_ROOT,
) -> dict[str, Any]:
    rows = []
    for candidate in candidates:
        rows.append(
            {
                "label": candidate.label,
                "family": candidate.family,
                "role": candidate.role,
                "paths": [_display_path(path) for path in candidate.paths],
                "complete": candidate.is_complete,
                "missing_paths": [_display_path(path) for path in candidate.missing_paths],
                "score_sha256": (
                    candidate_score_sha256(candidate) if candidate.is_complete else None
                ),
                "metadata": dict(candidate.metadata),
            }
        )
    payload = {
        "schema_version": 2,
        "expected_labels": list(EXPECTED_CANDIDATE_LABELS),
        "formal_backtest_labels": list(formal_backtest_candidate_labels()),
        "status": dict(status),
        "candidates": rows,
    }
    atomic_write_json(payload, output_root / "inventory.json")
    return payload


def _inventory_path(value: Any) -> Path:
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def validate_inventory_file(
    *,
    output_root: Path,
    expected_candidates: Sequence[CandidateSpec] | None = None,
    require_complete: bool,
) -> dict[str, Any]:
    inventory_path = output_root / "inventory.json"
    if not inventory_path.is_file():
        raise RuntimeError("缺少 inventory.json；拒绝复用 mask/汇总")
    payload = json.loads(inventory_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 2:
        raise RuntimeError("inventory schema 已过期；请重建 core-40 inventory")
    if payload.get("expected_labels") != list(EXPECTED_CANDIDATE_LABELS):
        raise RuntimeError("inventory expected_labels 与当前 28 候选契约漂移")
    if payload.get("formal_backtest_labels") != list(
        formal_backtest_candidate_labels()
    ):
        raise RuntimeError("inventory formal_backtest_labels 与 core-40 契约漂移")
    rows = payload.get("candidates")
    if not isinstance(rows, list):
        raise RuntimeError("inventory candidates schema 非法")
    by_label = {str(row.get("label")): row for row in rows if isinstance(row, Mapping)}
    if len(by_label) != len(rows):
        raise RuntimeError("inventory candidate 标签重复/非法")

    expected_present = (
        [candidate.label for candidate in expected_candidates]
        if expected_candidates is not None
        else list(EXPECTED_CANDIDATE_LABELS)
    )
    if set(by_label) != set(expected_present):
        raise RuntimeError(
            "inventory 当前候选集合漂移: "
            f"actual={sorted(by_label)}, expected={sorted(expected_present)}"
        )
    if require_complete:
        if expected_present != list(EXPECTED_CANDIDATE_LABELS):
            raise RuntimeError("正式汇总必须包含完整 28 候选")
        if payload.get("status", {}).get("complete") is not True:
            raise RuntimeError("inventory 未标记 complete；拒绝正式汇总")

    expected_by_label = {
        candidate.label: candidate for candidate in (expected_candidates or ())
    }
    score_hashes: dict[str, str] = {}
    for label in expected_present:
        row = by_label[label]
        raw_paths = row.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            raise RuntimeError(f"inventory {label} 缺 score paths")
        paths = tuple(_inventory_path(value) for value in raw_paths)
        if any(not path.is_file() for path in paths):
            missing = [str(path) for path in paths if not path.is_file()]
            raise RuntimeError(f"inventory {label} score 文件缺失: {missing[:5]}")
        candidate = CandidateSpec(
            label=label,
            family=str(row.get("family") or "inventory"),
            role=str(row.get("role") or "r3"),
            paths=paths,
            metadata=row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {},
        )
        actual_sha = candidate_score_sha256(candidate)
        if row.get("score_sha256") != actual_sha:
            raise RuntimeError(f"inventory {label} score 内容 SHA 漂移；请重建 inventory")
        if label in expected_by_label:
            expected_paths = tuple(path.resolve() for path in expected_by_label[label].paths)
            if tuple(path.resolve() for path in paths) != expected_paths:
                raise RuntimeError(f"inventory {label} 路径与当前 discover 结果漂移")
        score_hashes[label] = actual_sha
    return {
        "payload": payload,
        "rows": by_label,
        "score_sha256": score_hashes,
        "inventory_sha256": sha256_file(inventory_path),
    }


def _end_identity(end: pd.Timestamp | None) -> str | None:
    return pd.Timestamp(end).date().isoformat() if end is not None else None


def prepare_masks(
    candidates: Sequence[CandidateSpec],
    market: MarketData,
    *,
    end: pd.Timestamp | None,
    output_root: Path = OUTPUT_ROOT,
) -> dict[str, dict[str, Any]]:
    masks_root = output_root / "masks"
    manifests: dict[str, dict[str, Any]] = {}
    inventory = validate_inventory_file(
        output_root=output_root,
        expected_candidates=candidates,
        require_complete=False,
    )
    score_hashes = inventory["score_sha256"]
    formal_candidates = _formal_candidate_specs(candidates)

    def provenance(labels: Sequence[str]) -> dict[str, Any]:
        return {
            "inventory_sha256": inventory["inventory_sha256"],
            "requested_end": _end_identity(end),
            "candidate_score_sha256": {
                label: score_hashes[label] for label in labels
            },
        }

    fair_all = _stream_fair_mask(formal_candidates, market, end=end)
    fair_all_labels = [candidate.label for candidate in formal_candidates]
    manifests[FAIR_ALL_VIEW] = persist_mask(
        fair_all,
        masks_root / f"{FAIR_ALL_VIEW}.parquet",
        candidate_labels=fair_all_labels,
        view=FAIR_ALL_VIEW,
        provenance=provenance(fair_all_labels),
    )

    long_candidates = [
        candidate
        for candidate in formal_candidates
        if candidate.label != "r2_weekly"
    ]
    fair_long: pd.DataFrame | None = None
    if any(candidate.label == "v3" for candidate in long_candidates):
        fair_long = _stream_fair_mask(long_candidates, market, end=end)
        fair_long_labels = [candidate.label for candidate in long_candidates]
        manifests[FAIR_LONG_VIEW] = persist_mask(
            fair_long,
            masks_root / f"{FAIR_LONG_VIEW}.parquet",
            candidate_labels=fair_long_labels,
            view=FAIR_LONG_VIEW,
            provenance=provenance(fair_long_labels),
        )

    native_root = masks_root / NATIVE_VIEW
    for candidate in formal_candidates:
        score = load_candidate_score(candidate, end=end)
        native = build_fair_mask(
            {candidate.label: score},
            market.all_market,
            market.listed_days,
            market.st,
            market.suspended,
            market.tradeable,
        )
        key = f"{NATIVE_VIEW}/{candidate.label}"
        manifests[key] = persist_mask(
            native,
            native_root / f"{candidate.label}.parquet",
            candidate_labels=[candidate.label],
            view=NATIVE_VIEW,
            provenance=provenance([candidate.label]),
        )
    atomic_write_json(
        {
            "schema_version": 3,
            "inventory_sha256": inventory["inventory_sha256"],
            "requested_end": _end_identity(end),
            "formal_backtest_labels": fair_all_labels,
            "masks": manifests,
        },
        masks_root / "manifest.json",
    )
    atomic_write_json(
        mask_comparison_intervals(
            fair_all,
            fair_long,
            all_candidate_labels=fair_all_labels,
            long_candidate_labels=[candidate.label for candidate in long_candidates],
        ),
        output_root / "comparison_intervals.json",
    )
    return manifests


def _validate_backtest_completion_gate(
    output_dir: Path,
    params: FactorScoreBacktestParams,
) -> pd.DataFrame:
    """在写 ``_SUCCESS`` 前验证完整分组与多头/基准 NAV。"""
    missing = [
        name
        for name in BACKTEST_REQUIRED_FILES
        if name != "_SUCCESS.json"
        and (
            not (output_dir / name).is_file()
            or (output_dir / name).stat().st_size == 0
        )
    ]
    if missing:
        raise RuntimeError(f"回测 completion gate 产物缺失/为空: {missing}")

    group_path = output_dir / "group_nav.parquet"
    if not group_path.is_file():
        raise RuntimeError("回测 completion gate 缺 group_nav.parquet")
    group_nav = pd.read_parquet(group_path)
    expected_groups = int(params.n_groups)
    if (
        group_nav.empty
        or not group_nav.columns.is_unique
        or len(group_nav.columns) != expected_groups
    ):
        raise RuntimeError(
            "回测 completion gate group_nav 不完整: "
            f"expected_columns={expected_groups}, actual_columns={len(group_nav.columns)}, "
            f"rows={len(group_nav)}"
        )

    long_path = output_dir / "long_nav.parquet"
    if not long_path.is_file():
        raise RuntimeError("回测 completion gate 缺 long_nav.parquet")
    long_nav = pd.read_parquet(long_path)
    try:
        required_navs = {
            "long_nav": long_nav_series(long_nav),
            "benchmark_nav": benchmark_nav_series(long_nav),
        }
    except KeyError as exc:
        raise RuntimeError(f"回测 completion gate long_nav 列不完整: {exc}") from exc
    empty = [
        name
        for name, series in required_navs.items()
        if pd.to_numeric(series, errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
        .empty
    ]
    if empty:
        raise RuntimeError(f"回测 completion gate NAV 为空: {empty}")
    return long_nav


def _commit_directory(temporary: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        os.replace(temporary, destination)
        return
    backup = destination.with_name(f".{destination.name}.backup-{uuid.uuid4().hex}")
    os.replace(destination, backup)
    try:
        os.replace(temporary, destination)
    except BaseException:
        os.replace(backup, destination)
        raise
    else:
        shutil.rmtree(backup)


def _backtest_complete(output_dir: Path) -> bool:
    return all(
        (output_dir / name).is_file() and (output_dir / name).stat().st_size > 0
        for name in BACKTEST_REQUIRED_FILES
    )


def run_backtest_task(
    candidate: CandidateSpec,
    *,
    view: str,
    mode: str,
    mask: pd.DataFrame,
    market: MarketData,
    end: pd.Timestamp | None,
    output_root: Path = OUTPUT_ROOT,
    matrix_root: str | Path | None = None,
    matrix_preload: dict[str, Any] | None = None,
    skip_existing: bool = False,
    max_workers: int | None = None,
    executor: Executor | None = None,
    equal_weight_cache: EqualWeightSingleFlight | None = None,
    use_running_total_optimization: bool = False,
    runner: Callable[..., Any] = run_score_backtest,
    candidate_score_identity: str | None = None,
    market_identity: Mapping[str, Any] | None = None,
    runtime_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """运行一个 candidate×view×mode，并以目录交换提交完整产物。"""

    output_dir = output_root / "backtests" / view / mode / candidate.label
    score = load_candidate_score(candidate, end=end)
    # fair 视图必须把持久化 mask 本身作为唯一评价轴；不能重新扩回候选
    # 自己的日期/股票全集，否则虽然新增格子全 False，mask 内容 SHA 也会漂移。
    aligned_mask = mask.astype(bool).copy()
    score = score.reindex(index=aligned_mask.index, columns=aligned_mask.columns)
    start_date, end_date = mask_active_interval(aligned_mask)
    params = build_backtest_params(mode, start=start_date, end=end_date)
    score_for_run = score.where(aligned_mask)
    score_identity = candidate_score_identity or candidate_score_sha256(candidate)
    market_payload = dict(market_identity or market_data_identity(market))
    runtime_payload = runtime_execution_identity(
        base_identity=runtime_identity,
        matrix_preload=matrix_preload,
        use_running_total_optimization=use_running_total_optimization,
    )
    run_identity = build_run_identity(
        candidate=candidate,
        candidate_score_sha256_value=score_identity,
        mask=aligned_mask,
        params=params,
        market_identity=market_payload,
        runtime_identity=runtime_payload,
    )
    run_identity_sha = json_content_sha256(run_identity)

    if skip_existing and _backtest_complete(output_dir):
        try:
            _validate_backtest_completion_gate(output_dir, params)
            existing = json.loads(
                (output_dir / "_SUCCESS.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError, RuntimeError):
            # 文件非空不等于正式完成；任何结构/内容门禁失败都原样重跑。
            existing = None
        if existing is not None:
            identity_matches = (
                existing.get("candidate") == candidate.label
                and existing.get("view") == view
                and existing.get("mode") == mode
                and existing.get("run_identity") == run_identity
                and existing.get("run_identity_sha256") == run_identity_sha
                and existing.get("write_legacy") is False
            )
            if identity_matches:
                return existing

    temporary = output_dir.with_name(f".{candidate.label}.tmp-{uuid.uuid4().hex}")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True, exist_ok=False)
    try:
        runner_kwargs: dict[str, Any] = {
            "target_universe": aligned_mask,
            "tradeable": market.tradeable,
            "st": market.st,
            "suspended": market.suspended,
            "listed_days": market.listed_days,
            "data_loader": market.data_loader,
            "write_legacy": False,
            "write_charts": False,
            "matrix_root": str(matrix_root or (PROJECT_ROOT / ".data/matrix")),
            "max_workers": max_workers,
        }
        if executor is not None:
            runner_kwargs["executor"] = executor
        if equal_weight_cache is not None:
            runner_kwargs["equal_weight_cache"] = equal_weight_cache
        if matrix_preload is not None:
            runner_kwargs["matrix_preload"] = matrix_preload
        if use_running_total_optimization:
            runner_kwargs["use_running_total_optimization"] = True
        runner(
            score_for_run,
            temporary,
            params,
            **runner_kwargs,
        )
        long_nav = _validate_backtest_completion_gate(temporary, params)
        benchmark_sha = series_content_sha256(benchmark_nav_series(long_nav))
        marker = {
            "schema_version": 2,
            "candidate": candidate.label,
            "view": view,
            "mode": mode,
            "start": start_date.date().isoformat(),
            "end": end_date.date().isoformat(),
            "mask_sha256": frame_content_sha256(aligned_mask),
            "benchmark_nav_sha256": benchmark_sha,
            "params": params.to_dict(),
            "candidate_score_sha256": score_identity,
            "params_sha256": run_identity["params_sha256"],
            "runtime_contract_sha256": json_content_sha256(runtime_payload),
            "market_identity_sha256": json_content_sha256(market_payload),
            "run_identity": run_identity,
            "run_identity_sha256": run_identity_sha,
            "write_legacy": False,
        }
        atomic_write_json(marker, temporary / "_SUCCESS.json")
        _commit_directory(temporary, output_dir)
        return marker
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def _load_validated_mask(
    path: Path,
    *,
    view: str,
    candidate_labels: Sequence[str],
    inventory: Mapping[str, Any],
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    manifest_path = path.with_suffix(".manifest.json")
    if not path.is_file() or not manifest_path.is_file():
        raise RuntimeError(f"mask/manifest 缺失: {path}；请重跑 --stage masks")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_score_sha = {
        label: inventory["score_sha256"][label] for label in candidate_labels
    }
    provenance = manifest.get("provenance")
    checks = {
        "view": manifest.get("view") == view,
        "candidate_labels": manifest.get("candidate_labels") == list(candidate_labels),
        "inventory_sha256": isinstance(provenance, Mapping)
        and provenance.get("inventory_sha256") == inventory["inventory_sha256"],
        "requested_end": isinstance(provenance, Mapping)
        and provenance.get("requested_end") == _end_identity(end),
        "candidate_score_sha256": isinstance(provenance, Mapping)
        and provenance.get("candidate_score_sha256") == expected_score_sha,
        "parquet_sha256": manifest.get("parquet_sha256") == sha256_file(path),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(
            f"mask provenance 漂移 ({view}): {failed}；拒绝复用，请重跑 --stage masks"
        )
    mask = pd.read_parquet(path).astype(bool)
    if manifest.get("mask_sha256") != frame_content_sha256(mask):
        raise RuntimeError(f"mask 内容 SHA 漂移: {path}；拒绝复用")
    return mask


def _validate_mask_bundle_manifest(
    *,
    output_root: Path,
    inventory: Mapping[str, Any],
    end: pd.Timestamp | None,
    formal_labels: Sequence[str],
) -> None:
    path = output_root / "masks/manifest.json"
    if not path.is_file():
        raise RuntimeError("缺少 masks/manifest.json；请重跑 --stage masks")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if (
        payload.get("schema_version") != 3
        or payload.get("inventory_sha256") != inventory["inventory_sha256"]
        or payload.get("requested_end") != _end_identity(end)
        or payload.get("formal_backtest_labels") != list(formal_labels)
    ):
        raise RuntimeError("mask bundle 与 core-40 inventory/--end 漂移；拒绝复用")


def run_backtests(
    candidates: Sequence[CandidateSpec],
    market: MarketData,
    *,
    end: pd.Timestamp | None,
    output_root: Path = OUTPUT_ROOT,
    matrix_root: str | Path | None = None,
    matrix_preload: dict[str, Any] | None = None,
    skip_existing: bool,
    max_workers: int | None,
    task_workers: int = 1,
    use_running_total_optimization: bool = False,
    runner: Callable[..., Any] = run_score_backtest,
) -> dict[str, Any]:
    masks_root = output_root / "masks"
    inventory = validate_inventory_file(
        output_root=output_root,
        expected_candidates=candidates,
        require_complete=False,
    )
    formal_candidates = _formal_candidate_specs(candidates)
    all_labels = [candidate.label for candidate in formal_candidates]
    _validate_mask_bundle_manifest(
        output_root=output_root,
        inventory=inventory,
        end=end,
        formal_labels=all_labels,
    )
    fair_all_path = masks_root / f"{FAIR_ALL_VIEW}.parquet"
    fair_all = _load_validated_mask(
        fair_all_path,
        view=FAIR_ALL_VIEW,
        candidate_labels=all_labels,
        inventory=inventory,
        end=end,
    )
    fair_long_path = masks_root / f"{FAIR_LONG_VIEW}.parquet"
    long_candidates = [
        candidate
        for candidate in formal_candidates
        if candidate.label != "r2_weekly"
    ]
    long_labels = [candidate.label for candidate in long_candidates]
    fair_long = (
        _load_validated_mask(
            fair_long_path,
            view=FAIR_LONG_VIEW,
            candidate_labels=long_labels,
            inventory=inventory,
            end=end,
        )
        if fair_long_path.exists()
        else None
    )
    if "v3" in all_labels and any(candidate.is_r3 for candidate in candidates):
        if fair_long is None:
            raise RuntimeError("缺少 fair_r3_v3_long mask；拒绝静默省略长交集")
    atomic_write_json(
        mask_comparison_intervals(
            fair_all,
            fair_long,
            all_candidate_labels=all_labels,
            long_candidate_labels=long_labels,
        ),
        output_root / "comparison_intervals.json",
    )

    # 宽表身份只计算一次；40 个 task 复用，避免每个 view/mode 重哈希。
    score_identities = dict(inventory["score_sha256"])
    shared_market_identity = market_data_identity(market)
    shared_runtime_identity = runtime_execution_identity(
        matrix_preload=matrix_preload,
        use_running_total_optimization=use_running_total_optimization,
    )

    if task_workers < 1:
        raise ValueError(f"task_workers 必须 >= 1，got {task_workers}")

    views: list[tuple[str, Sequence[CandidateSpec], Callable[[CandidateSpec], pd.DataFrame]]] = [
        (
            NATIVE_VIEW,
            formal_candidates,
            lambda candidate: _load_validated_mask(
                masks_root / NATIVE_VIEW / f"{candidate.label}.parquet",
                view=NATIVE_VIEW,
                candidate_labels=[candidate.label],
                inventory=inventory,
                end=end,
            ),
        ),
        (FAIR_ALL_VIEW, formal_candidates, lambda _candidate: fair_all),
    ]
    if fair_long is not None:
        views.append(
            (
                FAIR_LONG_VIEW,
                long_candidates,
                lambda _candidate: fair_long,
            )
        )

    task_specs: list[
        tuple[str, str, CandidateSpec, Callable[[CandidateSpec], pd.DataFrame]]
    ] = []
    for view, view_candidates, mask_loader in views:
        for mode in BACKTEST_MODES:
            for candidate in view_candidates:
                task_specs.append((view, mode, candidate, mask_loader))

    expected_tasks = expected_backtest_tasks(
        all_labels,
        requested_views=[view for view, _candidates, _loader in views],
        modes=BACKTEST_MODES,
    )
    actual_tasks = tuple(
        (view, mode, candidate.label)
        for view, mode, candidate, _mask_loader in task_specs
    )
    if actual_tasks != expected_tasks:
        raise RuntimeError(
            "core-40 task 构造漂移: "
            f"actual={len(actual_tasks)}, expected={len(expected_tasks)}"
        )

    def run_one(
        spec: tuple[
            str,
            str,
            CandidateSpec,
            Callable[[CandidateSpec], pd.DataFrame],
        ],
        shared_executor: Executor | None,
        equal_weight_cache: EqualWeightSingleFlight | None,
    ) -> dict[str, Any]:
        view, mode, candidate, mask_loader = spec
        return run_backtest_task(
            candidate,
            view=view,
            mode=mode,
            mask=mask_loader(candidate),
            market=market,
            end=end,
            output_root=output_root,
            matrix_root=matrix_root,
            matrix_preload=matrix_preload,
            skip_existing=skip_existing,
            max_workers=max_workers,
            executor=shared_executor,
            equal_weight_cache=equal_weight_cache,
            use_running_total_optimization=use_running_total_optimization,
            runner=runner,
            candidate_score_identity=score_identities[candidate.label],
            market_identity=shared_market_identity,
            runtime_identity=shared_runtime_identity,
        )

    markers_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    if task_workers == 1:
        for spec in task_specs:
            view, mode, candidate, _mask_loader = spec
            markers_by_key[(view, mode, candidate.label)] = run_one(
                spec,
                None,
                None,
            )
    else:
        process_workers = max_workers
        if process_workers is None:
            process_workers = max(1, min(8, (os.cpu_count() or 4) - 2))
        with ProcessPoolExecutor(
            max_workers=process_workers,
            max_tasks_per_child=1,
            mp_context=multiprocessing.get_context("spawn"),
        ) as shared_executor:
            equal_weight_cache = EqualWeightSingleFlight()
            with ThreadPoolExecutor(max_workers=task_workers) as task_pool:
                futures = {
                    task_pool.submit(
                        run_one,
                        spec,
                        shared_executor,
                        equal_weight_cache,
                    ): (
                        spec[0],
                        spec[1],
                        spec[2].label,
                    )
                    for spec in task_specs
                }
                for future in as_completed(futures):
                    markers_by_key[futures[future]] = future.result()

    ordered_keys = [
        (view, mode, candidate.label)
        for view, mode, candidate, _mask_loader in task_specs
    ]
    markers = [markers_by_key[key] for key in ordered_keys]

    benchmark_gates: dict[str, Any] = {}
    for view, view_candidates, _mask_loader in views:
        if view == NATIVE_VIEW:
            continue
        expected_fair_labels = [candidate.label for candidate in view_candidates]
        for mode in BACKTEST_MODES:
            fair_hashes = {
                label: markers_by_key[(view, mode, label)]["benchmark_nav_sha256"]
                for label in expected_fair_labels
            }
            shared = verify_shared_benchmark_hash(fair_hashes)
            gate_key = f"{view}/{mode}"
            benchmark_gates[gate_key] = {
                "shared_benchmark_nav_sha256": shared,
                "expected_candidates": expected_fair_labels,
                "candidate_hashes": fair_hashes,
            }
    payload = {
        "formal_backtest_labels": all_labels,
        "expected_tasks": [list(task) for task in expected_tasks],
        "markers": markers,
        "benchmark_gates": benchmark_gates,
    }
    atomic_write_json(payload, output_root / "backtests/manifest.json")
    return payload


def _annotate(frame: pd.DataFrame, marker: Mapping[str, Any]) -> pd.DataFrame:
    result = frame.copy().reset_index()
    result.insert(0, "candidate", marker["candidate"])
    result.insert(0, "mode", marker["mode"])
    result.insert(0, "view", marker["view"])
    return result


def expected_backtest_tasks(
    candidate_labels: Sequence[str],
    *,
    requested_views: Sequence[str],
    modes: Sequence[str],
) -> tuple[tuple[str, str, str], ...]:
    allowed_views = {NATIVE_VIEW, FAIR_ALL_VIEW, FAIR_LONG_VIEW}
    if not requested_views or set(requested_views) - allowed_views:
        raise ValueError(f"requested_views 非法: {requested_views}")
    if not modes or set(modes) - set(BACKTEST_MODES):
        raise ValueError(f"modes 非法: {modes}")
    labels_tuple = tuple(candidate_labels)
    if len(labels_tuple) != len(set(labels_tuple)):
        raise ValueError("formal candidate_labels 重复")
    nonformal = set(labels_tuple) - set(FORMAL_BACKTEST_CANDIDATE_LABELS)
    if nonformal:
        raise ValueError(
            "正式回测不允许单 seed/per-path diagnostic: "
            f"{sorted(nonformal)}"
        )
    tasks: list[tuple[str, str, str]] = []
    for view in requested_views:
        labels = (
            [label for label in labels_tuple if label != "r2_weekly"]
            if view == FAIR_LONG_VIEW
            else list(labels_tuple)
        )
        for mode in modes:
            tasks.extend((view, mode, label) for label in labels)
    return tuple(tasks)


def expected_relative_comparison_pairs(
    candidate_labels: Sequence[str],
    *,
    requested_views: Sequence[str],
    modes: Sequence[str],
) -> tuple[tuple[str, str, str, str], ...]:
    """返回正式相对基线的精确坐标；core-40 全量应为 50 对。"""

    # 复用 task 参数门，同时拒绝 diagnostic 标签。
    expected_backtest_tasks(
        candidate_labels,
        requested_views=requested_views,
        modes=modes,
    )
    labels_tuple = tuple(candidate_labels)
    result: list[tuple[str, str, str, str]] = []
    for view in requested_views:
        view_labels = (
            tuple(label for label in labels_tuple if label != "r2_weekly")
            if view == FAIR_LONG_VIEW
            else labels_tuple
        )
        candidates = tuple(
            label for label in view_labels if label not in BASELINE_LABELS
        )
        for mode in modes:
            for baseline in BASELINE_LABELS:
                if baseline not in view_labels:
                    continue
                result.extend(
                    (view, mode, candidate, baseline)
                    for candidate in candidates
                )
    return tuple(result)


def _is_hidden_or_transient(path: Path, root: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return True
    return any(
        part.startswith(".")
        or ".tmp-" in part
        or ".tmp." in part
        or ".backup-" in part
        for part in parts
    )


def _validated_task_markers(
    *,
    output_root: Path,
    inventory: Mapping[str, Any],
    requested_views: Sequence[str],
    modes: Sequence[str],
    end: pd.Timestamp | None,
) -> list[tuple[Path, dict[str, Any]]]:
    candidate_labels = list(formal_backtest_candidate_labels())
    expected_tasks = expected_backtest_tasks(
        candidate_labels,
        requested_views=requested_views,
        modes=modes,
    )
    expected_set = set(expected_tasks)
    backtests_root = output_root / "backtests"
    actual: dict[tuple[str, str, str], Path] = {}
    if backtests_root.exists():
        for marker_path in backtests_root.rglob("_SUCCESS.json"):
            if _is_hidden_or_transient(marker_path, backtests_root):
                continue
            relative = marker_path.relative_to(backtests_root)
            if len(relative.parts) != 4:
                continue
            view, mode, candidate, filename = relative.parts
            if filename != "_SUCCESS.json" or view not in requested_views or mode not in modes:
                continue
            key = (view, mode, candidate)
            if key in actual:
                raise RuntimeError(f"重复 _SUCCESS marker: {key}")
            actual[key] = marker_path
    missing = sorted(expected_set - set(actual))
    extra = sorted(set(actual) - expected_set)
    if missing or extra:
        raise RuntimeError(
            "回测任务矩阵不完整，拒绝聚合: "
            f"missing={missing[:10]} (n={len(missing)}), "
            f"extra={extra[:10]} (n={len(extra)})"
        )

    _validate_mask_bundle_manifest(
        output_root=output_root,
        inventory=inventory,
        end=end,
        formal_labels=candidate_labels,
    )
    masks_root = output_root / "masks"
    fair_all = None
    fair_long = None
    mask_sha_by_view_candidate: dict[tuple[str, str], str] = {}
    if FAIR_ALL_VIEW in requested_views:
        fair_all = _load_validated_mask(
            masks_root / f"{FAIR_ALL_VIEW}.parquet",
            view=FAIR_ALL_VIEW,
            candidate_labels=candidate_labels,
            inventory=inventory,
            end=end,
        )
        fair_sha = frame_content_sha256(fair_all)
        for label in candidate_labels:
            mask_sha_by_view_candidate[(FAIR_ALL_VIEW, label)] = fair_sha
    if FAIR_LONG_VIEW in requested_views:
        long_labels = [label for label in candidate_labels if label != "r2_weekly"]
        fair_long = _load_validated_mask(
            masks_root / f"{FAIR_LONG_VIEW}.parquet",
            view=FAIR_LONG_VIEW,
            candidate_labels=long_labels,
            inventory=inventory,
            end=end,
        )
        long_sha = frame_content_sha256(fair_long)
        for label in long_labels:
            mask_sha_by_view_candidate[(FAIR_LONG_VIEW, label)] = long_sha
    if NATIVE_VIEW in requested_views:
        for label in candidate_labels:
            native = _load_validated_mask(
                masks_root / NATIVE_VIEW / f"{label}.parquet",
                view=NATIVE_VIEW,
                candidate_labels=[label],
                inventory=inventory,
                end=end,
            )
            mask_sha_by_view_candidate[(NATIVE_VIEW, label)] = frame_content_sha256(native)

    atomic_write_json(
        mask_comparison_intervals(
            fair_all if fair_all is not None else _load_validated_mask(
                masks_root / f"{FAIR_ALL_VIEW}.parquet",
                view=FAIR_ALL_VIEW,
                candidate_labels=candidate_labels,
                inventory=inventory,
                end=end,
            ),
            fair_long,
            all_candidate_labels=candidate_labels,
            long_candidate_labels=[label for label in candidate_labels if label != "r2_weekly"],
        ),
        output_root / "comparison_intervals.json",
    )

    current_runtime = runtime_contract_identity()
    shared_execution_options: dict[str, Any] | None = None
    validated: list[tuple[Path, dict[str, Any]]] = []
    for key in expected_tasks:
        view, mode, candidate = key
        marker_path = actual[key]
        directory = marker_path.parent
        if not _backtest_complete(directory):
            raise RuntimeError(f"回测产物不完整: {directory}")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        identity = marker.get("run_identity")
        if not isinstance(identity, Mapping):
            raise RuntimeError(f"旧/非法 marker 缺 run_identity: {marker_path}")
        expected_params = build_backtest_params(
            mode,
            start=marker.get("start"),
            end=marker.get("end"),
        ).to_dict()
        market_identity = identity.get("market")
        marker_runtime = identity.get("runtime")
        execution_options: dict[str, Any] | None = None
        runtime_base_matches = False
        runtime_schema_valid = False
        execution_options_match = False
        if isinstance(marker_runtime, Mapping):
            runtime_schema_valid = set(marker_runtime) == {
                *current_runtime,
                "matrix_preload",
                "running_total_optimization",
            }
            runtime_base_matches = all(
                marker_runtime.get(name) == value
                for name, value in current_runtime.items()
            )
            preload_identity = marker_runtime.get("matrix_preload")
            preload_valid = preload_identity is None or (
                isinstance(preload_identity, Mapping)
                and set(preload_identity)
                == {
                    "transport_contract",
                    "identity",
                    "frame_source_identities_sha256",
                    "frame_semantics_sha256",
                }
                and preload_identity.get("transport_contract")
                == "local_readonly_mmap_v2"
                and isinstance(preload_identity.get("identity"), Mapping)
                and isinstance(
                    preload_identity.get("frame_source_identities_sha256"), str
                )
                and len(preload_identity["frame_source_identities_sha256"]) == 64
                and isinstance(
                    preload_identity.get("frame_semantics_sha256"), str
                )
                and len(preload_identity["frame_semantics_sha256"]) == 64
            )
            running_total = marker_runtime.get("running_total_optimization")
            if preload_valid and isinstance(running_total, bool):
                execution_options = {
                    "matrix_preload": preload_identity,
                    "running_total_optimization": running_total,
                }
                execution_options_match = (
                    shared_execution_options is None
                    or execution_options == shared_execution_options
                )
        identity_checks = {
            "marker_coordinates": (
                marker.get("candidate"), marker.get("view"), marker.get("mode")
            ) == (candidate, view, mode),
            "identity_candidate": identity.get("candidate") == candidate,
            "score_sha": identity.get("candidate_score_sha256")
            == inventory["score_sha256"][candidate],
            "mask_sha": identity.get("mask_sha256")
            == mask_sha_by_view_candidate[(view, candidate)],
            "params": identity.get("params") == expected_params,
            "params_sha": identity.get("params_sha256")
            == json_content_sha256(expected_params),
            "runtime_schema": runtime_schema_valid,
            "runtime_code": runtime_base_matches,
            "runtime_execution_options": execution_options_match,
            "market_schema": isinstance(market_identity, Mapping)
            and isinstance(market_identity.get("frame_sha256"), Mapping)
            and set(market_identity["frame_sha256"])
            == {"close", "adj_factor", "all_market", "tradeable", "listed_days", "st", "suspended"}
            and bool(market_identity.get("calendar_index_sha256")),
            "benchmark": identity.get("benchmark", {}).get("explicit_equal_weight")
            is True,
            "run_identity_sha": marker.get("run_identity_sha256")
            == json_content_sha256(identity),
            "top_params": marker.get("params") == expected_params,
            "top_score_sha": marker.get("candidate_score_sha256")
            == inventory["score_sha256"][candidate],
            "market_identity_sha": marker.get("market_identity_sha256")
            == json_content_sha256(market_identity),
            "runtime_identity_sha": marker.get("runtime_contract_sha256")
            == json_content_sha256(marker_runtime),
            "write_legacy": marker.get("write_legacy") is False,
            "benchmark_nav_sha": bool(marker.get("benchmark_nav_sha256")),
        }
        failed = [name for name, passed in identity_checks.items() if not passed]
        if failed:
            raise RuntimeError(f"_SUCCESS 身份校验失败 {key}: {failed}")
        if shared_execution_options is None:
            assert execution_options is not None
            shared_execution_options = execution_options
        validated.append((marker_path, marker))
    return validated


def aggregate_results(
    *,
    output_root: Path = OUTPUT_ROOT,
    requested_views: Sequence[str] | None = None,
    modes: Sequence[str] | None = None,
    end: pd.Timestamp | None = None,
) -> dict[str, Any]:
    actual_views = tuple(
        requested_views or (NATIVE_VIEW, FAIR_ALL_VIEW, FAIR_LONG_VIEW)
    )
    actual_modes = tuple(modes or BACKTEST_MODES)
    inventory = validate_inventory_file(
        output_root=output_root,
        expected_candidates=None,
        require_complete=True,
    )
    formal_labels = list(formal_backtest_candidate_labels())
    expected_tasks = expected_backtest_tasks(
        formal_labels,
        requested_views=actual_views,
        modes=actual_modes,
    )
    validated_markers = _validated_task_markers(
        output_root=output_root,
        inventory=inventory,
        requested_views=actual_views,
        modes=actual_modes,
        end=end,
    )
    if len(validated_markers) != len(expected_tasks):
        raise RuntimeError(
            "validated marker 数量与 core 任务契约不符: "
            f"actual={len(validated_markers)}, expected={len(expected_tasks)}"
        )

    summaries: list[pd.DataFrame] = []
    annual: list[pd.DataFrame] = []
    coverage_rows: list[pd.DataFrame] = []
    nav_map: dict[tuple[str, str, str], pd.DataFrame] = {}
    nav_panel: dict[str, pd.Series] = {}
    markers: list[dict[str, Any]] = []

    for marker_path, marker in validated_markers:
        markers.append(marker)
        directory = marker_path.parent
        summary_path = directory / "summary.parquet"
        annual_path = directory / "summary_by_year.parquet"
        coverage_path = directory / "coverage.parquet"
        long_nav_path = directory / "long_nav.parquet"
        if summary_path.exists():
            summaries.append(_annotate(pd.read_parquet(summary_path), marker))
        if annual_path.exists():
            annual.append(_annotate(pd.read_parquet(annual_path), marker))
        if coverage_path.exists():
            coverage_rows.append(_annotate(pd.read_parquet(coverage_path), marker))
        if long_nav_path.exists():
            nav = pd.read_parquet(long_nav_path)
            key = (marker["view"], marker["mode"], marker["candidate"])
            nav_map[key] = nav
            for column in nav.columns:
                nav_panel["|".join((*key, str(column)))] = nav[column]

    summary_frame = pd.concat(summaries, ignore_index=True, sort=False) if summaries else pd.DataFrame()
    annual_frame = pd.concat(annual, ignore_index=True, sort=False) if annual else pd.DataFrame()
    coverage_frame = (
        pd.concat(coverage_rows, ignore_index=True, sort=False)
        if coverage_rows
        else pd.DataFrame()
    )
    nav_panel_frame = pd.concat(nav_panel, axis=1).sort_index() if nav_panel else pd.DataFrame()

    expected_task_set = set(expected_tasks)

    def coordinates(frame: pd.DataFrame) -> set[tuple[str, str, str]]:
        required = ["view", "mode", "candidate"]
        if frame.empty or not set(required).issubset(frame.columns):
            return set()
        return set(map(tuple, frame[required].itertuples(index=False, name=None)))

    if len(summary_frame) != len(expected_tasks) or coordinates(summary_frame) != expected_task_set:
        raise RuntimeError(
            "summary 坐标与 core 任务契约不符: "
            f"rows={len(summary_frame)}, coordinates={len(coordinates(summary_frame))}, "
            f"expected={len(expected_tasks)}"
        )
    for name, frame in (
        ("annual", annual_frame),
        ("coverage", coverage_frame),
    ):
        if coordinates(frame) != expected_task_set:
            raise RuntimeError(
                f"{name} 坐标与 core 任务契约不符: "
                f"actual={len(coordinates(frame))}, expected={len(expected_tasks)}"
            )
    if set(nav_map) != expected_task_set:
        raise RuntimeError(
            "long NAV 坐标与 core 任务契约不符: "
            f"actual={len(nav_map)}, expected={len(expected_tasks)}"
        )

    ratio_rows: list[pd.DataFrame] = []
    ci_rows: list[dict[str, Any]] = []
    view_modes = sorted({(view, mode) for view, mode, _ in nav_map})
    for view, mode in view_modes:
        candidates = {
            candidate: nav
            for (nav_view, nav_mode, candidate), nav in nav_map.items()
            if nav_view == view and nav_mode == mode
        }
        for baseline in BASELINE_LABELS:
            if baseline not in candidates:
                continue
            baseline_nav = long_nav_series(candidates[baseline])
            for candidate, nav in candidates.items():
                if candidate in BASELINE_LABELS:
                    continue
                candidate_nav = long_nav_series(nav)
                aligned = pd.concat(
                    [candidate_nav.rename("candidate"), baseline_nav.rename("baseline")],
                    axis=1,
                    join="inner",
                ).dropna()
                if aligned.empty:
                    continue
                normalized_candidate = aligned["candidate"] / aligned["candidate"].iloc[0]
                normalized_baseline = aligned["baseline"] / aligned["baseline"].iloc[0]
                ratio = (normalized_candidate / normalized_baseline).rename("relative_nav_ratio")
                ratio_frame = ratio.reset_index().rename(columns={ratio.index.name or "index": "date"})
                ratio_frame.insert(1, "view", view)
                ratio_frame.insert(2, "mode", mode)
                ratio_frame.insert(3, "candidate", candidate)
                ratio_frame.insert(4, "baseline", baseline)
                ratio_rows.append(ratio_frame)
                ci_rows.append(
                    {
                        "view": view,
                        "mode": mode,
                        "candidate": candidate,
                        "baseline": baseline,
                        **paired_daily_return_ci(candidate_nav, baseline_nav),
                    }
                )

    relative_ratios = (
        pd.concat(ratio_rows, ignore_index=True, sort=False) if ratio_rows else pd.DataFrame()
    )
    paired_ci = pd.DataFrame(ci_rows)

    expected_pairs = expected_relative_comparison_pairs(
        formal_labels,
        requested_views=actual_views,
        modes=actual_modes,
    )
    actual_ci_pairs = tuple(
        map(
            tuple,
            paired_ci[["view", "mode", "candidate", "baseline"]].itertuples(
                index=False,
                name=None,
            ),
        )
    ) if not paired_ci.empty else ()
    if len(actual_ci_pairs) != len(set(actual_ci_pairs)) or set(actual_ci_pairs) != set(
        expected_pairs
    ):
        raise RuntimeError(
            "paired CI 坐标与正式 core 契约不符: "
            f"actual={len(actual_ci_pairs)}, expected={len(expected_pairs)}"
        )
    actual_ratio_pairs = (
        set(
            map(
                tuple,
                relative_ratios[
                    ["view", "mode", "candidate", "baseline"]
                ].itertuples(index=False, name=None),
            )
        )
        if not relative_ratios.empty
        else set()
    )
    if actual_ratio_pairs != set(expected_pairs):
        raise RuntimeError(
            "relative ratio 坐标与正式 core 契约不符: "
            f"actual={len(actual_ratio_pairs)}, expected={len(expected_pairs)}"
        )

    outputs = {
        "summary.parquet": summary_frame,
        "annual.parquet": annual_frame,
        "nav_panel.parquet": nav_panel_frame,
        "relative_ratios.parquet": relative_ratios,
        "paired_daily_return_ci.parquet": paired_ci,
        "coverage.parquet": coverage_frame,
    }
    for name, frame in outputs.items():
        atomic_write_parquet(frame, output_root / name)

    benchmark_groups: dict[str, dict[str, str]] = {}
    for marker in markers:
        if marker["view"] == NATIVE_VIEW:
            continue
        key = f"{marker['view']}/{marker['mode']}"
        benchmark_groups.setdefault(key, {})[marker["candidate"]] = marker[
            "benchmark_nav_sha256"
        ]
    benchmark_gates: dict[str, dict[str, Any]] = {}
    for view in actual_views:
        if view == NATIVE_VIEW:
            continue
        expected_labels = (
            [label for label in formal_labels if label != "r2_weekly"]
            if view == FAIR_LONG_VIEW
            else formal_labels
        )
        for mode in actual_modes:
            key = f"{view}/{mode}"
            values = benchmark_groups.get(key, {})
            if set(values) != set(expected_labels):
                raise RuntimeError(
                    "benchmark gate 候选集合不完整: "
                    f"{key} actual={sorted(values)}, expected={sorted(expected_labels)}"
                )
            benchmark_gates[key] = {
                "shared_benchmark_nav_sha256": verify_shared_benchmark_hash(values),
                "expected_candidates": expected_labels,
                "candidate_hashes": values,
            }
    manifest = {
        "schema_version": 2,
        "formal_backtest_labels": formal_labels,
        "expected_task_count": len(expected_tasks),
        "expected_relative_pair_count": len(expected_pairs),
        "comparison_policy": {
            "primary": FAIR_ALL_VIEW,
            "long_intersection": FAIR_LONG_VIEW,
            "baselines": list(BASELINE_LABELS),
            "win_thresholds": None,
            "paired_ci_is_descriptive": True,
            "paired_ci_method": "descriptive_iid_normal_95",
            "paired_ci_assumption": (
                "daily paired differences treated as iid; autocorrelation not adjusted"
            ),
            "paired_ci_strict_inference": False,
            "formal_backtest_labels": formal_labels,
            "expected_task_count": len(expected_tasks),
            "expected_relative_pair_count": len(expected_pairs),
        },
        "benchmark_gates": benchmark_gates,
        "completed_tasks": markers,
        "outputs": {
            name: {
                "path": _display_path(output_root / name),
                "sha256": sha256_file(output_root / name),
                "rows": int(len(frame)),
            }
            for name, frame in outputs.items()
        },
    }
    # OUTPUT_ROOT 同时是 postprocess 的正式 score 根；回测汇总必须使用
    # 独立文件名，绝不覆盖 postprocess lineage manifest。
    atomic_write_json(manifest, output_root / BACKTEST_MANIFEST_NAME)
    return manifest


def _parse_stages(values: Sequence[str] | None) -> tuple[str, ...]:
    if not values:
        return ("inventory", "masks", "backtest", "compare")
    stages: list[str] = []
    for value in values:
        for stage in str(value).split(","):
            stage = stage.strip().lower()
            if stage == "all":
                return ("inventory", "masks", "backtest", "compare")
            if stage not in {"inventory", "masks", "backtest", "compare"}:
                raise ValueError(f"未知 stage: {stage}")
            if stage not in stages:
                stages.append(stage)
    return tuple(stages)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        action="append",
        help="inventory/masks/backtest/compare/all；可重复或逗号分隔",
    )
    parser.add_argument(
        "--score-manifest",
        action="append",
        default=[],
        help="Stage-2 后处理 score manifest，可重复",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="允许长流程中间态只处理当前已存在候选；正式主表不要启用",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="跳过已有 _SUCCESS.json 的 candidate×view×mode",
    )
    parser.add_argument(
        "--matrix-root",
        default=str(PROJECT_ROOT / ".data/matrix"),
        help="MatrixAdapter 根目录",
    )
    parser.add_argument(
        "--end",
        default=None,
        help="可选水位上限；实际仍取各候选动态共同交集",
    )
    parser.add_argument("--max-workers", type=int, default=None)
    parser.add_argument(
        "--task-workers",
        type=int,
        default=1,
        help=(
            "并发 candidate×view×mode 任务数；>1 时这些任务共享一条 "
            "max-workers 大小的 RQAlpha 进程池"
        ),
    )
    parser.add_argument(
        "--preload-parent",
        default=None,
        help=(
            "提供即启用 matrix 物理宽表单次加载，并在该本机目录创建只读 "
            "mmap bundle；任务结束（含异常）后自动清理"
        ),
    )
    parser.add_argument(
        "--use-running-total-optimization",
        action="store_true",
        help=(
            "显式启用逐单 running-total 优化；默认关闭并保持旧 "
            "order_target_percent 路径"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stages = _parse_stages(args.stage)
    end = pd.Timestamp(args.end) if args.end else None
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    if stages == ("compare",):
        aggregate_results(end=end)
        return 0

    preload: R3MatrixPreload | None = None
    try:
        candidates = discover_candidates(args.score_manifest)
        status = validate_candidate_inventory(
            candidates,
            allow_partial=args.allow_partial,
        )

        if "inventory" in stages:
            write_inventory(candidates, status)

        market: MarketData | None = None
        if "masks" in stages or "backtest" in stages:
            formal_candidates = _formal_candidate_specs(candidates)
            union_dates, union_symbols, ranges = _candidate_axes(
                formal_candidates,
                end=end,
            )
            intervals = dynamic_comparison_intervals(ranges)
            atomic_write_json(intervals, OUTPUT_ROOT / "raw_score_intervals.json")
            if len(union_dates) == 0 or len(union_symbols) == 0:
                raise RuntimeError("候选 score 没有可评价轴")
            if args.preload_parent is not None:
                preload = build_r3_matrix_preload(
                    matrix_root=args.matrix_root,
                    preload_parent=args.preload_parent,
                )
            market = load_market_data(
                matrix_root=args.matrix_root,
                start=max(PUBLICATION_START, pd.Timestamp(union_dates.min())),
                end=pd.Timestamp(union_dates.max()),
                symbols=list(union_symbols),
                preload_bundle=preload.bundle if preload is not None else None,
            )

        if "masks" in stages:
            assert market is not None
            prepare_masks(candidates, market, end=end)
        if "backtest" in stages:
            assert market is not None
            run_backtests(
                candidates,
                market,
                end=end,
                matrix_root=args.matrix_root,
                matrix_preload=preload.spec if preload is not None else None,
                skip_existing=args.skip_existing,
                max_workers=args.max_workers,
                task_workers=args.task_workers,
                use_running_total_optimization=(
                    args.use_running_total_optimization
                ),
            )
        if "compare" in stages:
            aggregate_results(end=end)
        return 0
    finally:
        if preload is not None:
            preload_root = preload.bundle.root
            preload.cleanup()
            print(f"[r3-backtest] preload cleaned root={preload_root}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
