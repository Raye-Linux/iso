# FL Studio. The installer and the app share one space. A short PipeWire
# buffer keeps latency low; FL Studio ASIO runs on top of it, and Raye
# ASIO is there for the lowest latency. Fonts come from the layer's own
# list now, so Microsoft's core fonts are no longer fetched, and FL Studio
# never loads GDI+, so Windows 7 SP1 (1.36 GB) is not fetched for it.
name="FL Studio"
match="*flstudio* *fl_studio* *fl-studio* *fl?studio*"
verbs="vcrun2022"
# The existing prefix selects both graphics drivers; disable Wayland to avoid duplicate windows.
env="PIPEWIRE_LATENCY=256/48000 WINEDLLOVERRIDES=winewayland.drv=d"
title="fl-studio"
# Signing in (Help > Sign in, Unlock) happens in the browser, which hands
# the result back through the links FL Studio's installer registers
opens="x-scheme-handler/flstudio;x-scheme-handler/fl-cloud-plugins;application/x-flstudio-project"
# a project double-clicked in Files opens in FL Studio, as FL registers .flp
files="flp"
regdefaults="HKCU\Software\Wine\Drivers|Graphics|x11;HKCU\Software\Image-Line\FL Studio 26\General\FruityLoopsMainForm|PluginMenuDisplayMode|0;HKCU\Software\Image-Line\FL Studio 26\General\MIDIForm|DetachPlugsBox|1"
striptoolbar="SysBtnsPanel"
toolbarlabel="Raye - FL Studio"
