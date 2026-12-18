#!/usr/bin/env bash
# Run in the RK3588 terminal: bash l2u_join_nradio.sh [--scan-only] [SSID]
set +x
set -euo pipefail
export LC_ALL=C
umask 077

die() { printf '%s\n' "$*" >&2; exit 1; }
scan_only=0
if [[ ${1:-} == --scan-only ]]; then scan_only=1; shift; fi
(( $# <= 1 )) || die '用法：bash l2u_join_nradio.sh [--scan-only] [SSID]'
ssid=${1-'@NRadio-494C'}
# iw displays some bytes as escapes. Accept unambiguous printable names only.
[[ -n $ssid && ${#ssid} -le 32 && $ssid != *[![:print:]]* && $ssid != *\\* &&
   $ssid != ' '* && $ssid != *' ' ]] || die '此脚本适用于 1–32 字节、无反斜杠及首尾空格的可打印 ASCII 网络名。'
for cmd in iw ip timeout sudo; do
    command -v "$cmd" >/dev/null || die "缺少 $cmd；请在机器狗 RK3588 的 Linux 终端运行。"
done
sudo -v
sudo iw dev wlan0 info >/dev/null || die '无法读取 wlan0；请确认在 RK3588 上运行。'

linked() {
    local link
    link=$(sudo iw dev wlan0 link) || return 1
    [[ $link == 'Connected to '* && $(sed -n 's/^[[:blank:]]*SSID: //p' <<<"$link") == "$ssid" ]]
}
report() {
    local i addresses
    for ((i=0; i<20; i++)); do
        if linked; then
            addresses=$(ip -o -4 addr show dev wlan0 scope global |
                awk '$3=="inet" && $4 !~ /^169\.254\./ && $0 !~ / (tentative|dadfailed|deprecated)( |$)/ {sub(/\/.*/, "", $4); print $4}')
            if [[ -n $addresses ]]; then
                printf '已连接 %s；wlan0 当前 IPv4：%s\n' "$ssid" "$addresses"; return 0
            fi
        fi
        sleep 2
    done
    if linked; then die '已关联目标热点，但 wlan0 没有可用的 IPv4。请核对路由器 DHCP 和机器狗的 STA 地址设置。'; fi
    die '未确认 wlan0 已连到目标热点。请保留上面的厂商错误码。'
}
if (( !scan_only )) && linked; then report; exit 0; fi

work=$(mktemp -d)
trap 'rm -f -- "$work/scan" "$work/error" "$work/psk"; rmdir -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
found=; completed=0; others=0
for attempt in 1 2 3; do
    printf '扫描 %s（%s/3）…\n' "$ssid" "$attempt"
    if sudo timeout 25 iw dev wlan0 scan >"$work/scan" 2>"$work/error"; then
        completed=$((completed + 1))
        count=$(awk '/^BSS /{n++} END{print n+0}' "$work/scan")
        if (( count > others )); then others=$count; fi
        found=$(TARGET_SSID="$ssid" awk '
            function record() {
                if (name == ("#" ENVIRON["TARGET_SSID"]) && freq &&
                    (!best || signal > strongest)) {best=freq; strongest=signal}
            }
            /^BSS / {record(); name=""; freq=0; signal=-999; next}
            $1=="freq:" && $2 ~ /^[0-9]+([.][0-9]+)?$/ {freq=int($2)}
            $1=="signal:" {signal=$2+0}
            /^[[:blank:]]*SSID: / {sub(/^[[:blank:]]*SSID: /,""); name=("#" $0)}
            END {record(); if (best) print best}' "$work/scan")
        if [[ -n $found ]]; then break; fi
        printf '本轮扫描完成，看到 %s 个接入点，没有匹配此名称。\n' "$count"
    else
        rc=$?
        if grep -Eiq 'resource busy|\(-16\)' "$work/error"; then
            echo 'wlan0 正忙，本轮没有有效扫描结果。'
        elif (( rc == 124 )); then
            echo '本轮扫描超时，没有有效扫描结果。'
        else
            cat "$work/error" >&2; die "扫描失败（退出码 $rc）；未切换网络。"
        fi
    fi
    if (( attempt < 3 )); then sleep "$((attempt * 4))"; fi
done
if [[ -z $found ]]; then
    if (( !completed )); then die '扫描均忙或超时，无法判断热点是否可见。退出其他配网页面，稍后再试。'; fi
    if (( !others )); then die '完成的扫描里一个接入点也没看到。请把路由器放近，用手机对照 Wi-Fi 列表。'; fi
    die "能看到其他接入点，但没看到 $ssid。请用手机核对实际广播名、大小写及开头的 @，确认路由器开启 SSID 广播。"
fi
printf '已发现：%s，频率 %s MHz。\n' "$ssid" "$found"
if (( scan_only )); then exit 0; fi
command -v robot-wifi-cli >/dev/null || die '缺少厂商 robot-wifi-cli，未连接。'
if [[ -n ${SSH_CONNECTION:-} ]]; then
    peer=${SSH_CONNECTION%% *}
    route=$(ip route get "$peer") || die '无法确认 SSH 的返回路径。请在本机终端或有线连接上运行。'
    if [[ $route =~ [[:space:]]dev[[:space:]]+wlan[0-9]+([[:space:]]|$) ]]; then
        die '当前 SSH 走机器狗的 Wi-Fi。为避免切网时断联，请在机器狗本机终端或有线 SSH 中运行。'
    fi
fi
if (( found >= 2400 && found < 2500 )); then band=--2.4g
elif (( found >= 4900 && found < 5925 )); then band=--5g
else die "厂商工具未说明支持 $found MHz，未连接。"; fi
[[ -t 0 ]] || die '需要交互终端来隐藏密码；请在终端中运行 bash l2u_join_nradio.sh。'
printf '请输入 %s 的 Wi-Fi 密码（输入不显示）：' "$ssid" >&2
IFS= read -rs secret || die '密码输入已取消。'
printf '\n' >&2
if ! (( ${#secret} >= 8 && ${#secret} <= 63 )) && ! [[ $secret =~ ^[[:xdigit:]]{64}$ ]]; then
    die '请输入 8–63 字节的 Wi-Fi 密码或 64 位十六进制 PSK。'
fi
printf '%s\n' "$secret" >"$work/psk"; unset secret
rc=0
sudo robot-wifi-cli connect --ssid "$ssid" --psk-file "$work/psk" "$band" || rc=$?
rm -f -- "$work/psk"
if (( rc )); then die "厂商连接失败（退出码 $rc）。请记录上面的 error_code；脚本没有重启网络服务。"; fi
report
