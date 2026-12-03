/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* CT1741 command and playback firmware for the MCS-51 core. */
#include "command.h"

/*
 * Provisional internal interface, corroborated by MAME's CT1741 model.
 * P1 is the MCU special-function register, not an ISA port.
 * The XDATA latch is read for host input and written for host output.
 */
__sfr __at (0x90) ct1741_p1;
__xdata __at (0x0000) volatile uint8_t ct1741_data;

/* Private v1 hardware-control mailbox, not a physical CT1741 pinout. */
__xdata __at (0x0100) volatile uint8_t ct1741_action;
__xdata __at (0x0101) volatile uint8_t ct1741_arg0;
__xdata __at (0x0102) volatile uint8_t ct1741_arg1;
__xdata __at (0x0103) volatile uint8_t ct1741_arg2;
__xdata __at (0x0104) volatile uint8_t ct1741_arg3;
/* Optional completion handshake: A5h enables it, 00h completes a byte. */
__xdata __at (0x0105) volatile uint8_t ct1741_completion;

/* Read-only serial input mailbox: A5h means a completed frame is ready. */
__xdata __at (0x0106) volatile uint8_t ct1741_midi_status;
__xdata __at (0x0107) volatile uint8_t ct1741_midi_data;

/* Timestamp belongs to the byte reserved by the status read. */
__xdata __at (0x0108) volatile uint8_t ct1741_midi_time0;
__xdata __at (0x0109) volatile uint8_t ct1741_midi_time1;
__xdata __at (0x010a) volatile uint8_t ct1741_midi_time2;
/* Warm UART exit request/acknowledgment and atomic four-byte output. */
__xdata __at (0x010b) volatile uint8_t ct1741_uart_exit_request;
__xdata __at (0x010c) volatile uint8_t ct1741_packet0;
__xdata __at (0x010d) volatile uint8_t ct1741_packet1;
__xdata __at (0x010e) volatile uint8_t ct1741_packet2;
__xdata __at (0x010f) volatile uint8_t ct1741_packet3;

/* Non-UART MIDI publication is distinct from an ordinary DSP reply. */
__xdata __at (0x0110) volatile uint8_t ct1741_midi_irq_data;

#define HOST_OUTPUT_FULL 0x01
#define HOST_MIDI_OUTPUT 0x04
#define HOST_INPUT_READY 0x02

static CT1741Command command;

void main(void)
{
    uint8_t response;

    ct1741_p1 = 0xff; /* Release quasi-bidirectional input pins. */
    ct1741_reset(&command);
    ct1741_completion = 0xa5;

    for (;;) {
        uint8_t status = ct1741_p1;

        if (command.midi_uart && ct1741_uart_exit_request == 0xa5) {
            ct1741_uart_exit(&command);
            ct1741_uart_exit_request = 0;
            continue;
        }

        if ((status & HOST_OUTPUT_FULL) &&
            !((status & HOST_INPUT_READY) &&
              (command.midi_uart ||
               (command.midi_poll == 0x31 && (status & HOST_MIDI_OUTPUT) &&
                command.response_index == command.response_count))))
            continue;

        if (!(status & HOST_OUTPUT_FULL) &&
            ct1741_take(&command, &response)) {
            ct1741_data = response;
            continue;
        }

        if (status & HOST_INPUT_READY) {
            uint8_t action;
            ct1741_accept(&command, ct1741_data);
            action = ct1741_take_action(&command);
            if (action) {
                ct1741_arg0 = command.args[0];
                ct1741_arg1 = command.args[1];
                ct1741_arg2 = command.args[2];
                ct1741_arg3 = command.args[3];
                ct1741_action = action;
            }
            ct1741_completion = 0;
        } else if ((command.midi_uart || command.midi_poll) &&
                   !command.parameter && ct1741_midi_status == 0xa5) {
            if (command.midi_uart == 0x36 || command.midi_uart == 0x37) {
                ct1741_packet0 = ct1741_midi_time0;
                ct1741_packet1 = ct1741_midi_time1;
                ct1741_packet2 = ct1741_midi_time2;
                ct1741_packet3 = ct1741_midi_data;
            } else if (!command.midi_uart && command.midi_poll == 0x31) {
                ct1741_midi_irq_data = ct1741_midi_data;
            } else {
                ct1741_data = ct1741_midi_data;
            }
        }
    }
}
