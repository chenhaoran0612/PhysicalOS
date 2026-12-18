#!/bin/sh
# Run with: sh tests/l2u_wifi_check.sh
set -eu

case ${0##*/} in
    iw)
        [ "$*" = 'dev wlan0 link' ] || exit 1
        case $scenario in
            disconnected) printf 'Not connected.\n'; exit 0 ;;
            wrong) ssid=Neu_guest ;;
            previous) ssid=ZTE_52C179 ;;
            *) ssid=Neu ;;
        esac
        printf 'Connected to 02:00:00:00:00:01 (on wlan0)\n\tSSID: %s\n' "$ssid"
        exit 0 ;;
    ip)
        case " $* " in
            *" link "*) printf '3: wlan0: <UP> link/ether 14:0a:02:f5:48:a5 brd ff:ff:ff:ff:ff:ff\n'; exit 0 ;;
            *" route "*) printf 'default via 192.0.2.1 dev wlan0\n'; exit 0 ;;
            *" addr "*|*" address "*) ;;
            *) exit 0 ;;
        esac
        case " $* " in
            *" dev wlan0 "*) ;;
            *) printf '2: eth0    inet 198.51.100.232/24 scope global eth0\n' ;;
        esac
        case $scenario in
            empty) exit 0 ;;
            linklocal) address=169.254.10.10 ;;
            *) address=192.0.2.149 ;;
        esac
        printf '3: wlan0    inet %s/24 brd 192.0.2.255 scope global dynamic wlan0\n' "$address"
        if [ "$scenario" = two ]; then
            printf '3: wlan0    inet 192.0.2.152/24 scope global secondary wlan0\n'
        fi
        exit 0 ;;
    ping) [ "$*" = '-n -I wlan0 -c 1 -W 1 192.0.2.1' ]; exit $? ;;
    sleep) exit 0 ;;
    timeout) exit 0 ;;
esac

test_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
subject=$test_dir/../scripts/l2u_wifi_check.sh
scratch=$(mktemp -d)
trap 'rm -f "$scratch/ip" "$scratch/iw" "$scratch/ping" "$scratch/sleep" "$scratch/timeout"' EXIT
cp "$0" "$scratch/ip"
chmod +x "$scratch/ip"
for cmd in iw ping sleep timeout; do ln -s ip "$scratch/$cmd"; done

check() {
    scenario=$1; expected=$2; export scenario
    output=$(PATH="$scratch:$PATH" sh "$subject" status) || :
    if ! printf '%s\n' "$output" | awk -v expected="$expected" '
        {
            for (i=1; i<=NF; i++) {
                if ($i == "state=" expected) state++
                if ($i == "ssid=Neu") target_ssid++
                if ($i ~ /^app_ip=/) { ips++; if ($i == "app_ip=192.0.2.149") match_ip++ }
            }
        }
        END { exit !(state==1 && (expected=="ready" ? (ips==1 && match_ip==1 && target_ssid==1) : ips==0)) }
    '; then
        printf '%s: expected %s, got [%s]\n' "$scenario" "$expected" "$output" >&2
        exit 1
    fi
}

check normal ready
check disconnected disconnected
check wrong other-ssid
check previous other-ssid
check empty waiting-ip
check linklocal waiting-ip
check two ambiguous-ip
printf '7 L2U Wi-Fi status scenarios passed\n'

# Exercise the exact paste block, including the detached recorder, without hardware.
scenario=normal; export scenario
output=$(sh "$subject" paste | env HOME="$scratch" PATH="$scratch:$PATH" sh)
log=$(printf '%s\n' "$output" | sed -n 's/^tail -n 80 -f "\(.*\)"$/\1/p')
[ -n "$log" ] && [ -f "$log" ] || { printf 'No log path: %s\n' "$output" >&2; exit 1; }
tries=0
while ! grep -qx end "$log" && [ "$tries" -lt 100 ]; do
    /bin/sleep 0.1
    tries=$((tries + 1))
done
grep -qx end "$log" && grep -q 'gateway=192.0.2.1 icmp=reply' "$log" &&
    grep -q 'wlan0 MAC: 14:0a:02:f5:48:a5' "$log" || { printf 'Recorder failed: %s\n' "$log" >&2; exit 1; }
for script in "$scratch"/l2u-wifi.*/check.sh; do rm -f "$script"; rmdir "${script%/*}"; done
rm -f "$log" "$scratch/ip" "$scratch/iw" "$scratch/ping" "$scratch/sleep" "$scratch/timeout"
rmdir "$scratch"
trap - EXIT
printf 'Paste and detached board recording passed\n'
