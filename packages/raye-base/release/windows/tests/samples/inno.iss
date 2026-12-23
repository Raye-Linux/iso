; SPDX-License-Identifier: GPL-3.0-or-later
[Setup]
AppName=Raye Sample Inno
AppVersion=1.0
AppPublisher=Raye Samples
VersionInfoVersion=1.0
DefaultDirName={autopf}\Raye Sample Inno
DefaultGroupName=Raye Sample Inno
DisableDirPage=no
DisableProgramGroupPage=yes
OutputBaseFilename=inno-setup
OutputDir=.
UninstallDisplayIcon={app}\sample.exe
[Files]
Source: "sample.exe"; DestDir: "{app}"
[Icons]
Name: "{group}\Raye Sample Inno"; Filename: "{app}\sample.exe"
