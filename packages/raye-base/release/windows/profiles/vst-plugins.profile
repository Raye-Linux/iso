# Audio plugin installers (VST, VST3, CLAP). Double-clicked on their own
# they would get a space of their own, and FL Studio would never see what
# they install. space= sends them to FL Studio's space, with its settings.
# The file name sorts last on purpose: the runner takes the first profile
# that matches, so a program with its own profile is never caught by
# *vst* (TAL's MSIs are named installer_vst3_64.msi).
#
# match= only knows names. detect="plugins" makes this the profile for any
# other download raye-windows-plugin-kind finds a plugin in (a plugin
# maker, Native Access, Kontakt, iLok... in its version details), and the
# one the runner asks about when it is not sure.
name="Audio plugins"
match="surge-xt-* dexed-* tal-* valhallasupermassivewin_*.exe vital* *vst*"
space="fl-studio"
detect="plugins"
