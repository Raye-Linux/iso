// Where the clock is on a screen, in the coordinates of its corner.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QScreen>

struct Place {
    bool top = false;    // the taskbar is along the top
    bool left = false;   // the clock is at the left (a taskbar on that side)
    int side = 8;        // from the plate to the side of the screen
    int edge = 8;        // from the plate to the top or bottom of the screen
    qreal scale = 1;
    qreal width = 0;     // of the clock under the plate
    bool dark = true;
};

// Windows are dark in the colours the person uses.
bool darkWindows();

Place placeOn(const QScreen *screen, const QString &panels);
