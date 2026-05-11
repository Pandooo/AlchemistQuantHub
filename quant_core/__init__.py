"""quant_core — 横向标准化收束工具

提供给所有纵向模块 (data/factor/strategy) 的统一标准:
- factor: BaseFactor 单一范式 + 算子公式库
- data: DataAdapter Protocol + adapter (raw → matrix) + field registry
- strategy: WeightFrame + NavFrame + StrategyBase + BacktestRunner (RQAlphaPlus 引擎)
- scorer: 资产打分器 (统计 + 线性/NN/树/组合)
- optimizer: portfolio_optimize (mv/risk_parity/te/cvxpy/index_enhancement)
- attribution: performance_attribute (Brinson BHB/BF + Barra)
- runtime: Runner ABC + cache_dir
- version: 数据飞轮版本管理

参见 quant_core/README.md + CLAUDE.md
"""

__version__ = "1.0.0a12"  # core_version, 与 quant_core/version/current.yaml 对齐
