// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/apm-version.h"
#define CHECK(x) do { if (!(x)) __builtin_trap(); } while (0)

int main(void)
{
    CHECK(apm_parse_version("1.0", 3) == APM_VERSION_10);
    CHECK(apm_parse_version("1.1", 4) == APM_VERSION_11);
    CHECK(apm_parse_version("1.2", 3) == APM_VERSION_12);
    CHECK(!apm_parse_version("1.3", 3));
    CHECK(!apm_parse_version("1.2x", 4));
    CHECK(!apm_parse_version("2.0", 3));
    CHECK(!apm_parse_version("", 0));
    CHECK(!apm_parse_version("1.2", 2));
    for (u16 max = APM_VERSION_10; max <= APM_VERSION_12; max++) {
        for (u16 req = APM_VERSION_10; req <= 0x0103; req++)
            CHECK(apm_negotiate_version(max, req) == (req < max ? req : max));
        CHECK(!apm_negotiate_version(max, 0));
        CHECK(!apm_negotiate_version(max, 0x010a));
        CHECK(apm_version_allows(max, 0x07));
        CHECK(apm_version_allows(max, 0x0e) == (max >= APM_VERSION_11));
        CHECK(apm_version_allows(max, 0x0f) == (max >= APM_VERSION_11));
        CHECK(apm_version_allows(max, 0x10) == (max >= APM_VERSION_12));
        CHECK(apm_unsupported_code(max) == (max == APM_VERSION_12 ? 0x0c : 0x86));
    }
    return 0;
}
