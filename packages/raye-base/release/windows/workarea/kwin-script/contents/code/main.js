// SPDX-License-Identifier: GPL-3.0-or-later
// KWin does not set _NET_WORKAREA on Xwayland's root, so X11 programs
// (Wine above all) take the whole screen for the work area. This sends
// KWin's own work area, per desktop and screen, to raye-xwayland-workarea,
// which writes it where Wine and GTK read it. Sent again whenever screens,
// desktops or a panel change; while Xwayland is not running the helper keeps
// it and Xwayland-session.d applies it.
const SERVICE = "org.raye.XWaylandWorkArea";
let last = "";

function publish() {
    const size = workspace.virtualScreenSize;
    const desktops = workspace.desktops.map(function (desktop) {
        return workspace.screens.map(function (screen) {
            const a = workspace.clientArea(KWin.MaximizeArea, screen, desktop);
            return [a.x, a.y, a.width, a.height];
        });
    });
    const message = JSON.stringify({size: [size.width, size.height], desktops: desktops});
    if (message === last) {
        return;
    }
    last = message;
    callDBus(SERVICE, "/org/raye/XWaylandWorkArea", SERVICE, "Set", message);
}

function watch(window) {
    if (window.dock) {
        window.frameGeometryChanged.connect(function () { publish(); });
    }
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(function (window) {
    watch(window);
    publish();
});
workspace.windowRemoved.connect(function (window) {
    if (window.dock) {
        publish();
    }
});
workspace.screensChanged.connect(function () { publish(); });
workspace.virtualScreenSizeChanged.connect(function () { publish(); });
workspace.desktopsChanged.connect(function () { publish(); });
publish();
