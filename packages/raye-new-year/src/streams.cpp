// SPDX-License-Identifier: GPL-3.0-or-later
#include "streams.h"

#include <QJsonObject>
#include <QSet>

using namespace Qt::StringLiterals;

namespace
{
template<typename Visit>
void eachRunning(const QJsonArray &dump, QLatin1StringView mediaClass, Visit visit)
{
    for (const QJsonValue &entry : dump) {
        const QJsonObject info = entry[u"info"].toObject();
        const QJsonObject props = info[u"props"].toObject();
        if (props[u"media.class"].toString() == mediaClass && info[u"state"].toString() == "running"_L1)
            visit(entry[u"id"].toInt(), props);
    }
}
}

namespace Streams
{
bool screenShared(const QJsonArray &dump)
{
    QSet<int> previews;
    eachRunning(dump, "Stream/Input/Video"_L1, [&previews](int, const QJsonObject &props) {
        if (props[u"node.name"].toString() == "plasmashell"_L1)
            previews.insert(props[u"node.target"].toVariant().toInt());
    });
    bool shared = false;
    eachRunning(dump, "Stream/Output/Video"_L1, [&](int id, const QJsonObject &) { shared = shared || !previews.contains(id); });
    return shared;
}

bool listening(const QJsonArray &dump)
{
    bool any = false;
    eachRunning(dump, "Stream/Input/Audio"_L1, [&any](int, const QJsonObject &) { any = true; });
    return any;
}
}
