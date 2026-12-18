#!/usr/bin/env bash
# Integration cases for scripts/l2u_join_nradio.sh; all board commands are doubles.
set -eu
subject="$(cd "$(dirname "$0")/.." && pwd)/scripts/l2u_join_nradio.sh"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export CASE_DIR="$scratch" TARGET_SSID='@NRadio-494C'
mkdir "$scratch/bin"
cat > "$scratch/bin/double" <<'MOCK'
#!/usr/bin/env bash
set -eu
case ${0##*/} in
  sudo)
    case "${1:-}" in -v|true) exit 0;; esac
    case "${1:-}" in -n) shift;; esac
    exec "$@";;
  sleep) exit 0;;
  ip)
    case " $* " in
      *" route get "*) echo '10.0.0.1 dev wlan0 src 10.0.0.236';;
      *" dev wlan0 "*) echo '4: wlan0    inet 203.0.113.82/24 scope global dynamic wlan0';;
    esac;;
  iw)
    case "$*" in
      'dev wlan0 link')
        if [[ "$MODE" == joined || -f "$CASE_DIR/joined" ]]; then
          printf 'Connected to 02:45:ab:ea:81:01 (on wlan0)\n\tSSID: %s\n' "$TARGET_SSID"
        else echo 'Not connected.'; fi;;
      'dev wlan0 info') printf 'Interface wlan0\n\tifindex 4\n';;
      'dev wlan0 scan'*)
        echo scan >> "$CASE_DIR/scans"
        if [[ "$MODE" == busy || ( "$MODE" == retry && ! -e "$CASE_DIR/first" ) ]]; then
          touch "$CASE_DIR/first"; echo 'command failed: Device or resource busy (-16)' >&2; exit 16
        fi
        ssid=$TARGET_SSID
        if [[ "$MODE" == missing ]]; then ssid="${ssid}-guest"; fi
        printf 'BSS 02:45:ab:ea:81:01(on wlan0)\n\tfreq: 2437\n\tsignal: -48.00 dBm\n\tSSID: %s\n' "$ssid";;
      *) exit 91;;
    esac;;
  robot-wifi-cli)
    printf '%s\n' "$1" >> "$CASE_DIR/vendor"
    [[ "$1" == connect && ( "$MODE" == joinok || "$MODE" == authfail ) ]] || exit 92
    shift
    keyfile= ssid= band=
    while (( $# )); do
      case "$1" in
        --psk-file) keyfile=$2; shift 2;;
        --ssid) ssid=$2; shift 2;;
        --2.4g|--5g) band=$1; shift;;
        *) echo 'unexpected argument' >&2; exit 93;;
      esac
    done
    [[ "$ssid" == "$TARGET_SSID" && "$band" == --2.4g && -f "$keyfile" ]] || exit 94
    export KEYFILE="$keyfile"
    python3 -c 'import os,stat; p=os.environ["KEYFILE"]; assert stat.S_IMODE(os.stat(p).st_mode) & 0o077 == 0; assert open(p).read().rstrip("\n") == os.environ["DUMMY_PSK"]' || exit 95
    printf '%s' "$keyfile" > "$CASE_DIR/keypath"
    if [[ "$MODE" == authfail ]]; then echo 'RW_PROGRESS {"error_code":"AUTH_FAILED"}'; exit 3; fi
    touch "$CASE_DIR/joined";;
esac
MOCK
chmod +x "$scratch/bin/double"
for cmd in iw ip robot-wifi-cli sudo sleep; do ln -s double "$scratch/bin/$cmd"; done
export PATH="$scratch/bin:$PATH"
unset SSH_CONNECTION
die() { printf 'FAIL: %s\n%s\n' "$1" "$output" >&2; exit 1; }
run_case() {
  MODE=$1; export MODE; shift
  : > "$scratch/scans"; : > "$scratch/vendor"; rm -f "$scratch/first"
  code=0; output=$(bash "$subject" "$@" </dev/null 2>&1) || code=$?
  ! grep -q '^connect$' "$scratch/vendor" || die "$MODE sent a join"
}
run_case visible --scan-only
[[ "$code" == 0 && "$output" == *"$TARGET_SSID"* && -s "$scratch/scans" ]] || die 'broadcast SSID not detected'
run_case retry --scan-only
[[ "$code" == 0 && $(wc -l < "$scratch/scans") -ge 2 ]] || die 'did not recover from EBUSY'
run_case missing --scan-only
[[ "$code" != 0 && -s "$scratch/scans" ]] || die 'near-match SSID treated as exact'
grep -Eiq '没有|未|找不到|不到|不可见|not found|absent' <<<"$output" || die 'no scan result for missing SSID'
run_case busy --scan-only
[[ "$code" != 0 && $(wc -l < "$scratch/scans") -ge 2 ]] || die 'persistent busy scan not identified'
grep -Eiq '忙|占用|busy|-16' <<<"$output" || die 'busy radio reported as missing SSID'
TARGET_SSID='Room [2].WiFi'
run_case visible --scan-only "$TARGET_SSID"
[[ "$code" == 0 && "$output" == *"$TARGET_SSID"* ]] || die 'SSID with punctuation did not match literally'
run_case joined "$TARGET_SSID"
[[ "$code" == 0 && "$output" == *'203.0.113.82'* ]] || die 'already associated: missing DHCP address'
printf '6 scan and association scenarios passed\n'
export SSH_CONNECTION='10.0.0.1 55555 10.0.0.236 22'
run_case wireless "$TARGET_SSID"
[[ "$code" != 0 && "$output" == *SSH* ]] || die 'wireless SSH guard'
unset SSH_CONNECTION

# A real controlling terminal verifies hidden input and the password-file lifecycle.
export DUMMY_PSK='mock !Key#123$'
python3 - "$subject" <<'PY'
import errno, os, pathlib, pty, select, signal, sys, time

subject = sys.argv[1]
case_dir = pathlib.Path(os.environ["CASE_DIR"])
for mode in ("joinok", "authfail"):
    os.environ["MODE"] = mode
    for path in ("joined", "vendor", "keypath"):
        (case_dir / path).unlink(missing_ok=True)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("bash", ["bash", subject, os.environ["TARGET_SSID"]])
    data = bytearray()
    sent = False
    expires = time.monotonic() + 12
    try:
        while True:
            remain = expires - time.monotonic()
            if remain <= 0 or not select.select([fd], [], [], max(0, remain))[0]:
                raise RuntimeError(f"{mode}: simulation timed out")
            try:
                block = os.read(fd, 4096)
            except OSError as err:
                if err.errno == errno.EIO:
                    break
                raise
            if not block:
                break
            data.extend(block)
            if not sent and "输入不显示".encode() in data:
                os.write(fd, (os.environ["DUMMY_PSK"] + "\n").encode())
                sent = True
    except BaseException:
        os.kill(pid, signal.SIGKILL)
        raise
    finally:
        os.close(fd)
        _, status = os.waitpid(pid, 0)
    log = data.decode()
    assert sent and os.environ["DUMMY_PSK"] not in log, (mode, sent, log.replace(os.environ["DUMMY_PSK"], "<test-key>"))
    assert (case_dir / "vendor").read_text().splitlines() == ["connect"], mode
    assert not pathlib.Path((case_dir / "keypath").read_text()).exists(), mode
    if mode == "joinok":
        assert status == 0 and "203.0.113.82" in log, log
    else:
        assert status != 0 and "AUTH_FAILED" in log and "已连接" not in log, log
print("wireless SSH guard and 2 interactive credential/connection scenarios passed")
PY
