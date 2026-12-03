# 风格数据源 (style)

## 用途

平台**自算**的风格类数据: 风格得分与风格指数。与外部供应商源不同, 这里的"数据源"是已定版的
研究结论 —— 研究定版后, 把确定性计算抽成独立管线, 落 `.data/raw/style/<数据集>/`, 再经
`matrix/style/` 的 BaseMatrix 类转成 matrix 供其他研究消费。

## 子目录

| 数据集 | 内容 | raw 落点 | 定版来源 |
|---|---|---|---|
| [macro_style/](macro_style/README.md) | 六风格 (低波红利 / 小微 / 价值 / 成长 / 国家 / 大市值) 的月末得分、风格指数日收益 (不扣费 / 扣费)、每期成分与权重 | `.data/raw/style/macro_style/{score,index_ret,constituent}/` | `strategy/panyue/tool/style_index_monitor` SPEC 1.11.0 |

## 纪律

- 管线代码**只依赖 `quant_core`、第三方包与本目录自身**; 禁止 import `strategy/`、`factor/<author>/`、`ops/`,
  禁止读研究目录的任何文件 —— 研究可以归档、删除, 管线照常运行。
- 输入只能是 matrix (经 `quant_core.matrix.MatrixAdapter`) 与标准因子得分 (经 `quant_core.runtime.paths` 解析路径)。
- 定版口径的常量集中在各数据集的 `constants.py`, 逐条注明研究 SPEC 节号; 改口径 = 改风格定义, 须先改研究 SPEC 并经用户裁定。
- 与研究产物的逐位对账脚本放根目录 `tests/` (不入 git)。
