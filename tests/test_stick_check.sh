#!/bin/bash
# "Check the USB stick for errors" compares every file with md5sum.txt. xorriso
# writes into the BIOS boot file while it makes the image (-boot-info-table), so
# that file must not be in the list: a good stick would be called damaged.
#
#   tests/test_stick_check.sh              the list build.sh makes
#   tests/test_stick_check.sh --iso FILE   also every sum in the built image
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
line=$(grep 'xargs -0 md5sum > md5sum.txt' "$here/build.sh")
tmp=$(mktemp -d); trap 'mountpoint -q "$tmp/m" && umount "$tmp/m"; rm -rf "$tmp"' EXIT
mkdir -p "$tmp/iso/boot/grub/i386-pc" "$tmp/iso/casper" "$tmp/m"
for f in boot/grub/i386-pc/eltorito.img boot/grub/i386-pc/normal.mod boot/grub/grub.cfg casper/vmlinuz; do echo "$f" > "$tmp/iso/$f"; done
iso=$tmp/iso bash -euo pipefail -c "$line"
got=$(sed 's/^[0-9a-f]*  //' "$tmp/iso/md5sum.txt" | tr '\n' ' ')
[ "$got" = "./boot/grub/grub.cfg ./boot/grub/i386-pc/normal.mod ./casper/vmlinuz " ] || { echo "FAIL: the list is: $got"; exit 1; }
if [ "${1:-}" = --iso ]; then
    mount -o loop,ro "$2" "$tmp/m"
    (cd "$tmp/m" && md5sum -c --quiet md5sum.txt) || { echo "FAIL: a good stick would be called damaged"; exit 1; }
fi
echo ok
