// What was already shown or refused, as empty files.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QDir>
#include <QFile>
#include <QStandardPaths>

#include <fcntl.h>
#include <unistd.h>

namespace Marks
{
// one account
inline QString folder()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + QStringLiteral("/raye-new-year");
}
inline bool has(const QString &name)
{
    return QFile::exists(folder() + QLatin1Char('/') + name);
}
inline bool set(const QString &name)
{
    QDir().mkpath(folder());
    QFile file(folder() + QLatin1Char('/') + name);
    return file.open(QIODevice::WriteOnly);
}

// the whole PC: /var/lib/raye-new-year, where every account may add a file
// (see data/raye-new-year.conf)
inline const char *pcMark() { return "/var/lib/raye-new-year/2027-news-shown"; }
inline bool onThisPc() { return QFile::exists(QString::fromLatin1(pcMark())); }
inline void setOnThisPc()
{
    const int file = ::open(pcMark(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
    if (file >= 0)
        ::close(file);
}

inline QString refused() { return QStringLiteral("2027-not-this-year"); }
inline QString shown() { return QStringLiteral("2027-shown"); }
}
