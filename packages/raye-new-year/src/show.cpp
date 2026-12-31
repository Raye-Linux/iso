// SPDX-License-Identifier: GPL-3.0-or-later
#include "show.h"
#include "bus.h"
#include "marks.h"
#include "moments.h"
#include "place.h"
#include "release.h"

#include <KLocalizedString>
#include <LayerShellQt/Window>

#include <QDBusConnection>
#include <QDateTime>
#include <QElapsedTimer>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQuickWindow>
#include <QSysInfo>
#include <QTimer>

#include <algorithm>
#include <cmath>
#include <memory>
#include <unistd.h>
#include <vector>

using namespace Qt::StringLiterals;

namespace
{
// room for the paper around the plate
constexpr QSize Room(700, 380);
// a clock that was set by hand meanwhile
constexpr double ClockJump = 0.75;

class Stage : public QObject
{
    Q_OBJECT
public:
    Stage(Showing what, const QTimeZone &zone)
        : m_what(what)
        , m_midnight(Moments::midnight(zone))
    {
        m_since.start();
        // the turn alone starts just before the leaf falls
        m_first = what == Showing::Turn ? -1.5 : wallSeconds();
        m_wall = wallSeconds();
    }

    // The same number for every screen.
    Q_INVOKABLE double seconds() const { return m_first + m_since.nsecsElapsed() / 1e9; }

    bool clockJumped() const { return std::abs(wallSeconds() - m_wall - m_since.nsecsElapsed() / 1e9) > ClockJump; }

public Q_SLOTS:
    // the lock screen came, or Do Not Disturb
    void onLocked(bool locked)
    {
        if (locked)
            Q_EMIT stop();
    }
    void onChanged(const QString &, const QVariantMap &changed, const QStringList &)
    {
        if (changed.value(u"Inhibited"_s).toBool())
            Q_EMIT stop();
    }

Q_SIGNALS:
    void stop();

private:
    double wallSeconds() const { return (QDateTime::currentMSecsSinceEpoch() - m_midnight) / 1000.0; }

    Showing m_what;
    qint64 m_midnight;
    double m_first;
    double m_wall;
    QElapsedTimer m_since;
};

void lay(QQuickWindow *window, QScreen *screen, const Place &place)
{
    using LayerShellQt::Window;
    window->setScreen(screen);
    window->setPosition(screen->geometry().topLeft());
    auto *layer = Window::get(window);
    // without this every window goes to the first screen
    layer->setScreen(screen);
    layer->setScope(u"raye-new-year"_s);
    layer->setLayer(Window::LayerOverlay);
    layer->setAnchors(Window::Anchors(place.top ? Window::AnchorTop : Window::AnchorBottom)
                      | (place.left ? Window::AnchorLeft : Window::AnchorRight));
    // over the taskbar, not beside it, and it takes no room from windows
    layer->setExclusiveZone(-1);
    layer->setKeyboardInteractivity(Window::KeyboardInteractivityNone);
    window->setFlags(window->flags() | Qt::FramelessWindowHint | Qt::WindowTransparentForInput | Qt::WindowDoesNotAcceptFocus);
}
} // namespace

int runShow(int &argc, char **argv, Showing what)
{
    QGuiApplication app(argc, argv);
    app.setApplicationName(u"raye-new-year"_s);
    app.setDesktopFileName(u"org.raye.newyear"_s);
    app.setQuitOnLastWindowClosed(false);
    KLocalizedString::setApplicationDomain(TRANSLATION_DOMAIN);
    if (!QGuiApplication::platformName().startsWith("wayland"_L1))
        return 0;

    const auto zone = Bus::trustedZone();
    if (!zone)
        return 0;
    const QString bad = Bus::badMoment();
    if (!bad.isEmpty()) {
        qInfo("raye-new-year: nothing is shown (%ls)", qUtf16Printable(bad));
        return 0;
    }

    const bool still = Bus::animationsOff();
    const qint64 midnight = Moments::midnight(*zone);
    // asked again at midnight: until then it is only on its way
    const bool version = !still && Release::read().turnsFrom39(QSysInfo::productVersion(), midnight);
    Stage stage(what, *zone);
    if (what == Showing::Countdown && Moments::step(stage.seconds()) != Moments::Step::Show)
        return 0;

    QObject::connect(&stage, &Stage::stop, &app, [&app] { app.exit(0); });
    QDBusConnection bus = QDBusConnection::sessionBus();
    bus.connect(u"org.freedesktop.ScreenSaver"_s, u"/ScreenSaver"_s, u"org.freedesktop.ScreenSaver"_s, u"ActiveChanged"_s,
                &stage, SLOT(onLocked(bool)));
    bus.connect(u"org.freedesktop.Notifications"_s, u"/org/freedesktop/Notifications"_s, u"org.freedesktop.DBus.Properties"_s,
                u"PropertiesChanged"_s, &stage, SLOT(onChanged(QString, QVariantMap, QStringList)));

    QQmlEngine engine;
    // who has a full-screen window; without an answer nothing is shown
    QQmlComponent watchComponent(&engine, QUrl(u"qrc:/raye/newyear/Watch.qml"_s));
    const std::unique_ptr<QObject> watch(watchComponent.create());
    if (!watch) {
        qWarning().noquote() << watchComponent.errorString();
        return 0;
    }
    QQmlComponent showComponent(&engine, QUrl(u"qrc:/raye/newyear/Show.qml"_s));
    const QString panels = Bus::panels();
    std::vector<std::unique_ptr<QQuickWindow>> windows;
    const QList<QScreen *> screens = QGuiApplication::screens();
    for (QScreen *screen : screens) {
        const Place place = placeOn(screen, panels);
        QObject *made = showComponent.createWithInitialProperties({
            {u"stage"_s, QVariant::fromValue<QObject *>(&stage)},
            {u"still"_s, still},
            {u"withVersion"_s, version},
            {u"dark"_s, place.dark},
            {u"onTop"_s, place.top},
            {u"onLeft"_s, place.left},
            {u"side"_s, place.side},
            {u"edge"_s, place.edge},
            {u"size"_s, place.scale},
            {u"clockWidth"_s, place.width},
            {u"width"_s, qMin(Room.width(), screen->geometry().width())},
            {u"height"_s, qMin(Room.height(), screen->geometry().height())},
        });
        auto *window = qobject_cast<QQuickWindow *>(made);
        if (!window) {
            qWarning().noquote() << showComponent.errorString();
            return 0;
        }
        lay(window, screen, place);
        windows.emplace_back(window);
        // a screen that is pulled out takes its window with it, for good
        QObject::connect(screen, &QObject::destroyed, window, [&windows, at = windows.size() - 1] { windows[at].reset(); });
    }

    const double planned = what == Showing::Turn ? stage.seconds() + 0.8 : still ? 0.0 : Moments::CountdownStart;
    // the list of windows fills in a moment: a late start waits for it too
    const double begins = std::max(planned, stage.seconds() + 0.7);
    const double ends = still ? Moments::TooLate : version ? 5.8 : 4.5;
    bool visible = false, said = false;
    QTimer beat;
    beat.setTimerType(Qt::PreciseTimer);
    QObject::connect(&beat, &QTimer::timeout, &app, [&] {
        const double t = stage.seconds();
        if (stage.clockJumped() || watch->property("busy").toBool()) {
            qInfo("raye-new-year: stopped (%s)", stage.clockJumped() ? "the clock was changed" : "a full-screen window");
            return app.exit(0);
        }
        if (!visible && t >= begins) {
            visible = true;
            Marks::set(Marks::shown());
            for (const auto &window : windows) {
                if (window)
                    window->show();
            }
        }
        if (!said && t >= 0) {
            said = true;
            Bus::say(i18n("Happy New Year 2027"));
        }
        if (t >= ends)
            app.exit(Release::read().isHere(QDateTime::currentMSecsSinceEpoch(), midnight) ? 1 : 0);
    });
    beat.start(50);
    const bool goOn = app.exec() == 1;
    windows.clear();
    if (goOn) {
        const QByteArray self = QCoreApplication::applicationFilePath().toLocal8Bit();
        ::execl(self.constData(), self.constData(), "--news", static_cast<char *>(nullptr));
    }
    return 0;
}

#include "show.moc"
