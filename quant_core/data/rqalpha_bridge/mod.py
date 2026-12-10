"""MatrixDataMod — rqalpha 扩展模块, 注入 MatrixDataSource.

调用方 (RQAlphaPlusRunner) 通过 rqalpha config 字符串引用本模块, 不直接 import:
    config["mod"]["matrix_data"] = {
        "lib": "quant_core.data.rqalpha_bridge.mod",
        "enabled": True,
        "matrix_root": "...",                  # 可空 → MatrixAdapter 默认
        "matrix_preload": {                     # 可空 → ordinary matrix store
            "root": "/dev/shm/aqh-matrix-...",
            "identity": {...},
            "frame_source_identities": {...},
            "frame_semantics": {...},
        },
        "universe": [...],                      # 可空
        "stock_fields": {...},                  # 可空, 覆盖 default_mapping.yaml
        "index_fields": {...},                  # 可空
        "listed_date_mapping": {...},           # 可空
        "constraints": {...},                   # 可空, BacktestConstraints.to_dict()
        "structured_bar_cache_size": 8192,      # 可空, ordinary-disk per-DataSource LRU
    }
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rqalpha.interface import AbstractMod

from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints
from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource
from quant_core.matrix import MatrixAdapter, MatrixPreloadBundle


def _plain_config(value: Any) -> Any:
    """Convert rqalpha's attribute config wrappers into plain containers."""
    if isinstance(value, Mapping) or hasattr(value, "items"):
        return {str(key): _plain_config(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_config(item) for item in value]
    return value


class MatrixDataMod(AbstractMod):
    def start_up(self, env, mod_config) -> None:
        matrix_root = getattr(mod_config, "matrix_root", None)
        preload_raw = getattr(mod_config, "matrix_preload", None)
        preload = _plain_config(preload_raw) if preload_raw else None
        bundle = None
        adapter = None
        try:
            if preload:
                required = {"root", "identity", "frame_semantics"}
                missing = required - set(preload)
                if missing:
                    raise ValueError(f"matrix_preload 缺字段: {sorted(missing)}")
                source_identities = preload.get("frame_source_identities")
                legacy_source_identities = preload.get("frame_identities")
                if source_identities is None and legacy_source_identities is None:
                    raise ValueError(
                        "matrix_preload 缺字段: ['frame_source_identities']"
                    )
                bundle = MatrixPreloadBundle.attach(
                    preload["root"],
                    expected_identity=preload["identity"],
                    expected_frame_source_identities=source_identities,
                    expected_frame_semantics=preload["frame_semantics"],
                    expected_frame_identities=legacy_source_identities,
                    verify_hashes=bool(preload.get("verify_hashes", False)),
                )
            adapter = MatrixAdapter(
                matrix_root or ".data/matrix",
                code_style="ricequant",
                preload_bundle=bundle,
                strict_preload=bundle is not None,
            )
            constraints_raw = getattr(mod_config, "constraints", None)
            constraints = (
                BacktestConstraints.from_dict(constraints_raw)
                if constraints_raw
                else None
            )
            structured_bar_cache_size = getattr(
                mod_config,
                "structured_bar_cache_size",
                None,
            )
            data_source_options = {}
            if structured_bar_cache_size is not None:
                data_source_options["structured_bar_cache_size"] = (
                    structured_bar_cache_size
                )
            ds = MatrixDataSource(
                matrix_adapter=adapter,
                stock_fields=getattr(mod_config, "stock_fields", None),
                index_fields=getattr(mod_config, "index_fields", None),
                universe=getattr(mod_config, "universe", None),
                listed_date_mapping=getattr(mod_config, "listed_date_mapping", None),
                constraints=constraints,
                **data_source_options,
            )
            env.set_data_source(ds)
        except BaseException:
            if adapter is not None:
                adapter.close()
            elif bundle is not None:
                bundle.close()
            raise
        self._data_source = ds

    def tear_down(self, code, exception=None) -> None:  # noqa: ARG002
        data_source = getattr(self, "_data_source", None)
        if data_source is not None:
            data_source.adapter.close()


def load_mod():
    """rqalpha 加载 mod 的约定入口."""
    return MatrixDataMod()
