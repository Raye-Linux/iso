#!/bin/sh
# Checks the microphone limit: one model only, and every file it names exists.
#
#   sh release/sound/tests/test-microphone.sh
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
paths=$here/../../debian/raye-release-paths
failures=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: $2"; failures=$((failures + 1)); fi; }

rules=$here/91-raye-microphone.rules
if udevadm verify --help >/dev/null 2>&1; then
    check "udevadm verify" "$(udevadm verify "$rules" >/dev/null 2>&1 && echo good)" good
fi
rule=$(grep -v '^#' "$rules")
check "both cards" "$(printf '%s\n' "$rule" | grep -o 'hwC[0-9]D0' | tr '\n' ' ')" "hwC0D0 hwC1D0 "
check "one model" "$(printf '%s\n' "$rule" | sed -n 's/.*subsystem_id}=="\([^"]*\)".*/\1/p' | sort -u)" 0x103c82bd

set_file=$(printf '%s\n' "$rule" | sed -n 's/.*ACP_PROFILE_SET}="\([^"]*\)".*/\1/p' | sort -u)
check "profile set exists" "$(ls "$here" | grep -Fxc "$set_file")" 1
check "path exists" "$(ls "$here" | grep -Fxc "$(grep -o 'raye-input-[a-z-]*' "$here/$set_file").conf")" 1
# after 90-pipewire-alsa.rules, and all three installed
check "installed" "$(grep -c 'release/sound/' "$paths")" 3

[ "$failures" = 0 ] || exit 1
