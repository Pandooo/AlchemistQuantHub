"""execute_factor — 因子统一执行入口

支持两种因子风格:
- DAG (quant_core.factor.core.Factor / OpNode / ScalarNode)
- BaseFactor (quant_core.factor.legacy.BaseFactor 子类)

数据访问统一走 MatrixAdapter (quant_core.data.adapter.matrix_query); 单测时可注入 data_loader 直接给 DataFrame。
emit RunRecord(runner='execute_factor', lineage={...})。
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable

import pandas as pd

from quant_core.factor.cache import ReplayCache
from quant_core.factor.core import EvalContext, Node, serialize
from quant_core.factor.legacy import BaseFactor
from quant_core.runtime import RunRecord, TaskState


def _default_data_loader() -> Callable[[str], pd.DataFrame]:
    """默认从 quant_core.data.adapter.MatrixAdapter 取数; 单测可注入自定义 loader。"""
    try:
        from quant_core.data.adapter.matrix_query import MatrixAdapter

        adapter = MatrixAdapter()

        def loader(field_name: str) -> pd.DataFrame:
            return adapter.get_matrix(field_name)

        return loader
    except Exception:  # noqa: BLE001
        # MatrixAdapter 未就绪时, 返回报错的 loader (单测应注入 data_loader)
        def loader(field_name: str) -> pd.DataFrame:
            raise RuntimeError(
                "MatrixAdapter 未就绪, 请通过 execute_factor(..., data_loader=lambda f: df) 注入"
            )

        return loader


def _hash_inputs(payload: dict[str, Any]) -> str:
    import json

    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def execute_factor(
    factor: Node | type[BaseFactor],
    ids: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    *,
    universe: Any = None,
    cache: bool = True,
    data_loader: Callable[[str], pd.DataFrame] | None = None,
    record_root: str = ".platform",
    emit_record: bool = True,
) -> pd.DataFrame:
    """执行因子, 返回 date × symbol DataFrame。

    Args:
        factor: Factor DAG (Node 实例) 或 BaseFactor 子类
        ids: 资产列表 (None = 全部, 由 data_loader 决定)
        start / end: 期间 (含)
        universe: 股票池 (M1.2 接入 Universe), 与 ids 二选一
        cache: 是否启用 ReplayCache
        data_loader: 自定义数据加载器 (单测用); 默认走 MatrixAdapter
        record_root: RunRecord 落地目录
        emit_record: 是否落地 RunRecord
    """
    loader = data_loader or _default_data_loader()
    record = RunRecord(
        runner="execute_factor",
        version="1.0.0",
        core_version="1.0.0a0",
        inputs_hash="",
        outputs_path="",
        status=TaskState.RUNNING,
    )

    if isinstance(factor, type) and issubclass(factor, BaseFactor):
        return _execute_basefactor(factor, ids, start, end, loader, record, record_root, emit_record)
    if isinstance(factor, Node):
        return _execute_dag(factor, ids, start, end, loader, cache, record, record_root, emit_record)
    raise TypeError(
        f"factor 必须是 Factor DAG (Node) 或 BaseFactor 子类, 收到 {type(factor).__name__}"
    )


def _execute_dag(
    root: Node,
    ids: list[str] | None,
    start: str | None,
    end: str | None,
    loader: Callable[[str], pd.DataFrame],
    cache: bool,
    record: RunRecord,
    record_root: str,
    emit_record: bool,
) -> pd.DataFrame:
    record.inputs_hash = _hash_inputs(
        {
            "factor_dag": root.to_dict(),
            "ids": list(ids) if ids else None,
            "start": start,
            "end": end,
        }
    )
    record.lineage["data_sources"] = sorted(_collect_field_names(root))

    try:
        ctx = EvalContext(data_loader=loader, ids=ids, start=start, end=end)
        result = root.evaluate(ctx)
        if not isinstance(result, pd.DataFrame):
            result = pd.DataFrame(result)
        record.status = TaskState.SUCCEEDED
        record.outputs_path = f"_inmemory:{root.key()}"
        return result
    except Exception as exc:  # noqa: BLE001
        record.status = TaskState.FAILED
        record.error_message = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if emit_record:
            try:
                record.write(record_root)
            except Exception:  # noqa: BLE001
                pass


def _execute_basefactor(
    factor_cls: type[BaseFactor],
    ids: list[str] | None,
    start: str | None,
    end: str | None,
    loader: Callable[[str], pd.DataFrame],
    record: RunRecord,
    record_root: str,
    emit_record: bool,
) -> pd.DataFrame:
    definition = factor_cls.definition()
    fields = sorted({dep.field for dep in definition.dependencies})
    record.inputs_hash = _hash_inputs(
        {
            "factor_code": factor_cls.factor_code or factor_cls.__name__,
            "fields": fields,
            "ids": list(ids) if ids else None,
            "start": start,
            "end": end,
        }
    )
    record.lineage["data_sources"] = fields

    try:
        # 加载所有依赖字段, 切片到 [start, end] + ids
        data: dict[str, pd.DataFrame] = {}
        for field_name in fields:
            df = loader(field_name)
            if ids:
                df = df.reindex(columns=ids)
            if start:
                df = df.loc[df.index >= start]
            if end:
                df = df.loc[df.index <= end]
            data[field_name] = df

        # 调 calc; 用户期望: data 是 dict[field -> DataFrame]
        instance = factor_cls()
        result = instance.calc(data)
        if not isinstance(result, pd.DataFrame):
            # 单期 calc 返回 Series 时, 升为单行 DataFrame
            if isinstance(result, pd.Series):
                result = result.to_frame().T
            else:
                raise TypeError(
                    f"BaseFactor.calc 必须返回 DataFrame 或 Series, 收到 {type(result).__name__}"
                )
        record.status = TaskState.SUCCEEDED
        record.outputs_path = f"_inmemory:{factor_cls.factor_code or factor_cls.__name__}"
        return result
    except Exception as exc:  # noqa: BLE001
        record.status = TaskState.FAILED
        record.error_message = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if emit_record:
            try:
                record.write(record_root)
            except Exception:  # noqa: BLE001
                pass


def _collect_field_names(node: Node) -> set[str]:
    """递归收集 DAG 中所有 Factor (字段引用) 节点的名字。"""
    from quant_core.factor.core import Factor as FieldNode

    found: set[str] = set()
    stack: list[Node] = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, FieldNode):
            found.add(current.field_name)
        stack.extend(current.dependencies())
    return found
