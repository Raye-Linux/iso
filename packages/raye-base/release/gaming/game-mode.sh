# Shared by helpers/src/game_watch.rs, raye-game-start and raye-game-end: where
# things are, and the person's choices from Settings > Gaming > Game Mode.
#
# ~/.config/raye/game-mode.conf, written by Settings:
#   enabled=true|false     Game Mode itself
#   effects=true|false     blur and see-through backgrounds pause in games
#   scheduler=true|false   the game scheduler while a game runs
#   scheduler_name=lavd|bpfland   sched_ext scheduler when scx_loader is active
#   scheduler_mode=gaming|auto|lowlatency   scx_loader mode during a game
#   power=true|false       "Best performance" power mode while plugged in
#   on=KEY ...             Windows programs turned on by hand
#   off=KEY ...            games turned off by hand
# A key is steam:APPID, app:FLATPAK-ID or windows:SPACE. A missing file or
# key means on (except scheduler, which is opt-in so kernel BORE stays default).

proc=${RAYE_GAME_PROC:-/proc}
sys=${RAYE_GAME_SYS:-/sys}
busctl=${RAYE_GAME_BUSCTL:-busctl}
systemctl=${RAYE_GAME_SYSTEMCTL:-systemctl}
scxctl=${RAYE_GAME_SCXCTL:-/usr/bin/scxctl}
xrt=${RAYE_GAME_XDG_RUNTIME:-${XDG_RUNTIME_DIR:-/run/user/$(id -u)}}
runtime=$xrt/raye-game-mode
conf=${RAYE_GAME_CONF:-${XDG_CONFIG_HOME:-$HOME/.config}/raye/game-mode.conf}
# the compositor's blur and see-through backgrounds
pausable=${RAYE_GAME_EFFECTS:-blur contrast}
# the cursor that grows when the mouse moves fast (KDE's "shake to find"):
# in a game a quick flick is aiming, not someone looking for the pointer,
# so it pauses in every game whatever "effects" says
cursor_effects=${RAYE_GAME_CURSOR_EFFECTS:-shakecursor}
statedir=${RAYE_GAME_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/raye/game-mode}

read_conf() {
    # the game scheduler (scx_lavd) is opt-in: kernel BORE stays the desktop
    # default until turned on in Settings > Gaming > Game Mode
    enabled=true effects=true scheduler=false scheduler_name=lavd scheduler_mode=gaming power=true on="" off=""
    [ -r "$conf" ] || return 0
    while IFS='=' read -r key value; do
        case $key in
            enabled) [ "$value" = false ] && enabled=false ;;
            effects) [ "$value" = false ] && effects=false ;;
            scheduler) case $value in true|1|on|yes) scheduler=true ;; *) scheduler=false ;; esac ;;
            scheduler_name)
                case $value in
                    lavd|scx_lavd) scheduler_name=lavd ;;
                    bpfland|scx_bpfland) scheduler_name=bpfland ;;
                esac ;;
            scheduler_mode)
                case $value in
                    gaming|auto|lowlatency) scheduler_mode=$value ;;
                esac ;;
            power) [ "$value" = false ] && power=false ;;
            on) on=$value ;;
            off) off=$value ;;
        esac
    done < "$conf"
}

# listed "word list" word
listed() {
    case " $1 " in *" $2 "*) return 0 ;; esac
    return 1
}

kwin() { "$busctl" --user --timeout=3 call org.kde.KWin /Effects org.kde.kwin.Effects "$@"; }
