// SPDX-License-Identifier: GPL-3.0-or-later
#include "moments.h"

#include <QDateTime>
#include <QTest>

using namespace Moments;

class TestMoments : public QObject
{
    Q_OBJECT

    static qint64 utc(const char *text)
    {
        return QDateTime::fromString(QLatin1String(text), Qt::ISODateWithMs).toMSecsSinceEpoch();
    }

private Q_SLOTS:
    void midnightInEveryCorner_data()
    {
        QTest::addColumn<QByteArray>("zone");
        QTest::addColumn<QByteArray>("utcTime");
        QTest::newRow("+14") << QByteArray("Pacific/Kiritimati") << QByteArray("2026-12-31T10:00:00Z");
        QTest::newRow("+13 in summer time") << QByteArray("Pacific/Auckland") << QByteArray("2026-12-31T11:00:00Z");
        QTest::newRow("+13:45 in summer time") << QByteArray("Pacific/Chatham") << QByteArray("2026-12-31T10:15:00Z");
        QTest::newRow("+10:30 in summer time") << QByteArray("Australia/Adelaide") << QByteArray("2026-12-31T13:30:00Z");
        QTest::newRow("+5:45") << QByteArray("Asia/Kathmandu") << QByteArray("2026-12-31T18:15:00Z");
        QTest::newRow("+1 in winter time") << QByteArray("Europe/Paris") << QByteArray("2026-12-31T23:00:00Z");
        QTest::newRow("0") << QByteArray("Europe/London") << QByteArray("2027-01-01T00:00:00Z");
        QTest::newRow("-3:30") << QByteArray("America/St_Johns") << QByteArray("2027-01-01T03:30:00Z");
        QTest::newRow("-5") << QByteArray("America/Toronto") << QByteArray("2027-01-01T05:00:00Z");
        QTest::newRow("-11") << QByteArray("Pacific/Pago_Pago") << QByteArray("2027-01-01T11:00:00Z");
    }
    void midnightInEveryCorner()
    {
        QFETCH(QByteArray, zone);
        QFETCH(QByteArray, utcTime);
        const QTimeZone tz(zone);
        QVERIFY(zoneKnown(tz));
        QCOMPARE(midnight(tz), utc(utcTime.constData()));
        QCOMPARE(fromMidnight(midnight(tz) - 10000, tz), -10.0);
    }

    void zonesNobodyChose()
    {
        for (const char *id : {"UTC", "Etc/UTC", "Etc/GMT+5", "Not/AZone", ""})
            QVERIFY2(!zoneKnown(QTimeZone(QByteArray(id))), id);
        QVERIFY(!zoneKnown(QTimeZone()));
        QVERIFY(!zoneKnown(QTimeZone::fromSecondsAheadOfUtc(3600)));
    }

    void stepsOfTheEvening()
    {
        QCOMPARE(step(-300), Step::Wait);
        QCOMPARE(step(-13.1), Step::Wait);
        QCOMPARE(step(-13), Step::Show);
        QCOMPARE(step(-4), Step::Show);
        QCOMPARE(step(4.9), Step::Show);
        QCOMPARE(step(5), Step::Nothing);
        // woken at ten past midnight
        QCOMPARE(step(600), Step::Nothing);
        // the zone moved west: midnight is an hour away again
        QCOMPARE(step(-3900), Step::Nothing);
        // the clock was set back by a year, or on by one
        QCOMPARE(step(-366 * 86400.0), Step::Nothing);
        QCOMPARE(step(365 * 86400.0), Step::Nothing);
    }

    void neverSleepsLong()
    {
        QCOMPARE(sleepMs(-300), 15000);
        QCOMPARE(sleepMs(-15), 2000);
        QCOMPARE(sleepMs(-13.001), 20);
        QCOMPARE(sleepMs(100), 20);
    }

    void aNightAsTheProgramLivesIt_data()
    {
        QTest::addColumn<double>("sleepsAt");
        QTest::addColumn<double>("wakesAt");
        QTest::addColumn<bool>("shows");
        QTest::newRow("awake") << 0.0 << 0.0 << true;
        QTest::newRow("sleeps and is back in time") << -200.0 << -60.0 << true;
        QTest::newRow("back in the last seconds") << -200.0 << -6.0 << true;
        QTest::newRow("sleeps over midnight") << -200.0 << 600.0 << false;
        QTest::newRow("clock jumps back by hours") << -100.0 << -20000.0 << false;
    }
    void aNightAsTheProgramLivesIt()
    {
        QFETCH(double, sleepsAt);
        QFETCH(double, wakesAt);
        QFETCH(bool, shows);
        double t = -300;
        bool slept = sleepsAt == 0;
        while (step(t) == Step::Wait) {
            t += sleepMs(t) / 1000.0;
            if (!slept && t >= sleepsAt) {
                slept = true;
                t = wakesAt;
            }
        }
        QCOMPARE(step(t) == Step::Show, shows);
    }

    void firstDaysOfJanuary()
    {
        const QTimeZone paris("Europe/Paris");
        QVERIFY(!firstDays(utc("2026-12-31T22:59:59Z"), paris));
        QVERIFY(!firstDays(utc("2026-12-31T23:00:03Z"), paris));
        QVERIFY(firstDays(utc("2026-12-31T23:00:06Z"), paris));
        QVERIFY(firstDays(utc("2027-01-07T22:59:00Z"), paris));
        QVERIFY(!firstDays(utc("2027-01-07T23:00:00Z"), paris));
        QVERIFY(!firstDays(utc("2028-01-02T12:00:00Z"), paris));
        QVERIFY(!firstDays(utc("2027-02-02T12:00:00Z"), paris));
    }
};

QTEST_GUILESS_MAIN(TestMoments)
#include "tst_moments.moc"
