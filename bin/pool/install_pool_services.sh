#!/usr/bin/env bash
# install_pool_services.sh — 池机 systemd 三件套安装 (lakebase-mount / aqh-scheduler / aqh-web)
#
# 用法 (池机 root):
#   bin/pool/install_pool_services.sh            # 安装/更新单元 + enable (不动现有挂载)
#   bin/pool/install_pool_services.sh --adopt-mount  # 额外: 停掉裸 nohup 挂载并交给 systemd 接管
#
# 前置:
#   /root/.lakebase.env  含 LAKEBASE_TOKEN=<挂载令牌> (0600)
#   /root/.aqh_web.env   可选, 含 AQH_WEB_HOST / AQH_WEB_PORT / AQH_SCHEDULE_TOKEN
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNITS=(lakebase-mount.service aqh-scheduler.service aqh-web.service)
ADOPT_MOUNT=0
if [ "${1:-}" = "--adopt-mount" ]; then
  ADOPT_MOUNT=1
elif [ -n "${1:-}" ]; then
  echo "✗ 未知参数: $1" >&2
  exit 2
fi

if [ ! -f /root/.lakebase.env ]; then
  echo "✗ 缺 /root/.lakebase.env (LAKEBASE_TOKEN=...) — 先创建 (chmod 600)" >&2
  exit 1
fi

# 必须在覆盖 unit / daemon-reload 之前停止旧 service，使 systemd 使用当前已加载
# unit 的 ExecStop（历史环境可能仍指向 /lakebasedata）。裸挂载不做宽泛 pkill；
# 由运维者定向退出后，本脚本只在两个候选根都已卸载时继续。
if [ "$ADOPT_MOUNT" -eq 1 ]; then
  if systemctl is-active --quiet lakebase-mount.service; then
    echo "→ 先按当前已加载 unit 停止 lakebase-mount.service"
    systemctl stop lakebase-mount.service
  fi
  for mount_path in /lakebasedata /lakebase; do
    if mountpoint -q "$mount_path"; then
      echo "✗ $mount_path 仍是挂载点；请先定向退出对应裸 client，拒绝 pkill 全部 Lakebase 进程" >&2
      exit 1
    fi
  done
fi

for unit in "${UNITS[@]}"; do
  install -m 644 "$HERE/$unit" "/etc/systemd/system/$unit"
  echo "✓ 安装 $unit"
done
systemctl daemon-reload
systemctl enable aqh-scheduler.service aqh-web.service lakebase-mount.service >/dev/null 2>&1
echo "✓ enable 完成"

if [ "$ADOPT_MOUNT" -eq 1 ]; then
  echo "→ 由 systemd 接管 /lakebase"
  systemctl start lakebase-mount.service
  sleep 5
  timeout 5 ls /lakebase >/dev/null && echo "✓ 挂载接管成功" || { echo "✗ 挂载探针失败" >&2; exit 1; }
fi

systemctl restart aqh-scheduler.service aqh-web.service
sleep 2
systemctl is-active lakebase-mount aqh-scheduler aqh-web | paste <(printf '%s\n' lakebase-mount aqh-scheduler aqh-web) -
echo "✓ 池侧服务就绪 (监控页: http://<AQH_WEB_HOST>:8000/schedule)"
