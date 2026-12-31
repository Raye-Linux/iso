// SPDX-License-Identifier: GPL-3.0-or-later
#include "moments.h"

#include <QDateTime>

#include <algorithm>

namespace Moments
{
bool zoneKnown(const QTimeZone &zone)
{
    if (!zone.isValid())
        return false;
    const QByteArray id = zone.id();
    return !id.isEmpty() && id != "UTC" && id != "UCT" && id != "Universal" && id != "Zulu"
        && id != "GMT" && id != "Factory" && !id.startsWith("Etc/") && !id.startsWith("UTC");
}

qint64 midnight(const QTimeZone &zone)
{
    return QDate(Year, 1, 1).startOfDay(zone).toMSecsSinceEpoch();
}

double fromMidnight(qint64 nowMs, const QTimeZone &zone)
{
    return (nowMs - midnight(zone)) / 1000.0;
}

Step step(double t)
{
    if (t < TooEarly || t >= TooLate)
        return Step::Nothing;
    return t < Prepare ? Step::Wait : Step::Show;
}

int sleepMs(double t)
{
    constexpr int longest = 15000;
    const double left = (Prepare - t) * 1000.0;
    return int(std::clamp(left, 20.0, double(longest)));
}

bool firstDays(qint64 nowMs, const QTimeZone &zone)
{
    const QDate day = QDateTime::fromMSecsSinceEpoch(nowMs, zone).date();
    return fromMidnight(nowMs, zone) >= TooLate && day.year() == Year && day.month() == 1 && day.day() <= 7;
}
}
