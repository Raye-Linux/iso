#!/bin/bash
# build.sh reads where the archive key is from tools/release*.conf. A clean copy
# of the repo has no release.local.conf, and that must not end the build.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
line=$(grep '^GPG_HOME=' "$here/build.sh")
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/tools"
run() { env -u GNUPGHOME bash -c "set -euo pipefail; here=$tmp; $line; echo \"home:\$GPG_HOME\"" 2>/dev/null; }
echo 'GNUPGHOME=/shared' > "$tmp/tools/release.conf"
[ "$(run)" = home:/shared ] || { echo "FAIL: stops without release.local.conf"; exit 1; }
echo 'GNUPGHOME=/local' > "$tmp/tools/release.local.conf"
[ "$(run)" = home:/local ] || { echo "FAIL: the local file does not win"; exit 1; }
rm "$tmp"/tools/*
[ "$(run)" = home: ] || { echo "FAIL: stops without any of the two"; exit 1; }
echo "ok"
