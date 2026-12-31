// SPDX-License-Identifier: GPL-3.0-or-later
#include "place.h"

#include <KConfigGroup>
#include <KSharedConfig>

#include <QColor>
#include <QDate>
#include <QFile>
#include <QFontMetricsF>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocale>

#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace
{
constexpr int PlateHeight = 40;
constexpr int BellRoom = 28, OwnBellButton = 48, ClockPadding = 16;

// The width of the taskbar's clock, from the same font and settings.
qreal clockWidth(const KConfigGroup &clock, bool bellInside)
{
    QFont font(u"Inter"_s);
    font.setPixelSize(12);
    font.setFeature("tnum", 1);
    const QFontMetricsF metrics(font);
    const QLocale locale;
    const QDate day(2026, 12, 31);
    const QString style = clock.readEntry("DateFormat", u"short"_s);
    const QString date = !clock.readEntry("ShowDate", true) ? QString()
        : style == "long"_L1    ? locale.toString(day, QLocale::LongFormat)
        : style == "medium"_L1  ? locale.toString(day, u"ddd, MMM d"_s)
        : style == "weekday"_L1 ? locale.toString(day, u"ddd d"_s)
        : style == "iso"_L1     ? day.toString(Qt::ISODate)
                                : locale.toString(day, QLocale::ShortFormat);
    const QString time = clock.readEntry("ShowSeconds", false) ? u"11:59:59 PM"_s : u"11:59 PM"_s;
    const bool oneLine = clock.readEntry("Lines", u"two"_s) == "one"_L1;
    const qreal text = oneLine && !date.isEmpty() ? metrics.horizontalAdvance(date + u"  "_s + time)
                                                  : std::max(metrics.horizontalAdvance(date), metrics.horizontalAdvance(time));
    return std::ceil(text) + ClockPadding + (bellInside ? BellRoom : 0);
}

// From Raye 4.0 on, the Windows 10 look has the bell on a button of its own.
bool bellCanStandApart()
{
    QFile panel(u"/usr/share/plasma/plasmoids/org.raye.quicksettings/contents/ui/main.qml"_s);
    return panel.open(QIODevice::ReadOnly) && panel.readAll().contains("actionCenterId");
}

} // namespace

bool darkWindows()
{
    const KConfigGroup window(KSharedConfig::openConfig(u"kdeglobals"_s), u"Colors:Window"_s);
    return window.readEntry("BackgroundNormal", QColor(0x13, 0x12, 0x17)).lightnessF() < 0.5;
}

Place placeOn(const QScreen *screen, const QString &panels)
{
    const auto shell = KSharedConfig::openConfig(u"rayeshellrc"_s);
    const QString look = shell->group(u"Appearance"_s).readEntry("Look", u"windows11"_s);
    const KConfigGroup taskbar = shell->group(u"Taskbar"_s);

    Place place;
    place.dark = look == "retro"_L1 || darkWindows();

    const QJsonArray all = QJsonDocument::fromJson(panels.toUtf8()).array();
    for (const QJsonValue &panel : all) {
        const QPoint corner(panel[u"x"].toInt(), panel[u"y"].toInt());
        if (corner != screen->geometry().topLeft() || !panel[u"clock"].toBool())
            continue;
        const QString edge = panel[u"edge"].toString();
        const int height = panel[u"height"].toInt();
        if (edge == "left"_L1 || edge == "right"_L1) {
            // too narrow for the plate: beside the clock, at the bar's foot
            place.left = edge == "left"_L1;
            place.side = height + 8;
            return place;
        }
        const bool classic = look == "windows7"_L1 || look == "retro"_L1;
        // "auto" follows the look
        const QString wanted = taskbar.readEntry("Bell", u"auto"_s);
        const bool bell = wanted == "auto"_L1 ? !classic : wanted == "true"_L1;
        const bool ownBell = bell && look == "windows10"_L1 && edge == "bottom"_L1 && bellCanStandApart();
        const int strip = taskbar.readEntry("ShowDesktopCorner", true) ? (classic ? 15 : 8) : 0;
        place.top = edge == "top"_L1;
        place.scale = std::clamp((height - 8) / qreal(PlateHeight), 0.8, 1.35);
        place.side = strip + (ownBell ? OwnBellButton : 0) + (classic || ownBell ? 0 : 4);
        place.edge = std::max(0, int(std::lround((height - PlateHeight * place.scale) / 2)));
        place.width = clockWidth(shell->group(u"Clock"_s), bell && !ownBell) / place.scale;
        return place;
    }
    return place;
}
