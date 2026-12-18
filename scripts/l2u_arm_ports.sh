#!/usr/bin/env bash
printf '=== 主机 %s | %s ===\n' "$(hostname)" "$(date -Is)"
echo '=== USB 设备和串口 ==='
command -v lsusb >/dev/null && lsusb
shopt -s nullglob
ports=(/dev/ttyACM* /dev/ttyUSB*)
(("${#ports[@]}")) || echo '未发现 USB 串口'
for p in "${ports[@]}"; do
  printf '\n%s -> %s\n' "$p" "$(readlink -f "/sys/class/tty/${p##*/}/device")"
  udevadm info -q property -n "$p" | grep -E '^(ID_MODEL|ID_USB_DRIVER|ID_USB_INTERFACE_NUM|ID_PATH)='
done

echo '=== ROS 关节反馈（每个话题最多等 6 秒）==='
[[ ! -r /opt/runtime/env.bash ]] || source /opt/runtime/env.bash
command -v ros2 >/dev/null || { echo '当前终端无 ROS，只完成了 USB 检查。'; exit; }
topics=$(timeout 12 ros2 topic list -t) || { echo '无法取得 ROS 话题列表'; exit 1; }
found=0
while read -r topic type; do
  [[ $type == '[sensor_msgs/msg/JointState]' ]] || continue
  found=1; echo "话题：$topic"
  if sample=$(timeout 6 ros2 topic echo "$topic" sensor_msgs/msg/JointState --once --qos-reliability best_effort </dev/null); then
    printf '%s\n' "$sample" | sed '/^velocity:/,$d'
  else
    echo '未取得样本；此话题不能用来判断 J1。'
  fi
done <<< "$topics"
((found)) || echo '没有发现标准 JointState 话题。'
