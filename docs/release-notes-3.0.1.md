# Raye Linux 3.0.1

December 20, 2026

Raye Linux 3.0.1 is a point release focused on installation reliability across UEFI and legacy BIOS PCs.

Already on Raye Linux 3.0? You do not need to reinstall. Open **Settings → Raye Update → Check for updates** to keep your system up to date.

For a new installation, [download the image](https://www.rayelinux.com/en/download/) and write it to a USB stick of 8 GB or more.

## What changed in 3.0.1

- **UEFI NVRAM fallback:** If a PC's firmware refuses to write a new UEFI boot entry (common on some laptops), the installer now retries automatically using the removable fallback path (`EFI/BOOT/BOOTX64.EFI` with signed shim and GRUB) instead of stopping.
- **Clearer bootloader error details:** When `grub-install` or `efibootmgr` fails, the installer now records and displays the real command error output instead of only the exit code.
- **Pre-install bootloader and disk checks:** The installer verifies that all required GRUB and shim packages are present before installing the bootloader, and adds stronger guards so the live USB stick cannot be targeted.
- **Updated Stable packages:** Built from Raye Linux 3.0 Stable (`resolute`) with `calamares-settings-raye 3.0.2`.

Everything else from [Raye Linux 3.0](https://dl.rayelinux.com/iso/3.0/release-notes-3.0.md) is included unchanged.
