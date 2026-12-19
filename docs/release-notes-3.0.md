# Raye Linux 3.0

December 19, 2026

Already using Raye? Open Settings → Raye Update → Check for updates. If Raye
asks you to restart, use the button in Raye Update. You can keep your current
installation.

For a new installation, [download the image](https://www.rayelinux.com/en/download/) and prepare a USB stick of 8 GB or more.

## Sign-in and recovery

In Raye Setup, choose a PIN or a password for sign-in and set up your security questions. To change your choices later, open Settings → Accounts → Sign-in options.

Use your PIN to sign in or unlock the screen. Your password still works, and sudo still requires it. If you forget your PIN or password, follow the link on the sign-in or lock screen. Answer the questions you set up to choose a new PIN or password.

## Desktop and shortcuts

In Settings → Personalization, choose Windows 10 for a left-aligned taskbar, Start tiles and Action Center. Choose Windows 11 to center the icons again.

In Start, right-click an app and choose Add to desktop, or drag it onto the desktop. You can also have Raye create shortcuts for newly installed apps.

Raye Community comes installed and pinned to the taskbar. Open it and sign in with your Raye account to chat with other users.

Each Steam game gets its own taskbar icon. You can also choose KDE Plasma (standard). Each desktop starts its own components, and switching back to Raye no longer opens the welcome screen.

## Display and games

In Settings → System → Display, select your monitor and choose Custom resolution. Enter the width, height and refresh rate. This also works on Hyprland.

To fill the screen while playing at a lower resolution, open Settings → Gaming → Stretched resolution. Choose the game resolution and smooth, sharp or FSR scaling. In Steam, open the game’s properties and paste the command shown into Launch Options.

In FL Studio, Raye ASIO opens at 44.1 kHz and maximized windows stay in place.

## Performance, audio and updates

Background tasks run at idle priority. There are fewer stutters, and Raye keeps apps open while swap space is available. On AC power the processor keeps its performance setting.

Headsets no longer pop when audio resumes. Raye picks faster Ubuntu mirrors and explains update errors more clearly. File Explorer keeps what you type during a search. New text is available in Ukrainian and Russian.

## Optional packages for x86-64-v3 processors

The amd64v3 packages are off by default. On a PC running the Raye kernel, enabling them also installs the Raye v3 kernel. It starts first on the next boot. The generic kernel stays in the boot menu.

**Warning! After the switch, this disk requires an x86-64-v3 processor. It will no longer boot on a PC or virtual machine without that support. Disabling the option stops new amd64v3 installations and leaves existing packages in place. If in doubt, leave it off.**

The next update downloads about 750 MB and reinstalls around 1,500 packages. Check compatibility with `/usr/libexec/raye-apt-v3 status`. If your processor supports it and you accept these limits, run `sudo /usr/libexec/raye-apt-v3 enable --yes`.

## Known issues

- In FL Studio, Raye ASIO stays at 44.1 kHz even if you select 48 kHz.
- TikTok LIVE Studio still needs testing on a physical graphics card. Use OBS Studio to stream for now.
- If your PC previously failed to display Ukrainian, open Settings → Time & language → Language once after updating.
- With Secure Boot, if you miss the blue key enrollment screen, use the new code shown at the next startup. The code from Setup has expired.
- In a virtual machine with VirtIO GPU, the screen can stay black after sleep. Save your work and shut the machine down before you leave it.

## Report a problem

https://github.com/Raye-Linux/iso/issues
or write to bonjour@rayelinux.com.
