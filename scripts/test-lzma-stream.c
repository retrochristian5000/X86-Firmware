// SPDX-License-Identifier: LGPL-3.0-or-later
#include "fw/lzma-stream.h"

int
main(void)
{
    static const unsigned char header[] = {
        0x5d, 0, 0, 0x80, 0, 0x78, 0x56, 0x34, 0x12, 0, 0, 0, 0,
    };
    unsigned int size = 0;
    if (!lzma_stream_size(header, sizeof(header), &size)
        || size != 0x12345678U)
        return 1;
    for (unsigned int i = 0; i < sizeof(header); i++) {
        size = 123;
        if (lzma_stream_size(header, i, &size) || size != 123)
            return 2;
    }
    unsigned char max_header[13] = { 0 };
    max_header[5] = max_header[6] = max_header[7] = 0xff;
    max_header[8] = 0x7f;
    if (!lzma_stream_size(max_header, sizeof(max_header), &size)
        || size != 0x7fffffffU)
        return 3;
    max_header[8] = 0x80;
    if (lzma_stream_size(max_header, sizeof(max_header), &size))
        return 4;
    max_header[8] = 0;
    max_header[9] = 1;
    if (lzma_stream_size(max_header, sizeof(max_header), &size))
        return 5;
    return 0;
}
