# CPU code generation policy for SeaBIOS, independent of ROM layout.
# The generic default is intentionally unchanged.
BIOS_CPU ?= i386
# Optional scheduling preference: never changes the instruction-set baseline.
BIOS_TUNE ?=

ifeq ($(BIOS_CPU),i386)
BIOS_CPU_CFLAGS := -march=i386
else ifneq ($(filter $(BIOS_CPU),i486 i586 i686),)
BIOS_CPU_CFLAGS := -march=$(BIOS_CPU) -mtune=$(BIOS_CPU) -mno-mmx -mno-sse -mno-sse2
else ifeq ($(BIOS_CPU),pentium)
BIOS_CPU_CFLAGS := -march=pentium -mtune=pentium -mno-mmx -mno-sse -mno-sse2
else ifeq ($(BIOS_CPU),pentium-mmx)
BIOS_CPU_CFLAGS := -march=pentium-mmx -mtune=pentium-mmx -mno-mmx -mno-sse -mno-sse2
else ifneq ($(filter $(BIOS_CPU),k6 k6-2 k6-3 athlon c3 c3-2),)
BIOS_CPU_CFLAGS := -march=$(BIOS_CPU) -mtune=$(BIOS_CPU) -mno-mmx -mno-sse -mno-sse2 -mno-3dnow -mno-3dnowa
else
$(error Unsupported BIOS_CPU: use i386, i486, i586, i686, pentium, pentium-mmx, k6, k6-2, k6-3, athlon, c3 or c3-2)
endif

ifneq ($(strip $(BIOS_TUNE)),)
ifneq ($(words $(BIOS_TUNE)),1)
$(error BIOS_TUNE must name exactly one CPU)
endif
ifeq ($(filter i386 i486 i586 i686 pentium pentium-mmx pentiumpro k6 k6-2 k6-3 athlon c3 c3-2 generic,$(BIOS_TUNE)),)
$(error Unsupported BIOS_TUNE: $(BIOS_TUNE))
endif
BIOS_CPU_CFLAGS := $(filter-out -mtune=%,$(BIOS_CPU_CFLAGS)) -mtune=$(BIOS_TUNE)
endif

# Inline assembly must obey the selected ISA too. Only 486+ profiles may
# use the single-instruction byte swap.
ifneq ($(BIOS_CPU),i386)
BIOS_CPU_CFLAGS += -DBIOS_CPU_HAS_BSWAP=1
endif

# Keep compiler-generated code from implicitly using MMX/SSE/3DNow! state in BIOS
# interrupt services. Preserve the existing stack and calling conventions.
ifneq ($(config-only),y)
ifneq ($(BIOS_CPU):$(strip $(BIOS_TUNE)),i386:)
bios-cpu-probe := $(shell printf '%s\n' 'int bios_cpu_probe(int x) { return x + 1; }' | \
    $(CC) -m32 $(BIOS_CPU_CFLAGS) -ffreestanding -Os -Werror \
    -x c -c - -o /dev/null >/dev/null 2>&1 && printf '%s' yes)
ifneq ($(bios-cpu-probe),yes)
$(error Compiler cannot generate firmware code for BIOS_CPU=$(BIOS_CPU) BIOS_TUNE=$(BIOS_TUNE))
endif
endif
endif
