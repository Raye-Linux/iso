// raye-new-year: the last ten seconds of 2026 on the taskbar's clock.
//
//   --evening    from the timer at 23:55: the notice, the wait
//   --countdown  the last ten seconds and the turn of the year
//   --sign-in    at each sign-in; only the first days of January matter
//   --turn       the turn alone, for a PC that was off at midnight
//   --news       the window "Raye 4.0", or its notice at a bad moment
//   --news-asked the window, after "Show me"
//   --ready      the notice
//
// SPDX-License-Identifier: GPL-3.0-or-later
#include "evening.h"
#include "news.h"
#include "show.h"

#include <cstdio>
#include <cstring>
#include <ctime>

namespace
{
// Read before anything of Qt is started: on every other day of every year
// the sign-in entry ends right here.
bool aroundNewYear()
{
    const std::time_t now = std::time(nullptr);
    std::tm day{};
    localtime_r(&now, &day);
    return (day.tm_year == 126 && day.tm_mon == 11 && day.tm_mday == 31)
        || (day.tm_year == 127 && day.tm_mon == 0 && day.tm_mday <= 7);
}
}

int main(int argc, char **argv)
{
    if (!aroundNewYear())
        return 0;
    const char *part = argc > 1 ? argv[1] : "";
    if (!std::strcmp(part, "--evening"))
        return runEvening(argc, argv);
    if (!std::strcmp(part, "--countdown"))
        return runShow(argc, argv, Showing::Countdown);
    if (!std::strcmp(part, "--sign-in"))
        return runSignIn(argc, argv);
    if (!std::strcmp(part, "--turn"))
        return runShow(argc, argv, Showing::Turn);
    if (!std::strcmp(part, "--ready"))
        return runReadyNotice(argc, argv);
    if (!std::strcmp(part, "--news"))
        return runNews(argc, argv, false);
    if (!std::strcmp(part, "--news-asked"))
        return runNews(argc, argv, true);
    std::fputs("raye-new-year is started by its timer.\n", stderr);
    return 2;
}
