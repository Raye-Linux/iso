// SPDX-License-Identifier: GPL-3.0-or-later
#include "streams.h"

#include <QJsonDocument>
#include <QTest>

// the two sides of a taskbar preview as a Raye PC lists them (Plasma 6.6)
static const char s_screen[] = R"({"id":65,"info":{"state":"running","props":{"media.class":"Stream/Output/Video","media.name":"kwin-screencast-org.kde.konsole","node.name":"kwin_wayland"}}})";
static const char s_preview[] = R"({"id":67,"info":{"state":"running","props":{"media.class":"Stream/Input/Video","media.name":"plasma-screencast-65","node.name":"plasmashell","node.target":65}}})";
static const char s_meeting[] = R"({"id":70,"info":{"state":"running","props":{"media.class":"Stream/Input/Video","node.name":"firefox","node.target":65}}})";
static const char s_second[] = R"({"id":80,"info":{"state":"running","props":{"media.class":"Stream/Output/Video","node.name":"kwin_wayland"}}})";
static const char s_paused[] = R"({"id":81,"info":{"state":"suspended","props":{"media.class":"Stream/Output/Video","node.name":"kwin_wayland"}}})";
static const char s_microphone[] = R"({"id":90,"info":{"state":"running","props":{"media.class":"Stream/Input/Audio","node.name":"firefox"}}})";
static const char s_other[] = R"({"id":30,"info":{"state":"suspended","props":{"node.name":"Dummy-Driver"}}},{"id":1,"type":"PipeWire:Interface:Core"})";

class TestStreams : public QObject
{
    Q_OBJECT
    static QJsonArray list(std::initializer_list<const char *> entries)
    {
        QByteArray all;
        for (const char *entry : entries)
            all += (all.isEmpty() ? "" : ",") + QByteArray(entry);
        const QJsonArray array = QJsonDocument::fromJson('[' + all + ']').array();
        Q_ASSERT(entries.size() == 0 || !array.isEmpty());
        return array;
    }
private Q_SLOTS:
    void screen()
    {
        QVERIFY(!Streams::screenShared({}));
        QVERIFY(!Streams::screenShared(list({s_other})));
        QVERIFY(!Streams::screenShared(list({s_other, s_screen, s_preview})));
        QVERIFY(Streams::screenShared(list({s_other, s_screen})));
        QVERIFY(Streams::screenShared(list({s_screen, s_meeting})));
        QVERIFY(Streams::screenShared(list({s_screen, s_preview, s_second, s_meeting})));
        QVERIFY(!Streams::screenShared(list({s_paused})));
    }
    void microphone()
    {
        QVERIFY(!Streams::listening(list({s_other, s_screen, s_preview})));
        QVERIFY(Streams::listening(list({s_other, s_microphone})));
    }
};

QTEST_GUILESS_MAIN(TestStreams)
#include "tst_streams.moc"
