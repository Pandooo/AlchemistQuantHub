"""gateway 任务定义.

各任务以独立 .py 模块呈现, 通过 `python -m agent.gateway.tasks.<name>` 启动.
gateway scheduler 通过 subprocess 触发, 任务失败不会拖垮调度器主进程.
"""
