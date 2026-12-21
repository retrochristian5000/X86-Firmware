#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later

import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import checkrom
import layoutrom


class StubSection:
    def __init__(self, name, finalloc, finalsegloc, fileid=None,
                 size=0, category=None, align=1):
        self.name = name
        self.finalloc = finalloc
        self.finalsegloc = finalsegloc
        self.fileid = fileid
        self.size = size
        self.category = category
        self.align = align


class StubSymbol:
    def __init__(self, offset):
        self.offset = offset


class LinkerScriptTests(unittest.TestCase):
    def test_output_sections_are_sorted_by_link_address(self):
        high = StubSection('.text.high', 0x2200, 0x220)
        low = StubSection('.text.low', 0x1100, 0x110)

        script = layoutrom.outSections([high, low], useseg=1)

        self.assertLess(script.index('.text.low'), script.index('.text.high'))

    def test_relative_sections_use_absolute_link_addresses(self):
        section = StubSection('.text.fixed', 0x1234, 0x234, '16')

        script = layoutrom.outRelSections([section])

        self.assertIn('. = ABSOLUTE(0x1234) ;', script)


class LowMemoryZeroFillTests(unittest.TestCase):
    def section(self, size, fileoff, relocs=()):
        section = layoutrom.Section()
        section.name = '.data.varlow.test'
        section.size = size
        section.fileoff = fileoff
        section.relocs = list(relocs)
        return section

    def test_only_unrelocated_zero_data_skips_the_rom_image(self):
        objdata = bytes(8) + b'\x07' + bytes(7)
        self.assertTrue(layoutrom.isZeroFilled(self.section(8, 0), objdata))
        # Initialized, relocated, truncated and empty data keep a ROM copy.
        self.assertFalse(layoutrom.isZeroFilled(self.section(8, 8), objdata))
        self.assertFalse(layoutrom.isZeroFilled(
            self.section(8, 0, relocs=[object()]), objdata))
        self.assertFalse(layoutrom.isZeroFilled(self.section(8, 12), objdata))
        self.assertFalse(layoutrom.isZeroFilled(self.section(0, 0), objdata))

    def test_zero_filled_sections_are_not_linked_into_the_image(self):
        copied = StubSection('.data.varlow.copied', 0xe1000, 0x1000,
                             fileid='32flat')
        cleared = StubSection('.data.varlow.cleared', 0xe1010, 0x1010,
                              fileid='32flat')
        cleared.zerofill = True

        script = layoutrom.outRelSections([copied, cleared])

        self.assertIn('.data.varlow.copied', script)
        self.assertNotIn('.data.varlow.cleared', script)


class SectionPlacementTests(unittest.TestCase):
    def test_fixed_gap_records_aligned_location(self):
        first = StubSection('.fixedaddr.ff00', None, None, '16', size=3)
        reset = StubSection('.fixedaddr.fff0', None, None, '16', size=16)
        code = StubSection('.text.aligned', None, None, '16', size=8,
                           align=16)
        with contextlib.redirect_stdout(io.StringIO()):
            layoutrom.fitSections([first, reset], [code])
        self.assertEqual(code.finalsegloc, 0xff10)
        self.assertEqual(code.finalloc, 0xfff10)
        self.assertEqual(reset.finalloc, 0xffff0)
        self.assertIn('.text.aligned 0xff10 :',
                      layoutrom.outSections([code], useseg=1))
        self.assertIn('ABSOLUTE(0xfff10)', layoutrom.outRelSections([code]))

    def test_fixed_gap_with_padding_cannot_overlap_next_entry(self):
        first = StubSection('.fixedaddr.ff00', None, None, '16', size=3)
        reset = StubSection('.fixedaddr.fff0', None, None, '16', size=16)
        code = StubSection('.text.too_large', None, None, '16',
                           size=0xe1, align=16)
        with contextlib.redirect_stdout(io.StringIO()):
            layoutrom.fitSections([first, reset], [code])
        self.assertIsNone(code.finalloc)

    def test_overlapping_fixed_sections_are_rejected(self):
        first = StubSection('.fixedaddr.ffe0', None, None, '16', size=17)
        reset = StubSection('.fixedaddr.fff0', None, None, '16', size=16)
        with self.assertRaisesRegex(SystemExit, 'overlaps'):
            layoutrom.fitSections([first, reset], [])

    def test_negative_layout_start_rounds_down(self):
        code = StubSection('.text.code', None, None, '32flat',
                           size=17, align=16)
        start, alignment = layoutrom.setSectionsStart([code], 16)
        self.assertEqual((start, alignment), (-16, 16))
        self.assertLessEqual(code.finalloc + code.size, 16)

    def test_segment_offsets_and_input_alignment_preserved(self):
        sections = [
            StubSection('.text.first', None, None, '16', size=3, align=4),
            StubSection('.text.second', None, None, '16', size=7, align=16),
        ]
        start, alignment = layoutrom.setSectionsStart(
            sections, 0xfff00, segoffset=layoutrom.BUILD_BIOS_ADDR)
        self.assertEqual(alignment, 16)
        self.assertEqual(start, sections[0].finalloc)
        for section in sections:
            self.assertEqual(section.finalloc % section.align, 0)
            self.assertEqual(section.finalsegloc,
                             section.finalloc - layoutrom.BUILD_BIOS_ADDR)
        self.assertLessEqual(sections[0].finalloc + sections[0].size,
                             sections[1].finalloc)
        self.assertLessEqual(sections[1].finalloc + sections[1].size, 0xfff00)


class VariantLayoutTests(unittest.TestCase):
    def test_auto_selects_standard_qemu_layout_by_fixed_capacity(self):
        for size, name in ((0, 'generic'), (64, 'generic'),
                           (128, 'seabios-128k'), (256, 'seabios-256k'),
                           (512, 'generic')):
            with self.subTest(size=size):
                cfg = {'CONFIG_QEMU': 1, 'CONFIG_ROM_SIZE': size}
                profile = layoutrom.select_profile(cfg)
                self.assertEqual(profile.name, name)
                self.assertEqual(profile.min_biostable, 2048)
                self.assertFalse(profile.compact_init_text)
                self.assertEqual(profile, layoutrom.select_profile(cfg, name))
                if size == 128:
                    self.assertTrue(layoutrom.select_profile(
                        cfg, compact=True).compact_init_text)
                else:
                    with self.assertRaises(ValueError):
                        layoutrom.select_profile(cfg, compact=True)

    def test_auto_preserves_non_qemu_entry_variants(self):
        for config, name in (({'CONFIG_COREBOOT': 1}, 'coreboot'),
                             ({'CONFIG_COREBOOT': 1,
                               'CONFIG_MULTIBOOT': 1}, 'multiboot'),
                             ({'CONFIG_CSM': 1}, 'csm')):
            with self.subTest(name=name):
                self.assertEqual(layoutrom.select_profile(
                    dict(config, CONFIG_ROM_SIZE=128)).name, name)

    def test_profiles_keep_128k_variants_distinct(self):
        cfg = {'CONFIG_QEMU': 1, 'CONFIG_ROM_SIZE': 128}
        for name in ('seabios-128k', 'seabios-microvm'):
            profile = layoutrom.select_profile(cfg, name, True)
            self.assertEqual(profile.name, name)
            self.assertTrue(profile.compact_init_text)
        with self.assertRaises(ValueError):
            layoutrom.select_profile(cfg, 'seabios-256k')
        with self.assertRaises(ValueError):
            layoutrom.select_profile(cfg, 'unknown')

    def test_external_ide_profile_requires_option_rom_and_disk_services(self):
        cfg = {'CONFIG_QEMU': 1, 'CONFIG_ROM_SIZE': 128,
               'CONFIG_ATA': 0, 'CONFIG_OPTIONROMS': 1,
               'CONFIG_DRIVES': 1, 'CONFIG_FLOPPY': 1}
        name = 'seabios-128k-external-ide'
        self.assertEqual(layoutrom.select_profile(cfg, name).name, name)
        for option, invalid in (('CONFIG_ATA', 1),
                                ('CONFIG_OPTIONROMS', 0),
                                ('CONFIG_DRIVES', 0),
                                ('CONFIG_FLOPPY', 0)):
            with self.subTest(option=option):
                with self.assertRaisesRegex(ValueError, 'External IDE'):
                    layoutrom.select_profile(dict(cfg, **{option: invalid}), name)

    def test_compact_init_text_preserves_alignment_and_data_order(self):
        sections = [
            StubSection('.text.a', None, None, size=1, align=1),
            StubSection('.text.b', None, None, size=16, align=16),
            StubSection('.text.c', None, None, size=1, align=1),
            StubSection('.rodata.a', None, None, size=1, align=1),
            StubSection('.data.a', None, None, size=1, align=1),
        ]
        original, _ = layoutrom.setSectionsStart(sections, 0x1000)
        compact, _ = layoutrom.setSectionsStart(
            sections, 0x1000, compact_init_text=True)
        self.assertGreater(compact, original)
        self.assertLess(sections[3].finalloc, sections[4].finalloc)
        for section in sections:
            self.assertEqual(section.finalloc % section.align, 0)
        ordered = sorted(sections, key=lambda s: s.finalloc)
        for left, right in zip(ordered, ordered[1:]):
            self.assertLessEqual(left.finalloc + left.size, right.finalloc)
        self.assertLessEqual(ordered[-1].finalloc + ordered[-1].size, 0x1000)


class RomAttributeReportTests(unittest.TestCase):
    def test_reports_retention_and_runtime_paths_without_mutation(self):
        root = StubSection('.text.runtime.entry', 0xf1000, 0,
                           '32flat', 12, '32flat', 4)
        child = StubSection('.text.helper', 0xf1010, 0,
                            '32flat', 40, '32flat', 16)
        init = StubSection('.text.init.start', 0xe1000, 0,
                           '32flat', 20, '32init')
        unused = StubSection('.text.runtime.unused', None, None,
                             '32flat', 100, None)
        fixed = StubSection('.fixedaddr.fff0', 0xffff0, 0xfff0,
                            '16', 16, 'fixed')
        sections = [root, child, init, fixed]
        allsections = sections + [unused]
        paths = {root: [], child: [root.name], fixed: []}
        before = [s.finalloc for s in allsections]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomAttributes(allsections, sections, paths)
        report = output.getvalue()
        self.assertRegex(report, r'explicit-runtime\s+retained=12 bytes '
                         r'\(1 sections\) discarded=100 bytes')
        self.assertIn('resident: 40 bytes .text.helper (first runtime root: '
                      '.text.runtime.entry)', report)
        self.assertIn('aligned: 16-byte boundary 40 bytes 32flat:.text.helper',
                      report)
        self.assertNotIn('resident: 20 bytes .text.init.start', report)
        self.assertEqual(before, [s.finalloc for s in allsections])


class RomSizeReportTests(unittest.TestCase):
    def test_only_reachable_rom_sections_are_ranked(self):
        sections = [
            StubSection('.text.small', 0x1000, 0, '32flat', 8, '32init'),
            StubSection('.text.large', 0x2000, 0, '32flat', 60, '32init'),
            StubSection('.rodata.table', 0x3000, 0, '16', 40, '16'),
            StubSection('.bss.scratch', 0x4000, 0, '32flat', 900, '32init'),
            StubSection('.text.unused', None, None, '32flat', 500, '32init'),
        ]
        positions = [section.finalloc for section in sections]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomSectionSizes(sections, limit=2)

        report = output.getvalue()
        self.assertIn('ROM size audit: retained input sections', report)
        self.assertIn('16', report)
        self.assertIn('32init', report)
        self.assertRegex(report, r'32init\s+68\n')
        self.assertRegex(report, r'16\s+40\n')
        self.assertNotIn('.bss.scratch', report)
        self.assertNotIn('.text.unused', report)
        self.assertLess(report.index('.text.large'),
                        report.index('.rodata.table'))
        self.assertNotIn('.text.small', report)
        self.assertEqual(positions, [section.finalloc for section in sections])


class RomStringCodeTests(unittest.TestCase):
    def test_report_excludes_unreferenced_helpers_and_non_string_code(self):
        sections = [
            StubSection('.text.strlen', 0x1000, 0, '16', 34, '16'),
            StubSection('.text.memcpy', 0x2000, 0, '32flat', 27, '32flat'),
            StubSection('.text.memmove', None, None, '32flat', 90, '32flat'),
            StubSection('.text.not_a_helper', 0x3000, 0, '16', 500, '16'),
        ]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomStringCode(sections)
        report = output.getvalue()
        self.assertIn('.text.strlen', report)
        self.assertIn('.text.memcpy', report)
        self.assertNotIn('.text.memmove', report)
        self.assertNotIn('.text.not_a_helper', report)
        self.assertLess(report.index('.text.strlen'), report.index('.text.memcpy'))


class RomStringReportTests(unittest.TestCase):
    def test_retained_read_only_sections_are_grouped_by_code_mode(self):
        sections = [
            StubSection('.rodata.str1.1.nomerge', 0x1000, 0, '16', 24, '16'),
            StubSection('.rodata.flags', 0x2000, 0, '32flat', 12, '32init'),
            StubSection('.rodata.str1.1.nomerge', 0x3000, 0, '32flat',
                        16, '32init'),
            StubSection('.rodata.unused', None, None, '32flat', 90, '32init'),
            StubSection('.text.boot', 0x4000, 0, '16', 500, '16'),
        ]
        before = [section.finalloc for section in sections]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomStringSections(sections, limit=2)

        report = output.getvalue()
        self.assertIn('ROM string audit: retained read-only sections', report)
        self.assertRegex(report, r'16\s+literal-pool\s+24\n')
        self.assertRegex(report, r'32init\s+literal-pool\s+16\n')
        self.assertRegex(report, r'32init\s+other-rodata\s+12\n')
        self.assertNotIn('.rodata.unused', report)
        self.assertNotIn('.text.boot', report)
        self.assertIn('.rodata.str1.1.nomerge', report)
        self.assertEqual(before, [section.finalloc for section in sections])


class RomAlignmentReportTests(unittest.TestCase):
    def test_start_padding_identifies_highest_aligned_sections(self):
        sections = [
            StubSection('.text.high', 0x1000, 0, '16', align=64),
            StubSection('.data.small', 0x2000, 0, '32flat', align=4),
            StubSection('.rodata.high', 0x3000, 0, '32flat', align=64),
        ]
        positions = [section.finalloc for section in sections]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomStartAlignment(
                sections, 0xe003f, 0xe0000, 64, 12, 0)

        report = output.getvalue()
        self.assertIn('boundary=64 padding=63 relocations=12 multiboot=0',
                      report)
        self.assertIn('alignment source: 16     .text.high', report)
        self.assertIn('alignment source: 32flat .rodata.high', report)
        self.assertNotIn('.data.small', report)
        self.assertEqual(positions, [section.finalloc for section in sections])

    def test_no_padding_when_link_start_is_already_aligned(self):
        section = StubSection('.text.entry', 0x1000, 0, '16', align=16)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            layoutrom.reportRomStartAlignment(
                [section], 0xe0100, 0xe0100, 16, 0, 12)
        self.assertIn('boundary=16 padding=0 relocations=0 multiboot=12',
                      output.getvalue())


class InitRelocationTests(unittest.TestCase):
    def test_relocation_patch_sites(self):
        src = StubSection('.text.init', 0xcb3b0, 0, size=16)
        dst = StubSection('.data.init', 0xcb400, 0, size=8)
        reloc = layoutrom.Reloc()
        reloc.symbol = layoutrom.Symbol()
        reloc.symbol.section = dst
        reloc.type = 'R_386_32'
        reloc.offset = 12
        src.relocs = [reloc]
        self.assertEqual(layoutrom.getRelocs([src], [dst]), [0xcb3bc])
        self.assertEqual(layoutrom.getRelocs([src], [dst], 'R_386_PC32'), [])
        reloc.offset = 13
        with self.assertRaisesRegex(ValueError, 'outside section'):
            layoutrom.getRelocs([src], [dst])
        reloc.offset = 0
        reloc.type = 'R_386_16'
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            layoutrom.getRelocs([src], [dst])
        reloc.type = 'R_386_PC32'
        src.relocs.append(reloc)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            layoutrom.getRelocs([src], [dst])


class ResetVectorTests(unittest.TestCase):
    def test_reset_vector_must_be_at_architectural_address(self):
        symbols = {'reset_vector': StubSymbol(0xfffe0)}
        rawdata = b'\xea\x5b\xe0\x00\xf0' + b'\0' * 27

        with self.assertRaisesRegex(ValueError, '0xffff0'):
            checkrom.checkResetVector(rawdata, 0xfffe0, symbols)



class Win3RomBreakpointTests(unittest.TestCase):
    def test_valid_and_missing_marker(self):
        addr = checkrom.WIN3_ROM_BREAKPOINT_ADDR
        data = checkrom.WIN3_ROM_BREAKPOINT_DATA
        symbols = {'win3_rom_breakpoint': StubSymbol(addr)}
        checkrom.checkWin3RomBreakpoint(data, addr, symbols, required=True)
        checkrom.checkWin3RomBreakpoint(data, addr, {}, required=False)
        with self.assertRaisesRegex(ValueError, 'Missing required'):
            checkrom.checkWin3RomBreakpoint(data, addr, {}, required=True)

    def test_reject_relocated_truncated_or_corrupted_marker(self):
        addr = checkrom.WIN3_ROM_BREAKPOINT_ADDR
        data = checkrom.WIN3_ROM_BREAKPOINT_DATA
        symbols = {'win3_rom_breakpoint': StubSymbol(addr)}
        for raw, start, message in (
                (data, addr + 1, 'outside linked image'),
                (data[:1], addr, 'outside linked image'),
                (b'\x00\xc0', addr, 'Invalid Windows')):
            with self.subTest(raw=raw, start=start):
                with self.assertRaisesRegex(ValueError, message):
                    checkrom.checkWin3RomBreakpoint(raw, start, symbols)
        symbols['win3_rom_breakpoint'].offset += 1
        with self.assertRaisesRegex(ValueError, 'not at 0xff066'):
            checkrom.checkWin3RomBreakpoint(data, addr, symbols)


class RomCapacityTests(unittest.TestCase):
    def run_check(self, actual_size, linked_size=None, rom_kib=128,
                  require_reset=True, missing=None, initend=None,
                  corrupt_reset=False):
        # Build a synthetic linked binary with a valid reset vector at the
        # architectural address, and stub only the objdump text parser.
        if linked_size is None:
            linked_size = actual_size
        end = layoutrom.BUILD_BIOS_ADDR + layoutrom.BUILD_BIOS_SIZE
        start = end - linked_size
        symbols = {
            'code32flat_start': StubSymbol(start),
            'code32flat_end': StubSymbol(end),
            'code32init_end': StubSymbol(end - 4096),
            'reset_vector': StubSymbol(checkrom.RESET_VECTOR_ADDR),
            'win3_rom_breakpoint': StubSymbol(checkrom.WIN3_ROM_BREAKPOINT_ADDR),
        }
        if missing:
            del symbols[missing]
        if initend is not None:
            symbols['code32init_end'].offset = initend
        image = bytearray(actual_size)
        resetoff = checkrom.RESET_VECTOR_ADDR - start
        if 0 <= resetoff <= len(image) - len(checkrom.RESET_VECTOR_DATA):
            image[resetoff:resetoff + len(checkrom.RESET_VECTOR_DATA)] = (
                checkrom.RESET_VECTOR_DATA)

        markeroff = checkrom.WIN3_ROM_BREAKPOINT_ADDR - start
        marker = checkrom.WIN3_ROM_BREAKPOINT_DATA
        if 0 <= markeroff <= len(image) - len(marker):
            image[markeroff:markeroff + len(marker)] = marker

        if corrupt_reset and 0 <= resetoff < len(image):
            image[resetoff] = 0

        with tempfile.TemporaryDirectory() as directory:
            objdump = os.path.join(directory, 'rom.objdump')
            raw = os.path.join(directory, 'bios.bin.raw')
            output = os.path.join(directory, 'bios.bin.prep')
            with open(objdump, 'w', encoding='ascii') as f:
                f.write('')
            with open(raw, 'wb') as f:
                f.write(image)
            stdout = io.StringIO()
            argv = ['checkrom.py']
            if require_reset:
                argv.append('--require-reset-vector')
            argv.extend([objdump, str(rom_kib), raw, output])
            with mock.patch.object(checkrom.layoutrom, 'parseObjDump',
                                   return_value=(None, symbols)):
                with mock.patch.object(checkrom.sys, 'argv', argv):
                    with contextlib.redirect_stdout(stdout):
                        try:
                            checkrom.main()
                            failed = False
                        except SystemExit as error:
                            self.assertEqual(error.code, 1)
                            failed = True
            exists = os.path.exists(output)
            binary = None
            if exists:
                with open(output, 'rb') as f:
                    binary = f.read()
            return failed, stdout.getvalue(), exists, binary

    def test_exact_128k_limit_is_accepted(self):
        failed, report, exists, image = self.run_check(128 * 1024)
        self.assertFalse(failed)
        self.assertTrue(exists)
        self.assertEqual(len(image), 128 * 1024)
        self.assertIn('Free: 0', report)

    def test_128k_limit_minus_64_is_accepted(self):
        failed, report, exists, image = self.run_check(131008)
        self.assertFalse(failed)
        self.assertTrue(exists)
        self.assertEqual(len(image), 128 * 1024)
        self.assertIn('Free: 64', report)
        self.assertEqual(image[:64], b'\0' * 64)
        self.assertEqual(image[-16:-11], checkrom.RESET_VECTOR_DATA)

    def test_pc_rom_requires_reset_symbol(self):
        failed, report, exists, _ = self.run_check(
            131008, missing='reset_vector')
        self.assertTrue(failed)
        self.assertIn('Missing required reset_vector', report)
        self.assertFalse(exists)

    def test_non_pc_mode_preserves_optional_reset_symbol(self):
        failed, _, exists, image = self.run_check(
            131008, missing='reset_vector', require_reset=False)
        self.assertFalse(failed)
        self.assertTrue(exists)
        self.assertEqual(len(image), 131072)

    def test_corrupt_reset_bytes_rejected(self):
        failed, report, exists, _ = self.run_check(
            131008, corrupt_reset=True)
        self.assertTrue(failed)
        self.assertIn('Invalid reset vector', report)
        self.assertFalse(exists)

    def test_missing_layout_symbol_rejected(self):
        failed, report, exists, _ = self.run_check(
            131008, missing='code32init_end')
        self.assertTrue(failed)
        self.assertIn('Missing ROM layout symbols: code32init_end', report)
        self.assertFalse(exists)

    def test_invalid_layout_boundaries_rejected(self):
        for initend in (0xd0000, 0x100001):
            with self.subTest(initend=initend):
                failed, report, exists, _ = self.run_check(
                    131008, initend=initend)
                self.assertTrue(failed)
                self.assertIn('Invalid ROM layout boundaries', report)
                self.assertFalse(exists)

    def test_negative_rom_capacity_rejected(self):
        failed, report, exists, _ = self.run_check(131008, rom_kib=-128)
        self.assertTrue(failed)
        self.assertIn('ROM size must be a nonnegative integer', report)
        self.assertFalse(exists)

    def test_128k_limit_plus_64_is_rejected(self):
        failed, report, exists, image = self.run_check(131136)
        self.assertTrue(failed)
        self.assertIn("ROM doesn't fit (131136 > 131072)", report)
        self.assertIn('64 bytes over', report)
        self.assertFalse(exists)
        self.assertIsNone(image)

    def test_128k_limit_plus_160_is_rejected(self):
        failed, report, exists, image = self.run_check(131232)
        self.assertTrue(failed)
        self.assertIn("ROM doesn't fit (131232 > 131072)", report)
        self.assertIn('160 bytes over', report)
        self.assertFalse(exists)
        self.assertIsNone(image)

    def test_mismatched_image_is_not_misreported_as_overfill(self):
        failed, report, exists, _ = self.run_check(
            131232, linked_size=131072)
        self.assertTrue(failed)
        self.assertIn('Unknown extra data', report)
        self.assertNotIn("ROM doesn't fit", report)
        self.assertFalse(exists)

    def test_auto_rom_size_selects_256k_for_overflow(self):
        failed, report, exists, image = self.run_check(131232, rom_kib=0)
        self.assertFalse(failed)
        self.assertTrue(exists)
        self.assertEqual(len(image), 256 * 1024)
        self.assertIn('of 256KiB rom', report)


if __name__ == '__main__':
    unittest.main()
