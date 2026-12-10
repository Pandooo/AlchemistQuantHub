#!/usr/bin/env bash
# 本机守护 (断点中继第 4 层): 每 INTERVAL 秒看云端调度状态文件 schedule_status.json 的更新时间 (r3)。
# - 作业退出码为 0 → 训练全部完成, 本脚本退出 0;
# - 作业退出码非 0 → 云端守护已重启 5 次仍失败, 本脚本退出 1 (等人看);
# - 没有退出码且状态文件超过 STALE 秒没更新 (作业被杀, 如 Pod 重启) → 进 Pod 重新 launch run_r3.sh。
# 用法 (本机 AQH 根目录, 后台运行; 每个 Pod 一个守护, 各用各的会话与状态文件):
#   bash factor/panyue/prism_vq_research/rounds/r3/deployment/watch_r3.sh <launch 作业名> --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 1
#   POD=nffund-pod-1 SESSION=gpu1 STATUS_NAME=schedule_status_pod1.json bash .../watch_r3.sh prism-r3-pod1 \
#       --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 1 --reverse --status schedule_status_pod1.json
set -uo pipefail

B=agent/skills/compute/aliyuncs/scripts/bastion.py
PY=.venv/bin/python3
JOB=${1:?launch 作业名}
shift
POD=${POD:-nffund-pod-0}
SESSION=${SESSION:-gpu}
STATUS_NAME=${STATUS_NAME:-schedule_status.json}
INTERVAL=${INTERVAL:-600}
STALE=${STALE:-1200}
REMOTE=/lakebase/panyue/aqh
STATUS=$REMOTE/factor/panyue/prism_vq_research/rounds/r3/$STATUS_NAME
RUN="cd $REMOTE && HOME=/tmp setpriv --reuid=1002 --regid=1002 --clear-groups bash factor/panyue/prism_vq_research/rounds/r3/deployment/run_r3.sh $*"

probe() {
  $PY $B run --session $SESSION "e=$REMOTE/logs/jobs/$JOB/run.exitcode; if [ -f \$e ]; then echo ST=EXIT_\$(cat \$e); elif [ -f $STATUS ]; then echo ST=AGE_\$(( \$(date +%s) - \$(stat -c %Y $STATUS) )); else echo ST=NOSTATUS; fi; echo HOST=\$(hostname)" --timeout 90 2>/dev/null | grep -E '^(ST|HOST)='
}

relaunch() {
  local host
  host=$($PY $B run --session $SESSION 'hostname' --timeout 60 2>/dev/null | grep -E '^nffund-pod|^quant' | tail -1)
  if [[ "$host" != "$POD" ]]; then
    $PY $B gpu --session $SESSION --pod "$POD" >/dev/null 2>&1 || { echo "[watch] 进不了 Pod $POD"; return 1; }
  fi
  JOB="prism-r3-${POD##*-}-$(date +%m%d%H%M)"
  $PY $B launch --session $SESSION --job "$JOB" "$RUN" | head -1
  echo "[watch] $(date '+%F %T') 已重新拉起, 新作业 $JOB"
}

while true; do
  out=$(probe)
  st=$(echo "$out" | grep '^ST=' | cut -d= -f2)
  echo "[watch] $(date '+%F %T') $POD job=$JOB $st"
  case "$st" in
    EXIT_0) echo "[watch] 训练全部完成"; exit 0 ;;
    EXIT_*) echo "[watch] 作业失败退出 ($st), 需要人看"; exit 1 ;;
    AGE_*)
      age=${st#AGE_}
      if (( age > STALE )); then echo "[watch] 状态文件 ${age}s 未更新, 判定作业已停"; relaunch; fi ;;
    *) echo "[watch] 读不到状态 (会话可能断开, 下一轮再看)" ;;
  esac
  sleep "$INTERVAL"
done
