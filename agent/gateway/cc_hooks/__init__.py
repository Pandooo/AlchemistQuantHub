"""Claude Code Hooks — CC 原生事件触发脚本层。

通过 .claude/settings.local.json 配置 PreToolUse / PostToolUse / Stop 事件,
CC 进程在对应生命周期触发本目录下的脚本, 写入 .state/ 状态文件供 gateway daemon 消费。
"""
