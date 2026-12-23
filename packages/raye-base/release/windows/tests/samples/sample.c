/* SPDX-License-Identifier: GPL-3.0-or-later
 * A window that says where it runs from and with what. It keeps a save file
 * beside itself, as many games do, and writes what it was given to
 * %TEMP%\raye-sample.txt for the checks. */
#include <windows.h>
#include <stdio.h>

int WINAPI WinMain(HINSTANCE a, HINSTANCE b, LPSTR args, int show)
{
    char exe[MAX_PATH], dir[MAX_PATH], tmp[MAX_PATH], text[2048];
    FILE *f;
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    GetCurrentDirectoryA(sizeof(dir), dir);
    snprintf(text, sizeof(text), "program: %s\nfolder: %s\ngiven: %s\n", exe, dir, args);
    GetTempPathA(sizeof(tmp), tmp);
    strncat(tmp, "raye-sample.txt", sizeof(tmp) - strlen(tmp) - 1);
    if ((f = fopen(tmp, "w"))) { fputs(text, f); fclose(f); }
    *strrchr(exe, '\\') = 0;
    strncat(exe, "\\save.dat", sizeof(exe) - strlen(exe) - 1);
    if ((f = fopen(exe, "a"))) { fputs("saved\n", f); fclose(f); }
    if (!strstr(args, "/quit")) MessageBoxA(NULL, text, "Raye Sample", MB_OK);
    return 0;
}
