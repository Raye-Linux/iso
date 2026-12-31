// SPDX-License-Identifier: GPL-3.0-or-later
#include "release.h"

#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>

#include <cmath>

using namespace Qt::StringLiterals;

namespace
{
constexpr auto Version = "4.0"_L1;
constexpr qint64 SameMidnight = 60000; // ms

QByteArray contents(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.read(4096) : QByteArray();
}
}

Release Release::parse(const QByteArray &readyLine, const QByteArray &json)
{
    Release release;
    const QJsonObject all = QJsonDocument::fromJson(json).object();
    if (all[u"clockOffset"].isDouble())
        release.clockOffset = all[u"clockOffset"].toDouble();
    if (all[u"release"].toString() != Version)
        return release;
    release.ready = all[u"ready"].toBool() && QLatin1StringView(readyLine.trimmed()) == Version;
    release.open = all[u"open"].toBool();
    release.opensAtMs = qint64(all[u"opensAt"].toDouble() * 1000);
    return release;
}

Release Release::read()
{
    return parse(contents(u"/run/raye-update/ready-release"_s), contents(u"/run/raye-update/release.json"_s));
}

bool Release::clockWrong() const
{
    return clockOffset && std::abs(*clockOffset) > ClockLimit;
}

bool Release::comesAt(qint64 midnightMs) const
{
    return ready && clockOffset && !clockWrong() && qAbs(opensAtMs - midnightMs) <= SameMidnight;
}

bool Release::turnsFrom39(const QString &system, qint64 midnightMs) const
{
    return system == "3.9"_L1 && comesAt(midnightMs);
}

bool Release::isHere(qint64 nowMs, qint64 midnightMs) const
{
    return comesAt(midnightMs) && nowMs - qint64(*clockOffset * 1000) >= opensAtMs;
}
