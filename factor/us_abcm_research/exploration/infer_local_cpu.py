#!/usr/bin/env python3
"""本地 CPU 推理驱动 —— 带一处**显式记录的偏差**: 放行 pack_sha256 身份门。

## 为什么需要这个驱动

`train_r1.py` 的 `_validate_checkpoint` 是 fail-closed 门, 要求 serving 用的 pack
与训练时那份逐位相同 (identity 元组含 `pack_sha256`)。而训练在 featurize 的
x86_64 Linux 上完成, 本地是 macOS ARM —— KNN 相关矩阵、scaler、标签这些大规模
归约的求和顺序随 BLAS 实现而变, 因此本地重建的 pack **不可能**逐位等同:

    训练时 pack_sha256  c24101c23e96d0d64ea1e8ac5cedddfdec3830454996b6d6b06514198ccb5e7f
    本地重建            cdfc564f72973d001c05ba6822b70cbd7b09411bdccc2dbf09a8a4bcc4e7b433

**已排除"数据变了"这一可能**: pack 依赖的 9 个 matrix 在远端建 pack 之后无任何
文件被修改; 期间唯一重建过的 `fmp_us_acs_mkt_cap_mdl_1d_market_cap` 不在 pack 内
(pack keys 无 `market_cap`, 因基线 `HEAD_ABLATION_ID=None` 不启用市值早停实验)。
形状、universe 审计、三个文件的 `code_sha256` 也全部一致 —— 只有浮点内容有差。

## 偏差的确切范围 (用户 2026-09-04 裁定"本地绕过 identity 门")

- **只覆盖内存中 pack 的 `pack_sha256` 标签值**, 使 identity 元组可比;
  pack 磁盘内容不动, `load_pack()` 自身的内容自校验 (`_validate_pack`) 先照常通过。
- identity 元组的**其余每一项仍严格比对** (schema_version / path / variant /
  model_year / seed / alpha_count / risk_count / code_sha256)。
- `train_r1.py` **不被修改** —— 该门对其他调用方保持原样。

## 未验证的影响

浮点差异经 scaler 与 GRU 传播后对 alpha_pred 的影响大概可忽略, 但**没有验证**:
要验证就得有原 pack, 而原 pack 在已释放实例的 /work 上。因此凡使用本驱动产出的
score 做的下游结论, 都应带此声明。

用法:
    python infer_local_cpu.py --years 2020-2026 [--device cpu]
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path

EXPECTED_TRAIN_PACK_SHA = (
    "c24101c23e96d0d64ea1e8ac5cedddfdec3830454996b6d6b06514198ccb5e7f"
)
MODULE_PATH = Path(__file__).with_name("train_r1.py")


def load_trainer():
    spec = importlib.util.spec_from_file_location("aqh_train_r1", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["aqh_train_r1"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--years", default="2020-2026")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--path", default="weekly")
    ap.add_argument("--round", dest="round_name", default="r3")
    args = ap.parse_args()

    os.environ.setdefault("AQH_US_ABCM_ALLOW_TRAINING", "1")
    m = load_trainer()

    original_load_pack = m.load_pack

    def load_pack_with_training_sha():
        pack = original_load_pack()          # 内容自校验照常执行
        local = pack["pack_sha256"]
        if local != EXPECTED_TRAIN_PACK_SHA:
            print(
                "[偏差] 放行 pack_sha256 身份门 (仅此一项):\n"
                f"        本地重建 {local}\n"
                f"        训练时   {EXPECTED_TRAIN_PACK_SHA}\n"
                "        原因: 跨架构浮点 (macOS ARM vs x86_64 Linux); 依赖 matrix 未变。\n"
                "        identity 其余各项仍严格比对。详见本文件 docstring。",
                flush=True,
            )
            pack["pack_sha256"] = EXPECTED_TRAIN_PACK_SHA
        return pack

    m.load_pack = load_pack_with_training_sha

    ns = argparse.Namespace(
        years=args.years, device=args.device,
        path=args.path, round_name=args.round_name, ablation=None,
    )
    t0 = time.time()
    rc = m.cmd_infer(ns)
    print(f"\ninfer 完成 rc={rc}  耗时 {time.time() - t0:.1f}s")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
