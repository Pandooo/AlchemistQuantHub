"""AQH — 研究员工作区 CLI 顶层包 (`python -m AQH` 与 `bin/aqh` 同一实现)。

命令面 (治理方案 §5.3):
    aqh init [--user NAME --cloud-root PATH --profile P -y ...]   初始化工作区 (10 步状态机, AQH/init/)
    aqh doctor                                环境自检
    aqh data pull [--core|--matrix N...|--standard|--registry|--raw DS...]   数据池 → 本地镜像同步
    aqh data push-registry                    上收我的 matrix 注册分片 (回放契约)
    aqh smoke                                 冒烟 (读 matrix → demo 因子 → IC)
    aqh plugin list|install NAME|publish PATH 插件市场操作
    aqh submit factor|strategy PATH           产物投稿 (P2 准入门启用前为占位)
    aqh upgrade                               升级托管区 (git pull dist)

设计约束: 仅标准库 + (venv 内) yaml; init 阶段无 venv 时只做文本替换。
包结构: cli (argparse 组装 + dispatch) / workspace (共享底座) / commands/* (子命令实现)。
"""

__version__ = "2.1.0"  # 临时基线, release 时 bump
