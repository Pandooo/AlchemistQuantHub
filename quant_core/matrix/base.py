"""BaseMatrix — matrix 类注册契约 (class-base 声明式 matrix 构建).

matrix 层的 class-base 事实源: 每个 matrix 的完整构建配方由一个 ``BaseMatrix``
子类声明 (类比 ``quant_core.factor.BaseFactor``)。底层落盘管线 (form_handlers /
raw_to_matrix.convert / md_generator / catalog + StateIndex sync) 完全复用
``quant_core.matrix.MatrixBuilder``, 本模块只声明"配方从哪来"。

matrix 无类型区分 (2026-07-03): matrix 是单一标准结构的 raw→consumer 事实源。
构建分派只看一点: ``build()`` 是否覆盖 (返回 None = 声明式装载走
``raw_to_matrix.convert``; 返回 frame/dict = 预成形, runner 委托
``MatrixBuilder.build_class_frame`` 落盘)。所有 matrix 统一落 ``.data/matrix/``。
``derivation`` / ``owner_code`` / ``rebuild_hint`` 均可选。

P1: deterministic 计算 — ``build()`` 由 MatrixRunner 调度, LLM 不直接执行。
P2: 文件 = 事实源 — matrix.py 类属性是事实源, ``.data/matrix/*.md`` 与 StateIndex 派生。
消费不变: ``MatrixAdapter.get_matrix`` / ``.data/matrix`` 布局零改动。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class MatrixDependency:
    """matrix 构建依赖声明。

    ``ref_type`` 显式区分装 raw 还是读上游 matrix — build 期必须静态知道 (不像
    factor loader 那样运行时判断)。

    Attributes:
        ref: ``ref_type="raw"`` 时为 raw dataset 名 (RawCatalog key) 或 ``.data/raw``
            相对路径; ``ref_type="matrix"`` 时为上游 matrix 名。
        ref_type: ``"raw"`` | ``"matrix"``。
        fields: 需要的列 (raw: 读取列裁剪; matrix: 记录消费列)。
        row_filter: raw 行过滤 ``{column, contains|equals|regex}`` (对齐
            ``executor._apply_row_filters``)。
    """

    ref: str
    ref_type: str = "raw"
    fields: tuple[str, ...] = ()
    row_filter: dict[str, Any] | None = None


@dataclass(frozen=True)
class MatrixOutput:
    """多产出声明 (一个 build 落多个 matrix, 如 OTIV 多指标或事件流 dict 返回)。

    Attributes:
        matrix_name: 该产出的 matrix 名。
        fields_spec: 该产出独立的 form fields_spec (raw_direct OTIV 场景)。
        md_overrides: 覆盖该产出的 md_meta 字段。
    """

    matrix_name: str
    fields_spec: dict[str, Any] = field(default_factory=dict)
    md_overrides: dict[str, Any] = field(default_factory=dict)


@dataclass
class MatrixFrameStream:
    """有界内存的预成形 frame 流。

    用于事件文本等无法一次装入 pandas 的大型 matrix。每个元素仍必须是已经
    成形且 dtype 稳定的 ``DataFrame``；底层通过 matrix store 的原子流式写入
    落盘，不改变普通 ``DataFrame`` build 的既有行为。
    """

    frames: Iterable[Any]
    manifest_factory: Callable[[], Mapping[str, Any]] | None = None


@dataclass(frozen=True)
class MatrixMetadata:
    """BaseMatrix 类属性快照 (对齐 md_generator 的 SourceInfo/Limits/AlternativeRefs)。"""

    matrix_name: str
    source: str
    author: str
    version: str
    # §1 SourceInfo
    matrix_source: str
    transform_desc: str
    derivation: str
    owner_code: str
    rebuild_hint: str
    # §3 Limits
    scope: str
    adjusted: str
    frequency: str
    known_limitations: tuple[str, ...]
    # §4 AlternativeRefs
    same_type_diff_source: tuple[dict[str, str], ...]
    same_source_other: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class MatrixDefinition:
    """规范化后的依赖/产出声明。"""

    dependencies: tuple[MatrixDependency, ...]
    outputs: tuple[MatrixOutput, ...] = ()


class BaseMatrix:
    # ── 身份 (matrix_name 全局唯一 = 去重锚点, 即 .data/matrix 文件名) ────────
    matrix_name: str = ""
    source: str = ""  # 数据源 (= matrix/<source>/ 目录名); derived 类可留空
    author: str = ""
    version: str = "v1"

    # ── §1 来源信息 (md_generator SourceInfo) ────────────────────────────────
    matrix_source: str = ""
    transform_desc: str = ""
    derivation: str = ""  # source_normalized / factor 硬校验非空
    owner_code: str = ""  # factor 硬校验非空 (维护者因子/管线代码)
    rebuild_hint: str = ""

    # ── §3 使用限制 (md_generator Limits) ────────────────────────────────────
    scope: str = "A 股"
    adjusted: str = "不复权"
    frequency: str = "1d"
    known_limitations: tuple[str, ...] = ()

    # ── §4 数据替代方向 (空 → builder 内 auto_alternatives_4_1/4_2) ───────────
    same_type_diff_source: tuple[dict[str, str], ...] = ()
    same_source_other: tuple[dict[str, str], ...] = ()

    # ── 依赖 / 形态 / 多产出 ──────────────────────────────────────────────────
    dependencies: tuple[MatrixDependency | str, ...] = ()
    outputs: tuple[MatrixOutput, ...] = ()

    # ── time_range 推断列 (事件长表等 RangeIndex frame 用; 空 → builder 从索引推断) ─
    time_range_col: str = ""

    # ── raw_direct 声明式装载 (仅 raw_direct 用; 覆盖 build() 的类忽略) ────────
    form: str = "OTV"
    fields_spec: dict[str, Any] = {}  # noqa: RUF012 — 类级只读默认, 消费端 dict() 复制
    raw_dataset: str = ""  # RawCatalog dataset 名 (优先)
    raw_cache_dir: str = ""  # 或 .data/raw 下相对路径 (如 "ricequant/cn_cs_quote_1d")
    date_col: str = ""
    unique_key: tuple[str, ...] = ()
    loader: dict[str, Any] = {}  # noqa: RUF012 — 同 fields_spec

    # ── PIT 输出契约 (只作用于**覆盖 build()** 的自由实现) ───────────────────
    #: build() 返回的 frame 必须是 MultiIndex(ann_date, biz_date) × symbol。
    #: 声明式路径 (不覆盖 build) 由 form handler 保证成形, 不走这道校验。
    #: 关掉它意味着"我知道我落的不是标准 PIT" —— 只在明确知道后果时用。
    pit_strict: bool = True
    #: ann_date 允许 NaT。默认否 —— PIT 切片 (ann_date <= T) 对 NaT 恒假,
    #: 这些行永远取不到, 等于静默丢数据。上游确有瑕疵且要保真落盘时才开。
    pit_allow_nat_ann: bool = False
    #: 校验 ann_date >= biz_date (公告日不早于报告期)。预告类数据可能合法违反。
    pit_check_ann_ge_biz: bool = True

    # ── classmethods (对齐 BaseFactor.metadata / definition) ─────────────────
    @classmethod
    def metadata(cls) -> MatrixMetadata:
        return MatrixMetadata(
            matrix_name=cls.matrix_name,
            source=cls.source,
            author=cls.author,
            version=cls.version,
            matrix_source=cls.matrix_source,
            transform_desc=cls.transform_desc,
            derivation=cls.derivation,
            owner_code=cls.owner_code,
            rebuild_hint=cls.rebuild_hint,
            scope=cls.scope,
            adjusted=cls.adjusted,
            frequency=cls.frequency,
            known_limitations=tuple(cls.known_limitations),
            same_type_diff_source=tuple(cls.same_type_diff_source),
            same_source_other=tuple(cls.same_source_other),
        )

    @classmethod
    def definition(cls) -> MatrixDefinition:
        normalized: list[MatrixDependency] = []
        for item in cls.dependencies:
            if isinstance(item, MatrixDependency):
                normalized.append(item)
            elif isinstance(item, str):
                normalized.append(_dependency_from_str(item))
            else:
                raise TypeError(f"{cls.__name__}.dependencies 元素必须是 MatrixDependency 或 str, 收到 {item!r}")
        return MatrixDefinition(
            dependencies=tuple(normalized),
            outputs=tuple(cls.outputs),
        )

    @classmethod
    def validate(cls) -> None:
        """类声明静态合规校验 (MatrixRunner / registry 加载时调用)。

        matrix 不再区分类型 (matrix_class 已移除, 不做校验/分派)。
        唯一结构校验: 未覆盖 build() 的类走声明式装载路径, 必须声明 form + raw 源。
        """
        errors: list[str] = []
        if not cls.matrix_name:
            errors.append("matrix_name 不能为空")
        # 未覆盖 build() (build 返回 None) → 声明式装载路径 (form + fields_spec → raw_to_matrix.convert)
        if cls.build is BaseMatrix.build:
            if not cls.form:
                errors.append("声明式 matrix (未覆盖 build) 必须声明 form")
            if not (cls.raw_dataset or cls.raw_cache_dir):
                errors.append("声明式 matrix (未覆盖 build) 必须声明 raw_dataset 或 raw_cache_dir")
        # 覆盖 build() 的类由 runner 校验返回 frame (owner_code/derivation 均可选)
        if errors:
            raise ValueError(f"{cls.__name__} 声明不合规: {errors}")

    # ── build 契约 (raw_state / source_normalized / factor 覆盖) ──────────────
    def build(self, ctx: MatrixBuildContext) -> Any:
        """返回预成形 matrix frame。

        - 返回 ``None`` (默认): 声明式 raw_direct 路径 — runner 用 ``form`` +
          ``fields_spec`` 走 ``raw_to_matrix.convert``。
        - 返回 ``pd.DataFrame``: 单产出 — runner 走 ``build_class_frame`` 落盘。
        - 返回 ``dict[matrix_name -> DataFrame]``: 多产出 — runner 逐个落。
        - 返回 ``MatrixFrameStream``: 单产出大型事件 matrix — runner 有界内存
          原子写入；不支持增量模式。

        ★ 全量矢量计算铁律: build 一次拿到全量 raw / 上游 matrix, 用 pandas/numpy
        面板操作 (pivot/groupby/merge/rolling) 一次成形 — **禁止逐日/逐 bar/逐行
        循环** (含 ``.map(lambda)`` / ``.apply(axis=1)`` / ``iterrows``)。逐 bar
        物理切片是 factor ``execute_factor`` 的防前视语义, 不是 matrix 的职责;
        matrix 的 PIT 安全由消费端 ``MatrixAdapter.get_matrix(T=...)`` 切片保证。
        代码归一用 ``symbol_normalize.normalize_symbol_series`` (unique 值矢量化)。
        """
        return None


def _dependency_from_str(ref: str) -> MatrixDependency:
    """str 简写 → MatrixDependency; 含 ``/`` 或 ``.data/raw`` 前缀视为 raw, 否则 matrix。"""
    ref = ref.strip()
    is_raw = ref.startswith(".data/raw") or "/" in ref
    return MatrixDependency(ref=ref, ref_type="raw" if is_raw else "matrix")


# 前向引用避免循环 import (MatrixBuildContext 定义在 execute.py)。
from typing import TYPE_CHECKING  # noqa: E402

if TYPE_CHECKING:
    from quant_core.matrix.execute import MatrixBuildContext
