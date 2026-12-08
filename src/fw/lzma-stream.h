// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __LZMA_STREAM_H
#define __LZMA_STREAM_H

#define LZMA_STREAM_HEADER_SIZE 13

// LZMA-Alone stores an eight-byte little-endian uncompressed size.
// SeaBIOS returns the decoded length as a signed 32-bit integer.
static inline int
lzma_stream_size(const unsigned char *src, unsigned int len,
                 unsigned int *size)
{
    if (len < LZMA_STREAM_HEADER_SIZE)
        return 0;
    if (src[9] || src[10] || src[11] || src[12] || (src[8] & 0x80))
        return 0;
    *size = (unsigned int)src[5] | (unsigned int)src[6] << 8
        | (unsigned int)src[7] << 16 | (unsigned int)src[8] << 24;
    return 1;
}

#endif
