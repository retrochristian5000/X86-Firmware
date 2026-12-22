#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check IBM EBDA discovery and PS/2 mouse services with deterministic mocks."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
system = (root / "src/system.c").read_text()
mouse = (root / "src/mouse.c").read_text()
usb = (root / "src/hw/usb-hid.c").read_text()
ebda_start = system.index("static void\nhandle_15c1(")
ebda = system[ebda_start:system.index("\n}\n", ebda_start) + 3]
disable = mouse[mouse.index("static void\nmouse_15c20000("):
                mouse.index("// Enable Mouse")]
reset = mouse[mouse.index("static void\nmouse_15c201("):
              mouse.index("// Set Sample Rate")]
command = usb[usb.index("inline int\nusb_mouse_command("):
              usb.index("// Check for USB events pending")]
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define BUILD_LOWRAM_END 0xa0000
#define RET_EUNSUPPORTED 0x86
#define RET_ENEEDRESEND 4
#define RET_EINTERFACE 3
#define CONFIG_USB_MOUSE 1
#define GET_LOW(v) (v)
#define SET_LOW(v,x) ((v)=(x))
#define GET_EBDA(seg, v) (assert((seg)==current_seg), v)
#define SET_EBDA(seg,v,x) (assert((seg)==current_seg), (v)=(x))
#define dprintf(...) ((void)0)
#define PSMOUSE_CMD_ENABLE 1
#define PSMOUSE_CMD_DISABLE 2
#define PSMOUSE_CMD_SETSCALE11 3
#define PSMOUSE_CMD_SETSCALE21 4
#define PSMOUSE_CMD_SETRATE 5
#define PSMOUSE_CMD_SETRES 6
#define PSMOUSE_CMD_RESET_BAT 7
#define PSMOUSE_CMD_GETID 8
#define PSMOUSE_CMD_GETINFO 9
struct bregs { u8 ah, bl, bh, cf; u16 es; };
static u16 current_seg;
static u8 size, mouse_flag1, UsbMouseReporting;
static int failure;
static u8 bat;
static u16 get_ebda_seg(void) { return current_seg; }
static void set_code_invalid_silent(struct bregs *r, u8 code)
{ r->ah=code; r->cf=1; }
#define set_code_invalid set_code_invalid_silent
static void set_code_success(struct bregs *r) { r->ah=0; r->cf=0; }
static int mouse_command(int cmd, u8 *param)
{
    if (failure) return -1;
    if (cmd == PSMOUSE_CMD_RESET_BAT) {
        param[0]=bat;
        param[1]=0;
    }
    return 0;
}
""" + ebda + disable + reset + command.replace("inline int", "static int", 1) + r"""
int main(void)
{
    struct bregs r = {.es=0x1234};
    current_seg=0;
    handle_15c1(&r);
    assert(r.cf && r.es==0x1234 && r.ah==0x86);
    current_seg=0xa000;
    handle_15c1(&r);
    assert(r.cf && r.es==0x1234);
    current_seg=0x9fc0; size=2;
    handle_15c1(&r);
    assert(r.cf && r.es==0x1234);
    size=1;
    handle_15c1(&r);
    assert(!r.cf && !r.ah && r.es==0x9fc0);
    current_seg=0x8800;
    handle_15c1(&r);
    assert(!r.cf && r.es==0x8800);
    size=0;
    handle_15c1(&r);
    assert(r.cf && r.es==0x8800);
    mouse_flag1=2; failure=1;
    mouse_15c20000(&r);
    assert(r.cf && mouse_flag1==2);
    failure=0;
    mouse_15c20000(&r);
    assert(!r.cf && !mouse_flag1);
    bat=0xfc; mouse_flag1=2;
    mouse_15c201(&r);
    assert(r.cf && r.ah==3 && !mouse_flag1);
    bat=0xaa;
    mouse_15c201(&r);
    assert(!r.cf && r.bl==0xaa && !r.bh);
    u8 info[3];
    assert(!usb_mouse_command(PSMOUSE_CMD_GETINFO, info));
    assert(info[0]==0 && info[1]==2 && info[2]==100);
    assert(!usb_mouse_command(PSMOUSE_CMD_ENABLE, NULL));
    assert(!usb_mouse_command(PSMOUSE_CMD_GETINFO, info));
    assert(info[0]==0x20);
    assert(!usb_mouse_command(PSMOUSE_CMD_DISABLE, NULL));
    assert(!usb_mouse_command(PSMOUSE_CMD_GETINFO, info));
    assert(info[0]==0);
    assert(!usb_mouse_command(PSMOUSE_CMD_ENABLE, NULL));
    assert(!usb_mouse_command(PSMOUSE_CMD_RESET_BAT, info));
    assert(!UsbMouseReporting && info[0]==0xaa && info[1]==0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ibm-") as tmp:
    source = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    source.write_text(program)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("IBM EBDA and pointing-device service checks passed")
