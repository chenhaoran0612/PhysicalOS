#!/bin/sh
# On the RK3588: sh l2u_wifi_check.sh [watch|status]
# On the Mac: sh l2u_wifi_check.sh paste | pbcopy
set -u
export LC_ALL=C
umask 077

snapshot() {
    link=$(iw dev wlan0 link) || { printf 'state=link-error\n'; return; }
    case $link in
        'Not connected.'*) printf 'state=disconnected\n'; return ;;
        'Connected to '*) ;;
        *) printf 'state=unknown-link\n'; return ;;
    esac
    ssid=$(printf '%s\n' "$link" | sed -n 's/^[[:space:]]*SSID: //p')
    if [ "$ssid" != 'Neu' ]; then
        printf 'state=other-ssid ssid=%s\n' "$ssid"
        return
    fi
    rows=$(ip -o -4 addr show dev wlan0 scope global) ||
        { printf 'state=ip-error\n'; return; }
    ips=$(printf '%s\n' "$rows" | awk '
        $2 == "wlan0" && $3 == "inet" && !/ (tentative|dadfailed|deprecated)( |$)/ {
            split($4, cidr, "/")
            split(cidr[1], octet, "[.]")
            if (octet[1] == 0 || octet[1] == 127 || octet[1] >= 224 ||
                (octet[1] == 169 && octet[2] == 254)) next
            if (!seen[cidr[1]]++) print cidr[1]
        }')
    case $ips in
        '') printf 'state=waiting-ip ssid=%s\n' "$ssid" ;;
        *'
'*)     printf 'state=ambiguous-ip ssid=%s ips=%s\n' "$ssid" "$(printf '%s' "$ips" | tr '\n' ',')" ;;
        *)  printf 'state=ready ssid=%s app_ip=%s\n' "$ssid" "$ips" ;;
    esac
}

require_tools() {
    for name in iw ip; do
        command -v "$name" >/dev/null || {
            printf 'Missing %s; run on the RK3588 with iw and ip installed.\n' "$name" >&2
            return 1
        }
    done
}

show_mac() {
    macrow=$(ip -o link show dev wlan0) || return 1
    printf '%s\n' "$macrow" | awk '
        { for (i=1; i<NF; i++) if ($i=="link/ether") {print "wlan0 MAC:", $(i+1); found=1; exit} }
        END {if (!found) exit 1}'
}

probe_gateway() {
    routes=$(ip -4 route show default dev wlan0) || { printf 'gateway=read-error'; return; }
    gateway=$(printf '%s\n' "$routes" | awk '$1=="default" && $2=="via" {print $3; exit}')
    case $gateway in
        '') printf 'gateway=no-default-on-wlan0'; return ;;
        *[!0-9.]*) printf 'gateway=unknown'; return ;;
    esac
    if ! command -v ping >/dev/null; then icmp=tool-missing
    elif ping -n -I wlan0 -c 1 -W 1 "$gateway" >/dev/null 2>&1; then icmp=reply
    else icmp=no-reply-or-error
    fi
    printf 'gateway=%s icmp=%s' "$gateway" "$icmp"
}

record() {
    show_mac || printf 'wlan0 MAC unavailable\n'
    ip -o -4 addr show scope global   # Includes internal interfaces for comparing the STA display.
    # Keep only link transitions/reasons; do not collect Wi-Fi profiles or credentials.
    if command -v timeout >/dev/null && command -v stdbuf >/dev/null; then
        (timeout 120 stdbuf -oL iw event -t | awk '
            /wlan0[ :]/ && /connected to|disconnected|deauth|disassoc/ { print "event:", $0; fflush() }
        ') &
        events=$!
    fi
    start=$(date +%s)
    count=0
    while [ "$count" -lt 60 ] && [ "$(($(date +%s) - start))" -lt 120 ]; do
        state=$(snapshot)
        probe=''
        case $state in
            state=ready*) if [ $((count % 5)) -eq 0 ] || [ "$state" != "${last:-}" ]; then
                probe=" $(probe_gateway)"
            fi ;;
        esac
        printf '%s %s%s\n' "$(date '+%F %T %z')" "$state" "$probe"
        last=$state
        count=$((count + 1))
        sleep 2
    done
    if [ -n "${events:-}" ]; then wait "$events"; fi
    printf 'end\n'
}

watch() {
    require_tools || return 1
    show_mac || { printf 'Cannot read wlan0 MAC. Run on the RK3588.\n' >&2; return 1; }
    snapshot
    log=$(mktemp "$HOME/l2u-wifi-log.XXXXXXXX") || return 1
    nohup sh "$0" _record </dev/null >>"$log" 2>&1 &
    printf 'Recording for 2 minutes. Follow live or reopen after SSH reconnects:\n'
    printf 'tail -n 80 -f "%s"\n' "$log"
}

paste_command() {
    # A single shell block also works in an existing, password-authenticated SSH session.
    printf '%s\n' '(' 'umask 077' 'd=$(mktemp -d "$HOME/l2u-wifi.XXXXXXXX") || exit 1'
    printf '%s\n' "cat > \"\$d/check.sh\" <<'L2U_CHECK_SCRIPT' || exit 1"
    cat "$0" || return 1
    printf '\n%s\n' 'L2U_CHECK_SCRIPT'
    printf '%s\n' 'sh "$d/check.sh" watch' ')'
}

case ${1:-watch} in
    status) require_tools && snapshot ;;
    watch) watch ;;
    _record) record ;;
    paste) paste_command ;;
    *) printf 'Usage: sh %s [watch|status|paste]\n' "$0" >&2; exit 2 ;;
esac
