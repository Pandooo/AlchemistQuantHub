"""MatrixDataMod — rqalpha 扩展模块, 注入 MatrixDataSource.

调用方 (RQAlphaPlusRunner) 通过 rqalpha config 字符串引用本模块, 不直接 import:
    config["mod"]["matrix_data"] = {
        "lib": "quant_core.data.rqalpha_bridge.mod",
        "enabled": True,
        "matrix_root": "...",                  # 可空 → MatrixAdapter 默认
        "universe": [...],                      # 可空
        "stock_fields": {...},                  # 可空, 覆盖 default_mapping.yaml
        "index_fields": {...},                  # 可空
        "listed_date_mapping": {...},           # 可空
        "constraints": {...},                   # 可空, BacktestConstraints.to_dict()
    }
"""

from __future__ import annotations

from rqalpha.interface import AbstractMod

from quant_core.data.adapter.matrix_query import MatrixAdapter
from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints
from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource


class MatrixDataMod(AbstractMod):
    def start_up(self, env, mod_config) -> None:
        matrix_root = getattr(mod_config, "matrix_root", None)
        adapter = MatrixAdapter(matrix_root) if matrix_root else MatrixAdapter()
        constraints_raw = getattr(mod_config, "constraints", None)
        constraints = BacktestConstraints.from_dict(constraints_raw) if constraints_raw else None
        ds = MatrixDataSource(
            matrix_adapter=adapter,
            stock_fields=getattr(mod_config, "stock_fields", None),
            index_fields=getattr(mod_config, "index_fields", None),
            universe=getattr(mod_config, "universe", None),
            listed_date_mapping=getattr(mod_config, "listed_date_mapping", None),
            constraints=constraints,
        )
        env.set_data_source(ds)

    def tear_down(self, code, exception=None) -> None:  # noqa: ARG002
        return


def load_mod():
    """rqalpha 加载 mod 的约定入口."""
    return MatrixDataMod()
