// When something may happen: plain arithmetic on the time and the time zone,
// without a clock, a bus or a window, so that every case can be tested.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QString>
#include <QTimeZone>

namespace Moments
{
// The one New Year this package is for. In any other year it does nothing.
constexpr int Year = 2027;

constexpr double CountdownStart = -10.0;
// the drawing is loaded a moment before its first frame
constexpr double Prepare = -13.0;
// a PC that comes back later than this shows nothing
constexpr double TooLate = 5.0;
// the timer starts the program about five minutes before; anything much
// earlier is a time zone that changed, and the timer comes again
constexpr double TooEarly = -15 * 60.0;
// no notice any more so close to the countdown
constexpr double LastNotice = -45.0;

enum class Step { Nothing, Wait, Show };

// A zone the PC really was given. "UTC" is what a PC without one has.
bool zoneKnown(const QTimeZone &zone);

// Milliseconds since 1970 of the first moment of the year in that zone.
qint64 midnight(const QTimeZone &zone);

// Seconds from midnight, negative before it.
double fromMidnight(qint64 nowMs, const QTimeZone &zone);

Step step(double t);

// How long to sleep before looking at the time again. Never long: a sleep of
// the PC or a changed clock is noticed at the next look.
int sleepMs(double t);

// 1 to 7 January, for a PC that was off at midnight.
bool firstDays(qint64 nowMs, const QTimeZone &zone);
}
