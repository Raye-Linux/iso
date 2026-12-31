// The part with the drawing.
//
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

enum class Showing { Countdown, Turn };

int runShow(int &argc, char **argv, Showing what);
