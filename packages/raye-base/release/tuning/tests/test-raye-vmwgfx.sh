#!/bin/sh
# Checks release/tuning/raye-vmwgfx.conf: on QEMU (Proxmox "VMware
# compatible" display) vmwgfx must not load, since it removes the firmware
# picture and then refuses the card; on real VMware it loads as before.
#
#   sh release/tuning/tests/test-raye-vmwgfx.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
conf=$here/../raye-vmwgfx.conf
[ -f "$conf" ] || { echo "FAIL $conf is missing"; exit 1; }
work=$(mktemp -d "${TMPDIR:-/tmp}/raye-vmwgfx.XXXXXX")
trap 'rm -r -f -- "$work"' EXIT INT TERM
line=$(sed -n 's/^install vmwgfx //p' "$conf")
[ -n "$line" ] || { echo "FAIL no install line for vmwgfx"; exit 1; }
printf '#!/bin/sh\necho "$@" > %s/loaded\n' "$work" > "$work/modprobe"
chmod +x "$work/modprobe"
cmd=$(printf '%s' "$line" | sed -e "s#/sys/class/dmi/id/sys_vendor#$work/vendor#" -e "s#/sbin/modprobe#$work/modprobe#")
failures=0
check() { # vendor, expect loaded (yes/no)
    rm -f "$work/loaded"; printf '%s\n' "$1" > "$work/vendor"
    CMDLINE_OPTS= sh -c "$cmd" || true
    if [ -f "$work/loaded" ]; then got=yes; else got=no; fi
    if [ "$got" = "$2" ]; then echo "ok   vendor '$1' -> loaded $got"
    else echo "FAIL vendor '$1' -> loaded $got"; failures=$((failures + 1)); fi
}
check QEMU no
check "VMware, Inc." yes
check "LENOVO" yes
[ "$failures" = 0 ]
