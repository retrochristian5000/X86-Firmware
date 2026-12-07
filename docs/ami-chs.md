# AMI-era CHS and fixed disk parameter tables

AMIBIOS 98 Technical Reference, pp. 32-33, distinguishes CHS
translation from LBA mode in its extended disk parameter table.
Phoenix EDD 1.1, sections 2.3.1-2.3.2, distinguishes physical
IDENTIFY geometry from the logical geometry used by INT 13h.
These standardized interfaces are not proprietary AMI interrupts.

Preserve existing valid NORMAL/LARGE/R-ECHS/LBA and host-supplied
mappings and the existing reserved-cylinder policy. In explicit
CMOS CHS modes, invalid physical geometry leaves legacy CHS
unavailable instead of inventing another mapping; EDD access is
independent. In automatic detection, invalid physical geometry
uses the existing LBA fallback. Reject an unrepresentable LARGE
head doubling before changing the mapping.

The fixed disk parameter table stores head counts in bytes, while
INT 13h AH=08h stores the maximum head index. A 256-head logical
mapping is retained for INT 13h but no FDPT is published for it
because zero is ambiguous in the byte-sized count. Clear stale
tables and IVT pointers for unavailable geometries. EDD AH=48h
no longer asserts valid physical geometry for zero cylinder
counts or invalid sectors per track. No changes to disk contents,
partition tables, or ATA transfer commands.

References:
- AMIBIOS 98 Technical Reference:
  https://ptacts.uspto.gov/ptacts/public-informations/petitions/1459466/download-documents?artifactId=bG5WN2gV_MI3x8JC7S2kwt39OvQ9Txv96MZuJH5XOdXezD2wo3GMuYE#page=39
- Phoenix Enhanced Disk Drive Specification 1.1, sections 2.3:
  https://citeseerx.ist.psu.edu/document?doi=cdc772d07adf090bea0d99330af4f5afa5123b36&repid=rep1&type=pdf#page=11
