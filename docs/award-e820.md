# Award-compatible E820 memory reporting

AwardBIOS 6.0's User Guide (Award Software, printed page 60) identifies
INT 15h AX=E820h as a memory-size service prepared during POST. This is
the industry-standard memory map, not a proprietary Award interrupt.
SeaBIOS implements it independently; it must not identify itself as
Award firmware or invent vendor-specific services.

- AwardBIOS 6.0 User Guide, POST code table:
  https://paperzz.com/doc/8888144/awardbios%E2%84%A2-6.0-user-guide
- ACPI 1.0b, section 14.1 (INT 15h E820h):
  https://uefi.org/sites/default/files/resources/ACPI_1_Errata_B.pdf

The shared map builder rejects overflowing 64-bit intervals before
modifying the map. If a new entry cannot fit the fixed 128-entry table,
firmware stops with a diagnostic instead of publishing a silently
truncated memory map. This does not increase the number of supported
entries or claim support for a larger memory topology. Zero-length PCI
resource queries do not intersect memory; an unrepresentable query is
treated as occupied. Normal memory ranges, E820 continuation tokens, and
the 20-byte BIOS result format are unchanged.

Run `python3 scripts/test-e820-map.py` to test the actual map builder
with host fixtures, including splitting, merging, reservations, holes,
overflow and full-table behavior. The small synthetic table forces the
capacity boundary. This test does not boot an Award ROM or a guest OS.
