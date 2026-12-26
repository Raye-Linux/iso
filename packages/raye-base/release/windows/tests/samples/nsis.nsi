; SPDX-License-Identifier: GPL-3.0-or-later
; KIND: chooses (default), stubborn, person, or two of one maker: Alpha, Beta
Unicode true
!ifndef KIND
  !define KIND chooses
!endif
!define APP "Raye Sample ${KIND}"
Name "${APP}"
OutFile "${OUT}"
Icon "${ICO}"
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "CompanyName" "Raye Samples"
VIAddVersionKey "FileDescription" "${APP} Setup"
VIAddVersionKey "FileVersion" "1.0"
VIAddVersionKey "LegalCopyright" "GPL-3.0-or-later"
!if ${KIND} == stubborn
  InstallDir "C:\Program Files\${APP}"
  RequestExecutionLevel admin
!else if ${KIND} == person
  InstallDir "$LOCALAPPDATA\Programs\${APP}"
  RequestExecutionLevel user
!else if ${KIND} == Alpha
  InstallDir "$PROGRAMFILES64\Raye Samples\${KIND}"
  RequestExecutionLevel admin
!else if ${KIND} == Beta
  InstallDir "$PROGRAMFILES64\Raye Samples\${KIND}"
  RequestExecutionLevel admin
!else
  InstallDir "$PROGRAMFILES64\${APP}"
  RequestExecutionLevel admin
!endif
!define UN "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}"
Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles
Section
  SetOutPath $INSTDIR
  File "/oname=sample.exe" "${EXE}"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortcut "$SMPROGRAMS\${APP}\${APP}.lnk" "$INSTDIR\sample.exe"
  WriteRegStr HKCU "${UN}" DisplayName "${APP}"
  WriteRegStr HKCU "${UN}" DisplayVersion "1.0"
  WriteRegStr HKCU "${UN}" Publisher "Raye Samples"
  WriteRegStr HKCU "${UN}" DisplayIcon "$INSTDIR\sample.exe"
  WriteRegStr HKCU "${UN}" InstallLocation "$INSTDIR"
  WriteRegStr HKCU "${UN}" UninstallString '"$INSTDIR\uninstall.exe"'
SectionEnd
Section Uninstall
  Delete "$INSTDIR\sample.exe"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  RMDir /r "$SMPROGRAMS\${APP}"
  DeleteRegKey HKCU "${UN}"
SectionEnd
