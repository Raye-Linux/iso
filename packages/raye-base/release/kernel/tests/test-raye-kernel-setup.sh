#!/bin/sh
# Tests of raye-kernel-setup: each step of the switch (enroll, trial
# boot kept or failed, offline, remove, rebind, status) on a fake root,
# with mokutil, clevis, apt, GRUB, nm-online and raye-tpm replaced by
# stubs that record their calls.
#
#   sh release/kernel/tests/test-raye-kernel-setup.sh
# The checks are strings run by eval, so they expand late on purpose.
# shellcheck disable=SC2016,SC2034
set -u
here=$(cd "$(dirname "$0")" && pwd)
script=$here/../raye-kernel-setup
pass=0
fail=0
current=

uuid=0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0
raye=7.0.0-42-raye
ubuntu=7.0.0-42-generic

# ------------------------------------------------------------- the stubs
write_stubs() {
    bin=$1
    mkdir -p "$bin"
    cat > "$bin/mokutil" <<'STUB'
#!/bin/sh
echo "mokutil $*" >> "$CALLS"
case "$1" in
--sb-state) [ -e "$CTL/sb" ] && echo "SecureBoot enabled" || echo "SecureBoot disabled" ;;
--test-key)
    if [ -e "$CTL/enrolled" ]; then echo "$2 is already enrolled"
    elif [ -e "$CTL/key-queued" ]; then echo "$2 is already in the enrollment request"
    else echo "$2 is not enrolled"; fi
    ;;
--generate-hash=*) echo '$6$salt$hash' ;;
--import) [ -e "$CTL/import-fails" ] && exit 1; : > "$CTL/key-queued" ;;
--list-new) [ -e "$CTL/list-new" ] && cat "$CTL/list-new"; exit 0 ;;
esac
exit 0
STUB
    cat > "$bin/clevis" <<'STUB'
#!/bin/sh
echo "clevis $*" >> "$CALLS"
dev= key=
cmd="$1 $2"; shift 2
while [ $# -gt 0 ]; do
    case "$1" in
    -d) dev=$2; shift ;;
    -s) shift ;;
    -k) key=$2; shift ;;
    esac
    shift
done
n=$(basename "$dev")
case "$cmd" in
"luks list") [ -e "$CTL/slots-$n" ] && cat "$CTL/slots-$n"; exit 0 ;;
"luks pass") [ -e "$CTL/answers-$n" ] || exit 1; printf 'secret-%s' "$n"; exit 0 ;;
"luks bind")
    [ -e "$CTL/bind-fails" ] && exit 1
    cat "$key" > "$CTL/bound-key-$n"; : > "$CTL/answers-$n"; exit 0 ;;
esac
exit 0
STUB
    cat > "$bin/apt-get" <<'STUB'
#!/bin/sh
echo "apt-get $*" >> "$CALLS"
for a in "$@"; do
    if [ "$a" = -s ]; then
        for b in "$@"; do case $b in -*|purge|install) ;; *) echo "Purg $b [1]" ;; esac; done
        exit 0
    fi
    if [ "$a" = --print-uris ]; then
        [ -e "$CTL/need-download" ] && echo "'http://archive.example/linux-image-raye.deb' linux-image-raye.deb 1000 SHA256:00"
        exit 0
    fi
done
# the archive answers the lists but not the download (a server down)
if [ -e "$CTL/archive-down" ]; then
    for b in "$@"; do [ "$b" = linux-raye ] && exit 100; done
fi
echo "Setting up linux-image-raye ..."
echo "Warning: os-prober will be executed to detect other bootable partitions." >&2
[ -e "$CTL/apt-fails" ] && exit 100
exit 0
STUB
    cat > "$bin/apt-cache" <<'STUB'
#!/bin/sh
echo "apt-cache $*" >> "$CALLS"
# the archive has the kernel ("archive"), and the NVIDIA modules of a
# branch when "archive-<package>" is there
pkg=
for a in "$@"; do pkg=$a; done
case $pkg in
linux-modules-nvidia-*-raye) [ -e "$CTL/archive-$pkg" ] && { echo "Package: $pkg"; exit 0; } ;;
*) [ -e "$CTL/archive" ] && { echo "Package: $pkg"; exit 0; } ;;
esac
echo "E: No packages found" >&2
exit 100
STUB
    cat > "$bin/update-grub" <<'STUB'
#!/bin/sh
echo "update-grub $*" >> "$CALLS"
echo "Generating grub configuration file ..." >&2
echo "Warning: os-prober will be executed to detect other bootable partitions." >&2
exit 0
STUB
    # both write GRUB's state file; "lost-writes" of them are undone at once by
    # another program that had read the file before (grub2-common.service...)
    for g in grub-set-default:saved_entry grub-reboot:next_entry; do
        cat > "$bin/${g%:*}" <<STUB
#!/bin/sh
echo "${g%:*} \$*" >> "\$CALLS"
[ -e "\$CTL/${g%:*}-fails" ] && exit 1
left=\$(cat "\$CTL/lost-writes" 2>/dev/null || echo 0)
if [ "\$left" -gt 0 ]; then echo \$((left - 1)) > "\$CTL/lost-writes"; exit 0; fi
{ grep -v "^${g#*:}=" "\$CTL/grubenv" 2>/dev/null; echo "${g#*:}=\$1"; } > "\$CTL/grubenv.new"
mv "\$CTL/grubenv.new" "\$CTL/grubenv"
STUB
    done
    cat > "$bin/grub-editenv" <<'STUB'
#!/bin/sh
[ "$2" = list ] && cat "$CTL/grubenv" 2>/dev/null
exit 0
STUB
    printf '#!/bin/sh\nexit 0\n' > "$bin/sleep"
    # the kernels that started here, one "Linux version ..." line each
    cat > "$bin/journalctl" <<'STUB'
#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" = --grep ] && what=$2; shift; done
grep -m 1 -- "$what" "$CTL/journal" 2>/dev/null
STUB
    cat > "$bin/uname" <<'STUB'
#!/bin/sh
cat "$CTL/uname"
STUB
    cat > "$bin/id" <<'STUB'
#!/bin/sh
if [ "${1:-}" = -u ]; then cat "$CTL/uid"; else /usr/bin/id "$@"; fi
STUB
    cat > "$bin/nm-online" <<'STUB'
#!/bin/sh
echo "nm-online $*" >> "$CALLS"
[ -e "$CTL/online" ]
STUB
    # installed packages: lines "ii  name" in $CTL/dpkg-installed
    cat > "$bin/dpkg-query" <<'STUB'
#!/bin/sh
echo "dpkg-query $*" >> "$CALLS"
[ -e "$CTL/dpkg-installed" ] && cat "$CTL/dpkg-installed"
exit 0
STUB
    chmod 755 "$bin"/*
}

write_tpm_tool() {
    mkdir -p "$R/usr/libexec"
    cat > "$R/usr/libexec/raye-tpm" <<'STUB'
#!/bin/sh
echo "raye-tpm $*" >> "$CALLS"
echo "raye-tpm says: $1"
rc=0
[ -e "$CTL/tpm-rc-$1" ] && rc=$(cat "$CTL/tpm-rc-$1")
exit "$rc"
STUB
    chmod 755 "$R/usr/libexec/raye-tpm"
}

# ------------------------------------------------------------ the world
setup() {
    current=$1
    T=$(mktemp -d)
    R=$T/root
    CTL=$T/ctl
    CALLS=$T/calls
    export RAYE_KERNEL_TEST_ROOT="$R" CTL CALLS
    mkdir -p "$CTL" "$R/boot/grub" "$R/etc/default/grub.d" "$R/usr/share/raye/kernel" \
        "$R/var/lib" "$R/run" "$R/dev/disk/by-uuid" "$R/proc/sys/kernel/random"
    echo 11111111-2222-3333-4444-555555555555 > "$R/proc/sys/kernel/random/boot_id"
    : > "$CALLS"
    write_stubs "$T/bin"
    write_tpm_tool
    PATH=$T/bin:$basepath
    export PATH
    echo 0 > "$CTL/uid"
    echo "$ubuntu" > "$CTL/uname"
    : > "$CTL/sb"
    echo cert > "$R/usr/share/raye/kernel/raye-boot.der"
    : > "$R/boot/vmlinuz-$ubuntu"
    cat > "$R/boot/grub/grub.cfg" <<CFG
menuentry 'Raye' --class ubuntu \$menuentry_id_option 'gnulinux-simple-$uuid' {
}
submenu 'Advanced options for Raye' \$menuentry_id_option 'gnulinux-advanced-$uuid' {
	menuentry 'Raye, with Linux $raye' --class ubuntu \$menuentry_id_option 'gnulinux-$raye-advanced-$uuid' {
	}
	menuentry 'Raye, with Linux $raye (recovery mode)' \$menuentry_id_option 'gnulinux-$raye-recovery-$uuid' {
	}
	menuentry 'Raye, with Linux $ubuntu' --class ubuntu \$menuentry_id_option 'gnulinux-$ubuntu-advanced-$uuid' {
	}
}
CFG
}

# a LUKS disk bound to the TPM; "answers": the TPM opens it on this boot
add_tpm_disk() {
    name=$1 answers=$2
    : > "$R/dev/$name"
    ln -s "../../$name" "$R/dev/disk/by-uuid/uuid-$name"
    echo "luks-$name UUID=uuid-$name none luks,discard" >> "$R/etc/crypttab"
    echo "1: tpm2 '{\"hash\":\"sha256\",\"key\":\"ecc\",\"pcr_bank\":\"sha256\",\"pcr_ids\":\"7\"}'" > "$CTL/slots-$name"
    [ "$answers" = yes ] && : > "$CTL/answers-$name"
    return 0
}

add_local_debs() {
    mkdir -p "$R/usr/share/raye/kernel/debs"
    : > "$R/usr/share/raye/kernel/debs/linux-image-${raye}_7.0.0-42.1_amd64.deb"
    : > "$R/usr/share/raye/kernel/debs/linux-headers-${raye}_7.0.0-42.1_amd64.deb"
}

kernel_installed() { : > "$R/boot/vmlinuz-$raye"; }

state() { echo "$R/var/lib/raye-kernel/$1"; }

run() {
    "$script" "$@" > "$T/out" 2> "$T/err"
    rc=$?
}

run_in() {
    input=$1; shift
    printf '%s' "$input" | "$script" "$@" > "$T/out" 2> "$T/err"
    rc=$?
}

teardown() { rm -rf -- "$T"; }

# ----------------------------------------------------------- assertions
ok() { pass=$((pass + 1)); }
bad() {
    fail=$((fail + 1))
    echo "FAIL [$current] $*"
    echo "  stdout: $(cat "$T/out" 2>/dev/null)"
    echo "  stderr: $(cat "$T/err" 2>/dev/null)"
}
check() { if eval "$1"; then ok; else bad "$2"; fi; }
called() { grep -qF -- "$1" "$CALLS"; }
out_is() { [ "$(cat "$T/out")" = "$1" ]; }
quiet_output() {
    ! grep -qiE "os-prober|Setting up|Generating grub|raye-tpm says" "$T/out" "$T/err"
}
logfile() { echo "$R/var/log/raye/kernel-setup.log"; }

basepath=$PATH

# ================================================================ status
setup "status: nothing set up"
run status
check '[ $rc = 0 ] && out_is not-enrolled' "not-enrolled expected"
check '[ ! -e "$(logfile)" ]' "status writes no log"
teardown

setup "status: no Secure Boot"
rm "$CTL/sb"
run status
check 'out_is no-secure-boot' "no-secure-boot expected"
teardown

setup "status: key queued"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run status
check 'out_is pending' "pending expected"
: > "$CTL/enrolled"
run status
check 'out_is enrolled' "enrolled expected once the key is in"
teardown

setup "status: trial and failed"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
run status
check 'out_is trial' "trial expected"
rm "$(state trial)"; : > "$(state failed)"
run status
check 'out_is failed' "failed expected"
teardown

setup "status: the TPM no longer opens a disk"
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run status
check 'out_is tpm-needs-password' "tpm-needs-password expected (root, flag)"
echo 1000 > "$CTL/uid"
run status
check 'out_is not-enrolled' "a user cannot see the flag itself, and there is no cache yet"
mkdir -p "$R/run/raye-kernel"; echo stale > "$R/run/raye-kernel/tpm-status"
run status
check 'out_is tpm-needs-password' "tpm-needs-password expected (user, cache)"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
run status
check 'out_is trial' "a trial boot outranks the TPM state"
teardown

setup "status and enroll: NVIDIA driver with prebuilt modules"
# Raye installs NVIDIA's driver with the modules Ubuntu signed for its own
# kernel: on the Raye kernel they would not load, the trial boot would still
# "start" on the fallback driver, and the PC would keep a kernel with no
# NVIDIA driver. Until the Raye kernel has its modules, the switch is refused.
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-generic-hwe-26.04.list"
run status
check 'out_is nvidia' "nvidia expected while NVIDIA's prebuilt modules are installed"
run enroll
check '[ $rc != 0 ]' "enroll must refuse on an NVIDIA PC"
check '! called "mokutil --import"' "no key queued on an NVIDIA PC"
check '! called "apt-get install"' "no kernel installed on an NVIDIA PC"
check 'grep -q "NVIDIA" "$T/err"' "the refusal names NVIDIA"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
run status
check 'out_is trial' "a switch already under way keeps its own state"
teardown

# ============================================================ tpm-status
setup "tpm-status: no encrypted disk"
run tpm-status
check '[ $rc = 0 ] && out_is none' "none expected"
check '[ "$(cat "$R/run/raye-kernel/tpm-status")" = none ]' "root writes the cache"
check '[ "$(stat -c %a "$R/run/raye-kernel/tpm-status")" = 644 ]' "cache readable by everyone"
teardown

setup "tpm-status: TPM disk opens"
add_tpm_disk vda3 yes
run tpm-status
check 'out_is ok' "ok expected"
teardown

setup "tpm-status: TPM disk does not open"
add_tpm_disk vda3 yes
add_tpm_disk vdb1 no
run tpm-status
check 'out_is stale' "stale expected"
check '[ "$(cat "$R/run/raye-kernel/tpm-status")" = stale ]' "cache says stale"
teardown

setup "tpm-status: disk password only"
: > "$R/dev/vda3"; ln -s ../../vda3 "$R/dev/disk/by-uuid/uuid-vda3"
echo "luks-vda3 UUID=uuid-vda3 none luks" > "$R/etc/crypttab"
run tpm-status
check 'out_is none' "a disk without a TPM binding is none"
teardown

setup "tpm-status: flag left by the boot check"
add_tpm_disk vda3 yes
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run tpm-status
check 'out_is stale' "the flag means stale"
teardown

setup "tpm-status: as a user"
echo 1000 > "$CTL/uid"
add_tpm_disk vda3 no
run tpm-status
check 'out_is none' "no cache: none"
check '! called "clevis"' "a user never runs clevis"
mkdir -p "$R/run/raye-kernel"; echo ok > "$R/run/raye-kernel/tpm-status"
run tpm-status
check 'out_is ok' "cache value"
echo 'bogus value' > "$R/run/raye-kernel/tpm-status"
run tpm-status
check 'out_is none' "anything else in the cache: none"
teardown

# ================================================================ enroll
setup "enroll: key queued for MokManager"
run enroll
check '[ $rc = 0 ]' "exit 0"
check 'grep -qE "^[0-9]{6}$" "$T/out" && [ "$(wc -l < "$T/out")" -eq 1 ]' "only the six-digit code on stdout"
check '[ -e "$(state pending)" ]' "pending set"
check 'called "mokutil --import"' "key imported"
check '! called "apt-get"' "nothing installed before the key is in"
check '[ -e "$(logfile)" ] && [ "$(stat -c %a "$(logfile)")" = 640 ]' "log file, root and adm only"
teardown

setup "enroll-key: queue only the key with Secure Boot off"
mkdir -p "$R/sys/firmware/efi"
run enroll-key
check '[ "$rc" = 1 ] && ! called "mokutil --import"' "Secure Boot on leaves the key alone"
rm "$CTL/sb"
rmdir "$R/sys/firmware/efi"
run enroll-key
check '[ "$rc" = 1 ] && ! called "mokutil --import"' "legacy BIOS leaves the key alone"
mkdir "$R/sys/firmware/efi"
run status key
check 'out_is not-enrolled' "no key enrolled or pending"
run enroll-key
check '[ "$rc" = 0 ] && grep -qxE "[0-9]{6}" "$T/out"' "prints the six-digit code"
check '[ -e "$(state key-pending)" ] && called "mokutil --import"' "key queued"
run status key
check 'out_is pending' "key is pending before the restart"
rm "$CTL/key-queued"
run status key
check 'out_is pending' "pending for a user, who cannot read MokNew"
: > "$CTL/key-queued"
run enroll-key
check '[ "$rc" = 1 ] && [ ! -s "$T/out" ]' "no replacement code for a pending key"
rm "$CTL/key-queued"
run finish
run status key
check 'out_is not-enrolled && [ ! -e "$(state key-pending)" ]' "a skipped request clears at boot"
run enroll-key
: > "$CTL/enrolled"
run finish
check '! called "apt-get" && ! called "grub-reboot"' "key-only enrollment leaves the kernel alone"
run status key
check 'out_is enrolled' "enrolled after the restart"
teardown

setup "enroll: the firmware refuses the request"
: > "$CTL/import-fails"
run enroll
check '[ $rc = 1 ] && [ ! -e "$(state pending)" ]' "exit 1, nothing pending"
check '[ -z "$(cat "$T/out")" ]' "no code printed"
teardown

setup "enroll: key already in, TPM predicted"
: > "$CTL/enrolled"
add_local_debs
add_tpm_disk vda3 yes
# the kernel package puts the kernel in /boot
cat > "$T/bin/apt-get" <<STUB
#!/bin/sh
echo "apt-get \$*" >> "\$CALLS"
for a in "\$@"; do [ "\$a" = --print-uris ] && exit 0; done
: > "$R/boot/vmlinuz-$raye"
echo "Setting up linux-image-raye ..."
echo "Warning: os-prober will be executed to detect other bootable partitions." >&2
exit 0
STUB
run enroll
check '[ $rc = 0 ]' "exit 0"
check 'quiet_output' "no apt, GRUB or raye-tpm lines on stdout/stderr"
check 'grep -q "os-prober" "$(logfile)" && grep -q "raye-tpm says" "$(logfile)"' "tool output kept in the log"
check 'called "raye-tpm bind-next --kernel raye"' "binding predicted for the Raye kernel"
check '[ ! -d "$(state keys)" ]' "no passphrase copy when the prediction worked"
check 'called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$ubuntu-advanced-$uuid"' "Ubuntu's kernel stays the default"
check 'called "grub-reboot gnulinux-advanced-$uuid>gnulinux-$raye-advanced-$uuid"' "one trial boot of the Raye kernel"
check '[ "$(cat "$(state trial)")" = "$(cat "$R/proc/sys/kernel/random/boot_id")" ]' "trial remembers the boot that set it"
check 'grep -qx "GRUB_DEFAULT=saved" "$R/etc/default/grub.d/60-raye-kernel.cfg"' "GRUB keeps the saved entry"
teardown

setup "enroll: no Secure Boot, nothing to ask"
rm "$CTL/sb"
add_local_debs
kernel_installed
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ]' "installed and tried at once"
check '! called "mokutil --import"' "no key queued"
check 'quiet_output' "quiet"
teardown

# ======================================================= TPM fallbacks
for case in 2 1 4; do
    setup "trial: raye-tpm exits $case, passphrase kept"
    : > "$CTL/enrolled"
    add_local_debs
    kernel_installed
    add_tpm_disk vda3 yes
    echo "$case" > "$CTL/tpm-rc-bind-next"
    run enroll
    check '[ $rc = 0 ] && [ -e "$(state trial)" ]' "the trial still happens"
    check '[ "$(cat "$(state keys)/vda3")" = secret-vda3 ]' "passphrase copied for the old path"
    check '[ "$(stat -c %a "$(state keys)")" = 700 ] && [ "$(stat -c %a "$(state keys)/vda3")" = 600 ]' "root only"
    check '! grep -q secret-vda3 "$(logfile)"' "the passphrase never goes to the log"
    teardown
done

setup "trial: no TPM disk, raye-tpm has nothing to do"
: > "$CTL/enrolled"
add_local_debs
kernel_installed
echo 3 > "$CTL/tpm-rc-bind-next"
run enroll
check '[ -e "$(state trial)" ] && [ ! -d "$(state keys)" ]' "no copy needed"
teardown

setup "trial: raye-tpm missing"
: > "$CTL/enrolled"
add_local_debs
kernel_installed
add_tpm_disk vda3 yes
rm "$R/usr/libexec/raye-tpm"
run enroll
check '[ -e "$(state trial)" ] && [ -f "$(state keys)/vda3" ]' "old path used"
teardown

setup "trial: no Ubuntu kernel entry in GRUB"
: > "$CTL/enrolled"
add_local_debs
kernel_installed
rm "$R/boot/vmlinuz-$ubuntu"
run enroll
check '[ $rc != 0 ] && [ ! -e "$(state trial)" ]' "no trial boot without a way back"
check '! called "grub-reboot"' "GRUB untouched"
teardown

setup "trial: grub-reboot fails"
: > "$CTL/enrolled"
add_local_debs
kernel_installed
: > "$CTL/grub-reboot-fails"
run enroll
check '[ $rc != 0 ] && [ ! -e "$(state trial)" ]' "no trial flag"
teardown

setup "enroll: apt fails"
: > "$CTL/enrolled"
add_local_debs
: > "$CTL/apt-fails"
run enroll
check '[ $rc != 0 ] && [ ! -e "$(state trial)" ]' "nothing tried"
check '[ -n "$(cat "$T/err")" ] && quiet_output' "one Raye line on stderr, no apt line"
teardown

setup "enroll: the archive does not answer, the copy on the disk goes in"
rm "$CTL/sb"
: > "$CTL/archive"; : > "$CTL/archive-down"
add_local_debs
kernel_installed
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ]' "installed from the disk and tried"
check 'called "linux-image-${raye}_7.0.0-42.1_amd64.deb"' "the shipped package"
teardown

# ============================================================ preinstall
# Setup puts the kernel on the disk while its progress bar is up; the first
# start then has nothing to install in front of the sign-in screen.
apt_installs_the_kernel() {
    cat > "$T/bin/apt-get" <<STUB
#!/bin/sh
echo "apt-get \$*" >> "\$CALLS"
case "\$*" in *purge*linux-image-$raye*) rm -f "$R/boot/vmlinuz-$raye"; exit 0 ;; esac
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-image-$raye.list"
: > "$R/boot/vmlinuz-$raye"
STUB
}
setup "preinstall: Secure Boot, the start stays on Ubuntu's kernel"
: > "$CTL/archive"; : > "$CTL/need-download"
add_local_debs
apt_installs_the_kernel
run preinstall
check '[ $rc = 0 ] && [ -e "$(state ready)" ]' "in place"
check 'called "linux-image-${raye}_7.0.0-42.1_amd64.deb" && ! called "install -y -q linux-raye"' "from the disk, no download in Setup"
check 'called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$ubuntu-advanced-$uuid"' "Ubuntu's kernel starts"
check '! called "grub-reboot" && ! called "mokutil --import"' "no trial and no key yet"
check '[ "$(grep -n grub-set-default "$CALLS" | head -n 1 | cut -d: -f1)" -lt "$(grep -n "apt-get install" "$CALLS" | head -n 1 | cut -d: -f1)" ]' "and that is settled before the packages go in"
check 'grep -qx "GRUB_DEFAULT=saved" "$R/etc/default/grub.d/60-raye-kernel.cfg"' "the menu does not open on the newest kernel"
# the first start, with the key in
: > "$CTL/enrolled"; : > "$(state pending)"; : > "$CALLS"
run finish
check '[ $rc = 0 ] && [ -e "$(state trial)" ] && [ ! -e "$(state pending)" ]' "the next start is the trial"
check '! called "apt-get" && ! called "nm-online"' "nothing installed, no wait for the network"
check '[ ! -e "$(state ready)" ]' "used once"
teardown

setup "preinstall then enroll without Secure Boot: the first start is the trial"
rm "$CTL/sb"
: > "$CTL/archive"; : > "$CTL/need-download"
add_local_debs
apt_installs_the_kernel
run preinstall
: > "$CALLS"
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ] && ! called "apt-get"' "tried, not installed again"
teardown

for broken in update-grub grub-set-default; do
    setup "preinstall: $broken fails, only Ubuntu's kernel is left"
    add_local_debs
    apt_installs_the_kernel
    printf '#!/bin/sh\necho "%s $*" >> "$CALLS"\nexit 1\n' "$broken" > "$T/bin/$broken"
    run preinstall
    check '[ $rc != 0 ] && [ ! -e "$(state ready)" ]' "said"
    check '[ ! -e "$R/boot/vmlinuz-$raye" ] && [ ! -e "$R/etc/default/grub.d/60-raye-kernel.cfg" ]' "taken back out"
    teardown
done

setup "preinstall: the packages do not go in"
add_local_debs
mkdir -p "$R/var/lib/dpkg/info"; : > "$R/var/lib/dpkg/info/linux-headers-$raye.list"
: > "$CTL/apt-fails"
run preinstall
check '[ $rc != 0 ] && [ ! -e "$(state ready)" ]' "said"
check 'called "purge -y -q linux-headers-$raye" && [ ! -e "$R/etc/default/grub.d/60-raye-kernel.cfg" ]' "no half installed kernel stays"
teardown

setup "preinstall: NVIDIA driver without modules for the Raye kernel"
add_local_debs
mkdir -p "$R/var/lib/dpkg/info"; : > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-generic.list"
run preinstall
check '[ $rc != 0 ] && ! called "apt-get"' "nothing changed"
teardown

setup "preinstall: a Raye kernel is already installed"
# a failure would purge the kernel this computer runs
add_local_debs
mkdir -p "$R/var/lib/dpkg/info"; : > "$R/var/lib/dpkg/info/linux-image-7.0.0-40-raye.list"
run preinstall
check '[ $rc != 0 ] && ! called "apt-get" && ! called "update-grub"' "nothing changed"
check '[ ! -e "$R/etc/default/grub.d/60-raye-kernel.cfg" ] && [ ! -e "$(state ready)" ]' "nothing written"
teardown

setup "preinstall: the power went in the middle, the next one goes on"
add_local_debs
apt_installs_the_kernel
cp "$T/bin/apt-get" "$T/apt-good"
cat > "$T/bin/apt-get" <<STUB
#!/bin/sh
mkdir -p "$R/var/lib/dpkg/info" "$R/var/lib/dpkg/updates"
: > "$R/var/lib/dpkg/info/linux-image-$raye.list"
: > "$R/var/lib/dpkg/updates/0001"
kill -9 \$PPID
STUB
run preinstall
check '[ $rc != 0 ] && [ ! -e "$(state ready)" ] && [ -e "$(state preinstalling)" ]' "cut"
run finish
check '[ $rc = 0 ] && called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$ubuntu-advanced-$uuid"' "the start stays on Ubuntu's kernel"
cp "$T/apt-good" "$T/bin/apt-get"
cat > "$T/bin/dpkg" <<STUB
#!/bin/sh
echo "dpkg \$*" >> "\$CALLS"
case "\$1" in --configure) rm -f "$R/var/lib/dpkg/updates/0001" ;; --audit) ;; *) exec /usr/bin/dpkg "\$@" ;; esac
STUB
chmod 755 "$T/bin/dpkg"; : > "$CALLS"
run preinstall
check '[ $rc = 0 ] && [ -e "$(state ready)" ] && [ ! -e "$(state preinstalling)" ]' "finished by the next one"
check '[ "$(grep -n "dpkg --configure -a" "$CALLS" | head -n 1 | cut -d: -f1)" -lt "$(grep -n "apt-get install" "$CALLS" | head -n 1 | cut -d: -f1)" ]' "dpkg repaired before apt"
teardown

setup "ready and the key not in: Ubuntu's newest kernel starts, also after its update"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state ready)"
newer=7.0.0-50-generic
: > "$R/boot/vmlinuz-$newer"
sed -i "/^}\$/d" "$R/boot/grub/grub.cfg"
printf "\tmenuentry 'Raye, with Linux %s' --class ubuntu \$menuentry_id_option 'gnulinux-%s-advanced-%s' {\n\t}\n}\n" "$newer" "$newer" "$uuid" >> "$R/boot/grub/grub.cfg"
run finish
check '[ $rc = 0 ] && called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$newer-advanced-$uuid"' "the default follows Ubuntu's kernel"
check '[ -e "$(state ready)" ] && ! called "grub-reboot"' "still ready, no trial"
teardown

setup "Ubuntu's newest kernel has no start file (a full /boot): the one before starts"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel" "$R/usr/libexec/raye-start-file"; : > "$(state ready)"
newer=7.0.0-50-generic
: > "$R/boot/vmlinuz-$newer"
sed -i "/^}\$/d" "$R/boot/grub/grub.cfg"
printf "\tmenuentry 'Raye, with Linux %s' --class ubuntu \$menuentry_id_option 'gnulinux-%s-advanced-%s' {\n\t}\n}\n" "$newer" "$newer" "$uuid" >> "$R/boot/grub/grub.cfg"
echo whole > "$R/boot/initrd.img-$ubuntu"
run finish
check '[ $rc = 0 ] && called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$ubuntu-advanced-$uuid"' "a kernel that cannot start is not the default"
teardown

setup "Ubuntu's newest kernel has a cut start file: the one before starts"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel" "$R/usr/libexec/raye-start-file"; : > "$(state ready)"
newer=7.0.0-50-generic
: > "$R/boot/vmlinuz-$newer"
sed -i "/^}\$/d" "$R/boot/grub/grub.cfg"
printf "\tmenuentry 'Raye, with Linux %s' --class ubuntu \$menuentry_id_option 'gnulinux-%s-advanced-%s' {\n\t}\n}\n" "$newer" "$newer" "$uuid" >> "$R/boot/grub/grub.cfg"
echo whole > "$R/boot/initrd.img-$ubuntu"
echo cut > "$R/boot/initrd.img-$newer"
printf '#!/bin/sh\n! grep -q cut "$1" || exit 3\n' > "$R/usr/libexec/raye-start-file/raye-start-file-check"
chmod 755 "$R/usr/libexec/raye-start-file/raye-start-file-check"
run finish
check '[ $rc = 0 ] && called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$ubuntu-advanced-$uuid"' "a cut start file is not the default"
teardown

setup "both of Ubuntu's kernels are whole: the newest starts"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel" "$R/usr/libexec/raye-start-file"; : > "$(state ready)"
newer=7.0.0-50-generic
: > "$R/boot/vmlinuz-$newer"
sed -i "/^}\$/d" "$R/boot/grub/grub.cfg"
printf "\tmenuentry 'Raye, with Linux %s' --class ubuntu \$menuentry_id_option 'gnulinux-%s-advanced-%s' {\n\t}\n}\n" "$newer" "$newer" "$uuid" >> "$R/boot/grub/grub.cfg"
echo whole > "$R/boot/initrd.img-$ubuntu"
echo whole > "$R/boot/initrd.img-$newer"
printf '#!/bin/sh\n! grep -q cut "$1" || exit 3\n' > "$R/usr/libexec/raye-start-file/raye-start-file-check"
chmod 755 "$R/usr/libexec/raye-start-file/raye-start-file-check"
run finish
check '[ $rc = 0 ] && called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$newer-advanced-$uuid"' "the newest one starts"
teardown

setup "the package manager is busy: apt waits for it"
rm "$CTL/sb"
add_local_debs
kernel_installed
run enroll
check 'grep -q "apt-get install .*DPkg::Lock::Timeout=600" "$CALLS"' "a lock timeout"
teardown

setup "enroll: no trial possible, the kernel stays ready"
rm "$CTL/sb"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state ready)"
: > "$CTL/grub-reboot-fails"
run enroll
check '[ $rc != 0 ] && [ -e "$(state ready)" ]' "ready kept"
teardown

setup "preinstall: no copy on the disk"
: > "$CTL/archive"; : > "$CTL/online"
apt_installs_the_kernel
run preinstall
check '[ $rc = 0 ] && called "install -y -q linux-raye"' "from the archive"
teardown

# ================================================================ finish
setup "finish: nothing to do"
run finish
check '[ $rc = 0 ] && [ ! -s "$CALLS" ]' "no tool called"
teardown

setup "finish: another program writes GRUB's state file at the same moment"
# seen in a VM on a slow disk: "Raye kernel kept", and the next start was Ubuntu's
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; echo another-boot > "$(state trial)"
echo "$raye" > "$CTL/uname"
echo "saved_entry=old" > "$CTL/grubenv"
echo 1 > "$CTL/lost-writes"
run finish
check '[ $rc = 0 ] && ! grep -q "saved_entry=old" "$CTL/grubenv"' "the kept kernel is the default all the same"
teardown

setup "enroll: the trial start is lost to another program"
rm "$CTL/sb"
add_local_debs
kernel_installed
echo 2 > "$CTL/lost-writes"
run enroll
check '[ $rc = 0 ] && grep -q "^next_entry=.*$raye" "$CTL/grubenv" && grep -q "^saved_entry=.*$ubuntu" "$CTL/grubenv"' "asked again until it is there"
teardown

setup "enroll: the state file can not be written"
rm "$CTL/sb"
add_local_debs
kernel_installed
echo 1000 > "$CTL/lost-writes"
run enroll
check '[ $rc != 0 ] && [ ! -e "$(state trial)" ]' "no trial announced that will not happen"
teardown

setup "the step at start-up comes after the units that write the same file"
check 'grep -q "^After=.*grub2-common.service.*grub-initrd-fallback.service" "$here/../raye-kernel-finish.service"' "ordered"
teardown

setup "finish: the trial boot started the Raye kernel"
kernel_installed
echo "$raye" > "$CTL/uname"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
add_tpm_disk vda3 yes
run finish
check '[ $rc = 0 ] && out_is "Raye kernel kept"' "only Raye's line"
check 'called "grub-set-default 0"' "it becomes the default: the menu's first line, not inside Advanced options"
check 'called "raye-tpm prune"' "old bindings pruned"
check 'called "raye-tpm bind-next --kernel ubuntu"' "Ubuntu's kernel keeps a binding"
check '[ ! -e "$(state trial)" ] && [ ! -e "$(state failed)" ]' "trial done"
teardown

setup "finish: run again before the trial boot (package upgrade)"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"
cp "$R/proc/sys/kernel/random/boot_id" "$(state trial)"
run finish
check '[ $rc = 0 ] && [ -e "$(state trial)" ] && [ ! -e "$(state failed)" ]' "trial left for the next boot"
check '! called "grub-set-default" && ! called "raye-tpm"' "nothing changed"
echo 99999999-2222-3333-4444-555555555555 > "$R/proc/sys/kernel/random/boot_id"
run finish
check '[ -e "$(state failed)" ] && [ ! -e "$(state trial)" ]' "next boot: the trial is judged"
teardown

setup "finish: kept, old path (passphrase copy)"
kernel_installed
echo "$raye" > "$CTL/uname"
mkdir -p "$(state keys)"; : > "$(state trial)"
add_tpm_disk vda3 no
printf 'secret-vda3' > "$(state keys)/vda3"
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run finish
check '[ "$(cat "$CTL/bound-key-vda3")" = secret-vda3 ]' "bound again with the kept passphrase"
check '[ ! -e "$R/var/lib/raye-tpm/needs-password" ]' "the trial boot's password flag goes"
check '[ ! -d "$(state keys)" ]' "copy erased"
check 'grep -q "Raye kernel kept" "$T/out"' "kept"
check 'called "raye-tpm record"' "new binding tagged"
teardown

setup "finish: the Raye kernel did not start"
kernel_installed
mkdir -p "$(state keys)"; : > "$(state trial)"
printf 'secret-vda3' > "$(state keys)/vda3"
run finish
check '[ $rc = 0 ] && [ -e "$(state failed)" ]' "failed recorded"
check '[ ! -d "$(state keys)" ]' "copy erased"
check '! called "raye-tpm prune" && ! called "grub-set-default"' "nothing else changed"
teardown

setup "finish: key in, kernel shipped on the disk"
: > "$CTL/enrolled"
add_local_debs
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check '[ $rc = 0 ] && [ -e "$(state trial)" ] && [ ! -e "$(state pending)" ]' "installed, trial set"
check '! called "nm-online"' "no network wait for a local package"
check 'called "linux-image-${raye}_7.0.0-42.1_amd64.deb"' "local package installed"
check 'quiet_output' "quiet"
teardown

setup "finish: the disk also carries the packages that follow new kernels"
: > "$CTL/enrolled"
add_local_debs
for p in linux-raye linux-image-raye linux-headers-raye; do
    : > "$R/usr/share/raye/kernel/debs/${p}_7.0.0-42.1_amd64.deb"
done
: > "$R/usr/share/raye/kernel/debs/linux-image-raye_6.9.0-1_amd64.deb"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check 'called "debs/linux-raye_7.0.0-42.1_amd64.deb"' "linux-raye installed from the disk"
check 'called "debs/linux-image-raye_7.0.0-42.1_amd64.deb"' "with its image package"
check 'called "debs/linux-headers-raye_7.0.0-42.1_amd64.deb"' "and its headers package"
check '! called "linux-image-raye_6.9.0-1"' "not another version"
teardown

setup "finish: key in, download needed, online"
: > "$CTL/enrolled"
: > "$CTL/archive"; : > "$CTL/need-download"; : > "$CTL/online"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check 'called "nm-online -q -t 60"' "waits for the network"
check 'called "install -y -q linux-raye"' "installed from the archive"
check '[ -e "$(state trial)" ]' "trial set"
teardown

setup "finish: key in, download needed, offline"
: > "$CTL/enrolled"
: > "$CTL/archive"; : > "$CTL/need-download"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check '[ $rc = 0 ] && [ -e "$(state pending)" ] && [ ! -e "$(state trial)" ]' "tries again next boot"
check '! called "install -y -q linux-raye"' "nothing installed"
check 'grep -q "next boot" "$T/out"' "says so"
teardown

setup "finish: offline, but the kernel is also on the disk"
: > "$CTL/enrolled"
: > "$CTL/archive"; : > "$CTL/need-download"
add_local_debs
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check 'called "linux-image-${raye}_7.0.0-42.1_amd64.deb"' "falls back to the shipped package"
check '[ -e "$(state trial)" ]' "trial set"
teardown

setup "finish: package already downloaded"
: > "$CTL/enrolled"
: > "$CTL/archive"
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check '! called "nm-online"' "no wait when nothing is downloaded"
check '[ -e "$(state trial)" ]' "trial set"
teardown

setup "finish: no package anywhere"
: > "$CTL/enrolled"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check '[ $rc = 0 ] && [ -e "$(state pending)" ]' "next boot, no failed unit"
teardown

setup "finish: key turned down at the blue screen"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check '[ $rc = 0 ] && [ ! -e "$(state pending)" ]' "pending dropped"
teardown

setup "finish: key still waiting for MokManager"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
echo "[key 1]" > "$CTL/list-new"
run finish
check '[ -e "$(state pending)" ]' "pending kept"
teardown

# ================================================================ remove
setup "remove: back to Ubuntu's kernel"
mkdir -p "$(state keys)"; : > "$(state pending)"; : > "$(state failed)"
echo GRUB_DEFAULT=saved > "$R/etc/default/grub.d/60-raye-kernel.cfg"
run remove
check '[ $rc = 0 ]' "exit 0"
check 'called "purge -y -q linux-image-*-raye linux-headers-*-raye"' "kernel purged"
check '[ ! -e "$(state pending)" ] && [ ! -e "$(state failed)" ] && [ ! -d "$(state keys)" ]' "state cleared"
check '[ ! -e "$R/etc/default/grub.d/60-raye-kernel.cfg" ]' "GRUB setting removed"
check 'called "update-grub"' "menu rebuilt"
check '! called "raye-tpm bind-next"' "nothing to bind from Ubuntu's kernel"
check 'quiet_output' "quiet"
teardown

setup "remove: while running the Raye kernel"
echo "$raye" > "$CTL/uname"
add_tpm_disk vda3 yes
run remove
check 'called "raye-tpm bind-next --kernel ubuntu"' "Ubuntu's kernel gets a binding before the next boot"
check '[ "$(grep -n "raye-tpm bind-next" "$CALLS" | cut -d: -f1)" -lt "$(grep -n "apt-get purge" "$CALLS" | cut -d: -f1)" ]' "bound before the purge"
teardown

# ================================================================ rebind
setup "rebind: the password lets the TPM open the disk again"
add_tpm_disk vda3 no
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run_in 'my pass wörd
' rebind
check '[ $rc = 0 ]' "exit 0"
check '[ "$(cat "$CTL/bound-key-vda3")" = "my pass wörd" ]' "key used as typed"
check '[ "$(tail -c 1 "$CTL/bound-key-vda3" | od -An -tx1 | tr -d " ")" != 0a ]' "no trailing newline"
check 'called "raye-tpm record"' "binding tagged"
check '[ ! -e "$R/var/lib/raye-tpm/needs-password" ]' "flag cleared"
check '[ "$(cat "$R/run/raye-kernel/tpm-status")" = ok ]' "cache refreshed"
check '! ls "$R/run" | grep -q raye-rebind' "key file erased"
check '! grep -q "pass wörd" "$(logfile)"' "password never logged"
teardown

setup "rebind: wrong password"
add_tpm_disk vda3 no
: > "$CTL/bind-fails"
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run_in 'wrong' rebind
check '[ $rc = 1 ]' "exit 1"
check '[ -e "$R/var/lib/raye-tpm/needs-password" ]' "flag kept"
check '[ "$(cat "$R/run/raye-kernel/tpm-status")" = stale ]' "still stale"
check '! ls "$R/run" | grep -q raye-rebind' "key file erased"
teardown

setup "rebind: two disks, the password opens only one"
add_tpm_disk vda3 yes
add_tpm_disk vdb1 no
: > "$CTL/bind-fails"
run_in 'pw' rebind
check '[ $rc = 1 ]' "not done while one disk still asks"
teardown

setup "rebind: no disk bound to the TPM"
run_in 'pw' rebind
check '[ $rc = 1 ]' "nothing to do is not success"
teardown

setup "rebind: the TPM already opens every disk"
add_tpm_disk vda3 yes
run_in 'pw' rebind
check '[ $rc = 0 ] && ! called "luks bind"' "nothing bound"
teardown

# ================================================================ misc
setup "root only"
echo 1000 > "$CTL/uid"
for c in preinstall enroll enroll-key finish rebind remove; do
    run "$c"
    check '[ $rc = 1 ] && [ ! -s "$CALLS" ]' "$c refused for a user"
done
teardown

setup "unknown command"
run frobnicate
check '[ $rc = 2 ]' "exit 2"
teardown

setup "boot unit"
unit=$here/../raye-kernel-finish.service
check '! grep -v "^#" "$unit" | grep -q "network-online"' "no network-online.target in the boot"
check 'grep -q "^ExecStart=/usr/libexec/raye-kernel-setup finish$" "$unit"' "runs finish"
teardown

setup "state at boot"
unit=$here/../raye-tpm-status.service
check 'grep -q "^ExecStart=/usr/libexec/raye-kernel-setup tpm-status$" "$unit"' "writes the TPM state"
check 'grep -q "^WantedBy=multi-user.target$" "$unit"' "at every start"
check 'grep -q "^Type=exec$" "$unit"' "does not hold the start-up"
check 'grep -q "release/kernel/raye-tpm-status.service" "$here/../../../debian/raye-release-paths"' "shipped in raye-kernel"
teardown

setup "polkit"
policy=$here/../org.raye.kernel.policy
# the whole <action> block, however many languages it carries
action() { awk -v id="$1" 'index($0, "id=\"" id "\"") {p=1} p; p && /<\/action>/ {exit}' "$policy"; }
check 'action org.raye.kernel | grep -q "<allow_active>auth_admin</allow_active>"' "changing the kernel asks the password"
check 'action org.raye.kernel.tpm-status | grep -q "<allow_active>yes</allow_active>"' "reading the TPM state does not"
check 'action org.raye.kernel.tpm-status | grep -q "exec.argv1\">tpm-status<"' "only for tpm-status"
check '! action org.raye.kernel | grep -q "<allow_active>yes</allow_active>"' "the kernel change never goes without the password"
if command -v xmllint >/dev/null 2>&1; then
    check 'xmllint --noout "$policy" 2>/dev/null' "well-formed XML"
fi
teardown

# =========================================================== Ubuntu's kernel
ubuntu_installed() {
    printf 'ii  linux-generic-hwe-26.04\nii  linux-image-%s\nii  linux-modules-%s\nii  linux-headers-generic-hwe-26.04\n' \
        "$ubuntu" "$ubuntu" > "$CTL/dpkg-installed"
}
raye_is_a_package() {
    mkdir -p "$R/var/lib/dpkg/info"; : > "$R/var/lib/dpkg/info/linux-image-$raye.list"
}

setup "finish: kept, Ubuntu's kernel stays as the way back"
kernel_installed; raye_is_a_package; ubuntu_installed
: > "$CTL/enrolled"
echo "$raye" > "$CTL/uname"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
add_tpm_disk vda3 yes
run finish
check '[ $rc = 0 ] && out_is "Raye kernel kept"' "kept, one line"
check '! called "apt-get"' "no package removed, now or at the next start"
check 'called "grub-set-default 0"' "the newest Raye kernel is the default"
check 'called "raye-tpm bind-next --kernel ubuntu"' "Ubuntu's kernel opens the disk too"
run finish
check '! called "apt-get"' "not at the next start either"
teardown

setup "a trial start that was lost is repeated once"
rm "$CTL/sb"; add_local_debs; kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; echo other-boot > "$(state trial)"
echo "Linux version 7.0.1-r1-raye (build@host) #1" > "$CTL/journal"
run finish
check '[ -e "$(state failed)" ]' "Ubuntu's kernel runs: failed"
run switch-due
check '[ $rc = 0 ] && out_is yes' "the kernel ran here before: once more"
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ] && [ ! -e "$(state failed)" ]' "second trial set"
echo other-boot > "$(state trial)"
run finish
run switch-due
check '[ $rc = 1 ] && out_is no' "never a third one by itself"
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ]' "a person can always try again"
echo other-boot > "$(state trial)"; echo "$raye" > "$CTL/uname"
run finish
check '[ -z "$(ls "$R/var/lib/raye-kernel")" ]' "it started: nothing left to remember"
teardown

setup "finish: GRUB does not keep the choice, the trial is not over"
rm "$CTL/sb"; add_local_debs; kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; echo other-boot > "$(state trial)"
echo "$raye" > "$CTL/uname"; echo 99 > "$CTL/lost-writes"
run finish
check '[ $rc != 0 ] && [ -e "$(state trial)" ] && [ ! -e "$(state failed)" ]' "asked again at the next start"
echo 0 > "$CTL/lost-writes"
run finish
check '[ $rc = 0 ] && [ ! -e "$(state trial)" ] && grep -qx "saved_entry=0" "$CTL/grubenv"' "kept then"
teardown

setup "a Raye kernel that never started is not tried again"
rm "$CTL/sb"; add_local_debs; kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state failed)"
echo "Linux version $ubuntu (build@host) #1" > "$CTL/journal"
run switch-due
check '[ $rc = 1 ] && out_is no' "no second trial"
teardown

setup "enroll on the newest Raye kernel already running: no trial"
rm "$CTL/sb"; add_local_debs; kernel_installed
echo "$raye" > "$CTL/uname"
run enroll
check '[ $rc = 0 ] && [ ! -e "$(state trial)" ] && ! called "grub-reboot"' "nothing to try"
check 'grep -qx "saved_entry=0" "$CTL/grubenv"' "the menu opens on it, its first line"
teardown

setup "finish: the trial failed, Ubuntu's kernel stays"
kernel_installed; raye_is_a_package; ubuntu_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
run finish
check '[ -e "$(state failed)" ] && ! called "apt-get purge"' "nothing removed when the Raye kernel did not start"
teardown

setup "remove: Ubuntu's kernel was removed, it comes back first"
echo "$raye" > "$CTL/uname"
rm -f "$R/boot/vmlinuz-$ubuntu"; kernel_installed
run remove
check '[ $rc = 0 ]' "exit 0"
check 'called "apt-get install -y -q linux-generic-hwe-26.04"' "Ubuntu's kernel installed again"
check '[ "$(grep -n "install -y -q linux-generic" "$CALLS" | cut -d: -f1)" -lt "$(grep -n "apt-get purge" "$CALLS" | cut -d: -f1)" ]' "before the Raye kernel goes"
teardown

setup "remove: Ubuntu's kernel cannot come back, the Raye kernel stays"
echo "$raye" > "$CTL/uname"
rm -f "$R/boot/vmlinuz-$ubuntu"; kernel_installed
: > "$CTL/apt-fails"
run remove
check '[ $rc != 0 ] && ! called "apt-get purge"' "never the last kernel removed"
teardown

setup "NVIDIA: the Raye kernel has modules for the installed driver"
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-7.0.0-44-generic.list"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-generic-hwe-26.04.list"
add_local_debs
: > "$R/usr/share/raye/kernel/debs/linux-modules-nvidia-580-open-${raye}_580.178.04+raye1_amd64.deb"
run status
check 'out_is not-enrolled' "not blocked: the switch can go ahead"
run enroll
check '[ $rc = 0 ] && called "mokutil --import"' "the key is queued"
rm -f "$CTL/sb"
run enroll
check 'called "linux-modules-nvidia-580-open-${raye}_580.178.04+raye1_amd64.deb"' "the Raye NVIDIA modules go in with the kernel"
teardown

setup "NVIDIA: Raye modules only for another driver"
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-570-server-7.0.0-44-generic.list"
add_local_debs
: > "$R/usr/share/raye/kernel/debs/linux-modules-nvidia-580-open-${raye}_580.178.04+raye1_amd64.deb"
run status
check 'out_is nvidia' "still blocked for 570-server"
teardown

setup "NVIDIA: only the Raye kernel's own modules are installed"
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-${raye}.list"
run status
check 'out_is not-enrolled' "the Raye modules are not Ubuntu's prebuilt ones"
teardown

# a PC installed from an image that carried them: modules for one Raye kernel,
# without the package that brings those of the next one
raye_modules() {  # $1: branch, $2: kernel release
    mkdir -p "$R/var/lib/dpkg/info"
    echo "/lib/modules/$2/raye/nvidia/nvidia.ko" > "$R/var/lib/dpkg/info/linux-modules-nvidia-$1-$2.list"
}
setup "NVIDIA: Raye modules that would stay with the old kernel"
echo "$raye" > "$CTL/uname"
: > "$CTL/enrolled"; : > "$CTL/archive"
: > "$CTL/archive-linux-modules-nvidia-580-open-raye"
kernel_installed
raye_modules 580-open "$raye"
: > "$R/var/lib/dpkg/info/linux-raye.list"
run switch-due
check '[ $rc = 0 ] && out_is yes' "due: kernel updates come, the modules do not"
run enroll
check '[ $rc = 0 ] && called "install -y -q linux-raye linux-modules-nvidia-580-open-raye"' "the package that follows the kernel goes in"
echo /usr/share/doc > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-raye.list"
run switch-due
check '[ $rc = 1 ] && out_is no' "done once it is in: no loop"
teardown

setup "NVIDIA: an old Raye kernel put in by hand, with its modules"
echo "$raye" > "$CTL/uname"
: > "$CTL/enrolled"; : > "$CTL/archive"
raye_modules 580-open "$raye"
run switch-due
check '[ $rc = 1 ] && out_is no' "not due while the archive has no modules for 580-open"
: > "$CTL/archive-linux-modules-nvidia-580-open-raye"
run switch-due
check '[ $rc = 0 ] && out_is yes' "due once it has them"
# the package that follows the kernel is in, at the old kernel's version:
# named too, or 7.3 would start once without its modules
kernel_installed
echo /usr/share/doc > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-raye.list"
run switch-due
check '[ $rc = 0 ] && out_is yes' "still due: linux-raye is not in"
run enroll
check '[ $rc = 0 ] && called "install -y -q linux-raye linux-modules-nvidia-580-open-raye"' "its modules come up with the kernel"
teardown

setup "NVIDIA: Raye modules that need nothing"
echo "$raye" > "$CTL/uname"
: > "$CTL/enrolled"; : > "$CTL/archive"
: > "$CTL/archive-linux-modules-nvidia-580-open-raye"
: > "$CTL/archive-linux-modules-nvidia-580-raye"
raye_modules 580-open 7.3.8-r1v3-raye
: > "$R/var/lib/dpkg/info/linux-raye.list"
run switch-due
check '[ $rc = 1 ] && out_is no' "the v3 kernel's modules have their own package"
# removed, not purged: dpkg keeps the name and no file
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-$raye.list"
run switch-due
check '[ $rc = 1 ] && out_is no' "a driver taken out does not come back"
teardown

# ================================================ EAC v2 boot line, status
eac_cfg=$here/../62-raye-eac.cfg
eac_line() {  # $1: Secure Boot byte or "none", $2: GRUB_CMDLINE_LINUX before
    v=$T/sbvar
    rm -f "$v"
    [ "$1" = none ] || printf '\007\000\000\000\00'"$1" > "$v"
    (GRUB_CMDLINE_LINUX=$2; RAYE_EAC_SB_VAR=$v; . "$eac_cfg"; printf '%s' "$GRUB_CMDLINE_LINUX")
}
setup "EAC: boot line with Secure Boot on"
check '[ "$(eac_line 1 "")" = "lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0" ]' "the three options"
check '[ "$(eac_line 1 "quiet")" = "quiet lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0" ]' "added after what is there"
check '[ "$(eac_line 1 "lockdown=none")" = "lockdown=none" ]' "a lockdown chosen by hand is left alone"
check '[ "$(eac_line 0 "quiet")" = "quiet" ]' "Secure Boot off: nothing"
check '[ "$(eac_line none "quiet")" = "quiet" ]' "no EFI variable: nothing"
# the real variable: SecureBoot in EFI_GLOBAL_VARIABLE (UEFI spec), the one mokutil reads
check 'grep -q "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c" "$eac_cfg"' "the snippet reads the global SecureBoot variable"
check 'grep -q "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c" "$here/../raye-eac-status"' "raye-eac-status reads the same variable"
teardown

setup "EAC: raye-eac-status"
st=$here/../raye-eac-status
E=$T/eac
mkdir -p "$E/sys/firmware/efi/efivars" "$E/sys/class/tpm/tpm0" "$E/sys/kernel/security/tpm0" \
    "$E/sys/kernel/iommu_groups/0" "$E/proc/sys/kernel"
printf '\007\000\000\000\001' > "$E/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
echo 2 > "$E/sys/class/tpm/tpm0/tpm_version_major"
: > "$E/sys/kernel/security/tpm0/binary_bios_measurements"
echo "none [integrity] confidentiality" > "$E/sys/kernel/security/lockdown"
echo "capability,landlock,lockdown,yama,apparmor,bpf,ima,evm" > "$E/sys/kernel/security/lsm"
echo 1 > "$E/proc/sys/kernel/kexec_load_disabled"
echo DMA-FQ > "$E/sys/kernel/iommu_groups/0/type"
echo "BOOT_IMAGE=/vmlinuz quiet lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0" > "$E/proc/cmdline"
echo "$raye" > "$CTL/uname"
RAYE_EAC_TEST_ROOT=$E "$st" > "$T/out" 2> "$T/err"; rc=$?
check '[ $rc = 0 ] && tail -n 1 "$T/out" | grep -qx "eac-v2: ready"' "everything holds: ready"
echo "capability,landlock,lockdown,yama,apparmor" > "$E/sys/kernel/security/lsm"
echo identity > "$E/sys/kernel/iommu_groups/0/type"
echo 0 > "$E/proc/sys/kernel/kexec_load_disabled"
RAYE_EAC_TEST_ROOT=$E "$st" > "$T/out" 2> "$T/err"; rc=$?
check '[ $rc = 1 ] && grep -q "^bpf-lsm  *no" "$T/out" && grep -q "^iommu-no-passthrough  *no" "$T/out" && grep -q "^kexec-disabled  *no" "$T/out"' "each failure named"
check 'tail -n 1 "$T/out" | grep -qx "eac-v2: not ready"' "not ready"
teardown

setup "EAC: shipped"
paths=$here/../../../debian/raye-release-paths
check 'grep -qE "^raye-kernel +release/kernel/62-raye-eac.cfg +etc/default/grub.d/62-raye-eac.cfg$" "$paths"' "boot line snippet installed"
check 'grep -qE "^raye-kernel +release/kernel/raye-eac-status +usr/bin/raye-eac-status$" "$paths"' "status tool installed"
check 'grep -qE "^ *linux-generic-hwe-26.04 (\| [a-z0-9.-]+ )*\| raye-kernel-image,$" "$here/../../../debian/control"' "raye-system accepts the Raye kernel in place of Ubuntu's (purging Ubuntu's must not take raye-system with it)"
teardown

# ============================================ V1: archive, due, fallback
setup "archive: image, headers and the NVIDIA modules for the driver"
# V1 installs the metapackages, so kernel updates come with apt like any
# other update; NVIDIA's driver gets the Raye kernel's modules package,
# which stands in for its DKMS package
: > "$CTL/enrolled"; : > "$CTL/archive"
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-open-generic-hwe-26.04.list"
run status
check 'out_is nvidia' "blocked while the archive has no Raye modules for 580-open"
: > "$CTL/archive-linux-modules-nvidia-580-open-raye"
run status
check 'out_is not-enrolled' "not blocked once the archive has them"
kernel_installed
run enroll
check '[ $rc = 0 ] && called "install -y -q linux-raye linux-modules-nvidia-580-open-raye"' "kernel, headers and NVIDIA modules from the archive"
teardown

setup "switch-due: what Raye Update asks before switching"
run switch-due
check '[ $rc = 0 ] && out_is yes' "Ubuntu's kernel running, nothing set up: due"
check '[ ! -e "$(logfile)" ]' "read-only, no log"
echo 1000 > "$CTL/uid"
run switch-due
check '[ $rc = 0 ] && out_is yes' "a user may ask"
echo 0 > "$CTL/uid"
rm "$CTL/sb"
run switch-due
check '[ $rc = 0 ] && out_is yes' "no Secure Boot: due too (nothing to enroll)"
: > "$CTL/sb"
mkdir -p "$R/var/lib/raye-kernel"
for f in pending trial failed; do
    : > "$(state $f)"
    run switch-due
    check '[ $rc = 1 ] && out_is no' "not due while $f"
    rm "$(state $f)"
done
mkdir -p "$R/var/lib/dpkg/info"
: > "$R/var/lib/dpkg/info/linux-modules-nvidia-580-generic-hwe-26.04.list"
run switch-due
check '[ $rc = 1 ] && out_is no' "not due when the NVIDIA driver would be lost"
rm "$R/var/lib/dpkg/info/linux-modules-nvidia-580-generic-hwe-26.04.list"
mkdir -p "$R/var/lib/raye-tpm"; : > "$R/var/lib/raye-tpm/needs-password"
run switch-due
check '[ $rc = 1 ] && out_is no' "not due while the disk asks its password"
teardown

setup "switch-due: the trial boot was set up on this start"
# after the blue screen the kernel goes in at this start (finish): one
# more restart and it runs. Raye Update restarts right away.
mkdir -p "$R/var/lib/raye-kernel"
cat "$R/proc/sys/kernel/random/boot_id" > "$(state trial)"
run switch-due
check '[ $rc = 2 ] && out_is restart' "restart expected right after the kernel went in"
echo 99999999-0000-0000-0000-000000000000 > "$(state trial)"
run switch-due
check '[ $rc = 1 ] && out_is no' "an older trial (the restart did not take it): no loop of restarts"
teardown

setup "switch-due: already on the Raye kernel"
# after a switch, status still says not-enrolled: switch-due must not
echo "$raye" > "$CTL/uname"
: > "$CTL/enrolled"
run switch-due
check '[ $rc = 1 ] && out_is no' "done: Raye kernel running, key in, no archive"
: > "$CTL/archive"
mkdir -p "$R/var/lib/dpkg/info"; : > "$R/var/lib/dpkg/info/linux-raye.list"
run switch-due
check '[ $rc = 1 ] && out_is no' "done: the metapackage is installed"
rm "$R/var/lib/dpkg/info/linux-raye.list"
run switch-due
check '[ $rc = 0 ] && out_is yes' "the archive has the metapackage, this PC not yet: due"
teardown

setup "switch-due: a Raye kernel signed with the earlier key"
# a PC that switched during the beta runs a Raye kernel the earlier key
# signed: the new one needs the new key first
echo "$raye" > "$CTL/uname"
: > "$CTL/archive"
run switch-due
check '[ $rc = 0 ] && out_is yes' "due: the new key is not in"
teardown

setup "trial: falls back to the kernel that runs"
# from a Raye kernel of the beta, the trial falls back to that kernel,
# not to Ubuntu's (which may be gone)
old=7.0.0-40-raye
: > "$CTL/enrolled"
echo "$old" > "$CTL/uname"
: > "$R/boot/vmlinuz-$old"
rm "$R/boot/vmlinuz-$ubuntu"
add_local_debs
kernel_installed
sed -i "s|^}$|\tmenuentry 'Raye, with Linux $old' --class ubuntu \$menuentry_id_option 'gnulinux-$old-advanced-$uuid' {\n\t}\n}|" "$R/boot/grub/grub.cfg"
run enroll
check '[ $rc = 0 ] && [ -e "$(state trial)" ]' "trial set"
check 'called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$old-advanced-$uuid"' "the running kernel stays the default"
check 'called "grub-reboot gnulinux-advanced-$uuid>gnulinux-$raye-advanced-$uuid"' "one trial boot of the new one"
teardown

setup "finish offline: the Beta's older kernel next to the V1 one is left out"
# measured on a Beta 2: /usr/share/raye/kernel/debs still holds the
# Beta's 7.0.14-raye next to 7.0.14-44r4-raye. sort -V puts 7.0.14-raye
# on top: both were installed and the older one was started.
beta=7.0.14-raye v1=7.0.14-44r4-raye
: > "$CTL/enrolled"
: > "$CTL/archive"; : > "$CTL/need-download"
mkdir -p "$R/usr/share/raye/kernel/debs"
for k in "$beta" "$v1"; do
    : > "$R/usr/share/raye/kernel/debs/linux-image-${k}_7.0.0-1_amd64.deb"
    : > "$R/usr/share/raye/kernel/debs/linux-headers-${k}_7.0.0-1_amd64.deb"
done
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check 'called "linux-image-${v1}_7.0.0-1_amd64.deb"' "the V1 kernel is installed"
check 'called "linux-headers-${v1}_7.0.0-1_amd64.deb"' "with its headers"
check '! called "linux-image-${beta}_"' "the Beta's older kernel is not installed"
check '! called "linux-headers-${beta}_"' "nor its headers"
teardown

setup "trial: the V1 kernel is tried, not the Beta's older one"
beta=7.0.14-raye v1=7.0.14-44r4-raye
: > "$CTL/enrolled"
: > "$R/boot/vmlinuz-$beta"; : > "$R/boot/vmlinuz-$v1"
sed -i "s|^}$|\tmenuentry 'Raye, with Linux $beta' --class ubuntu \$menuentry_id_option 'gnulinux-$beta-advanced-$uuid' {\n\t}\n\tmenuentry 'Raye, with Linux $v1' --class ubuntu \$menuentry_id_option 'gnulinux-$v1-advanced-$uuid' {\n\t}\n}|" "$R/boot/grub/grub.cfg"
add_local_debs
run enroll
check 'called "grub-reboot gnulinux-advanced-$uuid>gnulinux-$v1-advanced-$uuid"' "one trial boot of the V1 kernel"
teardown

setup "finish: kept, the Beta's older Raye kernel would sort first in the menu"
# GRUB's first line starts the kernel sort -V puts on top: with the
# Beta's 7.0.14-raye still there, that is the older one, not this one
beta=7.0.14-raye v1=7.0.14-44r4-raye
raye=$v1
: > "$R/boot/vmlinuz-$beta"; kernel_installed; raye_is_a_package; ubuntu_installed
sed -i "s|^}$|\tmenuentry 'Raye, with Linux $beta' --class ubuntu \$menuentry_id_option 'gnulinux-$beta-advanced-$uuid' {\n\t}\n\tmenuentry 'Raye, with Linux $v1' --class ubuntu \$menuentry_id_option 'gnulinux-$v1-advanced-$uuid' {\n\t}\n}|" "$R/boot/grub/grub.cfg"
echo "$v1" > "$CTL/uname"
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state trial)"
run finish
check '[ $rc = 0 ] && out_is "Raye kernel kept"' "kept"
check '! called "grub-set-default 0"' "not the menu's first line, which starts the older kernel"
check 'called "grub-set-default gnulinux-advanced-$uuid>gnulinux-$v1-advanced-$uuid"' "the kernel that started is the default"
raye=7.0.0-42-raye
teardown

setup "finish: the archive fails, the copy on the disk does the job"
# measured in VM 130: the network was up, the archive did not answer, and
# the switch waited for the next start although the kernel was on the disk
: > "$CTL/enrolled"
: > "$CTL/archive"; : > "$CTL/need-download"; : > "$CTL/online"; : > "$CTL/archive-down"
add_local_debs
kernel_installed
mkdir -p "$R/var/lib/raye-kernel"; : > "$(state pending)"
run finish
check 'called "install -y -q linux-raye"' "the archive was tried first"
check 'called "linux-image-${raye}_7.0.0-42.1_amd64.deb"' "then the package on the disk"
check '[ -e "$(state trial)" ]' "trial set"
teardown

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
