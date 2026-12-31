// What Raye Update says about the new version: two small files in /run.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QByteArray>
#include <QString>

#include <optional>

struct Release {
    // it is downloaded and checked, only the restart is missing
    bool ready = false;
    // Raye Update offers the restart now
    bool open = false;
    qint64 opensAtMs = 0;
    // seconds the PC's clock is ahead of the server's; nothing without an answer
    std::optional<double> clockOffset;

    // more than this and the PC does not count seconds in public
    static constexpr double ClockLimit = 30.0;

    static Release parse(const QByteArray &readyLine, const QByteArray &json);
    static Release read();

    bool clockWrong() const;
    // it may be named: it opens at this very midnight
    bool comesAt(qint64 midnightMs) const;
    // the leaves turn from 3.9: not on a PC that already has a 4.0 before its last one
    bool turnsFrom39(const QString &system, qint64 midnightMs) const;
    // and midnight is past, by the server's time
    bool isHere(qint64 nowMs, qint64 midnightMs) const;
};
