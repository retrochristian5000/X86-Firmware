/* SPDX-License-Identifier: LGPL-3.0-or-later */
#include <assert.h>
#include "command.h"

static void expect(CT1741Command *state, uint8_t expected)
{
    uint8_t value = 0;
    assert(ct1741_take(state, &value));
    assert(value == expected);
}

static void test_unsupported_frames(void)
{
    static const uint8_t commands[] = { 0x16, 0x17 };
    CT1741Command state;
    uint8_t value;

    for (unsigned int i = 0; i < sizeof(commands); i++) {
        ct1741_reset(&state);
        expect(&state, 0xaa);
        assert(ct1741_accept(&state, commands[i]));
        assert(ct1741_accept(&state, 0xf2));
        assert(!ct1741_take_action(&state));
        assert(ct1741_accept(&state, 0xf3));
        assert(!ct1741_take_action(&state));
        assert(!ct1741_take(&state, &value));
        assert(ct1741_accept(&state, 0xe1));
        expect(&state, 4);
        expect(&state, 5);
    }
}

static void test_windows_probe(void)
{
    static const uint8_t identity[] =
        "COPYRIGHT (C) CREATIVE TECHNOLOGY LTD, 1992.";
    static const uint8_t probes[] = { 0x0e, 0x0f, 0x37, 0xe1 };
    static const uint8_t replies[] = { 0xff, 0x07, 0x38, 0x00 };
    CT1741Command state;
    uint8_t value;

    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(ct1741_accept(&state, 0xe3));
    for (unsigned int i = 0; i < sizeof(identity); i++) {
        assert(!ct1741_accept(&state, 0xe1));
        expect(&state, identity[i]);
    }
    assert(!ct1741_take(&state, &value));
    for (unsigned int i = 0; i < sizeof(probes); i++) {
        assert(ct1741_accept(&state, 0xf9));
        assert(!ct1741_take(&state, &value));
        assert(ct1741_accept(&state, probes[i]));
        expect(&state, replies[i]);
        assert(!ct1741_take(&state, &value));
        assert(!ct1741_take_action(&state));
    }
    assert(ct1741_accept(&state, 0xe3));
    expect(&state, 'C');
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take(&state, &value));
    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    expect(&state, 5);
}

int main(void)
{
    CT1741Command state;
    uint8_t value = 0;

    ct1741_reset(&state);
    assert(!ct1741_accept(&state, 0xe1));
    expect(&state, 0xaa);
    assert(!ct1741_take(&state, &value));

    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    assert(!ct1741_accept(&state, 0xe4));
    expect(&state, 5);

    for (unsigned int i = 0; i < 256; i++) {
        assert(ct1741_accept(&state, 0xe0));
        assert(ct1741_accept(&state, (uint8_t)i));
        expect(&state, (uint8_t)(i ^ 0xff));
    }

    assert(ct1741_accept(&state, 0xe4));
    assert(ct1741_accept(&state, 0xe1)); /* Parameter, not command. */
    assert(ct1741_accept(&state, 0xe8));
    expect(&state, 0xe1);

    assert(ct1741_accept(&state, 0xe0));
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(ct1741_accept(&state, 0xe8));
    expect(&state, 0);
    assert(!ct1741_take(&state, &value));

    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take(&state, &value));
    assert(ct1741_accept(&state, 0x41));
    assert(ct1741_accept(&state, 0xac));
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0x44));
    assert(!ct1741_accept(&state, 0xb6));
    assert(ct1741_take_action(&state) == CT1741_ACTION_RATE);
    assert(state.args[0] == 0xac && state.args[1] == 0x44);

    assert(ct1741_accept(&state, 0xb6));
    assert(ct1741_accept(&state, 0x30));
    assert(ct1741_accept(&state, 0x34));
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0x12));
    assert(ct1741_take_action(&state) == CT1741_ACTION_START);
    assert(state.args[0] == 0xb6 && state.args[1] == 0x30);
    assert(state.args[2] == 0x34 && state.args[3] == 0x12);

    assert(ct1741_accept(&state, 0xc8)); /* ADC frame is consumed. */
    assert(ct1741_accept(&state, 0xe1));
    assert(ct1741_accept(&state, 0xe1));
    assert(ct1741_accept(&state, 0xe1));
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0xd5));
    assert(ct1741_take_action(&state) == CT1741_ACTION_DMA_CONTROL);
    assert(state.args[0] == 0xd5);
    assert(ct1741_accept(&state, 0xd1));
    assert(ct1741_take_action(&state) == CT1741_ACTION_SPEAKER);
    assert(ct1741_accept(&state, 0xd8));
    expect(&state, 0xff);

    assert(ct1741_accept(&state, 0xc0));
    assert(ct1741_accept(&state, 0));
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take_action(&state));
    /* Independent known vectors: the mask repeats every four requests. */
    {
        const uint8_t inputs[] = { 0x00, 0x55, 0xff, 0x5a, 0x00 };
        const uint8_t outputs[] = { 0x40, 0x30, 0xc6, 0xc6, 0x5c };
        unsigned int i;

        for (i = 0; i < sizeof(inputs); i++) {
            assert(ct1741_accept(&state, 0xe2));
            assert(!ct1741_take_action(&state));
            assert(ct1741_accept(&state, inputs[i]));
            assert(ct1741_take_action(&state) == CT1741_ACTION_DMA_ID);
            assert(state.args[0] == outputs[i]);
            assert(!ct1741_take(&state, &value));
        }
    }
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(ct1741_accept(&state, 0xe2));
    assert(ct1741_accept(&state, 0x00));
    assert(ct1741_take_action(&state) == CT1741_ACTION_DMA_ID);
    assert(state.args[0] == 0x40);
    for (unsigned int i = 0; i < 256; i++) {
        assert(ct1741_accept(&state, 0x10));
        assert(!ct1741_take_action(&state));
        assert(ct1741_accept(&state, (uint8_t)i));
        assert(!ct1741_accept(&state, 0xe1));
        assert(ct1741_take_action(&state) == CT1741_ACTION_DIRECT_DAC);
        assert(state.args[0] == i);
        assert(!ct1741_take(&state, &value));
    }
    assert(ct1741_accept(&state, 0x10));
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take_action(&state));
    /* DAC pause: complete the frame once, including command-like bytes.
     * Reset must discard an incomplete frame or unconsumed action. */
    {
        static const uint16_t durations[] = { 0, 0xf2d1, 0xffff };
        for (unsigned int i = 0; i < sizeof(durations)/sizeof(durations[0]); i++) {
            assert(ct1741_accept(&state, 0x80));
            assert(ct1741_accept(&state, (uint8_t)durations[i]));
            assert(!ct1741_take_action(&state));
            assert(ct1741_accept(&state, durations[i] >> 8));
            assert(!ct1741_accept(&state, 0xe1));
            assert(ct1741_take_action(&state) == CT1741_ACTION_DAC_PAUSE);
            assert(state.args[0] == (uint8_t)durations[i]);
            assert(state.args[1] == durations[i] >> 8);
            assert(!ct1741_take_action(&state));
            assert(!ct1741_take(&state, &value));
        }
        assert(ct1741_accept(&state, 0x80));
        assert(ct1741_accept(&state, 0xff));
        ct1741_reset(&state);
        expect(&state, 0xaa);
        assert(!ct1741_take_action(&state));
    }
    /* Every possible MIDI byte is data, including DSP command opcodes. */
    for (unsigned int i = 0; i < 256; i++) {
        assert(ct1741_accept(&state, 0x38));
        assert(!ct1741_take_action(&state));
        assert(ct1741_accept(&state, (uint8_t)i));
        assert(!ct1741_accept(&state, 0xe1));
        assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_OUT);
        assert(state.args[0] == i);
        assert(!ct1741_take_action(&state));
        assert(!ct1741_take(&state, &value));
    }
    assert(ct1741_accept(&state, 0x38));
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0x38));
    assert(ct1741_accept(&state, 0x90));
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    expect(&state, 5);
    /* 30h is a parameterless mode command, not UART mode or an IRQ. */
    assert(ct1741_accept(&state, 0x30));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_POLL);
    assert(state.midi_poll);
    assert(!ct1741_take(&state, &value));
    assert(ct1741_accept(&state, 0x30));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_POLL);
    assert(state.midi_poll);
    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    expect(&state, 5);
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!state.midi_poll);
    assert(!ct1741_take_action(&state));
    assert(ct1741_accept(&state, 0xe4));
    assert(ct1741_accept(&state, 0x5a));
    assert(ct1741_accept(&state, 0xd1));
    assert(ct1741_take_action(&state) == CT1741_ACTION_SPEAKER);
    assert(ct1741_accept(&state, 0x30));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_POLL);
    /* All supported UART variants consume raw output, including opcodes. */
    for (unsigned int mode = 0x34; mode <= 0x37; mode++) {
        assert(ct1741_accept(&state, (uint8_t)mode));
        assert(ct1741_take_action(&state) ==
               (mode == 0x34 ? CT1741_ACTION_MIDI_UART :
                mode == 0x35 ? CT1741_ACTION_MIDI_UART_IRQ :
                mode == 0x36 ? CT1741_ACTION_MIDI_TIMESTAMP :
                               CT1741_ACTION_MIDI_TIMESTAMP_IRQ));
        assert(state.midi_uart == mode && state.midi_poll);
        assert(!ct1741_take(&state, &value));
        for (unsigned int i = 0; i < 256; i++) {
            assert(ct1741_accept(&state, (uint8_t)i));
            assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_OUT);
            assert(state.args[0] == i);
            assert(!ct1741_take(&state, &value));
        }
        ct1741_uart_exit(&state);
        expect(&state, 0xaa);
        assert(!state.midi_uart && state.midi_poll);
        assert(ct1741_accept(&state, 0xe8));
        expect(&state, 0x5a);
        assert(ct1741_accept(&state, 0xd8));
        expect(&state, 0xff);
    }
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!state.midi_uart && !state.midi_poll);
    /* 31h toggles interrupt input without changing command decoding. */
    assert(ct1741_accept(&state, 0x31));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_INPUT_IRQ);
    assert(state.args[0] == 1 && state.midi_poll == 0x31);
    assert(!state.midi_uart && !ct1741_take(&state, &value));
    assert(ct1741_accept(&state, 0xe1));
    expect(&state, 4);
    expect(&state, 5);
    assert(ct1741_accept(&state, 0x38));
    assert(ct1741_accept(&state, 0x31)); /* Parameter, not toggle. */
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_OUT);
    assert(state.args[0] == 0x31 && state.midi_poll == 0x31);
    assert(ct1741_accept(&state, 0x34));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_UART);
    ct1741_uart_exit(&state);
    expect(&state, 0xaa);
    assert(!state.midi_uart && state.midi_poll == 0x31);
    assert(ct1741_accept(&state, 0x31));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_INPUT_IRQ);
    assert(!state.args[0] && !state.midi_poll);
    assert(!ct1741_take(&state, &value));
    assert(ct1741_accept(&state, 0x31));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_INPUT_IRQ);
    assert(state.args[0] == 1);
    assert(ct1741_accept(&state, 0x30));
    assert(ct1741_take_action(&state) == CT1741_ACTION_MIDI_POLL);
    assert(state.midi_poll == 0x30);
    ct1741_reset(&state);
    expect(&state, 0xaa);
    assert(!state.midi_poll);
    test_unsupported_frames();
    test_windows_probe();
    return 0;
}
