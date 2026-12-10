#!/bin/bash
#
# A stick whose copy of the image is damaged must say so, in words.
#
# Reported on 1.0 (2026-12-10): copied to a Ventoy stick, "Boot in normal
# mode" stopped on
#     error: invalid magic number.
#     error: you need to load the kernel first.
# Reproduced in a VM with Ventoy 1.1.19: an intact copy boots (UEFI with and
# without Secure Boot, and BIOS), a copy of the right size whose last 40 MB
# were never written gives exactly those two lines, and a copy cut 50 MB
# short gives "attempt to read or write outside of disk `loop'". Every file
# is still listed, so `[ -f /casper/vmlinuz ]` passes; but the kernel lies
# in the last 36 MB of the image, the last part a copy writes, and it reads
# back as zeros.
#
# So the image checks that its own end reads back:
#  - build.sh writes .disk/raye-complete ("set raye_complete=1") and gives it
#    the lowest sort weight, so xorriso puts it after every other file;
#  - grub.cfg sources it after the search and shows "This USB stick was not
#    written correctly" when raye_complete is not set;
#  - every linux and initrd line of the menu is followed by a check of its
#    status, so damage elsewhere in a boot file ends on the same message
#    instead of GRUB's;
#  - that message names the way out for Ventoy too (copy again, eject,
#    File checksum), not only for Rufus and balenaEtcher.
#
#   tests/test_damaged_copy.sh              the repository
#   tests/test_damaged_copy.sh --iso FILE   also the built ISO: the marker is
#                                           the file at the highest address
#   tests/test_damaged_copy.sh --self-test  show that the checks fail on bad input
#
# Exit 0 when everything holds, 1 otherwise.

set -uo pipefail

here=$(cd "$(dirname "$0")/.." && pwd)
CFG=$here/boot/grub/grub.cfg
BUILD=$here/build.sh
MARK=/.disk/raye-complete
MARK_LINE='set raye_complete=1'

fail=0
err() { echo "FAIL: $*"; fail=1; }

check_cfg() {
    local cfg=$1 unchecked msg
    # the marker is read after root points at the image, or it is looked
    # for on the small EFI partition and every stick looks damaged
    awk -v m="$MARK" '
        /^search .*--file \/casper\/vmlinuz/ { s = NR }
        index($0, "source " m) && s && !src { src = NR }
        END { exit !(s && src > s) }' "$cfg" ||
        err "grub.cfg does not source $MARK after finding the image"
    grep -Eq 'if \[ "\$raye_complete" != 1 \]; then set raye_broken=1; fi' "$cfg" ||
        err "grub.cfg does not call a stick whose $MARK does not read back broken"
    grep -q '^function raye_damaged' "$cfg" || err "grub.cfg defines no raye_damaged"
    awk '/^menuentry "This USB stick was not written correctly"/ { e = 1; next }
         e && /^}/ { exit !ok }
         e && /^[[:space:]]*raye_damaged[[:space:]]*$/ { ok = 1 }
         END { if (!e) exit 1 }' "$cfg" ||
        err "the \"not written correctly\" entry does not run raye_damaged"
    # each linux / initrd line, followed by the check of its status
    unchecked=$(awk '
        /^[[:space:]]*menuentry / { inside = 1 }
        inside && /^}/ { inside = 0 }
        want { if ($0 !~ /^[[:space:]]*if \[ "\$\?" != 0 \]; then raye_damaged; fi[[:space:]]*$/) print want; want = "" }
        inside && /^[[:space:]]*(linux|initrd)[[:space:]]/ { want = NR ": " $0 }
        END { if (want) print want }' "$cfg")
    [ -z "$unchecked" ] ||
        err "boot lines whose failure ends on GRUB's own words: $(tr '\n' '|' <<<"$unchecked")"
    # the way out, for the way most people make a stick of several ISOs
    msg=$(awk '/^function raye_damaged/,/^}/' "$cfg")
    grep -q 'Ventoy' <<<"$msg" || err "the damaged-copy message says nothing to Ventoy users"
    grep -qi 'checksum\|SHA-256' <<<"$msg" || err "the damaged-copy message does not say how to check the file"
    grep -q 'Rufus' <<<"$msg" || err "the damaged-copy message lost Rufus (DD Image mode)"
    # a GRUB line wider than the screen wraps in the middle of a word
    sed -n 's/^[[:space:]]*echo "\(.*\)"$/\1/p' <<<"$msg" |
        awk 'length($0) > 76 { bad = 1 } END { exit bad }' ||
        err "a line of the damaged-copy message is wider than 76 columns"
    if command -v grub-script-check > /dev/null; then
        grub-script-check "$cfg" || err "grub.cfg does not parse"
    fi
    return 0
}

check_build() {
    local build=$1
    grep -Fq "echo '$MARK_LINE' > \"\$iso$MARK\"" "$build" ||
        err "build.sh does not write $MARK"
    grep -Eq -- "--sort-weight -1 $MARK( |\\\\|$)" "$build" ||
        err "build.sh does not put $MARK after every other file (--sort-weight -1)"
    return 0
}

# The file at the highest address of the ISO 9660 tree, then what it holds
last_file() {
    python3 -I - "$1" <<'EOF'
import struct, sys
f = open(sys.argv[1], 'rb')
def block(lba, n=2048):
    f.seek(lba * 2048)
    return f.read(n)
pvd = block(16)
if pvd[1:6] != b'CD001':
    sys.exit('not an ISO 9660 image')
best = None
todo = [pvd[156:156 + 34]]
seen = set()
while todo:
    rec = todo.pop()
    lba, size = struct.unpack_from('<I', rec, 2)[0], struct.unpack_from('<I', rec, 10)[0]
    if lba in seen:
        continue
    seen.add(lba)
    data = block(lba, size)
    at = 0
    while at < len(data):
        n = data[at]
        if n == 0:
            at = (at // 2048 + 1) * 2048
            continue
        r = data[at:at + n]
        name = r[33:33 + r[32]]
        if name not in (b'\0', b'\1'):
            if r[25] & 2:
                todo.append(r)
            else:
                l, s = struct.unpack_from('<I', r, 2)[0], struct.unpack_from('<I', r, 10)[0]
                if s and (best is None or l > best[0]):
                    best = (l, s, name.decode('latin-1'))
        at += n
l, s, name = best
sys.stdout.write(name + '\n')
sys.stdout.flush()
sys.stdout.buffer.write(block(l, min(s, 256)).replace(b'\0', b''))
EOF
}

check_iso() {
    local iso=$1 out
    out=$(last_file "$iso") || { err "$iso could not be read as ISO 9660"; return 0; }
    [ "$(sed -n 2p <<<"$out")" = "$MARK_LINE" ] ||
        err "the last file of $iso is $(head -1 <<<"$out"), not $MARK:" \
            "a copy cut short would not be noticed"
    return 0
}

self_test() {
    local t ok=1
    t=$(mktemp -d)
    try() { # <what> <command...>: the command must FAIL
        local what=$1; shift
        (fail=0; "$@" > /dev/null; exit $fail) && { echo "self-test: $what not caught"; ok=0; }
    }
    (fail=0; check_cfg "$CFG" > /dev/null; check_build "$BUILD" > /dev/null; exit $fail) ||
        { echo "self-test: the repository itself fails, the cases below prove nothing"; ok=0; }
    grep -vF "source $MARK" "$CFG" > "$t/c1"
    try "a menu that does not read the marker" check_cfg "$t/c1"
    awk -v m="$MARK" '/^search / { print "    source " m } !index($0, "source " m)' "$CFG" > "$t/c2"
    try "the marker read before root is found" check_cfg "$t/c2"
    awk 'f && /raye_damaged; fi/ { f = 0; next } /^[[:space:]]*linux .*raye\.try/ { f = 1 } { print }' "$CFG" > "$t/c3"
    try "a Try entry whose kernel failure is not checked" check_cfg "$t/c3"
    awk 'f && /raye_damaged; fi/ { f = 0; next } /^[[:space:]]*initrd/ && !d { f = 1; d = 1 } { print }' "$CFG" > "$t/c4"
    try "an initrd failure not checked" check_cfg "$t/c4"
    sed '/^function raye_damaged/,/^}/ { /Ventoy/d }' "$CFG" > "$t/c5"
    try "a message without Ventoy" check_cfg "$t/c5"
    sed 's/--sort-weight -1 /--sort-weight 0 /' "$BUILD" > "$t/b1"
    try "the marker not placed last" check_build "$t/b1"
    grep -vF "$MARK_LINE" "$BUILD" > "$t/b2"
    try "the marker not written" check_build "$t/b2"
    # two small images, when xorriso is here to make them
    if command -v xorriso > /dev/null; then
        mkdir -p "$t/tree/.disk" "$t/tree/casper"
        echo "$MARK_LINE" > "$t/tree$MARK"
        head -c 300000 /dev/urandom > "$t/tree/casper/vmlinuz"
        xorriso -as mkisofs -quiet -r -o "$t/good.iso" --sort-weight -1 "$MARK" "$t/tree" 2> /dev/null
        xorriso -as mkisofs -quiet -r -o "$t/bad.iso" --sort-weight 5 "$MARK" "$t/tree" 2> /dev/null
        (fail=0; check_iso "$t/good.iso" > /dev/null; exit $fail) ||
            { echo "self-test: an image with the marker last is refused"; ok=0; }
        try "an image whose marker is not last" check_iso "$t/bad.iso"
    else
        echo "self-test: no xorriso here, the ISO case did not run"
    fi
    rm -rf "$t"
    [ "$ok" = 1 ] && echo "self-test ok"
    [ "$ok" = 1 ]
}

ISO=
while [ $# -gt 0 ]; do
    case $1 in
        --iso) ISO=${2:?--iso needs a file}; shift ;;
        --self-test) self_test; exit $? ;;
        *) sed -n '3,33p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
    esac
    shift
done

check_cfg "$CFG"
check_build "$BUILD"
if [ -n "$ISO" ]; then
    if [ -f "$ISO" ]; then check_iso "$ISO"; else err "no such ISO: $ISO"; fi
fi
[ "$fail" = 0 ] && echo "ok: a damaged copy of the image says so"
exit "$fail"
