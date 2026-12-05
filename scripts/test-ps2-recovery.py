#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Native mocks for BIOS PS/2 reply validation and mouse callback state."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ps2 = (root / "src/hw/ps2port.c").read_text()
mouse = (root / "src/mouse.c").read_text()
header = (root / "src/hw/ps2port.h").read_text()
defines = "\n".join(line for line in header.splitlines()
                    if line.startswith(("#define I8042_STR_", "#define PORT_PS2_",
                                        "#define PSMOUSE_CMD_DISABLE")))
recv = ps2[ps2.index("#define PS2_RET_ACK"):
           ps2.index("static int\nps2_sendbyte(")]
ctl = ps2[ps2.index("static int\n__i8042_command("):
          ps2.index("static int\ni8042_command(")]
remove = mouse[mouse.index("static void\nmouse_15c207("):
               mouse.index("static void\nmouse_15c2XX(")]
parse = mouse[mouse.index("void\nprocess_mouse("):]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_MOUSE 1
#define RET_ENEEDRESEND 4
#define dprintf(...) ((void)0)
static u8 statuses[16], bytes[16];
static unsigned pos, total, elapsed, warnings, callbacks, commands;
static int disable_ret;
static u8 inb(u16 port)
{
    if (port == PORT_PS2_STATUS)
        return pos < total ? statuses[pos] : 0;
    assert(port == PORT_PS2_DATA && pos < total);
    return bytes[pos++];
}
static void outb(int data, u16 port) { (void)data; (void)port; }
static int i8042_wait_read(void) { return pos >= total; }
static int i8042_wait_write(void) { return 0; }
static u32 timer_calc(int timeout) { return elapsed + timeout; }
static int timer_check(u32 end) { return elapsed >= end; }
static void yield(void) { elapsed++; }
static void warn_timeout(void) { warnings++; }

struct segoff_s { u32 segoff; };
#define SEGOFF(seg, off) ((struct segoff_s){ ((u32)(seg) << 16) | (off) })
struct bregs { u16 es, bx; int status; };
static struct {
    u8 mouse_flag1, mouse_flag2, mouse_data[3];
    struct segoff_s far_call_pointer;
} ebda;
static u16 get_ebda_seg(void) { return 0; }
#define GET_EBDA(seg, field) ((void)(seg), ebda.field)
#define SET_EBDA(seg, field, value) ((void)(seg), ebda.field = (value))
static int mouse_command(int cmd, u8 *param)
{
    assert(cmd == PSMOUSE_CMD_DISABLE && !param);
    commands++;
    return disable_ret;
}
static void set_code_invalid(struct bregs *r, int code) { r->status = code; }
static void set_code_success(struct bregs *r) { r->status = 0; }
static void invoke_mouse_handler(void) { callbacks++; }
"""
checks = r"""
static void reply(u8 status, u8 data)
{
    pos = elapsed = warnings = 0;
    total = 1;
    statuses[0] = status | I8042_STR_OBF;
    bytes[0] = data;
}
int main(void)
{
    u8 value = 0x55;
    reply(0, 0xfa);
    assert(ps2_recvbyte(0, 1, 5) == 0xfa);
    reply(I8042_STR_PARITY, 0xfa);
    assert(ps2_recvbyte(0, 1, 5) < 0 && pos == 1);
    reply(I8042_STR_AUXDATA | I8042_STR_TIMEOUT, 0xaa);
    assert(ps2_recvbyte(1, 0, 5) < 0 && pos == 1);
    reply(0, 0xfe);
    assert(ps2_recvbyte(0, 1, 5) == 0xfe);
    reply(I8042_STR_PARITY, 0xaa);
    assert(__i8042_command(0x01aa, &value) < 0 && value == 0x55);
    reply(0, 0x55);
    assert(__i8042_command(0x01aa, &value) == 0 && value == 0x55);

    ebda.mouse_flag2 = 0x83;
    ebda.far_call_pointer.segoff = 0x12345678;
    ebda.mouse_flag1 = 1;
    struct bregs regs = {0};
    disable_ret = -1;
    mouse_15c207(&regs);
    assert(regs.status == 4 && commands == 1);
    assert(ebda.mouse_flag2 == 0x83 && ebda.mouse_flag1 == 1);
    assert(ebda.far_call_pointer.segoff == 0x12345678);
    disable_ret = 0;
    mouse_15c207(&regs);
    assert(regs.status == 0 && commands == 2);
    assert(ebda.mouse_flag2 == 3 && !ebda.mouse_flag1);
    assert(!ebda.far_call_pointer.segoff);

    regs.es = 0x1234; regs.bx = 0x5678;
    mouse_15c207(&regs);
    assert(regs.status == 0 && ebda.mouse_flag2 == 0x83);
    process_mouse(0x00);
    process_mouse(0x01);
    assert(!ebda.mouse_flag1 && !callbacks);
    process_mouse(0x08);
    process_mouse(0x00);
    process_mouse(0x01);
    assert(callbacks == 1 && !ebda.mouse_flag1);
    assert(ebda.mouse_data[0] == 8 && ebda.mouse_data[1] == 0 &&
           ebda.mouse_data[2] == 1);
    process_mouse(0x38);
    process_mouse(0xff);
    process_mouse(0x00);
    assert(callbacks == 2 && !ebda.mouse_flag1);
    ebda.mouse_flag1 = 7;
    process_mouse(0);
    assert(!ebda.mouse_flag1 && callbacks == 2);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ps2-recovery-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(defines + "\n" + stub + recv + ctl +
                                 remove + parse + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(work / "test.c"), "-o", str(work / "test")], check=True)
    subprocess.run([str(work / "test")], check=True)
print("SeaBIOS PS/2 reply, callback removal and packet recovery checks passed")
