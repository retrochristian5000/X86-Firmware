// APM version policy shared by the BIOS and host-side tests.
// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __APM_VERSION_H
#define __APM_VERSION_H
#include "types.h"

#define APM_VERSION_10 0x0100
#define APM_VERSION_11 0x0101
#define APM_VERSION_12 0x0102
#define WHP_APM_VERSION_FILE "opt/org.seabios/whp-apm-version"

static inline u16
apm_parse_version(const char *data, u32 size)
{
    if ((size != 3 && size != 4) || data[0] != '1'
        || data[1] != '.' || data[2] < '0' || data[2] > '2'
        || (size == 4 && data[3] != 0))
        return 0;
    return APM_VERSION_10 + data[2] - '0';
}

static inline u16
apm_negotiate_version(u16 maximum, u16 requested)
{
    if (requested < APM_VERSION_10 || (requested & 0xf) > 9
        || ((requested >> 4) & 0xf) > 9
        || ((requested >> 8) & 0xf) > 9
        || ((requested >> 12) & 0xf) > 9)
        return 0;
    return requested < maximum ? requested : maximum;
}

static inline int
apm_version_allows(u16 maximum, u8 function)
{
    if (function >= 0x10)
        return maximum >= APM_VERSION_12;
    if (function >= 0x0e)
        return maximum >= APM_VERSION_11;
    return 1;
}

static inline u8
apm_unsupported_code(u16 maximum)
{
    return maximum >= APM_VERSION_12 ? 0x0c : 0x86;
}
#endif
