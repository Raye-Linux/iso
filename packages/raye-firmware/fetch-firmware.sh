#!/bin/sh
# Gets the files of firmware.manifest from linux-firmware.
#
#   fetch-firmware.sh                put them in upstream/
#   fetch-firmware.sh --check        check upstream/, offline
#   fetch-firmware.sh --unpack DEST  check, then write DEST/<path>.zst and
#                                    the links (debian/rules)
#
# RAYE_FIRMWARE_GIT=/path takes them from a local clone instead.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
manifest=$here/firmware.manifest
up=$here/upstream
repo=${RAYE_FIRMWARE_GIT:-https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git}
die() { echo "fetch-firmware: $*" >&2; exit 1; }

sums() { grep -E '^[0-9a-f]{64}  ' "$manifest"; }

check() {
    [ -d "$up" ] || die "no upstream/ folder: run fetch-firmware.sh first"
    ( cd "$up" && sums | sha256sum --quiet --strict -c - ) || die "a file is missing or is not the one of the manifest"
}

fetch() {
    read -r _ commit tag < "$manifest"
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    git clone -q --filter=blob:none --no-checkout --depth 1 --branch "$tag" "$repo" "$tmp/lf"
    [ "$(git -C "$tmp/lf" rev-parse HEAD)" = "$commit" ] || die "$tag is not $commit any more"
    { sums | sed 's/^[0-9a-f]*  //'; echo WHENCE; ls_licences "$tmp/lf"; } |
        git -C "$tmp/lf" checkout -q --pathspec-from-file=- "$tag"
    mkdir -p "$up"
    rm -rf "$tmp/lf/.git"
    cp -a "$tmp/lf/." "$up/"
}

# the licence texts of linux-firmware
ls_licences() {
    git -C "$1" ls-tree -r --name-only HEAD | grep -E '^(LICEN[CS]E|GPL|Apache|LICENSES/)'
}

unpack() {
    dest=$1
    sums | sed 's/^[0-9a-f]*  //' | while IFS= read -r path; do
        mkdir -p "$dest/$(dirname "$path")"
        zstd -q -19 --no-progress "$up/$path" -o "$dest/$path.zst"
    done
    grep '^link  ' "$manifest" | while read -r _ path target; do
        mkdir -p "$dest/$(dirname "$path")"
        ln -s "$(realpath -m --relative-to="$dest/$(dirname "$path")" "$dest/$target").zst" "$dest/$path.zst"
    done
}

case ${1:-} in
    '') fetch; check ;;
    --check) check ;;
    --unpack) [ $# = 2 ] || die "--unpack needs a folder"; check; unpack "$2" ;;
    *) sed -n '2,/^set/s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
