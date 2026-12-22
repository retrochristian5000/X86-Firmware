#ifndef __OUTPUT_H
#define __OUTPUT_H

#include "config.h" // CONFIG_DEBUG_LEVEL
#include "types.h" // u32

// output.c
void debug_banner(void);
void panic(const char *fmt, ...)
    __attribute__ ((format (printf, 1, 2))) __noreturn;
void printf(const char *fmt, ...)
    __attribute__ ((format (printf, 1, 2)));
// Returns the number of characters stored, excluding the terminator.
int snprintf(char *str, size_t size, const char *fmt, ...)
    __attribute__ ((format (printf, 3, 4)));
char * znprintf(size_t size, const char *fmt, ...)
    __attribute__ ((format (printf, 2, 3)));
void __dprintf(const char *fmt, ...)
    __attribute__ ((format (printf, 1, 2)));
struct bregs;
void __debug_enter(struct bregs *regs, const char *fname);
void __debug_isr(const char *fname);
void __debug_stub(struct bregs *regs, int lineno, const char *fname);
void __warn_invalid(struct bregs *regs, int lineno, const char *fname);
void __warn_unimplemented(struct bregs *regs, int lineno, const char *fname);
void __warn_internalerror(int lineno, const char *fname);
void __warn_noalloc(int lineno, const char *fname);
void __warn_timeout(int lineno, const char *fname);
void __set_invalid(struct bregs *regs, int lineno, const char *fname);
void __set_unimplemented(struct bregs *regs, int lineno, const char *fname);
void __set_code_invalid(struct bregs *regs, u32 linecode, const char *fname);
void __set_code_unimplemented(struct bregs *regs, u32 linecode
                              , const char *fname);
// Dumps at most len bytes, including a partial final little-endian word.
void hexdump(const void *d, int len);

#define dprintf(lvl, fmt, args...) do {                         \
        if (CONFIG_DEBUG_LEVEL && (lvl) <= CONFIG_DEBUG_LEVEL)  \
            __dprintf((fmt) , ##args );                         \
    } while (0)
// Severity labels are part of the same debug transport as dprintf.
#define warn_printf(fmt, args...) dprintf(1, "WARNING: " fmt, ##args)
#define error_printf(fmt, args...) dprintf(1, "ERROR: " fmt, ##args)

static inline int
debug_trace_level_enabled(int lvl)
{
    return lvl && lvl <= CONFIG_DEBUG_LEVEL;
}

#define debug_enter(regs, lvl) do {                             \
        if (CONFIG_DEBUG_LEVEL >= DEBUG_trace                   \
            && debug_trace_level_enabled(lvl))                 \
            __debug_enter((regs), __func__);                     \
    } while (0)
#define debug_isr(lvl) do {                                     \
        if (CONFIG_DEBUG_LEVEL >= DEBUG_trace                   \
            && debug_trace_level_enabled(lvl))                 \
            __debug_isr(__func__);                               \
    } while (0)
#define debug_stub(regs) do {                                   \
        if (CONFIG_DEBUG_LEVEL >= DEBUG_trace)                  \
            __debug_stub((regs), __LINE__, __func__);            \
    } while (0)
#define warn_invalid(regs)                      \
    __warn_invalid((regs), __LINE__, __func__)
#define warn_unimplemented(regs)                        \
    __warn_unimplemented((regs), __LINE__, __func__)
#define warn_internalerror()                    \
    __warn_internalerror(__LINE__, __func__)
#define warn_noalloc()                          \
    __warn_noalloc(__LINE__, __func__)
#define warn_timeout()                          \
    __warn_timeout(__LINE__, __func__)
#define set_invalid(regs)                       \
    __set_invalid((regs), __LINE__, __func__)
#define set_code_invalid(regs, code)                                    \
    __set_code_invalid((regs), ((u32)__LINE__ << 8) | (u8)(code), __func__)
#define set_unimplemented(regs)                         \
    __set_unimplemented((regs), __LINE__, __func__)
#define set_code_unimplemented(regs, code)                              \
    __set_code_unimplemented((regs), ((u32)__LINE__ << 8) | (u8)(code), __func__)

#endif // output.h
