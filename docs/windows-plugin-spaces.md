# Audio plugin installers and FL Studio's space

## The problem

`raye-run-windows` picks a space only from the installer's file name: a
profile's `match=` globs, otherwise a new space named after the file.
`vst-plugins.profile` sends `surge-xt-* dexed-* tal-* valhallasupermassivewin_*.exe
vital* *vst*` to `fl-studio`. Every other plugin setup (`setup-the-glue-v1-7-10.exe`,
`cableguys-shaperbox-v3-5-1.exe`, `setup-mikron-bundle-v1-1-2.exe`) got a space
of its own, so FL Studio never saw the plugin, its registry keys or its
content folders. Nothing told the person, and the only way to fix it was by
hand with `WINEPREFIX`.

## What changes

1. **Content, not only the name.** A new tool,
   `/usr/libexec/raye-windows-plugin-kind FILE`, reads the installer without
   running it and answers `yes`, `maybe` or `no`.
   - `yes`: the file name, an enclosing folder inside a downloaded archive,
     or the installer's version details (CompanyName, ProductName,
     FileDescription), or an MSI's own tables, name a plugin maker or a
     manager or library that goes with plugins (Native Instruments, Native
     Access, Kontakt, Reaktor, iLok/PACE, eLicenser, Arturia, FabFilter,
     u-he, Cytomic, Cableguys, Xfer, Antares, Soundtoys...), or say VST,
     VST3, AAX or CLAP. A generic `Setup.exe` or companion runtime inside an
     unzipped plugin folder lands in the same space as the plugin.
   - `maybe`: the installer's bytes name a plugin folder (`Common Files\VST3`,
     `VstPlugins`, `Common Files\CLAP`, `.vst3`, `.aaxplugin`), or its name uses
     a word plugins go by (plugin, synth, reverb, bundle...). A DAW's own
     installer names these folders too, so this is never decided alone.
   - It reads at most 512 MB. The 1.1 GB FL Studio installer takes 1.4 s.
2. **Asked once, when unsure.** For a download no profile names, `yes` sends
   it to the space of the profile marked `detect="plugins"` (`vst-plugins`,
   which points at `fl-studio`). For `maybe`, and only when that space
   exists, the person gets one question: *"“X” looks like it installs an
   audio plugin. Install it into FL Studio's space, so FL Studio finds it?"*
   The buttons are **Into FL Studio** and **Its own space**, in English and
   French. A profile matched by name is never read, so FL Studio's own
   installer and every checked program behave exactly as before.
3. **Safety net after the setup.** If a setup still made a new space and
   that space now has `Common Files\VST3`, `CLAP`, `VST2`, `Avid\...\Plug-Ins`
   or a `*VST*Plugins` folder (a ready space has none of these), the person
   is asked once whether to install it again into FL Studio's space. On yes,
   the space this setup made is removed with `raye-windows remove-space` and
   the setup runs again in `fl-studio`, with the same switches and a clean
   Wine environment. A space that already existed is never offered for
   removal.
4. **Install into a space.** `raye-run-windows --space SPACE --setup FILE
   [--args ARGS]` runs a setup in an existing space, whatever its name would
   have chosen. Dolphin gets **Install into a Windows space…** on .exe and
   .msi files (`/usr/share/kio/servicemenus/raye-windows-install-into.desktop`).
   It lists the existing spaces by their program's name, for example "FL
   Studio (fl-studio)". A KDE service menu is static, so the list is a
   question, not a submenu.
5. **Double-click a plugin file.** A bare `.dll` goes into
   `Program Files\VstPlugins`, `.vst3` into `Common Files\VST3`, and `.clap`
   into `Common Files\CLAP` in the plugin host's space. The `.vst3` and `.clap`
   MIME types are registered to open with `raye-run-windows`; a VST3 bundle
   directory is copied whole.
6. **Libraries stay with their plugin.** Native Access, Kontakt, iLok and
   Arturia Software Center count as `yes`, so a manager and the libraries it
   installs land in the same space as the plugins that read their registry
   keys.

## Files

| File | Change |
|---|---|
| `packages/raye-base/release/windows/raye-run-windows` | content detection, question, safety net, `--space … --setup` |
| `packages/raye-base/release/windows/raye-windows-plugin-kind` | new: the detector |
| `packages/raye-base/release/windows/raye-windows-install-into` (+ `.desktop`) | new: Dolphin "Install into" |
| `packages/raye-base/release/windows/profiles/vst-plugins.profile` | `detect="plugins"` |
| `packages/raye-base/debian/raye-release-paths` | ships the three new files |
| `release/windows/tests/test_run_windows.py`, `test_plugin_kind.py`, `test_install_into.py`, `test_shipped_profiles.py` | tests |
| `release/windows/raye-windows.xml`, `mimeapps.list`, `raye-run-windows.desktop` | double-click associations for `.vst3` and `.clap` |
| `release/windows/tests/test_plugin_file_types.py` | association tests |

## Not in this change

- **Moving an installed program to another space** (Store or Settings
  button). That code lives in `store/` (`store/windows/lib/spaces.h`,
  `raye-store-windows`), not in `iso`. A move has to run the uninstaller in
  the old space and the setup again in the new one, because registry keys
  and Wine paths are tied to the space. Copying `drive_c` folders is not
  enough. The `--space … --setup` form added here is the piece that button
  would call.

## Test plan

Automated tests:

```
cd packages/raye-base
python3 -I -m unittest discover -s release/windows/tests
python3 -I -m pytest -q debian/
```

By hand, on a Raye with FL Studio installed (use free plugins or ones you
own):

1. A setup whose name says nothing (Surge XT renamed `setup.exe`; a vendor
   setup such as FabFilter's) goes straight to `fl-studio`, with no question.
   `ls ~/.local/share/raye/windows/` shows no new space.
2. `free-reverb-setup.exe` (a `maybe`) asks once. **Into FL Studio** puts it
   there. **Its own space** makes its own space and does not ask again.
3. A plugin setup that slips through and puts in a VST3 asks after it
   finishes. On yes its space is gone and it runs again in `fl-studio`.
4. Notepad++ and 7-Zip installers: no question, same spaces as before.
5. In Dolphin, right-click an .exe, choose **Install into a Windows space…**,
   then **FL Studio**. The setup runs in `fl-studio`.
6. FL Studio > Options > Manage plugins > Find more plugins lists the new
   plugins, and they load and make sound.
7. With no `fl-studio` space, a `maybe` asks nothing and a `yes` creates
   `fl-studio`. FL Studio installed afterwards finds the plugin.
8. Double-click `.dll`, `.vst3` and `.clap` plugin files; each is copied into
   the corresponding plugin folder in `fl-studio`.
