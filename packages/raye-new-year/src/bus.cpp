// SPDX-License-Identifier: GPL-3.0-or-later
#include "bus.h"
#include "moments.h"
#include "streams.h"

#include <KConfigGroup>
#include <KSharedConfig>

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QDBusArgument>
#include <QDBusVariant>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>

#include <unistd.h>

using namespace Qt::StringLiterals;

namespace
{
constexpr int Patience = 1500; // ms

QVariant call(const QDBusConnection &bus, const QString &service, const QString &path,
              const QString &interface, const QString &method, const QVariantList &arguments = {})
{
    QDBusMessage message = QDBusMessage::createMethodCall(service, path, interface, method);
    message.setAutoStartService(bus.name() == QDBusConnection::systemBus().name());
    message.setArguments(arguments);
    const QDBusMessage answer = bus.call(message, QDBus::Block, Patience);
    if (answer.type() != QDBusMessage::ReplyMessage || answer.arguments().isEmpty())
        return {};
    return answer.arguments().constFirst();
}

QVariant property(const QDBusConnection &bus, const QString &service, const QString &path,
                  const QString &interface, const QString &name)
{
    const QVariant answer = call(bus, service, path, u"org.freedesktop.DBus.Properties"_s, u"Get"_s, {interface, name});
    return answer.canConvert<QDBusVariant>() ? answer.value<QDBusVariant>().variant() : QVariant();
}

QString sessionPath()
{
    const QVariant display = property(QDBusConnection::systemBus(), u"org.freedesktop.login1"_s,
                                      u"/org/freedesktop/login1/user/_%1"_s.arg(getuid()), u"org.freedesktop.login1.User"_s, u"Display"_s);
    if (!display.canConvert<QDBusArgument>())
        return {};
    QString id;
    QDBusObjectPath path;
    const QDBusArgument argument = display.value<QDBusArgument>();
    argument.beginStructure();
    argument >> id >> path;
    argument.endStructure();
    return path.path();
}

// Programs that send or take sound and pictures right now.
QJsonArray streams(bool *known)
{
    QProcess dump;
    dump.start(u"pw-dump"_s, {u"--no-colors"_s});
    *known = dump.waitForFinished(2500) && dump.exitStatus() == QProcess::NormalExit && dump.exitCode() == 0;
    if (!*known) {
        dump.kill();
        dump.waitForFinished(500);
        return {};
    }
    return QJsonDocument::fromJson(dump.readAllStandardOutput()).array();
}

} // namespace

namespace Bus
{
std::optional<QTimeZone> trustedZone()
{
    const QDBusConnection bus = QDBusConnection::systemBus();
    const QString service = u"org.freedesktop.timedate1"_s, path = u"/org/freedesktop/timedate1"_s;
    if (!property(bus, service, path, service, u"NTPSynchronized"_s).toBool())
        return {};
    const QTimeZone zone(property(bus, service, path, service, u"Timezone"_s).toString().toUtf8());
    if (!Moments::zoneKnown(zone))
        return {};
    return zone;
}

QString badMoment()
{
    const QDBusConnection system = QDBusConnection::systemBus(), session = QDBusConnection::sessionBus();

    const QString login = sessionPath();
    const QString sessionInterface = u"org.freedesktop.login1.Session"_s;
    if (login.isEmpty() || !property(system, u"org.freedesktop.login1"_s, login, sessionInterface, u"Active"_s).toBool())
        return u"another-session"_s;
    if (property(system, u"org.freedesktop.login1"_s, login, sessionInterface, u"LockedHint"_s).toBool())
        return u"locked"_s;
    const QVariant locked = call(session, u"org.freedesktop.ScreenSaver"_s, u"/ScreenSaver"_s, u"org.freedesktop.ScreenSaver"_s, u"GetActive"_s);
    if (!locked.isValid() || locked.toBool())
        return u"locked"_s;

    const QVariant inhibited = property(session, u"org.freedesktop.Notifications"_s, u"/org/freedesktop/Notifications"_s,
                                        u"org.freedesktop.Notifications"_s, u"Inhibited"_s);
    if (!inhibited.isValid() || inhibited.toBool())
        return u"do-not-disturb"_s;

    // (a PC without power profiles has no battery saver either)
    const QString profiles = u"org.freedesktop.UPower.PowerProfiles"_s;
    if (property(system, profiles, u"/org/freedesktop/UPower/PowerProfiles"_s, profiles, u"ActiveProfile"_s).toString() == "power-saver"_L1)
        return u"battery-saver"_s;

    bool known = false;
    const QJsonArray nodes = streams(&known);
    if (!known)
        return u"no-answer-about-recording"_s;
    if (Streams::screenShared(nodes))
        return u"screen-shared"_s;
    return {};
}

bool callOrFilm()
{
    bool known = false;
    if (Streams::listening(streams(&known)) || !known)
        return true;
    // a player keeps the screen on while a film runs
    const QVariant kept = call(QDBusConnection::sessionBus(), u"org.freedesktop.PowerManagement.Inhibit"_s,
                               u"/org/freedesktop/PowerManagement/Inhibit"_s,
                               u"org.freedesktop.PowerManagement.Inhibit"_s, u"HasInhibit"_s);
    return kept.toBool();
}

bool animationsOff()
{
    const KConfigGroup kde(KSharedConfig::openConfig(u"kdeglobals"_s), u"KDE"_s);
    return kde.readEntry("AnimationDurationFactor", 1.0) <= 0;
}

QString panels()
{
    return call(QDBusConnection::sessionBus(), u"org.kde.plasmashell"_s, u"/PlasmaShell"_s, u"org.kde.PlasmaShell"_s, u"evaluateScript"_s,
                {uR"(var all = [];
panels().forEach(function (p) {
    var s = screenGeometry(p.screen);
    all.push({x: s.x, y: s.y, edge: p.location, height: p.height,
              clock: p.widgets("org.raye.clock").length > 0});
});
print(JSON.stringify(all));)"_s}).toString();
}

void say(const QString &text)
{
    const QDBusConnection bus = QDBusConnection::sessionBus();
    const QString orca = u"org.gnome.Orca.Service"_s;
    if (bus.interface()->isServiceRegistered(orca))
        call(bus, orca, u"/org/gnome/Orca/Service"_s, orca, u"PresentMessage"_s, {text});
}
}
