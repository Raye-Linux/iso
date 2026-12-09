#!/bin/sh
# Checks release/tuning/raye-bbr3.service: it switches to bbr3 only on a
# kernel that offers it, so older kernels keep the bbr of 90-raye.conf.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
unit=$here/../raye-bbr3.service
work=$(mktemp -d "${TMPDIR:-/tmp}/raye-bbr3.XXXXXX")
trap 'rm -r -f -- "$work"' EXIT INT TERM
cond=$(sed -n 's/^ExecCondition=//p' "$unit")
[ -n "$cond" ] || { echo "no ExecCondition" >&2; exit 1; }
check() {  # check <available list> <expected exit>
    printf '%s\n' "$1" > "$work/avail"
    set +e; sh -c "$(echo "$cond" | sed "s#/proc/sys/net/ipv4/tcp_available_congestion_control#$work/avail#")"; got=$?; set -e
    [ "$got" = "$2" ] || { echo "'$1': exit $got, wanted $2" >&2; exit 1; }
}
check "reno cubic bbr bbr3" 0
check "reno cubic bbr" 1
check "reno cubic" 1
grep -qx 'ExecStart=/usr/sbin/sysctl -q -w net.ipv4.tcp_congestion_control=bbr3' "$unit"
grep -qx 'After=systemd-sysctl.service' "$unit"
echo "raye-bbr3: ok"
