#!/bin/sh
# Checks release/tuning/raye-bbr3.service: it only runs on a kernel that has
# no BBRv3 of its own (Ubuntu's), and before the sysctl files, so what a
# person wrote in /etc/sysctl.d wins on every kernel.
set -eu
unit=$(cd "$(dirname "$0")" && pwd)/../raye-bbr3.service
want() { grep -qx "$1" "$unit" || { echo "raye-bbr3.service: no line '$1'" >&2; exit 1; }; }
want 'ConditionPathExists=!/sys/module/tcp_bbr3'
want 'Before=systemd-sysctl.service sysinit.target shutdown.target'
want 'ExecStart=-/usr/sbin/sysctl -q -w net.ipv4.tcp_congestion_control=bbr'
if grep -q '^After=systemd-sysctl' "$unit"; then echo "raye-bbr3.service runs after the sysctl files" >&2; exit 1; fi
echo "raye-bbr3: ok"
