// SPDX-License-Identifier: GPL-3.0-or-later
#include "release.h"

#include <QTest>

class TestRelease : public QObject
{
    Q_OBJECT
    static constexpr qint64 Midnight = 1798779600000; // America/Toronto

    static QByteArray json(const char *ready, const char *offset, const char *opensAt = "1798779600", const char *version = "4.0")
    {
        return QByteArray("{\"release\":\"") + version + "\",\"ready\":" + ready + ",\"open\":false,\"opensAt\":" + opensAt
            + ",\"clockOffset\":" + offset + "}";
    }

private Q_SLOTS:
    void readyBeforeAndAfterMidnight()
    {
        const Release r = Release::parse("4.0\n", json("true", "0.4"));
        QVERIFY(r.comesAt(Midnight));
        QVERIFY(!r.isHere(Midnight - 1000, Midnight));
        // the PC's clock is a little ahead: not before the server's midnight
        QVERIFY(!r.isHere(Midnight + 300, Midnight));
        QVERIFY(r.isHere(Midnight + 400, Midnight));
    }

    void saysNothing_data()
    {
        QTest::addColumn<QByteArray>("line");
        QTest::addColumn<QByteArray>("text");
        QTest::newRow("no files") << QByteArray() << QByteArray();
        QTest::newRow("only the line") << QByteArray("4.0") << QByteArray();
        QTest::newRow("only the json") << QByteArray() << json("true", "0");
        QTest::newRow("not ready") << QByteArray("4.0") << json("false", "0");
        QTest::newRow("no server answered") << QByteArray("4.0") << json("true", "null");
        QTest::newRow("clock set on by hand") << QByteArray("4.0") << json("true", "86400");
        QTest::newRow("another midnight") << QByteArray("4.0") << json("true", "0", "1798801200");
        QTest::newRow("another version") << QByteArray("4.1") << json("true", "0", "1798779600", "4.1");
        QTest::newRow("broken") << QByteArray("4.0") << QByteArray("{\"release\":\"4.0\",\"ready\":tr");
    }
    void saysNothing()
    {
        QFETCH(QByteArray, line);
        QFETCH(QByteArray, text);
        const Release r = Release::parse(line, text);
        QVERIFY(!r.comesAt(Midnight));
        QVERIFY(!r.isHere(Midnight + 5000, Midnight));
    }

    void turnsOnlyFrom39()
    {
        const Release r = Release::parse("4.0\n", json("true", "0.4"));
        QVERIFY(r.turnsFrom39(QStringLiteral("3.9"), Midnight));
        // a 4.0 from Beta: the year and the window, no leaves from 3.9
        QVERIFY(!r.turnsFrom39(QStringLiteral("4.0"), Midnight));
        QVERIFY(r.isHere(Midnight + 400, Midnight));
        QVERIFY(!Release::parse({}, {}).turnsFrom39(QStringLiteral("3.9"), Midnight));
    }

    void wrongClock()
    {
        QVERIFY(!Release::parse({}, {}).clockWrong());
        QVERIFY(!Release::parse({}, json("false", "null")).clockWrong());
        QVERIFY(!Release::parse({}, json("false", "-29.9")).clockWrong());
        QVERIFY(Release::parse({}, json("false", "31")).clockWrong());
        QVERIFY(Release::parse({}, json("false", "-400")).clockWrong());
    }
};

QTEST_GUILESS_MAIN(TestRelease)
#include "tst_release.moc"
