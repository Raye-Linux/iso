// What PipeWire's list of streams tells: who sends or takes sound and
// pictures right now.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QJsonArray>

namespace Streams
{
// The screen or a window is shared or recorded. The little window previews
// of the taskbar are such streams too, taken by the desktop itself: those
// do not count.
bool screenShared(const QJsonArray &dump);

// Something listens to a microphone, as in a call.
bool listening(const QJsonArray &dump);
}
