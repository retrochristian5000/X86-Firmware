#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise CPU-profile selection and incremental rebuilds without a ROM."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CPUProfileTests(unittest.TestCase):
    def test_byte_swap_matches_cpu_profile(self):
        make = shutil.which("gmake") or shutil.which("make")
        objdump = shutil.which("objdump")
        if not make or not objdump:
            self.skipTest("GNU make and objdump required")
        checked = 0
        with tempfile.TemporaryDirectory(prefix="seabios-isa-") as tmp:
            work = Path(tmp)
            shutil.copyfile(ROOT / "scripts/cpu-profile.mk",
                            work / "cpu-profile.mk")
            (work / "Makefile").write_text(
                "config-only=y\ninclude cpu-profile.mk\n"
                'flags: ; @printf "%s\\n" "$(BIOS_CPU_CFLAGS)"\n')
            sample = work / "probe.c"
            sample.write_text(
                '#include "byteorder.h"\n'
                'u32 probe(u32 x) { return swab32(x); }\n'
                'u64 probe64(u64 x) { return swab64(x); }\n')
            for name in ("gcc", "clang"):
                cc = shutil.which(name)
                if not cc:
                    continue
                for cpu in ("i386", "i486", "i586", "i686"):
                    flags = subprocess.check_output(
                        [make, "--no-print-directory", "flags",
                         "BIOS_CPU=" + cpu], cwd=work, text=True).split()
                    for mode in ("-m16", "-m32"):
                        with self.subTest(cc=name, cpu=cpu, mode=mode):
                            obj = work / "probe.o"
                            result = subprocess.run(
                                [cc, mode, *flags, "-Os", "-ffreestanding",
                                 "-fno-pie", "-I" + str(ROOT / "src"),
                                 "-c", str(sample), "-o", str(obj)],
                                capture_output=True)
                            if result.returncode:
                                continue
                            header = subprocess.check_output(
                                [objdump, "-f", str(obj)], text=True)
                            if "elf32-i386" not in header:
                                continue
                            asm = subprocess.check_output(
                                [objdump, "-d", "-mi8086" if mode == "-m16"
                                 else "-mi386", str(obj)], text=True)
                            if cpu == "i386":
                                self.assertNotIn("bswap", asm)
                                self.assertIn("xchg", asm)
                            else:
                                self.assertIn("bswap", asm)
                            checked += 1
        if not checked:
            self.skipTest("no usable x86 ELF compiler")

    def test_independent_tuning_preserves_isa(self):
        make = shutil.which("gmake") or shutil.which("make")
        cc = shutil.which("gcc")
        objdump = shutil.which("objdump")
        if not all((make, cc, objdump)):
            self.skipTest("GNU firmware tools required")
        with tempfile.TemporaryDirectory(prefix="seabios-tune-") as tmp:
            work = Path(tmp)
            shutil.copyfile(ROOT / "scripts/cpu-profile.mk", work / "cpu-profile.mk")
            (work / "Makefile").write_text(
                "config-only=y\ninclude cpu-profile.mk\n"
                'flags: ; @printf "%s\\n" "$(BIOS_CPU_CFLAGS)"\n')
            sample = work / "probe.c"
            sample.write_text('#include "byteorder.h"\n'
                              'u32 probe(u32 x) { return swab32(x); }\n')
            def flags(cpu, tune):
                return subprocess.check_output(
                    [make, "--no-print-directory", "flags",
                     "BIOS_CPU=" + cpu, "BIOS_TUNE=" + tune],
                    cwd=work, text=True).split()
            for tune in ("i486", "pentium", "k6-2"):
                with self.subTest(tune=tune):
                    args = flags("i386", tune)
                    self.assertIn("-march=i386", args)
                    self.assertEqual([f for f in args if f.startswith("-mtune=")],
                                     ["-mtune=" + tune])
                    self.assertNotIn("-DBIOS_CPU_HAS_BSWAP=1", args)
                    for mode in ("-m16", "-m32"):
                        obj = work / "probe.o"
                        subprocess.run([cc, mode, *args, "-Os", "-ffreestanding",
                                        "-fno-pie", "-I" + str(ROOT / "src"),
                                        "-c", str(sample), "-o", str(obj)], check=True)
                        asm = subprocess.check_output(
                            [objdump, "-d", "-mi8086" if mode == "-m16" else "-mi386",
                             str(obj)], text=True)
                        self.assertNotIn("bswap", asm)
                        self.assertIn("xchg", asm)
            self.assertEqual(flags("pentium", "k6-2").count("-mtune=k6-2"), 1)
            self.assertNotIn("-mtune=pentium", flags("pentium", "k6-2"))
            for tune in ("unrecognized", "i486 pentium", "%"):
                result = subprocess.run([make, "flags", "BIOS_TUNE=" + tune],
                                        cwd=work, capture_output=True)
                self.assertNotEqual(result.returncode, 0)

    def test_unwind_flags_on_x86_elf_objects(self):
        source = (ROOT / "Makefile").read_text(encoding="utf-8")
        flags = next(line.split(":=", 1)[1].split()
                     for line in source.splitlines()
                     if line.startswith("BIOS_UNWIND_CFLAGS :="))
        self.assertEqual(flags, ["-fno-unwind-tables",
                                 "-fno-asynchronous-unwind-tables"])
        self.assertIn("$(BIOS_UNWIND_CFLAGS)", source)
        objdump = shutil.which("objdump")
        objcopy = shutil.which("objcopy")
        compilers = [cc for name in ("gcc", "clang")
                     if (cc := shutil.which(name))]
        if not objdump or not objcopy or not compilers:
            self.skipTest("x86 ELF compiler and binutils required")
        checked = 0
        with tempfile.TemporaryDirectory(prefix="seabios-unwind-") as tmp:
            work = Path(tmp)
            sample = work / "probe.c"
            sample.write_text(
                "extern unsigned peer(unsigned);\n"
                "unsigned probe(unsigned x) { return peer(x + 3) + 7; }\n",
                encoding="utf-8")
            for cc in compilers:
                for mode in ("-m16", "-m32"):
                    with self.subTest(cc=cc, mode=mode):
                        command = [cc, mode, "-march=i386", "-Os", "-g0",
                                   "-ffreestanding", "-fno-pie",
                                   "-fno-stack-protector", "-Werror",
                                   "-c", str(sample)]
                        enabled = work / "enabled.o"
                        disabled = work / "disabled.o"
                        result = subprocess.run(
                            command + ["-fasynchronous-unwind-tables",
                                       "-o", str(enabled)],
                            capture_output=True)
                        if result.returncode != 0:
                            continue
                        header = subprocess.run(
                            [objdump, "-f", str(enabled)],
                            capture_output=True, text=True)
                        if header.returncode or "elf32-i386" not in header.stdout:
                            continue
                        subprocess.run(command + flags + ["-o", str(disabled)],
                                       check=True, capture_output=True)
                        before = subprocess.check_output(
                            [objdump, "-h", str(enabled)], text=True)
                        after = subprocess.check_output(
                            [objdump, "-h", str(disabled)], text=True)
                        self.assertIn(".eh_frame", before)
                        self.assertNotIn(".eh_frame", after)
                        for obj in (enabled, disabled):
                            subprocess.run(
                                [objcopy, "-j", ".text", "-O", "binary",
                                 str(obj), str(obj.with_suffix(".bin"))],
                                check=True, capture_output=True)
                        self.assertEqual(enabled.with_suffix(".bin").read_bytes(),
                                         disabled.with_suffix(".bin").read_bytes())
                        checked += 1
        if not checked:
            self.skipTest("no usable x86 ELF compiler")

    def test_debug_info_default_and_opt_in(self):
        make = shutil.which("gmake") or shutil.which("make")
        if not make:
            self.skipTest("GNU make required")
        source = (ROOT / "Makefile").read_text(encoding="utf-8")
        start = source.index("BIOS_DEBUG_INFO ?=")
        end = source.index("# Default compiler flags", start)
        with tempfile.TemporaryDirectory(prefix="seabios-debug-") as tmp:
            work = Path(tmp)
            (work / "Makefile").write_text(
                source[start:end] +
                'flags: ; @printf "%s\\n" "$(BIOS_DEBUG_CFLAGS)"\n',
                encoding="utf-8")
            command = [make, "--no-print-directory", "flags"]
            env = dict(os.environ)
            env.pop("BIOS_DEBUG_INFO", None)
            env.pop("MAKEFLAGS", None)
            self.assertEqual(subprocess.check_output(
                command, cwd=work, env=env, text=True).strip(), "-g0")
            for value, flag in (("0", "-g0"), ("1", "-g")):
                self.assertEqual(subprocess.check_output(
                    command + ["BIOS_DEBUG_INFO=" + value], cwd=work,
                    env=env, text=True).strip(), flag)
            self.assertNotEqual(subprocess.run(
                command + ["BIOS_DEBUG_INFO=2"], cwd=work, env=env,
                capture_output=True).returncode, 0)
        self.assertIn("-MD $(BIOS_DEBUG_CFLAGS)", source)
        self.assertIn("CFLAGS16=$(CFLAGS16)", source)
        self.assertIn("CFLAGS32SEG=$(CFLAGS32SEG)", source)
        self.assertIn("CFLAGS32FLAT=$(CFLAGS32FLAT)", source)

    def test_config_only_skips_guest_compiler_probes(self):
        make = shutil.which("gmake") or shutil.which("make")
        if not make:
            self.skipTest("GNU make required")
        with tempfile.TemporaryDirectory(prefix="seabios-config-") as tmp:
            work = Path(tmp)
            log = work / "compiler-called"
            compiler = work / "compiler"
            compiler.write_text(
                '#!/bin/sh\n'
                'touch "$WHP_TEST_COMPILER_LOG"\n'
                'exit 1\n', encoding="utf-8")
            compiler.chmod(0o755)
            # Exercise the actual flag setup without running recursive Kconfig.
            source = (ROOT / "Makefile").read_text(encoding="utf-8")
            (work / "scripts").mkdir()
            shutil.copyfile(ROOT / "scripts/cpu-profile.mk",
                            work / "scripts/cpu-profile.mk")
            (work / "Makefile").write_text(
                source.split("# Run with", 1)[0] +
                "\noldnoconfig: ; @:\n", encoding="utf-8")
            env = dict(os.environ, WHP_TEST_COMPILER_LOG=str(log))
            result = subprocess.run(
                [make, "-n", "oldnoconfig", "CC=" + str(compiler)],
                cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(log.exists(), "configuration probed guest CC")

    def test_profile_stamp(self):
        make = shutil.which("gmake") or shutil.which("make")
        cc = shutil.which("gcc") or shutil.which("clang")
        if not make or not cc:
            self.skipTest("GNU make and an x86-capable compiler are required")

        # Test the real recipe, not an independently maintained copy.
        source = (ROOT / "Makefile").read_text(encoding="utf-8")
        start = source.index("profile-quote =")
        end = source.index("\n$(OUT)%.s:", start)
        with tempfile.TemporaryDirectory(prefix="seabios-cpu-") as tmp:
            work = Path(tmp)
            shutil.copyfile(ROOT / "scripts/cpu-profile.mk",
                            work / "cpu-profile.mk")
            (work / "Makefile").write_text(
                "OUT=out/\nQ=@\nconfig-only=n\n"
                "CFLAGS16=-m16\nCFLAGS32SEG=-m32\n"
                "CFLAGS32FLAT=-m32\nCFLAGSWHOLE=\n"
                "CPPFLAGS=-P -MT $@\nLD32BIT_FLAG=-melf_i386\n"
                "LD_NOEXECSTACK=-z noexecstack\nEXTRAVERSION=\nPYTHON=python3\n"
                "BIOS_IRQ_ASM=gas\nNASM=nasm\nNASMFLAGS=\n"
                "OBJCOPY=objcopy\nOBJDUMP=objdump\nSTRIP=strip\nVGA_SECTION_ASFLAGS=\n"
                "include cpu-profile.mk\n"
                "all: $(OUT)sample.o\n.PHONY: all FORCE\n"
                + source[start:end] +
                "\n$(OUT)sample.o: $(OUT)bios-cpu.profile sample.c\n"
                "\t$(CC) -m32 $(BIOS_CPU_CFLAGS) -Os -ffreestanding "
                "-Werror -c sample.c -o $@\n"
                "\t@echo built >> log\n", encoding="utf-8")
            (work / "sample.c").write_text(
                "unsigned probe(unsigned x) { return x + 1; }\n",
                encoding="utf-8")

            def build(cpu, compiler=cc, *flags):
                return subprocess.run(
                    [make, "--warn-undefined-variables", "BIOS_CPU=" + cpu,
                     "CC=" + compiler, *flags],
                    cwd=work, capture_output=True, text=True)

            for cpu, count in (
                ("i386", 1), ("i386", 1),
                ("pentium", 2), ("pentium", 2),
                ("pentium-mmx", 3), ("pentium-mmx", 3),
                ("i386", 4),
            ):
                result = build(cpu)
                self.assertEqual(result.returncode, 0,
                                 result.stdout + result.stderr)
                self.assertEqual(len((work / "log").read_text().splitlines()),
                                 count)
                stamp = (work / "out/bios-cpu.profile").read_text()
                self.assertNotIn("undefined variable", result.stderr)
                self.assertEqual(stamp.splitlines()[0], "BIOS_CPU=" + cpu)
                self.assertEqual(sorted(p.name for p in (work / "out").iterdir()),
                                 ["bios-cpu.profile", "sample.o"])
                self.assertIn("-march=" + cpu, stamp)
                if cpu != "i386":
                    for flag in ("-mno-mmx", "-mno-sse", "-mno-sse2"):
                        self.assertIn(flag, stamp)
            profile = work / "out/bios-cpu.profile"
            os.utime(profile, ns=(1_000_000_000, 1_000_000_000))
            result = build("i386")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(profile.stat().st_mtime_ns, 1_000_000_000)
            self.assertEqual(len((work / "log").read_text().splitlines()), 4)

            result = build("i386", cc, "CFLAGS32FLAT=-m32 -Oz")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("undefined variable", result.stderr)
            self.assertEqual(len((work / "log").read_text().splitlines()), 5)
            self.assertIn("CFLAGS32FLAT=-m32 -Oz",
                          (work / "out/bios-cpu.profile").read_text())
            for count, cpu in enumerate(("k6", "k6-2", "k6-3", "athlon",
                                         "c3", "c3-2"), 6):
                for _ in range(2):
                    result = build(cpu)
                    self.assertEqual(result.returncode, 0,
                                     result.stdout + result.stderr)
                    self.assertEqual(len((work / "log").read_text().splitlines()),
                                     count)
                    stamp = profile.read_text()
                    self.assertIn("BIOS_CPU=" + cpu, stamp)
                    self.assertIn("-march=" + cpu, stamp)
                    for flag in ("-mno-mmx", "-mno-sse", "-mno-sse2",
                                 "-mno-3dnow", "-mno-3dnowa"):
                        self.assertIn(flag, stamp)
            # A changed metadata or linker flag must invalidate existing objects.
            count = len((work / "log").read_text().splitlines())
            for setting in ("CFLAGS16=-m16 -g0 -fno-unwind-tables",
                            "CPPFLAGS=-P -DNEW_LAYOUT",
                            "LD_NOEXECSTACK=-z execstack",
                            "SEABIOS_CLANG_SIZE_OPT=Oz"):
                for repeat in range(2):
                    result = build("i386", cc, setting)
                    self.assertEqual(result.returncode, 0,
                                     result.stdout + result.stderr)
                    if repeat == 0:
                        count += 1
                    self.assertEqual(len((work / "log").read_text().splitlines()),
                                     count)
            for cpu in ("i486", "i586", "i686"):
                result = build(cpu)
                self.assertEqual(result.returncode, 0,
                                 result.stdout + result.stderr)
                self.assertIn("-march=" + cpu, profile.read_text())
                self.assertIn("-DBIOS_CPU_HAS_BSWAP=1", profile.read_text())
            before = len((work / "log").read_text().splitlines())
            for tune, increment in (("i486", 1), ("i486", 1), ("k6-2", 2)):
                result = build("i386", cc, "BIOS_TUNE=" + tune)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(len((work / "log").read_text().splitlines()),
                                 before + increment)
                self.assertIn("BIOS_TUNE=" + tune, profile.read_text())
            self.assertNotEqual(build("i786").returncode, 0)
            self.assertNotEqual(build("pentium-mmx", "false").returncode, 0)


if __name__ == "__main__":
    unittest.main()
