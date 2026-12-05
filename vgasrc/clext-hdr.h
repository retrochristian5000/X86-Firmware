// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef CLEXT_HDR_H
#define CLEXT_HDR_H

// GD5446 TRM 8.37 and 9.3.2.6: native 32K modes use mixed colors.
// VBE direct-color modes retain the ordinary RGB555 compatibility path.
static inline unsigned char
cirrus_mode_hdr(unsigned char hdr, int legacy)
{
    return hdr == 0xf0 && !legacy ? 0xe0 : hdr;
}

static inline unsigned short
cirrus_mode_clear_word(int legacy, int mixed_rgb555)
{
    if (!legacy)
        return 0;
    return mixed_rgb555 ? 0x7fff : 0xffff;
}

#endif
