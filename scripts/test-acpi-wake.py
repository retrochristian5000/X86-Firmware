#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check SeaBIOS ACPI S3 resume and APM soft-off from a guest.

scripts/test-acpi-wake.S boots from an IDE disk, checks the ACPI tables and
PM timer, then suspends to S3 four times with different FACS wake vector
setups (ACPI 6.5, 5.2.10) and finally powers off through APM. Each S3 entry
is answered with QMP system_wakeup. Success is a guest-initiated shutdown
with every marker present.
"""

import argparse
import json
from pathlib import Path
import select
import shutil
import socket
import subprocess
import tempfile
import time

CHECKS = {
    1: 'loading stage 2 through INT 13h',
    2: 'no valid RSDP in the F segment',
    3: 'RSDT or FADT missing or bad checksum',
    4: 'FACS missing, misaligned or too short',
    5: 'PM timer does not advance',
    6: 'PM1a_CNT write did not enter S3',
    7: 'legacy vector used although a version 1 FACS set the X vector',
    8: 'X vector used although only a 64-bit wake was requested',
    9: 'X vector used from the reserved bytes of a version 0 FACS',
    10: 'X vector entered with interrupts or paging on, or in real mode',
    11: 'X vector entered with a segment that is not flat 4 GB',
    12: 'APM installation check or connect failed',
    13: 'APM power off returned',
    14: 'resumed in an unexpected phase',
}
MARKERS = (
    'ACPITEST: stage 2', 'ACPITEST: pm timer', 'ACPITEST: tables',
    'ACPITEST: legacy resume', 'ACPITEST: x vector resume',
    'ACPITEST: 64-bit request used legacy vector',
    'ACPITEST: version 0 ignored x vector', 'ACPITEST: apm power off',
)
SUSPENDS = 4


class Qmp:
    def __init__(self, path, deadline):
        self.sock = None
        while self.sock is None:
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.connect(str(path))
                self.sock = sock
            except OSError:
                sock.close()
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        self.buf = b''
        self.read(deadline)                         # Greeting.
        self.command('qmp_capabilities', deadline)

    # One JSON message, or None if nothing arrived within the wait.
    def read(self, deadline, wait=None):
        while b'\n' not in self.buf:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            ready, _, _ = select.select([self.sock], [], [],
                                        min(left, wait or left))
            if not ready:
                if wait is not None:
                    return None
                continue
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError
            self.buf += chunk
        line, self.buf = self.buf.split(b'\n', 1)
        return json.loads(line)

    def send(self, name):
        self.sock.sendall((json.dumps({'execute': name}) + '\n').encode())

    def command(self, name, deadline):
        self.send(name)
        while True:
            msg = self.read(deadline)
            if 'return' in msg or 'error' in msg:
                return msg


def run(args, machine, disk, root):
    log = root / f'{machine}.log'
    qmp_path = root / f'{machine}.qmp'
    cmd = [str(args.qemu), '-M', f'{machine},accel=tcg', '-m', '32M',
           '-nodefaults', '-vga', 'none', '-display', 'none',
           '-serial', 'none', '-monitor', 'none', '-no-reboot',
           '-bios', str(args.bios), '-boot', 'order=c,menu=off',
           '-drive', f'if=ide,index=0,format=raw,snapshot=on,file={disk}',
           '-device', 'isa-debug-exit,iobase=0xf4,iosize=1',
           '-chardev', f'file,id=dbg,path={log}',
           '-device', 'isa-debugcon,iobase=0x402,chardev=dbg',
           '-chardev', f'socket,id=qmp,path={qmp_path},server=on,wait=on',
           '-mon', 'chardev=qmp,mode=control']
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 90
    suspends = 0
    shutdown = None
    try:
        qmp = Qmp(qmp_path, deadline)
        while time.monotonic() < deadline:
            try:
                msg = qmp.read(deadline, wait=1)
            except (EOFError, TimeoutError):
                break
            if msg is None:
                if proc.poll() is not None:
                    break
                continue
            event = msg.get('event')
            if event == 'SUSPEND':
                suspends += 1
                qmp.send('system_wakeup')
            elif event == 'SHUTDOWN':
                shutdown = msg.get('data', {}).get('reason')
        if time.monotonic() >= deadline:
            proc.kill()
    except (OSError, EOFError, TimeoutError):
        proc.kill()
    try:
        code = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = None
    stderr = proc.stderr.read() if proc.stderr else ''
    text = log.read_text(errors='replace') if log.exists() else ''
    missing = [m for m in MARKERS if m not in text]
    if (code == 0 and shutdown == 'guest-shutdown' and not missing
            and suspends == SUSPENDS):
        print(f'ACPI wake {machine}: passed ({suspends} S3 resumes, '
              'APM soft-off)')
        return True
    if code is None:
        reason = 'timed out'
    elif code & 1 and (code >> 1) >= 0x20:
        number = (code >> 1) - 0x20
        reason = f'check {number} failed: {CHECKS.get(number, "unknown")}'
    elif code == 0:
        reason = f'QEMU stopped, shutdown reason {shutdown}'
    else:
        reason = f'QEMU exited with {code}'
    print(f'ACPI wake {machine}: FAILED, {reason}; {suspends} S3 entries')
    if missing:
        print('  missing markers: ' + ', '.join(missing))
    if stderr.strip():
        print('  ' + stderr.strip().replace('\n', '\n  ')[:2000])
    for line in text.splitlines()[-8:]:
        print(f'    {line}')
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', type=Path,
                        default=shutil.which('qemu-system-i386'))
    parser.add_argument('--bios', required=True, type=Path)
    parser.add_argument('--assembler', default='as')
    parser.add_argument('--linker', default='ld')
    parser.add_argument('--machine', action='append',
                        help='machine type (default: pc and q35)')
    args = parser.parse_args()
    if args.qemu is None:
        parser.error('qemu-system-i386 not found; pass --qemu')
    args.qemu = Path(args.qemu).resolve(strict=True)
    args.bios = args.bios.resolve(strict=True)
    source = Path(__file__).with_name('test-acpi-wake.S').resolve()

    with tempfile.TemporaryDirectory(prefix='acpi-wake-test-') as tmp:
        root = Path(tmp)
        obj, disk = root / 'test.o', root / 'test.img'
        subprocess.run([args.assembler, '--32', '--fatal-warnings',
                        '-o', str(obj), str(source)], check=True, timeout=30)
        subprocess.run([args.linker, '-m', 'elf_i386', '-Ttext', '0x7c00',
                        '--oformat', 'binary', '-o', str(disk), str(obj)],
                       check=True, timeout=30)
        data = disk.read_bytes()
        if len(data) % 512 or data[510:512] != b'\x55\xaa':
            raise SystemExit('Invalid ACPI wake test image')
        with disk.open('r+b') as image:
            image.truncate(16 << 20)
        ok = True
        for machine in args.machine or ('pc', 'q35'):
            ok &= run(args, machine, disk, root)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
