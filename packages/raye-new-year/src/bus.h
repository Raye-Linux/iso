// What the program asks the running desktop. Every question has a short time
// limit, and no answer always means "do not show anything".
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QString>
#include <QTimeZone>

#include <optional>

namespace Bus
{
// The zone and whether the clock was set from the network; nothing when one
// of the two is missing.
std::optional<QTimeZone> trustedZone();

// Why this is a bad moment, in one word for the journal; "" for a good one.
// (Full-screen windows are not in here: the drawing looks for them itself.)
QString badMoment();

// Somebody is in a call or plays a film: the countdown on the clock is fine,
// a window is not.
bool callOrFilm();

bool animationsOff();

// What Raye's own shell knows about the taskbars, as JSON; "" without it.
QString panels();

// Read aloud by the screen reader, when one runs.
void say(const QString &text);
}
