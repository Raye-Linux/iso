# read by Plasma as it starts (sourced: no "exit" here)
/usr/libexec/raye-gnome/session restore
if [ "${DCONF_PROFILE:-}" = raye-gnome ]; then unset DCONF_PROFILE; fi
# the sign-in screen starts a GNOME keyring daemon for GNOME. In Plasma nobody
# ever opens it, and idle it stops a password change from reaching GNOME's safe
pkill -u "$(id -u)" -f '^/usr/bin/gnome-keyring-daemon --daemonize --login$' 2>/dev/null || true
