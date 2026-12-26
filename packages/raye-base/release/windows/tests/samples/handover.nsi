; SPDX-License-Identifier: GPL-3.0-or-later
; A setup that unpacks a second one, starts it and ends at once. The second
; shows its first window after WAIT milliseconds.
Unicode true
Name "Raye Sample handover"
OutFile "${OUT}"
Icon "${ICO}"
RequestExecutionLevel user
SilentInstall silent
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "Raye Sample handover"
VIAddVersionKey "CompanyName" "Raye Samples"
VIAddVersionKey "FileDescription" "Raye Sample handover Setup"
VIAddVersionKey "FileVersion" "1.0"
VIAddVersionKey "LegalCopyright" "GPL-3.0-or-later"
Section
  InitPluginsDir
  StrCmp $EXEFILE "second.exe" second
  CreateDirectory "$TEMP\raye-handover"
  CopyFiles /SILENT "$EXEPATH" "$TEMP\raye-handover\second.exe"
  Exec '"$TEMP\raye-handover\second.exe"'
  Quit
second:
  Sleep ${WAIT}
  SetOutPath "$TEMP\raye-handover"
  File "/oname=inner.exe" "${INNER}"
  ExecWait '"$TEMP\raye-handover\inner.exe"'
SectionEnd
