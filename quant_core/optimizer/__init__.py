"""quant_core.optimizer — 组合优化 (★ v5.1 广义化, 借鉴米筐 RQOptimizer 接口)

主入口: portfolio_optimize (路由到具体引擎)
具体引擎:
- mv_optimizer: 均值方差
- risk_parity_optimizer: 风险平价
- tracking_error_optimizer: 跟踪误差最小化
- cvxpy_general: AAQ 风格通用 cvxpy
- index_enhancement: 米筐风格指数增强
"""
from quant_core.optimizer.core import portfolio_optimize
__all__ = ["portfolio_optimize"]
