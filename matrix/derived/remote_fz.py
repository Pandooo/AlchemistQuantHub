"""remote_factor 池 fz (方正证券) score matrix — 存量收束迁移 (class-base)。

迁移源 (逻辑真搬, 不 import 原脚本): ``data/pipeline/sources/remote_factor/fetcher.py``
``build_matrix()`` — raw score 宽表 (index=date str, columns=stock) 直转
``MultiIndex(ann_date, biz_date)`` 双 index (ann==biz), 值/列零改动。

★ 5 文件同构 (remote_gf / remote_zxjt / remote_hy / remote_df / remote_fz):
``_RemoteScoreBase`` 每文件自带同一份 (MatrixClassRegistry 逐文件独立动态 load,
跨文件 import 兄弟模块不可靠) — 改动基类须同步其余 4 份。

★ build() 直读 raw parquet 而非 ``ctx.load_raw``: remote raw 为宽表 (index=date),
load_raw 的长表装载链路末尾 ``reset_index(drop=True)`` 会丢失日期索引; 直读口径
与旧 fetcher.build_matrix 逐字节 parity。

raw 水位由 ``remote_factor.refresh_standard_seeds`` 维护 (增量拉取远端库 → raw);
本类只做本地 raw → matrix 直转, 不做远程 fetch。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency


class _RemoteScoreBase(BaseMatrix):
    """远端因子池 score 直转基类 (下划线开头 → 不被 registry 发现; 5 文件同构, 改一处须同步)。"""

    source = "remote_factor"
    author = "panyue"
    transform_desc = (
        "raw score 宽表 (index=date str, columns=stock) 直转双 index: "
        "index astype(str) → MultiIndex(ann_date=biz_date=date); 值/列零改动"
    )
    derivation = (
        "matrix = raw score.parquet (date × stock 宽表) 原值直转; "
        "ann_date == biz_date == date (第三方预计算因子, 无公告延迟); 无缩放/过滤/重排"
    )
    scope = "A 股 (远端因子池覆盖范围, 各因子起止日期不一)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "远端因子池 raw score 直转; raw 水位由 remote_factor.refresh_standard_seeds 维护 (本类不做远程 fetch)",
        "第三方预计算因子值 (third_party_score), ann_date == biz_date (无公告延迟)",
        "股票代码为远端原生 Wind 格式 (XXXXXX.SZ/SH), 直转不重规范化",
    )

    _BROKERS = ("gf", "zxjt", "hy", "df", "fz")
    _BROKER_CN = {  # noqa: RUF012 — 类级只读常量
        "gf": "广发证券",
        "zxjt": "中信建投",
        "hy": "华源证券",
        "df": "东方证券",
        "fz": "方正证券",
    }
    _broker: str = ""
    _factor: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        broker, _, factor = cls.matrix_name.removeprefix("remote_").partition("_")
        if broker not in cls._BROKERS or not factor:
            raise ValueError(
                f"{cls.__name__}.matrix_name 不符合 remote_<broker>_<factor> 规约: {cls.matrix_name!r}"
            )
        cls._broker, cls._factor = broker, factor
        cls.matrix_source = (
            f"remote_factor.{broker} ({cls._BROKER_CN[broker]} 远端因子池) - {factor} (第三方预计算 score)"
        )
        cls.dependencies = (
            MatrixDependency(
                ref=f".data/raw/remote_factor/{broker}/{factor}",
                ref_type="raw",
                fields=("<stock_code>",),  # 宽表: 列名=股票 Wind 代码, 值=因子 score
            ),
        )

    def build(self, ctx):
        raw_path = (
            ctx.project_root / ".data" / "raw" / "remote_factor" / self._broker / self._factor / "score.parquet"
        )
        if not raw_path.exists():
            raise FileNotFoundError(
                f"raw 不存在: {raw_path} (先跑 remote_factor fetch_to_raw / refresh_standard_seeds)"
            )
        wide = pd.read_parquet(raw_path)
        # raw 的 index 是 YYYYMMDD 字符串; PIT 契约要求 ann_date/biz_date 为 datetime64,
        # 直接拿字符串建 MultiIndex 会被 pit_contract 拒 (2026-09-16 修: 契约加严后这批类
        # 全部无法重建, 只因存量 matrix 是加严前落的才一直没暴露)。
        idx = pd.to_datetime(wide.index.astype(str), format="%Y%m%d", errors="coerce")
        if idx.isna().any():                      # 非 YYYYMMDD 的 broker 退回通用解析
            idx = pd.to_datetime(wide.index.astype(str))
        wide.index = pd.MultiIndex.from_arrays([idx, idx], names=["ann_date", "biz_date"])
        return wide


class RemoteFzFactor1(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1"


class RemoteFzFactor10(_RemoteScoreBase):
    matrix_name = "remote_fz_factor10"


class RemoteFzFactor1001(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1001"


class RemoteFzFactor1002(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1002"


class RemoteFzFactor1003(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1003"


class RemoteFzFactor101(_RemoteScoreBase):
    matrix_name = "remote_fz_factor101"


class RemoteFzFactor102(_RemoteScoreBase):
    matrix_name = "remote_fz_factor102"


class RemoteFzFactor11(_RemoteScoreBase):
    matrix_name = "remote_fz_factor11"


class RemoteFzFactor1101(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1101"


class RemoteFzFactor1201(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1201"


class RemoteFzFactor1202(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1202"


class RemoteFzFactor1301(_RemoteScoreBase):
    matrix_name = "remote_fz_factor1301"


class RemoteFzFactor14(_RemoteScoreBase):
    matrix_name = "remote_fz_factor14"


class RemoteFzFactor16(_RemoteScoreBase):
    matrix_name = "remote_fz_factor16"


class RemoteFzFactor18(_RemoteScoreBase):
    matrix_name = "remote_fz_factor18"


class RemoteFzFactor19(_RemoteScoreBase):
    matrix_name = "remote_fz_factor19"


class RemoteFzFactor2(_RemoteScoreBase):
    matrix_name = "remote_fz_factor2"


class RemoteFzFactor201(_RemoteScoreBase):
    matrix_name = "remote_fz_factor201"


class RemoteFzFactor202(_RemoteScoreBase):
    matrix_name = "remote_fz_factor202"


class RemoteFzFactor3(_RemoteScoreBase):
    matrix_name = "remote_fz_factor3"


class RemoteFzFactor301(_RemoteScoreBase):
    matrix_name = "remote_fz_factor301"


class RemoteFzFactor4(_RemoteScoreBase):
    matrix_name = "remote_fz_factor4"


class RemoteFzFactor401(_RemoteScoreBase):
    matrix_name = "remote_fz_factor401"


class RemoteFzFactor402(_RemoteScoreBase):
    matrix_name = "remote_fz_factor402"


class RemoteFzFactor403(_RemoteScoreBase):
    matrix_name = "remote_fz_factor403"


class RemoteFzFactor404(_RemoteScoreBase):
    matrix_name = "remote_fz_factor404"


class RemoteFzFactor405(_RemoteScoreBase):
    matrix_name = "remote_fz_factor405"


class RemoteFzFactor406(_RemoteScoreBase):
    matrix_name = "remote_fz_factor406"


class RemoteFzFactor5(_RemoteScoreBase):
    matrix_name = "remote_fz_factor5"


class RemoteFzFactor501(_RemoteScoreBase):
    matrix_name = "remote_fz_factor501"


class RemoteFzFactor502(_RemoteScoreBase):
    matrix_name = "remote_fz_factor502"


class RemoteFzFactor503(_RemoteScoreBase):
    matrix_name = "remote_fz_factor503"


class RemoteFzFactor504(_RemoteScoreBase):
    matrix_name = "remote_fz_factor504"


class RemoteFzFactor6(_RemoteScoreBase):
    matrix_name = "remote_fz_factor6"


class RemoteFzFactor601(_RemoteScoreBase):
    matrix_name = "remote_fz_factor601"


class RemoteFzFactor602(_RemoteScoreBase):
    matrix_name = "remote_fz_factor602"


class RemoteFzFactor603(_RemoteScoreBase):
    matrix_name = "remote_fz_factor603"


class RemoteFzFactor8(_RemoteScoreBase):
    matrix_name = "remote_fz_factor8"


class RemoteFzFactor801(_RemoteScoreBase):
    matrix_name = "remote_fz_factor801"


class RemoteFzFactor9(_RemoteScoreBase):
    matrix_name = "remote_fz_factor9"


class RemoteFzFactor901(_RemoteScoreBase):
    matrix_name = "remote_fz_factor901"


class RemoteFzFactor902(_RemoteScoreBase):
    matrix_name = "remote_fz_factor902"
