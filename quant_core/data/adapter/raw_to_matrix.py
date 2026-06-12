"""raw_to_matrix — 主入口: load_raw → 路由 form_handler → 落 matrix + .md。

★ 全量铁律 (CLAUDE.md 数据三层补充, 2026-05-12 修订):
    matrix 初始化时**必须传入指标的全量 raw 数据** (raw 文件夹下所有年度/分区文件),
    不可在 build 阶段切时间窗口. 切片是消费端 (MatrixAdapter.get_matrix start/end) 的职责.

    理由:
    1. matrix 是项目级共享资产 (P3), 不同因子/策略消费同一份, 不应 case-by-case 切片
    2. 切片 build 会导致同指标多 matrix 文件 / 起点不一致 / 后续因子起点被限死
    3. 改回全量需 rebuild, 影响所有下游消费者 — 一次性全量代价远小于多次返工

    反模式 (一律禁止):
    - ❌ load_raw 时按年份/股票池预 filter 缩小 raw_df
    - ❌ raw_df 含 2007-2026 全部但只传 2010+ 切片
    - ❌ "先 build 一个小区间快速验证" — 验证用 MatrixAdapter.get_matrix(start, end) 切片读, 不切片建
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from quant_core.data.adapter.form_handlers import HANDLERS
from quant_core.data.adapter.symbol_normalize import (
    normalize_columns,
    normalize_dict_columns,
    parse_asset_cat,
)
from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.data.adapter.matrix_governance import validate_matrix_admission
from quant_core.data.adapter.validate_raw_header import find_readme, parse_header
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
    auto_alternatives_4_1,
    auto_alternatives_4_2,
)

FormType = Literal["OV", "OTV", "OOTV", "OTTV", "OTIV"]


def convert(
    *,
    raw_df: pd.DataFrame,
    matrix_name: str,
    form: FormType,
    fields_spec: dict[str, Any],
    md_meta: dict[str, Any],
    matrix_root: str | Path = ".data/matrix",
    user: str = "agent",
    version: str = "v1",
) -> list[Path]:
    """raw → matrix 转换 + .md 4 节落地。

    ★ 全量铁律: raw_df 应包含该指标的**全量历史** (所有可用年度/分区), 不切时间窗口.
    消费端切片走 `MatrixAdapter.get_matrix(start, end, universe)`.

    Args:
        raw_df: 原始 DataFrame (来自 raw 层 load) — **必须全量, 不预切时间**.
                若 raw 按年分区, 应 load 全部年度文件 + concat. md_meta.time_range
                必须反映 raw_df 实际时间范围 (用 raw_df 的 date 列 min/max 计算, 不硬编码).
        matrix_name: 目标 matrix 名 (规范: source_region_asset_cat_type_indicator)
                     OTIV 可含 <indicator> 占位符
        form: 5 形态之一
        fields_spec: 转换参数 — handler.fit(spec) 接收
        md_meta: matrix .md 的 4 节信息 (字段对应 md_generator.MatrixMd)
        matrix_root: matrix 落地根
        user / version: 元数据
    Returns:
        落地 .parquet 文件路径 list (OTIV 多个, 其他单个)
    """
    handler_cls = HANDLERS.get(form)
    if handler_cls is None:
        raise ValueError(f"未知 form: {form}, 应为 {list(HANDLERS)}")
    handler = handler_cls()
    if len(raw_df) == 0:
        raise ValueError(f"raw_df 为空, 无法转换为 matrix={matrix_name}")
    matrix_class = validate_matrix_admission(
        matrix_name,
        matrix_root=matrix_root,
        md_meta=md_meta,
    )
    md_meta = {**md_meta, "matrix_class": matrix_class}

    # ★ 全量铁律自动推断 time_range: 从 raw_df 的 date 列 min/max 计算, 覆盖用户硬编码.
    # 防止历史 build 误把 time_range 写成 "2010-01-01 - present" 而 raw 实际从 1990 起的问题.
    date_col = fields_spec.get("date_col", "date")
    if date_col in raw_df.columns:
        try:
            d_min = pd.to_datetime(raw_df[date_col]).min()
            d_max = pd.to_datetime(raw_df[date_col]).max()
            actual_time_range = f"{d_min.date()} - {d_max.date()}"
            user_supplied = md_meta.get("time_range", "")
            if user_supplied and user_supplied != actual_time_range:
                import warnings as _w
                _w.warn(
                    f"[raw_to_matrix] {matrix_name} time_range 用户传 '{user_supplied}' "
                    f"但 raw_df 实际 '{actual_time_range}'; 自动覆盖为实际值 (全量铁律)",
                    stacklevel=2,
                )
            md_meta = {**md_meta, "time_range": actual_time_range}
        except Exception:
            pass  # date_col 解析失败时尊重用户传入值
    # ★ 双 index 架构: 从 raw README header 注入 ann_date_col / biz_date_col (若 fields_spec 未显式声明)
    if form != "OV" and "ann_date_col" not in fields_spec:
        raw_path = md_meta.get("raw_path", "")
        readme = find_readme(raw_path) if raw_path else None
        schema = parse_header(readme) if readme else None
        if schema and schema.ann_date_col:
            fields_spec = {**fields_spec}
            fields_spec.setdefault("ann_date_col", schema.ann_date_col)
            fields_spec.setdefault("biz_date_col", schema.biz_date_col)
            fields_spec.setdefault("symbol_col", schema.symbol_col)
            if schema.ann_date_is_year:
                fields_spec["ann_date_is_year"] = True
            if schema.ann_date_is_quarter:
                fields_spec["ann_date_is_quarter"] = True
            if schema.biz_date_is_year:
                fields_spec["biz_date_is_year"] = True
            if schema.biz_date_is_quarter:
                fields_spec["biz_date_is_quarter"] = True
        elif form in ("OTV", "OOTV", "OTIV"):
            # 无 header + 无显式声明 → 默认 ann==biz==date_col (行情兼容)
            fields_spec = {**fields_spec}
            fields_spec.setdefault("ann_date_col", fields_spec.get("date_col", "date"))
            fields_spec.setdefault("biz_date_col", fields_spec.get("date_col", "date"))

    fitted = handler.fit(raw_df, fields_spec)

    # ★ 资产代码标准化: 统一为 Wind 格式 (XXXXXX.XX), 确保跨源可 join
    asset_cat = parse_asset_cat(matrix_name)
    if isinstance(fitted, dict):
        fitted = normalize_dict_columns(fitted, asset_cat)
    else:
        fitted = normalize_columns(fitted, asset_cat)

    def _index_date_range(obj: pd.DataFrame | dict[str, pd.DataFrame]) -> str | None:
        frames = obj.values() if isinstance(obj, dict) else [obj]
        mins = []
        maxs = []
        for frame in frames:
            idx = frame.index
            if isinstance(idx, pd.MultiIndex):
                level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
                vals = idx.get_level_values(level)
            else:
                vals = idx
            try:
                dates = pd.to_datetime(vals)
            except Exception:
                continue
            if len(dates):
                mins.append(dates.min())
                maxs.append(dates.max())
        if not mins:
            return None
        return f"{min(mins).date()} - {max(maxs).date()}"

    matrix_time_range = _index_date_range(fitted)
    if matrix_time_range:
        md_meta = {**md_meta, "time_range": matrix_time_range}

    handler.validate(fitted)

    parquet_paths = handler.write(fitted, matrix_name, matrix_root)
    if isinstance(parquet_paths, Path):
        parquet_paths = [parquet_paths]

    # ★ A1: OHLC 价格字段自动产出复权版 (_adj 后缀)
    # 检测 matrix_name 是否含 open/high/low/close (不含 vol/amount/adj_factor)
    _PRICE_INDICATORS = {"open", "high", "low", "close"}
    indicator_part = matrix_name.rsplit("_", 1)[-1].lower() if "_" in matrix_name else ""
    adj_matrix_field = fields_spec.get("adj_factor_matrix")
    if indicator_part in _PRICE_INDICATORS and adj_matrix_field is None:
        # 尝试自动发现同源 adj_factor matrix
        # 命名规约: 同前缀 + _adj_factor (e.g. gild_cn_eq_stock_quote_1d_close → gild_cn_eq_stock_quote_1d_adj_factor)
        prefix = matrix_name.rsplit("_", 1)[0]
        adj_candidate = f"{prefix}_adj_factor"
        adj_path = Path(matrix_root) / f"{adj_candidate}.parquet"
        if adj_path.exists():
            adj_matrix_field = adj_candidate
    if indicator_part in _PRICE_INDICATORS and adj_matrix_field:
        try:
            adj_df = pd.read_parquet(Path(matrix_root) / f"{adj_matrix_field}.parquet")
            # ★ 仅基于本次 fit 出来的原始 base parquet 派生复权版, 不能 mutate-while-iterating
            #   parquet_paths (否则 _adj 文件会被再次拿去乘 adj_factor → _adj_adj → 无限链式)
            base_paths = list(parquet_paths)
            adj_derived: list[Path] = []
            for pp in base_paths:
                # 跳过本身已是 _adj 后缀的派生 (防御性, 当前 base_paths 不应含此情况)
                if pp.stem.endswith("_adj"):
                    continue
                price_df = pd.read_parquet(pp)
                # 对齐 adj_factor 到 price_df index (backward as-of 处理缺失日)
                adj_aligned = sparse_observation_asof_to_calendar(adj_df, price_df.index)
                # 列对齐 (取交集)
                common_cols = price_df.columns.intersection(adj_aligned.columns)
                if len(common_cols) > 0:
                    adj_price = price_df[common_cols] * adj_aligned[common_cols]
                    adj_name = pp.stem + "_adj"
                    validate_matrix_admission(
                        adj_name,
                        matrix_root=matrix_root,
                        md_meta={
                            **md_meta,
                            "matrix_class": "source_normalized",
                            "derivation": f"{pp.stem} * {adj_matrix_field}",
                            "transform_desc": (
                                f"{md_meta.get('transform_desc', '')}; "
                                f"source_normalized adjusted price = {pp.stem} * {adj_matrix_field}"
                            ).strip("; "),
                        },
                    )
                    adj_out = pp.parent / f"{adj_name}.parquet"
                    adj_price.to_parquet(adj_out)
                    adj_derived.append(adj_out)
            parquet_paths.extend(adj_derived)
        except Exception:
            pass  # adj_factor 加载失败不阻塞原始 matrix 产出

    md_root = Path(matrix_root)
    md_root.mkdir(parents=True, exist_ok=True)
    for parquet_path in parquet_paths:
        actual_name = parquet_path.stem
        actual_md_meta = dict(md_meta)
        if actual_name.endswith("_adj") and actual_name != matrix_name:
            base_name = actual_name.removesuffix("_adj")
            actual_md_meta.update(
                {
                    "matrix_class": "source_normalized",
                    "derivation": f"{base_name} * {adj_matrix_field}",
                    "transform_desc": (
                        f"{md_meta.get('transform_desc', '')}; "
                        f"source_normalized adjusted price = {base_name} * {adj_matrix_field}"
                    ).strip("; "),
                    "adjusted": "后复权/复权因子口径",
                }
            )
        validate_matrix_admission(
            actual_name,
            matrix_root=matrix_root,
            md_meta=actual_md_meta,
        )
        si = SourceInfo(
            matrix_source=actual_md_meta.get("matrix_source", ""),
            transform_desc=actual_md_meta.get("transform_desc", f"{form} form fit"),
            matrix_class=actual_md_meta.get("matrix_class", "raw_direct"),
            owner_code=actual_md_meta.get("owner_code", ""),
            derivation=actual_md_meta.get("derivation", ""),
            initialized_at=actual_md_meta.get("initialized_at") or datetime.now(UTC).date().isoformat(),
            updated_at=actual_md_meta.get("updated_at") or datetime.now(UTC).date().isoformat(),
            initialized_by=actual_md_meta.get("initialized_by", user),
            version=version,
            update_reason=actual_md_meta.get("update_reason", "初始化"),
        )
        ru = RawUsage(
            raw_path=actual_md_meta.get("raw_path", ""),
            raw_fields=list(actual_md_meta.get("raw_fields", [])),
            extract_snippet=actual_md_meta.get("extract_snippet", ""),
        )
        lm = Limits(
            scope=actual_md_meta.get("scope", "A 股"),
            time_range=actual_md_meta.get("time_range", "2010-01-01 - present"),
            adjusted=actual_md_meta.get("adjusted", "不复权"),
            frequency=actual_md_meta.get("frequency", "1d"),
            known_limitations=list(actual_md_meta.get("known_limitations", [])),
        )
        alt = AlternativeRefs(
            same_type_diff_source=actual_md_meta.get("same_type_diff_source")
            or auto_alternatives_4_1(actual_name, matrix_root),
            same_source_other=actual_md_meta.get("same_source_other")
            or auto_alternatives_4_2(actual_name, matrix_root),
        )
        md = MatrixMd(
            matrix_name=actual_name,
            source_info=si,
            raw_usage=ru,
            limits=lm,
            alternatives=alt,
        )
        md.write(matrix_root)

    # ★ build 即登记: 构建成功自动 upsert 契约草稿 (配方持久化, 新 matrix 不再产生
    #   "建得出来、日更找不到配方" 的孤儿)。temp matrix (消费侧维护) 不登记;
    #   已有契约命中 (含 published 人工口径) 不重复登记; 失败不阻塞构建。
    if "temp_matrix" not in str(matrix_root):
        try:
            _auto_register_contract(
                matrix_names=[p.stem for p in parquet_paths],
                form=str(form),
                fields_spec=fields_spec,
                md_meta=md_meta,
                user=user,
            )
        except Exception as exc:  # noqa: BLE001
            import warnings as _w

            _w.warn(f"[raw_to_matrix] 契约自动登记失败 (不阻塞构建): {exc}", stacklevel=2)
    return parquet_paths


def _auto_register_contract(
    *,
    matrix_names: list[str],
    form: str,
    fields_spec: dict[str, Any],
    md_meta: dict[str, Any],
    user: str,
) -> None:
    """构建配方 → matrix_contract 草稿 (stage=draft, status=contract_candidate)。

    convert() 拿到的是调用方已加载的内存 DataFrame, raw 装载方式 (多文件 concat /
    行过滤) 不在视野内 — 因此登记的是**部分配方** (form / fields_spec / raw_path),
    诚实标 contract_candidate, 由巡检提示人工补全 build 节后转 auto_ready。
    """
    import re as _re

    from quant_core.state_index.registry_sync import find_contract_for_matrix, upsert_matrix_contract

    raw_path = str(md_meta.get("raw_path", ""))
    for name in matrix_names:
        if find_contract_for_matrix(name) is not None:
            continue  # 已有契约 (含人工 published) — 不造重复
        contract = {
            "id": f"auto_{name}",
            "status": "contract_candidate",
            "action": "matrix_rebuild",
            "matrix_class": str(md_meta.get("matrix_class", "raw_direct")),
            "matrix_regex": [f"^{_re.escape(name)}$"],
            "raw_path_regex": [f"^{_re.escape(raw_path)}$"] if raw_path else [],
            "build": {
                "form": form,
                "fields_spec": {k: v for k, v in fields_spec.items() if isinstance(v, (str, int, float, bool, list))},
                "raw_path": raw_path,
                "registered_by": user,
            },
            "notes": "build 即登记自动草稿: raw 装载方式需人工补全 build 节后转 auto_ready。",
        }
        upsert_matrix_contract(contract, stage="draft", shard="auto_registered.yaml")
