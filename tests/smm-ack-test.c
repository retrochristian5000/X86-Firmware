// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/smm-ack.h"

static unsigned int calls, pending;
static unsigned char final_status;

static unsigned char sample(void)
{
    calls++;
    return calls <= pending ? SMM_ACK_PENDING : final_status;
}

static void check(unsigned int limit, unsigned int delay,
                  unsigned char status, unsigned int expected_calls,
                  unsigned char expected)
{
    calls = 0;
    pending = delay;
    final_status = status;
    assert(smm_wait_ack(sample, limit) == expected);
    assert(calls == expected_calls);
}

int main(void)
{
    check(0, 0, SMM_ACK_OK, 0, SMM_ACK_PENDING);
    check(1, 0, SMM_ACK_OK, 1, SMM_ACK_OK);
    check(4, 3, SMM_ACK_OK, 4, SMM_ACK_OK);
    check(4, 4, SMM_ACK_OK, 4, SMM_ACK_PENDING);
    check(4, 0, SMM_ACK_BAD_REV, 1, SMM_ACK_BAD_REV);
    check(4, 2, 0xff, 3, 0xff);
    check(SMM_ACK_POLL_LIMIT, SMM_ACK_POLL_LIMIT, SMM_ACK_OK,
          SMM_ACK_POLL_LIMIT, SMM_ACK_PENDING);
    return 0;
}
