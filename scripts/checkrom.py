#!/usr/bin/env python
# Script to check a bios image and report info on it.
#
# Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import sys, struct
import layoutrom, buildrom

def subst(data, offset, new):
    return data[:offset] + new + data[offset + len(new):]

def checksum(data, start, size, csum):
    sumbyte = buildrom.checksum(data[start:start+size])
    return subst(data, start+csum, sumbyte)

RESET_VECTOR_ADDR = 0xffff0
RESET_VECTOR_DATA = b'\xea\x5b\xe0\x00\xf0'

def checkResetVector(rawdata, start, symbols, required=False):
    reset = symbols.get('reset_vector')
    if reset is None:
        if required:
            raise ValueError("Missing required reset_vector symbol")
        return
    if reset.offset != RESET_VECTOR_ADDR:
        raise ValueError("Reset vector is not at 0xffff0 (got 0x%x)" % (
            reset.offset,))

    resetoff = RESET_VECTOR_ADDR - start
    resetend = resetoff + len(RESET_VECTOR_DATA)
    if resetoff < 0 or resetend > len(rawdata):
        raise ValueError("Reset vector at 0xffff0 is outside linked image")
    if rawdata[resetoff:resetend] != RESET_VECTOR_DATA:
        raise ValueError("Invalid reset vector at 0xffff0")

WIN3_ROM_BREAKPOINT_ADDR = 0xff066
WIN3_ROM_BREAKPOINT_DATA = b'\x63\xc0'

def checkWin3RomBreakpoint(rawdata, start, symbols, required=False):
    marker = symbols.get('win3_rom_breakpoint')
    if marker is None:
        if required:
            raise ValueError("Missing required win3_rom_breakpoint symbol")
        return
    if marker.offset != WIN3_ROM_BREAKPOINT_ADDR:
        raise ValueError("Windows 3.x ROM breakpoint is not at 0xff066")
    offset = marker.offset - start
    end = offset + len(WIN3_ROM_BREAKPOINT_DATA)
    if offset < 0 or end > len(rawdata):
        raise ValueError("Windows 3.x ROM breakpoint outside linked image")
    if rawdata[offset:end] != WIN3_ROM_BREAKPOINT_DATA:
        raise ValueError("Invalid Windows 3.x ROM breakpoint bytes")

def main():
    # Get args
    args = sys.argv[1:]
    require_reset = bool(args and args[0] == '--require-reset-vector')
    if require_reset:
        args = args[1:]
    objinfo, finalsize, rawfile, outfile = args

    # Read in symbols
    with open(objinfo, 'r') as objinfofile:
        symbols = layoutrom.parseObjDump(objinfofile, 'in')[1]

    # Read in raw file
    with open(rawfile, 'rb') as f:
        rawdata = f.read()
    datasize = len(rawdata)
    try:
        finalsize = int(finalsize) * 1024
        if finalsize < 0:
            raise ValueError()
    except ValueError:
        print("Error!  ROM size must be a nonnegative integer in KiB")
        sys.exit(1)
    if finalsize == 0:
        finalsize = 64*1024
        if datasize > 64*1024:
            finalsize = 128*1024
            if datasize > 128*1024:
                finalsize = 256*1024
    # Check the linked image geometry before interpreting its byte count as
    # a ROM-budget overrun.  A mismatched binary must not masquerade as a
    # normal size optimization problem.
    required_symbols = ('code32flat_start', 'code32flat_end', 'code32init_end')
    missing = [name for name in required_symbols if name not in symbols]
    if missing:
        print("Error!  Missing ROM layout symbols: %s" % ', '.join(missing))
        sys.exit(1)
    start, end, initend = (symbols[name].offset for name in required_symbols)
    expend = layoutrom.BUILD_BIOS_ADDR + layoutrom.BUILD_BIOS_SIZE
    if end != expend:
        print("Error!  Code does not end at 0x%x (got 0x%x)" % (
            expend, end))
        sys.exit(1)
    if not 0 <= start <= initend <= end or start == end:
        print("Error!  Invalid ROM layout boundaries (0x%x, 0x%x, 0x%x)" % (
            start, initend, end))
        sys.exit(1)
    expdatasize = end - start
    if datasize != expdatasize:
        print("Error!  Unknown extra data (0x%x vs 0x%x)" % (
            datasize, expdatasize))
        sys.exit(1)
    if datasize > finalsize:
        print("Error!  ROM doesn't fit (%d > %d): %d bytes over" % (
            datasize, finalsize, datasize - finalsize))
        print("   Reduce linked ROM bytes or select a larger CONFIG_ROM_SIZE.")
        print("   Review the compiler flags and retained sections before")
        print("   disabling firmware features.")
        sys.exit(1)

    # A PC BIOS must enter through the fixed far jump at 0xffff0.  Verify the
    # linked bytes so a linker that drops or misrelocates nonstandard fixed
    # sections cannot silently produce an unbootable image.
    try:
        checkResetVector(rawdata, start, symbols, required=require_reset)
        checkWin3RomBreakpoint(rawdata, start, symbols,
                               required=require_reset)
    except ValueError as e:
        print("Error!  %s" % (e,))
        sys.exit(1)

    # Fix up CSM Compatibility16 table
    if 'csm_compat_table' in symbols and 'entry_csm' in symbols:
        # Field offsets within EFI_COMPATIBILITY16_TABLE
        ENTRY_FIELD_OFS = 14 # Compatibility16CallOffset (UINT16)
        SIZE_FIELD_OFS = 5   # TableLength (UINT8)
        CSUM_FIELD_OFS = 4   # TableChecksum (UINT8)

        tableofs = symbols['csm_compat_table'].offset - symbols['code32flat_start'].offset
        entry_addr = symbols['entry_csm'].offset - layoutrom.BUILD_BIOS_ADDR
        entry_addr = struct.pack('<H', entry_addr)
        rawdata = subst(rawdata, tableofs+ENTRY_FIELD_OFS, entry_addr)

        tsfield = tableofs+SIZE_FIELD_OFS
        tablesize = ord(rawdata[tsfield:tsfield+1])
        rawdata = checksum(rawdata, tableofs, tablesize, CSUM_FIELD_OFS)

    # Print statistics
    runtimesize = end - initend
    print("Total size: %d  Fixed: %d  Free: %d (used %.1f%% of %dKiB rom)" % (
        datasize, runtimesize, finalsize - datasize
        , (datasize / float(finalsize)) * 100.0
        , int(finalsize / 1024)))

    # Write final file
    f = open(outfile, 'wb')
    f.write((b"\0" * (finalsize - datasize)) + rawdata)
    f.close()

if __name__ == '__main__':
    main()
