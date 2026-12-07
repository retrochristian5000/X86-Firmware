# AMI font-related firmware interfaces

The AMIBIOS 98 Technical Reference, printed page 99, lists system
INT 10h services but does not list a proprietary runtime font service.
The standard VGA option ROM owns INT 10h/AH=11h.

RBIL documents a separate AMI Flash ROM query, INT 15h/AX=DB01h,
CL=03h, for the OEM logo subsystem. Table 00547 describes TEXTLOGO:
a font definition offset at 08h, logo data offset at 0Ah, font length
in words at 0Ch, and 16-byte character patterns. Attribute bit 3
selects the logo or system font. This is flash subsystem metadata,
not an INT 10h font-loading ABI. SeaBIOS has no corresponding AMI
flash subsystem; do not advertise one or fabricate a subsystem record.

For standard VGA font loading, validate the complete source table
within its 16-bit offset window before touching VGA font RAM or
publishing new font pointers. INT 10h/1120h references 128 8-byte
patterns; 1121h accepts a full 16-bit height argument and rejects
zero or values greater than 32 before narrowing. 1121h-1124h reject
invalid row selectors and zero custom rows without altering the
font pointer or BIOS data area. 1110h does not change height for a
zero-count request. The 1130h current height and highest-row ABI
is unchanged. No font data or AMI identifiers are copied.

References:
- AMIBIOS 98 Technical Reference, printed p. 99:
  https://ptacts.uspto.gov/ptacts/public-informations/petitions/1459466/download-documents?artifactId=bG5WN2gV_MI3x8JC7S2kwt39OvQ9Txv96MZuJH5XOdXezD2wo3GMuYE#page=106
- RBIL DB01h, tables 00545-00547:
  https://fd.lod.bz/rbil/interrup/bios_vendor/15db01.html
- RBIL 1121h and 1130h:
  https://delorie.com/djgpp/doc/rbinter/id/57/1.html
  https://fd.lod.bz/rbil/interrup/video/101130.html
