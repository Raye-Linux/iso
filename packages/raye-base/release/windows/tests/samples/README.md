# Small installers for checking "where do you want it"

A program of our own (`sample.c`) and installers around it, so the install
folder, the Start entry and the uninstall can be checked without anybody
else's software. Nothing here is shipped or run by the package tests.

    make            NSIS (chooses, stubborn, one person) and MSI: needs nsis, wixl, mingw-w64
    make inno       Inno Setup: ISCC="wine /path/ISCC.exe"

| File | What it does |
|---|---|
| nsis-setup.exe | asks Windows for its program folder, as most do |
| stubborn-setup.exe | writes `C:\Program Files` itself, whatever Windows says |
| person-setup.exe | installs for one person, in AppData\Local\Programs |
| sample.msi | Windows Installer, ProgramFilesFolder |
| inno-setup.exe | Inno Setup, {autopf} |
