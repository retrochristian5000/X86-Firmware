// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __APM_SOFTOFF_H
#define __APM_SOFTOFF_H

#define APM_PM1_SLP_TYP_MASK 0x1c00U
#define APM_PM1_SLP_EN       0x2000U

// An all-ones read can indicate an unimplemented I/O port.
static inline int
apm_softoff_port_valid(unsigned int port, unsigned int control)
{
    return port && port <= 0xfffeU && control < 0xffffU;
}

// QEMU PC publishes S5 with SLP_TYP=0. Preserve other control bits.
static inline unsigned int
apm_qemu_softoff_control(unsigned int control)
{
    return (control & ~(APM_PM1_SLP_TYP_MASK | APM_PM1_SLP_EN))
        | APM_PM1_SLP_EN;
}

#endif
