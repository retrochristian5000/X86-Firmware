/* SPDX-License-Identifier: LGPL-3.0-or-later */
#include "command.h"

#define DSP_MAJOR 4
#define DSP_MINOR 5

/* Keep the long identification reply in ROM, not the 8052 data RAM. */
#ifdef __SDCC
static const __code uint8_t copyright_reply[] =
#else
static const uint8_t copyright_reply[] =
#endif
    "COPYRIGHT (C) CREATIVE TECHNOLOGY LTD, 1992.";

static void reply(CT1741Command *state, uint8_t value)
{
    state->response[0] = value;
    state->response_count = 1;
    state->response_index = 0;
}

void ct1741_reset(CT1741Command *state)
{
    state->parameter = 0;
    state->arg_count = 0;
    state->arg_index = 0;
    state->args[0] = 0;
    state->args[1] = 0;
    state->args[2] = 0;
    state->args[3] = 0;
    state->action = 0;
    state->speaker = 0;
    state->midi_poll = 0;
    state->midi_uart = 0;
    state->dma_id_value = 0xaa;
    state->dma_id_mask = 0x96;
    state->test_register = 0;
    state->response[1] = 0;
    reply(state, 0xaa);
}

void ct1741_uart_exit(CT1741Command *state)
{
    state->midi_uart = 0;
    state->parameter = 0;
    state->arg_index = 0;
    state->arg_count = 0;
    state->action = 0;
    reply(state, 0xaa);
}

static void complete(CT1741Command *state)
{
    uint8_t cmd = state->parameter;
    uint8_t a = state->args[0];
    uint8_t b = state->args[1];
    uint8_t c = state->args[2];

    switch (cmd) {
    case 0xe0:
        reply(state, (uint8_t)~a);
        break;
    case 0xe2:
        /* Undocumented DMA identification: cumulative modulo-256 sum
         * with a rotating XOR mask. See README compatibility reference. */
        state->dma_id_value += (uint8_t)(a ^ state->dma_id_mask);
        state->dma_id_mask = (uint8_t)((state->dma_id_mask >> 2) |
                                      (state->dma_id_mask << 6));
        state->args[0] = state->dma_id_value;
        state->action = CT1741_ACTION_DMA_ID;
        break;
    case 0xf9:
        /* Undocumented Windows 98 compatibility probe. */
        switch (a) {
        case 0x0e: reply(state, 0xff); break;
        case 0x0f: reply(state, 0x07); break;
        case 0x37: reply(state, 0x38); break;
        default: reply(state, 0x00); break;
        }
        break;
    case 0xe4:
        state->test_register = a;
        break;
    case 0x10:
        state->action = CT1741_ACTION_DIRECT_DAC;
        break;
    case 0x38:
        state->action = CT1741_ACTION_MIDI_OUT;
        break;
    case 0x40:
        state->action = CT1741_ACTION_TIME_CONST;
        break;
    case 0x41:
        state->action = CT1741_ACTION_RATE;
        break;
    case 0x48:
        state->action = CT1741_ACTION_BLOCK;
        break;
    case 0x80:
        /* Duration is a little-endian count of sampling periods minus one. */
        state->action = CT1741_ACTION_DAC_PAUSE;
        break;
    case 0x14:
        state->args[2] = b;
        state->args[1] = a;
        state->args[0] = cmd;
        state->action = CT1741_ACTION_LEGACY_START;
        break;
    default:
        if ((cmd & 0xf0) == 0xb0 || (cmd & 0xf0) == 0xc0) {
            /* Playback only; reject ADC, reserved bit and mode bits. */
            if (!(cmd & 9) && !(a & 0xcf)) {
                state->args[0] = cmd;
                state->args[1] = a;
                state->args[2] = b;
                state->args[3] = c;
                state->action = CT1741_ACTION_START;
            }
        }
        break;
    }
    state->parameter = 0;
    state->arg_index = 0;
}

uint8_t ct1741_accept(CT1741Command *state, uint8_t value)
{
    if (state->response_index < state->response_count || state->action)
        return 0;

    if (state->midi_uart) {
        state->args[0] = value;
        state->args[1] = 0;
        state->args[2] = 0;
        state->args[3] = 0;
        state->action = CT1741_ACTION_MIDI_OUT;
        return 1;
    }

    if (state->parameter) {
        state->args[state->arg_index++] = value;
        if (state->arg_index == state->arg_count)
            complete(state);
        return 1;
    }

    state->args[0] = 0;
    state->args[1] = 0;
    state->args[2] = 0;
    state->args[3] = 0;
    state->arg_count = 0;
    switch (value) {
    case 0xe0: case 0xe4: case 0xe2: case 0x40: case 0x10:
    case 0x04: case 0x0f: case 0xf9: case 0x38:
        state->arg_count = 1;
        break;
    case 0x14: case 0x41: case 0x42: case 0x48: case 0x05: case 0x0e:
    case 0x74: case 0x75: case 0x76: case 0x77: case 0x80:
    case 0x16: case 0x17: case 0x24:
        state->arg_count = 2;
        break;
    case 0x34:
    case 0x35:
    case 0x36:
    case 0x37:
        state->midi_uart = value;
        state->action = value == 0x37 ? CT1741_ACTION_MIDI_TIMESTAMP_IRQ :
                        value == 0x36 ? CT1741_ACTION_MIDI_TIMESTAMP :
                        value == 0x35 ? CT1741_ACTION_MIDI_UART_IRQ :
                                        CT1741_ACTION_MIDI_UART;
        break;
    case 0x30:
        state->midi_poll = 0x30;
        state->action = CT1741_ACTION_MIDI_POLL;
        break;
    case 0x31:
        state->midi_poll = state->midi_poll == 0x31 ? 0 : 0x31;
        state->args[0] = state->midi_poll != 0;
        state->action = CT1741_ACTION_MIDI_INPUT_IRQ;
        break;
    case 0xe1:
        reply(state, DSP_MAJOR);
        state->response[1] = DSP_MINOR;
        state->response_count = 2;
        break;
    case 0xe3:
        state->response_index = 0;
        state->response_count = sizeof(copyright_reply);
        break;
    case 0xe8:
        reply(state, state->test_register);
        break;
    case 0x1c: case 0x90: case 0x91:
        state->args[0] = value;
        state->action = CT1741_ACTION_LEGACY_START;
        break;
    case 0xd0: case 0xd4: case 0xd5: case 0xd6: case 0xd9: case 0xda:
        state->args[0] = value;
        state->action = CT1741_ACTION_DMA_CONTROL;
        break;
    case 0xd1: case 0xd3:
        state->speaker = value == 0xd1;
        state->args[0] = state->speaker;
        state->action = CT1741_ACTION_SPEAKER;
        break;
    case 0xd8:
        reply(state, state->speaker ? 0xff : 0);
        break;
    case 0xf2: case 0xf3:
        state->args[0] = value == 0xf3;
        state->action = CT1741_ACTION_IRQ;
        break;
    default:
        if ((value & 0xf0) == 0xb0 || (value & 0xf0) == 0xc0)
            state->arg_count = 3;
        break;
    }
    if (state->arg_count)
        state->parameter = value;
    return 1;
}

uint8_t ct1741_take_action(CT1741Command *state)
{
    uint8_t action = state->action;
    state->action = 0;
    return action;
}

uint8_t ct1741_take(CT1741Command *state, uint8_t *value)
{
    if (state->response_index == state->response_count)
        return 0;

    if (state->response_count == sizeof(copyright_reply))
        *value = copyright_reply[state->response_index++];
    else
        *value = state->response[state->response_index++];
    return 1;
}
