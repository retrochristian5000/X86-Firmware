// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __RTC_DATE_H
#define __RTC_DATE_H

static inline int rtc_date_bcd_decode(unsigned int v)
{
    if (v > 0x99 || (v & 15) > 9)
        return -1;
    return (v >> 4) * 10 + (v & 15);
}

static inline unsigned int rtc_date_bcd_encode(unsigned int v)
{
    return ((v / 10) << 4) | (v % 10);
}

static inline int rtc_date_valid(unsigned int century, unsigned int year,
                                 unsigned int month, unsigned int day)
{
    int c = rtc_date_bcd_decode(century);
    int y = rtc_date_bcd_decode(year);
    int m = rtc_date_bcd_decode(month);
    int d = rtc_date_bcd_decode(day);
    if (c < 0 || y < 0 || m < 1 || m > 12 || d < 1)
        return 0;
    unsigned int full = c * 100 + y;
    if (!full)
        return 0;
    unsigned int limit;
    if (m == 2)
        limit = 28 + (full % 4 == 0 &&
                      (full % 100 != 0 || full % 400 == 0));
    else
        limit = 30 + ((m + (m > 7)) & 1);
    return (unsigned int)d <= limit;
}

static inline int rtc_date_component(unsigned int v, int binary)
{
    if (!binary)
        return rtc_date_bcd_decode(v) >= 0 ? (int)v : -1;
    if (v > 99)
        return -1;
    return rtc_date_bcd_encode(v);
}

#endif
