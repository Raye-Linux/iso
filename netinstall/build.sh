#!/bin/bash
#
# Builds the Raye Linux Net Install ISO: a small live system that asks for
# language, keyboard and network, then installs the newest signed
# raye-netinstall (packages/raye-netinstall) in memory, which does the rest.
#
#   sudo WORK=<new empty folder> ./netinstall/build.sh
#
#   TOOLS   root with the programs of tools.list; made when it isn't there,
#           kept for the next build
#   LEVEL   zstd level of the live system (22; 3 for a quick test)
#   OUT     where raye-netinstall-amd64.iso goes
#
# It holds no Raye version: it is only built again for a new kernel, new
# Wi-Fi firmware, Secure Boot, or a change in the first screens. NUMBER
# tells the builds apart. Nothing is published here.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) iso=$(cd "$(dirname "$0")/.." && pwd)
WORK=${WORK:?} OUT=${OUT:-$iso/out} TOOLS=${TOOLS:-$WORK-tools}
SUITE=resolute
MIRROR=${MIRROR:-http://archive.ubuntu.com/ubuntu}
NUMBER=$(cat "$here/NUMBER")
name=raye-netinstall-amd64
volume=RAYE_NETINSTALL
ROOT=$WORK/root apt=$iso/packages/raye-base/release/apt keyring=$iso/packages/raye-base/keyring/raye-archive-keyring.gpg

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'build.sh: %s\n' "$*" >&2; exit 1; }
listed() { sed 's/#.*//' "$1" | xargs | tr ' ' ','; }

make_root() { # <folder> <list> [options]
    local to=$1 list=$2; shift 2
    mmdebstrap --mode=root --variant=apt --architectures=amd64 --keyring=/usr/share/keyrings \
        --components=main,restricted,universe,multiverse \
        --aptopt='APT::Install-Recommends "false"' --aptopt='Acquire::Languages "none"' "$@" \
        --dpkgopt='path-exclude=/usr/share/man/*' --dpkgopt='path-exclude=/usr/share/info/*' \
        --include="$(listed "$list")" "$SUITE" "$to" \
        "deb $MIRROR $SUITE main restricted universe multiverse" \
        "deb $MIRROR $SUITE-updates main restricted universe multiverse" \
        "deb $MIRROR $SUITE-security main restricted universe multiverse"
}

overlay() {
    say "The first screens"
    local d=$ROOT/usr/share/raye/net-start kver
    kver=$(basename "$(ls -d "$ROOT"/usr/lib/modules/*)")
    install -d "$d/sources" "$ROOT/etc/apt/mirrors" "$ROOT/etc/NetworkManager/conf.d"
    install -m755 "$here/starter/main.py" "$here/starter/session" "$d/"
    install -m644 "$here"/starter/{wifi.py,words.py,number} "$d/"
    install -m644 "$here/starter/raye-net-start.service" "$ROOT/usr/lib/systemd/system/"
    echo "$NUMBER" > "$d/build"
    install -m644 "$keyring" "$ROOT/usr/share/keyrings/"
    install -m644 "$apt/raye-mirrors.list" "$ROOT/etc/apt/mirrors/raye.list"
    for s in ubuntu ubuntu-security; do
        install -m644 "$apt/$s-mirrors.list" "$ROOT/etc/apt/mirrors/$s-nearby.list"
    done
    # the first screens ask only Raye's servers; the package needs Ubuntu's too
    install -m644 "$apt/raye.sources" "$d/sources/"
    install -m644 "$apt/raye.sources" "$iso/config/ubuntu.sources" "$ROOT/etc/apt/sources.list.d/"
    : > "$ROOT/etc/apt/sources.list"
    rm -f "$ROOT/etc/apt/sources.list.d/0000"*
    python3 "$here/firmware.py" "$ROOT/usr/lib/modules/$kver" "$TOOLS/usr/lib/firmware" "$ROOT/usr/lib/firmware"
    { cat "$iso/config/casper.conf"; echo "export LIVEMEDIA_TIMEOUT=20"; } > "$ROOT/etc/casper.conf"
    echo raye-netinstall > "$ROOT/etc/hostname"
    # Ubuntu's file leaves cables to netplan, which is not here
    : > "$ROOT/etc/NetworkManager/conf.d/10-globally-managed-devices.conf"
    install -m755 "$here/initrd-hook" "$ROOT/etc/initramfs-tools/hooks/raye-net"
    chroot "$ROOT" systemctl enable raye-net-start.service 2>/dev/null
    : > "$ROOT/etc/machine-id"
    ln -sf ../run/systemd/resolve/stub-resolv.conf "$ROOT/etc/resolv.conf"
}

# the normal image's menu file with the net install's entries in it
menu() {
    awk -v own="$here/menu.cfg" '
        /^# The stick opens on the desktop to try/ { while ((getline line < own) > 0) print line; skip = 1; put = 1 }
        skip && /^fi$/ { skip = 0 }
        !skip { print }
        END { exit !put }' "$iso/boot/grub/grub.cfg" | sed "s|@LABEL@|$volume|"
}

pack() {
    say "Packing"
    local kver tree=$WORK/tree kind what ex=()
    kver=$(basename "$(ls -d "$ROOT"/usr/lib/modules/*)")
    install -d "$tree"/{casper,.disk,boot/grub/fonts,boot/grub/i386-pc,EFI/BOOT}
    # no package installed later in memory makes a start file again
    sed -i 's/^update_initramfs=.*/update_initramfs=yes/' "$ROOT/etc/initramfs-tools/update-initramfs.conf"
    chroot "$ROOT" update-initramfs -u -k all > "$WORK/initramfs.log" 2>&1
    cp "$ROOT/boot/vmlinuz-$kver" "$tree/casper/vmlinuz"
    sed -i 's/^update_initramfs=.*/update_initramfs=no/' "$ROOT/etc/initramfs-tools/update-initramfs.conf"
    if [ "${LEVEL:-22}" -ge 19 ]; then
        "$iso/tools/initrd-repack" "$ROOT/boot/initrd.img-$kver" "$tree/casper/initrd"
    else
        cp -L "$ROOT/boot/initrd.img-$kver" "$tree/casper/initrd"
    fi
    while read -r kind what; do
        case $kind in
            kernel) ex+=("usr/lib/modules/$kver/kernel/$what") ;;
            file) ex+=("$what") ;;
        esac
    done < "$here/left-out"
    chroot "$ROOT" dpkg-query -W --showformat='${Package} ${Version}\n' > "$tree/casper/filesystem.manifest"
    mksquashfs "$ROOT" "$tree/casper/filesystem.squashfs" -comp zstd -Xcompression-level "${LEVEL:-22}" -b 1M \
        -noappend -quiet -no-progress -mem 2G -processors "${PROCS:-8}" -wildcards -e "${ex[@]}"
    du -sx --block-size=1 "$ROOT" | cut -f1 > "$tree/casper/filesystem.size"
    echo "Raye Linux Net Install, build $NUMBER - amd64" > "$tree/.disk/info"
    echo 'set raye_complete=1' > "$tree/.disk/raye-complete"

    # Secure Boot: Microsoft-signed shim, then the signed CD GRUB, as in build.sh
    local shim=$TOOLS/usr/lib/shim/shimx64.efi.signed
    [ ! -f "$shim.latest" ] || shim=$shim.latest
    cp "$shim" "$tree/EFI/BOOT/BOOTX64.EFI"
    cp "$TOOLS/usr/lib/shim/mmx64.efi" "$tree/EFI/BOOT/"
    cp "$TOOLS/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed" "$tree/EFI/BOOT/grubx64.efi"
    menu > "$tree/boot/grub/grub.cfg"
    cp "$TOOLS/usr/share/grub/unicode.pf2" "$tree/boot/grub/fonts/"
    cp "$TOOLS"/usr/lib/grub/i386-pc/*.{mod,lst} "$tree/boot/grub/i386-pc/"
    chroot "$TOOLS" grub-mkimage -O i386-pc-eltorito -d /usr/lib/grub/i386-pc -p /boot/grub \
        -o /tmp/eltorito.img biosdisk iso9660 part_msdos part_gpt search \
        normal configfile linux echo test font gfxterm vbe all_video sleep reboot
    mv "$TOOLS/tmp/eltorito.img" "$tree/boot/grub/i386-pc/eltorito.img"
    (cd "$tree" && find . -type f ! -name md5sum.txt -print0 | sort -z | xargs -0 md5sum > md5sum.txt)
}

write_iso() {
    say "Writing $name.iso"
    install -d "$OUT" "$TOOLS/mnt/net"
    cp "$TOOLS/usr/lib/grub/i386-pc/boot_hybrid.img" "$WORK/"
    mount --bind "$WORK" "$TOOLS/mnt/net"
    trap 'umount "$TOOLS/mnt/net"' EXIT
    chroot "$TOOLS" sh -ec '
        cd /mnt/net
        mkfs.vfat -C -n RAYE_EFI efi.img 8192 >/dev/null
        mmd -i efi.img ::/EFI ::/EFI/BOOT ::/boot ::/boot/grub ::/.disk
        mcopy -i efi.img tree/EFI/BOOT/* ::/EFI/BOOT/
        mcopy -i efi.img tree/boot/grub/grub.cfg ::/boot/grub/
        mcopy -i efi.img tree/.disk/info ::/.disk/info
        xorriso -as mkisofs -r -J -joliet-long -iso-level 3 -V "$1" -o out.iso \
            --grub2-mbr boot_hybrid.img -partition_offset 16 --mbr-force-bootable \
            -append_partition 2 0xef efi.img -appended_part_as_gpt \
            -iso_mbr_part_type a2a0d0eb-e5b9-3344-87c0-68b6b72699c7 -c /boot.catalog \
            -b /boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
            -eltorito-alt-boot -e --interval:appended_partition_2:all:: -no-emul-boot \
            --sort-weight -1 /.disk/raye-complete tree' sh "$volume" > "$WORK/xorriso.log" 2>&1 ||
        { tail -20 "$WORK/xorriso.log" >&2; exit 1; }
    mv "$WORK/out.iso" "$OUT/$name.iso"
    (cd "$OUT" && sha256sum "$name.iso" > "$name.iso.sha256")
    ls -l "$OUT/$name.iso"
}

[ "$(id -u)" = 0 ] || die "run me as root"
[ -z "$(ls -A "$WORK" 2>/dev/null)" ] || die "$WORK is not empty"
install -d "$WORK"
[ -d "$TOOLS/usr/lib/shim" ] || { say "Programs for the build"; make_root "$TOOLS" "$here/tools.list"; }
say "The live system"
# firmware.py puts in the part of the firmware that a network driver can load
make_root "$ROOT" "$here/live.list" --dpkgopt='path-exclude=/usr/share/doc/*' \
    --dpkgopt='path-exclude=/usr/lib/firmware/*' \
    --dpkgopt='path-include=/usr/share/doc/*/copyright' --dpkgopt='path-exclude=/usr/share/locale/*'
overlay
pack
write_iso
