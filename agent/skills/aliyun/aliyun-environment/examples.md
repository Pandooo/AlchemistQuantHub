# 环境使用示例

以下 Bash 命令在已核实身份的本人 CPU shell 中执行。仅请求说明/检查时，不执行创建或复制步骤。

## 只读确认路径与权限

```bash
hostname
id
u=$(id -un)
readlink -f /lakebase
stat -L -c '%a %U:%G %n' /lakebase /lakebase/public "/lakebase/$u" "/lakebase/$u/workspace" "/lakebase/$u/envs" "/lakebase/$u/submit" "/lakebase/$u/jobs"
cat /lakebase/public/docs/AGENT_GUIDE.md
cat /lakebase/public/docs/DAILY_STATUS.md
```

路径缺失或权限不符即报告，不自动创建标准顶层目录。需要进一步排障且现场已有工具时，可对本人受影响路径运行 `namei -l`/`getfacl`；不探查他人私有目录，不通过写文件来测试公共目录权限。

## 固定公共 release 后读取元数据

quant02 上 readlink -f 会返回 `/mnt/lakebase/public/releases/...`，先解析共享根再核对前缀，使用跨机兼容写法：

```bash
shared_root=$(readlink -f /lakebase)
release_dir=$(readlink -f "$shared_root/public/current")
case "$release_dir" in
    "$shared_root"/public/releases/*)
        cat "$release_dir/DATA_RELEASE.json"
        cat "$release_dir/matrix/gild_cn_eq_stock_quote_1d_close_price.md"
        ;;
    *) printf '%s\n' '公共 release 路径异常，停止消费' ;;
esac
```

记录这次固定目录，不在后续任务中重新解析 current 混用另一代快照。只读取清单列出的获批准文件；ExtFactor 链接需单独核对来源与日期。

## 获授权后创建一个新的本人实验目录

先人工确认 `id` 为本人、workspace 实际路径不经异常软链指向公共/他人空间，再执行：

```bash
u=$(id -un)
if [ "$(id -u)" -eq 0 ] || [ ! -d "/lakebase/$u/workspace" ] || [ ! -w "/lakebase/$u/workspace" ]; then
    printf '%s\n' '身份或工作区异常，停止'
else
    umask 077
    mkdir -m 700 "/lakebase/$u/workspace/example-experiment"
fi
```

不加 `-p`，已存在则检查后再决定，不覆盖历史文件。代码、结果和日志放这个本人目录；不要在 `/lakebase`、public、ops 或共享 GPU 底座装包。创建目录并不等于申请 GPU 或发布标准因子。

## GPU 仅查询队列

```bash
command -v aqh-gpu
aqh-gpu status
cat /lakebase/public/docs/GPU_QUEUE_GUIDE.md
```

只查询不占卡。实际 smoke/train/shell 需按 GPU skill 的权限、作业 YAML 和冒烟门禁执行。

## 请求示例

- “解释 workspace、envs、submit、jobs 的作用，只读取我的权限，不修改文件。”
- “核对公共快照能否满足研究日期；若不是最新，不要自动更新生产数据。”
- “我的旧子目录属于 root，帮我整理管理员需要核对的路径，不要递归改属主。”
