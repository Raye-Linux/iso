# LINE for PC. Its installer checks the Authenticode signature of
# gdiplus.dll and refuses Wine's built-in copy ("Reason : NO_SIGNATURE").
# Installing Microsoft's signed gdiplus through winetricks fixes setup.
name="LINE"
match="lineinst*.exe line_inst*.exe line*setup*.exe"
verbs="gdiplus"
