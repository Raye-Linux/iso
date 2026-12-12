# Raye Linux 2.0

Raye Linux 2.0 is out, December 11, 2026. It brings a newer Raye kernel,
KDE Plasma as a third desktop, smoother games, Windows games on older
graphics chips, a volume display that stays out of the way, an on-screen
keyboard that works, and many fixes.

Français : https://dl.rayelinux.com/iso/2.0/release-notes-2.0.fr.md

## Update or install

- **Already on Raye 1.0?** You don't need the new download. Raye Update
  brings 2.0 by itself. To get it now, open Settings > Raye Update and click
  Check for updates, then restart when it asks. Nothing you installed is
  removed.
- **New install:** download the image from https://rayelinux.com/en/download/,
  check it, and write it to a USB stick of 8 GB or more with Rufus (DD Image
  mode), balenaEtcher or Ventoy. Start the computer from the stick (often
  F12, F11, F8 or Esc at power on).

## Please read: the new kernel

Raye 2.0 moves to the Raye kernel 7.3.8. It closes a security hole of the
7.0 kernel and brings BBRv3 for faster networking. We tested it on virtual
machines, with Raye, KDE Plasma and Hyprland, but **not yet on real PCs**.

- **Updating from 1.0:** the 7.0 kernel stays installed. If your PC does
  not start or something misbehaves, choose **Advanced options for Raye
  Linux** in the boot menu, then the line with 7.0, and tell us.
- **New install from the 2.0 image:** it has the 7.3.8 kernel only. If the
  stick does not start on your PC, tell us, and use the 1.0 image meanwhile.

## New in Raye Linux 2.0

- **KDE Plasma (standard).** A third desktop next to Raye and Raye on
  Hyprland: KDE Plasma as KDE makes it, with KDE's own Dolphin and System
  Settings, on the same Raye system. Turn it on in Settings >
  Personalization > Desktop environment, then pick it on the sign-in screen.
  Your Raye desktop is kept as it was.
- **Games.** Game mode keeps the game scheduler on performance for the whole
  game, the pointer no longer grows when you flick the mouse in a game, and
  Raye Update waits for the end of your game before it downloads, installs
  or restarts.
- **Windows games on older graphics chips.** Where DXVK cannot run (for
  example Intel HD Graphics 5500), Raye WinLayer and Raye Proton now draw
  Direct3D with OpenGL instead of stopping. Newer chips keep Vulkan. A
  program can choose with `direct3d=opengl` or `direct3d=vulkan`.
- **Volume display.** The volume, brightness and microphone display now
  sits just above the taskbar, centred, on Raye, KDE Plasma and Hyprland.
- **On-screen keyboard.** It types on the sign-in screen, opens from a tray
  button on the desktop, and has a bar button on Hyprland.
- **Windows open at the right size.** Settings shows its whole home page;
  on a small screen Settings, the Store and Raye's apps open maximized.
- **Boot menu.** Other Linux systems on the PC are listed again, even on
  btrfs (Fedora, openSUSE, another Raye).
- **Installer.** Reinstalling over Raye reuses the EFI partition instead of
  adding a second one, and the slideshow shows the real system. A USB stick
  copy that is incomplete or damaged (for example with Ventoy) now says so
  in plain words instead of "invalid magic number".
- **Store.** Raye Community is offered in the Store instead of being
  installed on every PC, and a removal that would take Raye or the desktop
  with it is refused.
- **Quieter updates.** apt no longer warns about i386 for Firefox's source.
- **More.** New folder icons (thanks Mr-Kotlet), Russian and Ukrainian
  translations (thanks ezzyqq), the first restore point is really made on a
  new install, screen recordings are MP4 and finish fast, and failed sleep
  is detected better.

## Known issues

- The new kernel has not been tested on real PCs yet (see above).
- Russian is not complete yet in Settings and the Store.
- In the light theme, the small folder icons in File Explorer are black.

## Report a problem

Tell us on Discord, https://discord.gg/rayelinux, or write to
bonjour@rayelinux.com. Say what computer you have, what you did, what you
expected and what happened. A photo of the screen helps.

Raye Linux is based on Ubuntu. It is not affiliated with or endorsed by
Canonical Ltd.
