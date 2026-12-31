# read by Plasma as it starts (sourced: no "exit" here)
/usr/libexec/raye-gnome/session restore
if [ "${DCONF_PROFILE:-}" = raye-gnome ]; then unset DCONF_PROFILE; fi
