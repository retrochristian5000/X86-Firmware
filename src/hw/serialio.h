#ifndef __SERIALIO_H
#define __SERIALIO_H

#include "types.h" // u16

#define PORT_LPT2              0x0278
#define PORT_SERIAL4           0x02e8
#define PORT_SERIAL2           0x02f8
#define PORT_LPT1              0x0378
#define PORT_LPT_MDA           0x03bc
#define PORT_SERIAL3           0x03e8
#define PORT_SERIAL1           0x03f8

// Serial port offsets
#define SEROFF_DATA    0
#define SEROFF_DLL     0
#define SEROFF_IER     1
#define SEROFF_DLH     1
#define SEROFF_IIR     2
#define SEROFF_LCR     3
#define SEROFF_MCR     4
#define SEROFF_LSR     5
#define SEROFF_MSR     6

// Common 8250-family UART register bits.
#define SER_LCR_DLAB   0x80
#define SER_IIR_ID     0x0f
#define SER_IIR_NONE   0x01
#define SER_IIR_THRE   0x02
#define SER_IER_THRE   0x02
#define SER_MCR_OUT2   0x08
#define SER_LSR_DR     0x01
#define SER_LSR_THRE   0x20
#define SER_LSR_TEMT   0x40

void serial_debug_preinit(void);
void serial_debug_putc(char c);
void serial_debug_flush(void);
extern u16 DebugOutputPort;
void qemu_debug_preinit(void);
void qemu_debug_putc(char c);

#endif // serialio.h
