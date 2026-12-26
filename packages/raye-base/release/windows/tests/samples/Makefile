# SPDX-License-Identifier: GPL-3.0-or-later
O ?= build
CC = x86_64-w64-mingw32-gcc
WINDRES = x86_64-w64-mingw32-windres
MAKENSIS ?= makensis
WIXL ?= wixl
all: $(O)/nsis-setup.exe $(O)/stubborn-setup.exe $(O)/person-setup.exe $(O)/alpha-setup.exe $(O)/beta-setup.exe $(O)/handover-setup.exe $(O)/sample.msi
$(O)/sample.ico:
	mkdir -p $(O)
	python3 -c "from PIL import Image, ImageDraw; i = Image.new('RGBA', (256, 256)); d = ImageDraw.Draw(i); d.rounded_rectangle((16, 16, 240, 240), 48, '#2f7d6b'); d.ellipse((80, 80, 176, 176), fill='#f4f1e8'); i.save('$@', sizes=[(s, s) for s in (16, 32, 48, 64, 256)])"
$(O)/sample.exe: sample.c $(O)/sample.ico
	printf '1 ICON "%s"\n' "$(abspath $(O))/sample.ico" | $(WINDRES) -o $(O)/icon.o
	$(CC) -O2 -s -mwindows -o $@ sample.c $(O)/icon.o
nsis = $(MAKENSIS) -V2 -DKIND=$(1) -DOUT=$(abspath $@) -DICO=$(abspath $(O))/sample.ico -DEXE=$(abspath $(O))/sample.exe nsis.nsi
$(O)/nsis-setup.exe: nsis.nsi $(O)/sample.exe
	$(call nsis,chooses)
$(O)/stubborn-setup.exe: nsis.nsi $(O)/sample.exe
	$(call nsis,stubborn)
$(O)/person-setup.exe: nsis.nsi $(O)/sample.exe
	$(call nsis,person)
$(O)/alpha-setup.exe: nsis.nsi $(O)/sample.exe
	$(call nsis,Alpha)
$(O)/beta-setup.exe: nsis.nsi $(O)/sample.exe
	$(call nsis,Beta)
$(O)/handover-setup.exe: handover.nsi $(O)/nsis-setup.exe
	$(MAKENSIS) -V2 -DOUT=$(abspath $@) -DICO=$(abspath $(O))/sample.ico -DINNER=$(abspath $(O))/nsis-setup.exe -DWAIT=90000 handover.nsi
$(O)/sample.msi: sample.wxs $(O)/sample.exe
	cp sample.wxs $(O) && cd $(O) && $(WIXL) -o sample.msi sample.wxs
inno: $(O)/sample.exe inno.iss
	cp inno.iss $(O) && cd $(O) && $(ISCC) /Q inno.iss
clean:
	rm -f $(O)/sample.* $(O)/icon.o $(O)/inno.iss $(O)/*-setup.exe
.PHONY: all inno clean
