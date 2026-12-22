#!/bin/bash
# The image says its /usr is settled (systemd's ConditionNeedsUpdate), after
# the last package step and before the image is packed.
#   bash tests/test_update_done.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
line() { grep -n -- "$1" "$here/build.sh" | tail -1 | cut -d: -f1; }
done_=$(line '^    in_root /usr/lib/systemd/systemd-update-done')
pack=$(line 'mksquashfs "\$root"')
apt=$(grep -n 'in_root .*apt-get\|in_root .*dpkg -i' "$here/build.sh" | tail -1 | cut -d: -f1)
[ -n "$done_" ] || { echo "FAIL: ldconfig runs again at every first start"; exit 1; }
[ "$done_" -gt "${apt:-0}" ] && [ "$done_" -lt "$pack" ] ||
    { echo "FAIL: systemd-update-done (line $done_) must come after apt (${apt:-0}) and before mksquashfs ($pack)"; exit 1; }
echo "ok: the image is marked as settled"
