// SPDX-License-Identifier: GPL-3.0-or-later
#include "news.h"
#include "bus.h"
#include "marks.h"
#include "place.h"
#include "release.h"

#include <KIdleTime>
#include <KLocalizedQmlContext>
#include <KLocalizedString>

#include <QElapsedTimer>
#include <QEventLoop>
#include <QGuiApplication>
#include <QIcon>
#include <QProcess>
#include <QQmlApplicationEngine>
#include <QQmlComponent>
#include <QQuickWindow>
#include <QTimer>

#include <memory>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace
{
void rest(int milliseconds)
{
    QEventLoop loop;
    QTimer::singleShot(milliseconds, &loop, &QEventLoop::quit);
    loop.exec();
}

class Restart : public QObject
{
    Q_OBJECT
public:
    using QObject::QObject;
public Q_SLOTS:
    void openUpdate() { QProcess::startDetached(u"raye-settings"_s, {u"--page"_s, u"update"_s}); }
};

constexpr int HandsAtRest = 4000; // ms
constexpr int WaitForRest = 60000;

// A new window takes the keyboard on Wayland, so it waits until nobody
// types or moves the mouse.
bool handsAtRest()
{
    bool rested = false;
    QEventLoop loop;
    KIdleTime *idle = KIdleTime::instance();
    QObject::connect(idle, &KIdleTime::timeoutReached, &loop, [&](int, int) {
        rested = true;
        loop.quit();
    });
    QTimer::singleShot(WaitForRest, &loop, &QEventLoop::quit);
    idle->addIdleTimeout(HandsAtRest);
    loop.exec();
    idle->removeAllIdleTimeouts();
    return rested;
}

// Raye Update works out its list first: up to a minute after midnight.
bool offered()
{
    QElapsedTimer since;
    since.start();
    while (since.elapsed() < 120000) {
        const Release release = Release::read();
        if (!release.ready)
            return false;
        if (release.open)
            return true;
        rest(1000);
    }
    return false;
}
}

int runNews(int &argc, char **argv, bool asked)
{
    QGuiApplication app(argc, argv);
    app.setApplicationName(u"raye-new-year"_s);
    app.setDesktopFileName(u"org.raye.newyear"_s);
    app.setWindowIcon(QIcon::fromTheme(u"raye-clock"_s));
    app.setQuitOnLastWindowClosed(false);
    KLocalizedString::setApplicationDomain(TRANSLATION_DOMAIN);
    if (!asked && Marks::onThisPc())
        return 0;
    if (!offered())
        return 0;

    QQmlApplicationEngine engine;
    KLocalization::setupLocalizedContext(&engine);

    if (!asked) {
        // a window only for somebody who has nothing else in front
        QQmlComponent watchComponent(&engine, QUrl(u"qrc:/raye/newyear/Watch.qml"_s));
        const std::unique_ptr<QObject> watch(watchComponent.create());
        QString reason;
        if (!handsAtRest())
            reason = u"somebody is typing"_s;
        else if (!watch || watch->property("busy").toBool())
            reason = u"a full-screen window"_s;
        else if (Bus::callOrFilm())
            reason = u"a call or a film"_s;
        else
            reason = Bus::badMoment();
        if (!reason.isEmpty()) {
            qInfo("raye-new-year: only the notice (%ls)", qUtf16Printable(reason));
            // Raye Update's own notice stays away when this file is there
            Marks::setOnThisPc();
            const QByteArray self = QCoreApplication::applicationFilePath().toLocal8Bit();
            ::execl(self.constData(), self.constData(), "--ready", static_cast<char *>(nullptr));
            return 0;
        }
    }

    engine.setInitialProperties({{u"dark"_s, darkWindows()},
                                 {u"still"_s, Bus::animationsOff()},
                                 {u"picturesUrl"_s, QUrl::fromLocalFile(QStringLiteral(PICTURES)).toString()},
                                 {u"visible"_s, false}});
    engine.load(QUrl(u"qrc:/raye/newyear/News.qml"_s));
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().value(0));
    if (!window)
        return 0;
    QObject::connect(window, SIGNAL(laterWanted()), &app, SLOT(quit()));
    // Raye Update asks before it restarts; nothing here does
    QObject::connect(window, SIGNAL(restartWanted()), new Restart(&app), SLOT(openUpdate()));
    QObject::connect(window, SIGNAL(restartWanted()), &app, SLOT(quit()));
    Marks::setOnThisPc();
    window->show();
    return app.exec();
}

#include "news.moc"
