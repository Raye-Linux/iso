#!/bin/bash
# config/live.list names raye-community (raye-desktop only recommends it, and
# the image build has Recommends off), so the image build has to build it (the
# community repo next to this one), or installing the image's packages fails.
#   tests/test_community_in_image.sh
here=$(cd "$(dirname "$0")/.." && pwd)
bad=0
fail() { echo "FAIL: $*"; bad=1; }
grep -qx 'raye-community' "$here/config/live.list" || fail "config/live.list does not name raye-community: the taskbar would pin an app that is not there"
grep -q 'compiled_sources() {.*\$src/community' "$here/build.sh" || fail "the image needs raye-community, build.sh does not build it"
[ "$bad" = 0 ] && echo "ok: raye-community is built for the image"
exit "$bad"
