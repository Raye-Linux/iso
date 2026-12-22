#!/bin/bash
#
# Builds the Raye Net Install ISO from a live root made beforehand.
#
#   sudo ROOT=<live root> FIRMWARE=<network firmware tree> INSTALLER=<installer repo> \
#        TOOLS=<root with xorriso and mtools> ./build-net.sh
#
# The image holds no Raye system: the installer's rayefetch step downloads it.
# Output: $OUT/raye-net-<version>-<date>-amd64.iso. Nothing is published here.
# WORK must be a new or empty folder.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
ROOT=${ROOT:?} FIRMWARE=${FIRMWARE:?} INSTALLER=${INSTALLER:?} TOOLS=${TOOLS:?}
OUT=${OUT:-$here/out} WORK=${WORK:-$here/work-net}
SUITE=resolute
version=$(cat "$here/VERSION") stamp=$(date +%Y%m%d)
name=raye-net-$(tr 'A-Z ' 'a-z-' <<<"$version")-$stamp-amd64
volume=$(tr 'a-z. ' 'A-Z__' <<<"RAYE NET $version")
apt=$here/packages/raye-base/release/apt

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'build-net.sh: %s\n' "$*" >&2; exit 1; }

# what the live system gets on top of its packages
overlay() {
    say "Raye's part of the live system"
    local d=$ROOT/usr/share/raye/netinstall s
    for s in etc/calamares usr/lib/calamares usr/lib/raye-textsetup usr/libexec usr/sbin usr/lib/systemd/system; do
        install -d "$ROOT/$s"
        cp -a "$INSTALLER/$s/." "$ROOT/$s/"
    done
    cp -a "$FIRMWARE/usr/lib/firmware/." "$ROOT/usr/lib/firmware/"
    { cat "$here/config/casper.conf"; echo "export LIVEMEDIA_TIMEOUT=20"; } > "$ROOT/etc/casper.conf"
    echo raye-net > "$ROOT/etc/hostname"
    # Ubuntu's file leaves cables to netplan, which is not here
    install -d "$ROOT/etc/NetworkManager/conf.d"
    : > "$ROOT/etc/NetworkManager/conf.d/10-globally-managed-devices.conf"

    # the same words as raye-release and raye-system, which own these files later
    install -d "$d/apt/etc/apt/"{sources.list.d,mirrors,preferences.d,apt.conf.d} "$d/apt/usr/share/keyrings"
    install -m644 "$here/config/ubuntu.sources" "$d/apt/etc/apt/sources.list.d/ubuntu.sources"
    install -m644 "$apt/raye.sources" "$apt/mozilla.sources" "$d/apt/etc/apt/sources.list.d/"
    install -m644 "$apt/raye-mirrors.list" "$d/apt/etc/apt/mirrors/raye.list"
    for s in ubuntu ubuntu-security; do
        install -m644 "$apt/$s-mirrors.list" "$d/apt/etc/apt/mirrors/$s.list"
        install -m644 "$apt/$s-mirrors.list" "$d/apt/etc/apt/mirrors/$s-nearby.list"
    done
    install -m644 "$apt/raye-pins.pref" "$d/apt/etc/apt/preferences.d/"
    install -m644 "$here/packages/raye-base/keyring/raye-archive-keyring.gpg" "$apt/mozilla-archive-keyring.asc" \
        "$d/apt/usr/share/keyrings/"
    for s in "$SUITE" "$SUITE-updates" "$SUITE-security"; do
        echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] mirror+file:/usr/share/raye/netinstall/apt/etc/apt/mirrors/ubuntu.list $s main restricted universe multiverse"
    done > "$d/bootstrap.list"

    # one list for both images: what the normal one installs, less the live parts
    printf '%s\n' casper calamares calamares-data calamares-settings-raye > "$d/live-only.list"
    grep -v '^\s*#' "$here/config/live.list" | grep -v '^\s*$' | grep -vxFf "$d/live-only.list" |
        grep -vxFf <(printf '%s\n' ${NOT_YET:-} nothing-else) > "$d/full.list"
    cp "$here/net/system.list" "$d/system.list"
    printf '%s\n' linux-image-raye linux-headers-raye linux-modules-broadcom-sta-raye > "$d/kernel.list"
    sed -n 's/.*in_root locale-gen \(.*\) >\/dev\/null/\1/p' "$here/build.sh" > "$d/locales"
    [ "$(wc -w < "$d/locales")" -ge 8 ] || die "no locales found in build.sh"

    install -Dm755 "$here/net/initrd-hook" "$ROOT/etc/initramfs-tools/hooks/raye-net"
    chroot "$ROOT" systemctl enable raye-setup-text.service 2>/dev/null
    : > "$ROOT/etc/machine-id"
    ln -sf ../run/systemd/resolve/stub-resolv.conf "$ROOT/etc/resolv.conf"
}

# the normal image's menu file with the net install's entries in it
menu() {
    awk -v own="$here/net/menu.cfg" '
        /^# The stick opens on the desktop to try/ { while ((getline line < own) > 0) print line; skip = 1; put = 1 }
        skip && /^fi$/ { skip = 0 }
        !skip { print }
        END { exit !put }' "$here/boot/grub/grub.cfg" | sed "s|@LABEL@|$volume|"
}

pack() {
    say "Packing"
    local kver tree=$WORK/tree kind what ex=()
    kver=$(basename "$(ls -d "$ROOT"/usr/lib/modules/*)")
    install -d "$tree"/{casper,.disk,boot/grub/fonts,boot/grub/i386-pc,EFI/BOOT}
    chroot "$ROOT" update-initramfs -u -k all > "$WORK/initramfs.log" 2>&1
    cp "$ROOT/boot/vmlinuz-$kver" "$tree/casper/vmlinuz"
    if [ "${LEVEL:-22}" -ge 19 ]; then
        "$here/tools/initrd-repack" "$ROOT/boot/initrd.img-$kver" "$tree/casper/initrd"
    else
        cp -L "$ROOT/boot/initrd.img-$kver" "$tree/casper/initrd"
    fi
    while read -r kind what; do
        case $kind in
            kernel) ex+=("usr/lib/modules/$kver/kernel/$what") ;;
            file) ex+=("$what") ;;
        esac
    done < "$here/net/live-left-out"
    chroot "$ROOT" dpkg-query -W --showformat='${Package} ${Version}\n' > "$tree/casper/filesystem.manifest"
    mksquashfs "$ROOT" "$tree/casper/filesystem.squashfs" -comp zstd -Xcompression-level "${LEVEL:-22}" -b 1M \
        -noappend -quiet -no-progress -mem 2G -processors "${PROCS:-8}" -wildcards -e "${ex[@]}"
    du -sx --block-size=1 "$ROOT" | cut -f1 > "$tree/casper/filesystem.size"
    echo "Raye Linux Net Install $version - amd64 ($stamp)" > "$tree/.disk/info"
    echo 'set raye_complete=1' > "$tree/.disk/raye-complete"

    # Secure Boot: Microsoft-signed shim, then the signed CD GRUB, as in build.sh
    local shim=$ROOT/usr/lib/shim/shimx64.efi.signed
    [ ! -f "$shim.latest" ] || shim=$shim.latest
    cp "$shim" "$tree/EFI/BOOT/BOOTX64.EFI"
    cp "$ROOT/usr/lib/shim/mmx64.efi" "$tree/EFI/BOOT/"
    cp "$ROOT/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed" "$tree/EFI/BOOT/grubx64.efi"
    menu > "$tree/boot/grub/grub.cfg"
    cp "$ROOT/usr/share/grub/unicode.pf2" "$tree/boot/grub/fonts/"
    cp "$ROOT"/usr/lib/grub/i386-pc/*.{mod,lst} "$tree/boot/grub/i386-pc/"
    chroot "$ROOT" grub-mkimage -O i386-pc-eltorito -d /usr/lib/grub/i386-pc -p /boot/grub \
        -o /tmp/eltorito.img biosdisk iso9660 part_msdos part_gpt search \
        normal configfile linux echo test font gfxterm vbe all_video sleep reboot
    mv "$ROOT/tmp/eltorito.img" "$tree/boot/grub/i386-pc/eltorito.img"
    (cd "$tree" && find . -type f ! -name md5sum.txt -print0 | sort -z | xargs -0 md5sum > md5sum.txt)
}

write_iso() {
    say "Writing $name.iso"
    install -d "$OUT" "$TOOLS/mnt/net"
    cp "$ROOT/usr/lib/grub/i386-pc/boot_hybrid.img" "$WORK/"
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
overlay
pack
write_iso
