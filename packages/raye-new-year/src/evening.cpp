// SPDX-License-Identifier: GPL-3.0-or-later
#include "evening.h"
#include "bus.h"
#include "marks.h"
#include "moments.h"
#include "release.h"

#include <KLocalizedString>

#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDateTime>
#include <QDebug>
#include <QProcess>
#include <QTimer>

#include <unistd.h>

using namespace Qt::StringLiterals;

namespace
{
const QString s_notifications = u"org.freedesktop.Notifications"_s;
const QString s_notificationsPath = u"/org/freedesktop/Notifications"_s;

// Goes on as the other half of this program, in the same process.
void become(const char *half)
{
    const QByteArray self = QCoreApplication::applicationFilePath().toLocal8Bit();
    ::execl(self.constData(), self.constData(), half, static_cast<char *>(nullptr));
    qWarning("raye-new-year: could not go on as %s", half);
}

// "--turn" draws the falling leaf so many seconds after its start
constexpr double TurnBefore = -2.0;

class Notice : public QObject
{
    Q_OBJECT
public:
    using QObject::QObject;

    // false when nobody took it
    bool show(const QString &title, const QString &text, const QStringList &actions, int milliseconds)
    {
        QDBusConnection bus = QDBusConnection::sessionBus();
        bus.connect(s_notifications, s_notificationsPath, s_notifications, u"ActionInvoked"_s, this, SLOT(onAction(uint, QString)));
        bus.connect(s_notifications, s_notificationsPath, s_notifications, u"NotificationClosed"_s, this, SLOT(onClosed(uint, uint)));
        QDBusMessage message = QDBusMessage::createMethodCall(s_notifications, s_notificationsPath, s_notifications, u"Notify"_s);
        const QVariantMap hints{{u"desktop-entry"_s, u"org.raye.newyear"_s},
                                {u"transient"_s, true},
                                {u"suppress-sound"_s, true}};
        message.setArguments({i18n("New Year"), 0u, u"raye-clock"_s, title, text, actions, hints, milliseconds});
        const QDBusReply<uint> reply = bus.call(message, QDBus::Block, 3000);
        m_id = reply.isValid() ? reply.value() : 0;
        return m_id != 0;
    }

    void take()
    {
        if (m_id == 0)
            return;
        QDBusMessage message = QDBusMessage::createMethodCall(s_notifications, s_notificationsPath, s_notifications, u"CloseNotification"_s);
        message.setArguments({m_id});
        QDBusConnection::sessionBus().call(message, QDBus::Block, 1000);
        m_id = 0;
    }

Q_SIGNALS:
    void chosen(const QString &action);
    void closed();

private Q_SLOTS:
    void onAction(uint id, const QString &action)
    {
        if (id == m_id && id != 0)
            Q_EMIT chosen(action);
    }
    void onClosed(uint id, uint)
    {
        if (id == m_id && id != 0)
            Q_EMIT closed();
    }

private:
    uint m_id = 0;
};

class Evening : public QObject
{
    Q_OBJECT
public:
    Evening()
    {
        connect(&m_notice, &Notice::chosen, this, [](const QString &action) {
            if (action == "no"_L1) {
                Marks::set(Marks::refused());
                QCoreApplication::quit();
            }
        });
        m_timer.setSingleShot(true);
        m_timer.setTimerType(Qt::PreciseTimer);
        connect(&m_timer, &QTimer::timeout, this, &Evening::look);
        m_timer.start(0);
    }

private:
    void look()
    {
        const auto zone = Bus::trustedZone();
        if (!zone) {
            // the time service may only be starting again: asked for a while,
            // so that a promised countdown is not lost and no second notice comes
            if (++m_withoutZone > 40) {
                qInfo("raye-new-year: the clock is not set from the network, or its time zone is not known: nothing is shown");
                return QCoreApplication::quit();
            }
            return m_timer.start(3000);
        }
        const Release release = Release::read();
        double t = Moments::fromMidnight(QDateTime::currentMSecsSinceEpoch(), *zone);
        const bool wrong = release.clockWrong();
        if (wrong)
            t -= *release.clockOffset;
        switch (Moments::step(t)) {
        case Moments::Step::Nothing:
            return QCoreApplication::quit();
        case Moments::Step::Show:
            m_notice.take();
            // the turn alone starts with its leaf: not before its moment
            if (wrong && t < TurnBefore)
                return m_timer.start(int((TurnBefore - t) * 1000));
            // nothing without its warning, so a bad moment lasts until here
            if (m_told)
                // with a wrong clock no seconds are counted: the year only turns
                become(wrong ? "--turn" : "--countdown");
            return QCoreApplication::quit();
        case Moments::Step::Wait:
            break;
        }
        if (!m_told && t < Moments::LastNotice)
            tell(Moments::midnight(*zone));
        m_timer.start(Moments::sleepMs(t));
    }

    void tell(qint64 midnight)
    {
        // (the drawing needs Wayland: no promise without it)
        if (qEnvironmentVariableIsEmpty("WAYLAND_DISPLAY"))
            return;
        const QString bad = Bus::badMoment();
        if (!bad.isEmpty()) {
            qInfo("raye-new-year: no notice now (%ls)", qUtf16Printable(bad));
            return;
        }
        QString text = i18n("The last ten seconds of 2026 will count down on the taskbar clock.");
        // the sentence about the new version: these two lines can go
        if (Release::read().comesAt(midnight))
            text += u' ' + i18n("Raye 4.0 comes at midnight.");
        m_told = m_notice.show(i18n("Almost 2027"), text, {u"no"_s, i18n("Not this year")}, 12000);
    }

    QTimer m_timer;
    Notice m_notice;
    int m_withoutZone = 0;
    bool m_told = false;
};
} // namespace

int runEvening(int &argc, char **argv)
{
    QCoreApplication app(argc, argv);
    KLocalizedString::setApplicationDomain(TRANSLATION_DOMAIN);
    if (Marks::has(Marks::refused()) || Marks::has(Marks::shown()))
        return 0;
    Evening evening;
    return app.exec();
}

int runSignIn(int &argc, char **argv)
{
    QCoreApplication app(argc, argv);
    if (Marks::has(Marks::refused()) || Marks::has(Marks::shown()))
        return 0;
    // the desktop comes first, and Raye Update looks about a minute after a
    // start; then a good moment is looked for, ten times
    int tries = 0;
    QTimer timer;
    QObject::connect(&timer, &QTimer::timeout, &app, [&] {
        const auto zone = Bus::trustedZone();
        if (zone && !Moments::firstDays(QDateTime::currentMSecsSinceEpoch(), *zone))
            return app.quit();
        if (zone && Bus::badMoment().isEmpty()) {
            become("--turn");
            return app.quit();
        }
        if (++tries == 10)
            return app.quit();
        timer.start(60000);
    });
    timer.start(90000);
    return app.exec();
}

int runReadyNotice(int &argc, char **argv)
{
    QCoreApplication app(argc, argv);
    KLocalizedString::setApplicationDomain(TRANSLATION_DOMAIN);
    if (!Release::read().ready)
        return 0;
    Notice notice;
    QObject::connect(&notice, &Notice::closed, &app, &QCoreApplication::quit);
    QObject::connect(&notice, &Notice::chosen, &app, [&app](const QString &action) {
        if (action == "show"_L1)
            become("--news-asked");
        app.quit();
    });
    if (!notice.show(i18n("Raye 4.0 is ready"), i18n("See what is new, and restart when you like."),
                     {u"show"_s, i18n("Show me"), u"later"_s, i18n("Later")}, 20000))
        return 0;
    QTimer::singleShot(10 * 60 * 1000, &app, &QCoreApplication::quit);
    return app.exec();
}

#include "evening.moc"
