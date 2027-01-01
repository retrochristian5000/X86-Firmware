/*
 *  util.c
 *
 *  ORIGINAL AUTHOR: Savio Lam (lam836@cs.cuhk.hk)
 *  MODIFIED FOR LINUX KERNEL CONFIG BY: William Roadcap (roadcap@cfw.com)
 *
 *  This program is free software; you can redistribute it and/or
 *  modify it under the terms of the GNU General Public License
 *  as published by the Free Software Foundation; either version 2
 *  of the License, or (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program; if not, write to the Free Software
 *  Foundation, Inc., 675 Mass Ave, Cambridge, MA 02139, USA.
 */

#ifndef _XOPEN_SOURCE
#define _XOPEN_SOURCE 700
#endif
#include <stdarg.h>
#include <limits.h>
#include <errno.h>
#include <poll.h>
#include <termios.h>
#include <wchar.h>
#include <locale.h>

#include "dialog.h"

volatile sig_atomic_t dialog_interrupted;
bool dialog_input_lost;
static SCREEN *dialog_screen;
#ifdef PDCURSES
static struct termios original_tty;
static bool original_tty_valid;
#endif

struct dialog_info dlg;
struct dialog_glyphs glyphs;
static bool color_enabled;

/* terminfo's no_color_video bits: bold (5), alternate charset (8).
 * They describe the terminal, not whether curses exports the macros. */
#define NCV_BOLD (1 << 5)
#define NCV_ALTCHARSET (1 << 8)

static bool color_forbids(int capability)
{
#ifdef PDCURSES
	/* PDCursesMod implements these terminfo calls as error stubs. Its VT
	 * port owns color and video attributes; do not interpret stub data. */
	(void)capability;
	return false;
#else
	int ncv = tigetnum("ncv");

	return ncv >= 0 && (ncv & capability);
#endif
}

/* Curses supplies cell/terminal mappings, not physical fonts. Some terminals
 * report no alternate character set, or only a partial acsc table. Do not
 * emit an unmapped DEC graphics letter (for example q in place of a line).
 * The user can also request ASCII when the actual terminal font or remote
 * terminal disagrees with an otherwise valid terminfo description. */
#ifndef PDCURSES
static const char *terminal_string(const char *name)
{
	char *value = tigetstr(name);

	return value && value != (char *)-1 && *value ? value : NULL;
}

/* A mapping must occur exactly once and designate a printable cell.
 * Distinct line primitives must not alias the same terminal character. */
static int terminal_glyph_target(const char *mapping, char code)
{
	const unsigned char *p = (const unsigned char *)mapping;
	int target = -1;

	for (; p && p[0] && p[1]; p += 2) {
		if (p[0] != (unsigned char)code)
			continue;
		if (target >= 0 || p[1] < 0x20 || p[1] == 0x7f)
			return -1;
		target = p[1];
	}
	return target;
}

static bool terminal_frame_valid(const char *mapping)
{
	const char codes[] = "lmkjqxtu";
	bool seen[UCHAR_MAX + 1] = { false };
	size_t i;

	if (!mapping || strlen(mapping) % 2)
		return false;
	for (i = 0; codes[i]; i++) {
		int target = terminal_glyph_target(mapping, codes[i]);

		if (target < 0 || seen[target])
			return false;
		seen[target] = true;
	}
	return true;
}

static chtype terminal_glyph(const char *mapping, bool alternate,
			     char code, chtype native, chtype fallback)
{
	int target;
	const char *p;

	if (!native || !alternate)
		return fallback;
	target = terminal_glyph_target(mapping, code);
	if (target < 0)
		return fallback;
	/* An arrow must not be advertised as another drawing primitive. */
	for (p = mapping; p && p[0] && p[1]; p += 2)
		if (p[0] != code && (unsigned char)p[1] == target)
			return fallback;
	return native;
}

#endif

static void glyph_setup(void)
{
#ifdef PDCURSES
	/* The VT port has its own ACS encoding, not DEC terminfo pairs.
	 * Without a reliable terminal mapping use portable single cells. */
#define GLYPH(field, name, code, fallback) glyphs.field = fallback
#else
	const char *mode = getenv("MENUCONFIG_GLYPHS");
	const char *map = terminal_string("acsc");
	bool alternate = terminal_string("smacs") && terminal_string("rmacs");

	if ((mode && strcmp(mode, "ascii") == 0) ||
	    (color_enabled && color_forbids(NCV_ALTCHARSET)))
		map = NULL;

#define GLYPH(field, name, code, fallback) \
	glyphs.field = terminal_glyph(map, alternate, code, ACS_##name, fallback)
#endif
#ifndef PDCURSES
	/* Connected edges and junctions must use one coherent shape set.
	 * A half-native box can produce disconnected corners on a terminal. */
	const char *arrow_map = map;
	if (!terminal_frame_valid(map))
		map = NULL;
#endif
	GLYPH(ulcorner, ULCORNER, 'l', '+');
	GLYPH(llcorner, LLCORNER, 'm', '+');
	GLYPH(urcorner, URCORNER, 'k', '+');
	GLYPH(lrcorner, LRCORNER, 'j', '+');
	GLYPH(hline, HLINE, 'q', '-');
	GLYPH(vline, VLINE, 'x', '|');
	GLYPH(ltee, LTEE, 't', '+');
	GLYPH(rtee, RTEE, 'u', '+');
#ifndef PDCURSES
	/* Missing compile-time ACS definitions can also yield mixed frames. */
	if (glyphs.ulcorner == '+' || glyphs.llcorner == '+' ||
	    glyphs.urcorner == '+' || glyphs.lrcorner == '+' ||
	    glyphs.hline == '-' || glyphs.vline == '|' ||
	    glyphs.ltee == '+' || glyphs.rtee == '+') {
		glyphs.ulcorner = glyphs.llcorner = '+';
		glyphs.urcorner = glyphs.lrcorner = '+';
		glyphs.hline = '-';
		glyphs.vline = '|';
		glyphs.ltee = glyphs.rtee = '+';
	}
	map = arrow_map;
#endif
	GLYPH(uarrow, UARROW, '-', '^');
	GLYPH(darrow, DARROW, '.', 'v');
	GLYPH(rarrow, RARROW, '+', '>');
#undef GLYPH
}

/* Work in terminal cells, never in UTF-8 bytes. Probe the actual curses
 * implementation since older narrow libraries may split multibyte text
 * even when the host locale supports it. Keep a readable single-cell
 * replacement on those libraries instead of spilling over the border. */
static bool unicode_display;

/* Measure the library's cursor advance in an unrefreshed window.
 * This is separate from libc's wcwidth and never probes the physical
 * terminal with interactive escape sequences. */
static int curses_cell_width(wchar_t ch)
{
	char sample[MB_LEN_MAX];
	mbstate_t state = { 0 };
	size_t n = wcrtomb(sample, ch, &state);
	WINDOW *probe;
	int width = -1;

	if (n == (size_t)-1)
		return -1;
	probe = newwin(1, 8, 0, 0);
	if (!probe)
		return -1;
	if (waddnstr(probe, sample, n) == OK)
		width = getcurx(probe);
	delwin(probe);
	return width;
}

static void text_setup(void)
{
	const char *mode = getenv("MENUCONFIG_TEXT");

	unicode_display = false;
	if (mode && !strcmp(mode, "ascii"))
		return;
	unicode_display = wcwidth(L'\u754c') == 2 &&
			  curses_cell_width(L'\u754c') == 2;
}

/* Return a complete character's byte length and rendered cell width.
 * Invalid bytes and control characters never reach curses as commands. */
static size_t text_cell(const char *s, size_t n, int *cells, bool *replace)
{
	mbstate_t state = { 0 };
	wchar_t wc;
	size_t bytes = mbrtowc(&wc, s, n, &state);
	int width;

	*replace = false;
	if (bytes == (size_t)-1 || bytes == (size_t)-2 || !bytes) {
		*replace = true;
		*cells = 1;
		return 1;
	}
	width = wcwidth(wc);
	if (width < 0 || (!unicode_display && wc > 127)) {
		*replace = true;
		width = 1;
	}
	*cells = width;
	return bytes;
}

size_t dialog_text_next(const char *s, size_t n)
{
	int cells;
	bool replace;

	return n ? text_cell(s, n, &cells, &replace) : 0;
}

/* Keep zero-cell combining marks attached to the base when switching
 * attributes for the first character of a button or checklist label. */
size_t dialog_text_cluster(const char *s, size_t n)
{
	size_t len = dialog_text_next(s, n);

	while (len < n && s[len]) {
		int cells;
		bool replace;
		size_t bytes = text_cell(s + len, n - len, &cells, &replace);

		if (cells)
			break;
		len += bytes;
	}
	return len;
}

int dialog_text_width(const char *s, size_t n)
{
	int total = 0, cells;
	bool replace;

	while (n && *s) {
		size_t bytes = text_cell(s, n, &cells, &replace);

		if (total > INT_MAX - cells)
			return INT_MAX;
		total += cells;
		s += bytes;
		n -= bytes;
	}
	return total;
}

/* Render a bounded horizontal slice. When a viewport starts in the second
 * cell of a double-width glyph, leave that cell blank, not a torn glyph. */
int dialog_text_put(WINDOW *win, const char *s, size_t n, int skip, int cols)
{
	int written = 0, cells;
	bool replace, base = false;

	while (n && *s && (cols > 0 || base)) {
		size_t bytes = text_cell(s, n, &cells, &replace);

		if (skip > 0) {
			if (cells > skip) {
				int gap = MIN(cols, cells - skip);

				while (gap-- > 0) {
					waddch(win, ' ');
					written++;
					cols--;
				}
			}
			skip -= MIN(skip, cells);
		} else if (cells <= cols) {
			if (cells || base) {
				if (replace)
					waddch(win, *s == '\t' ? ' ' : '?');
				else
					waddnstr(win, s, bytes);
			}
			if (cells)
				base = true;
			written += cells;
			cols -= cells;
		} else
			break;
		s += bytes;
		n -= bytes;
	}
	return written;
}

static void set_mono_theme(void)
{
	chtype supported = termattrs();
#ifdef PDCURSES
	/* The VT backend implements reverse video even though termattrs()
	 * advertises only its optional extra attributes. Keep focus visible. */
	supported |= A_REVERSE;
#endif
	chtype highlight = supported & A_REVERSE ? A_REVERSE :
			    supported & A_STANDOUT ? A_STANDOUT :
			    supported & A_BOLD ? A_BOLD : A_NORMAL;
	chtype bold = supported & A_BOLD;
	chtype dim = supported & A_DIM;

	dlg.screen.atr = A_NORMAL;
	dlg.shadow.atr = A_NORMAL;
	dlg.dialog.atr = A_NORMAL;
	dlg.title.atr = bold;
	dlg.border.atr = A_NORMAL;
	dlg.button_active.atr = highlight;
	dlg.button_inactive.atr = dim;
	dlg.button_key_active.atr = highlight;
	dlg.button_key_inactive.atr = bold;
	dlg.button_label_active.atr = highlight;
	dlg.button_label_inactive.atr = A_NORMAL;
	dlg.inputbox.atr = A_NORMAL;
	dlg.inputbox_border.atr = A_NORMAL;
	dlg.searchbox.atr = A_NORMAL;
	dlg.searchbox_title.atr = bold;
	dlg.searchbox_border.atr = A_NORMAL;
	dlg.position_indicator.atr = bold;
	dlg.menubox.atr = A_NORMAL;
	dlg.menubox_border.atr = A_NORMAL;
	dlg.item.atr = A_NORMAL;
	dlg.item_selected.atr = highlight;
	dlg.tag.atr = bold;
	dlg.tag_selected.atr = highlight;
	dlg.tag_key.atr = bold;
	dlg.tag_key_selected.atr = highlight;
	dlg.check.atr = bold;
	dlg.check_selected.atr = highlight;
	dlg.uarrow.atr = bold;
	dlg.darrow.atr = bold;
}

#define DLG_COLOR(dialog, f, b, h) \
do {                               \
	dlg.dialog.fg = (f);       \
	dlg.dialog.bg = (b);       \
	dlg.dialog.hl = (h);       \
} while (0)

static void set_classic_theme(void)
{
	DLG_COLOR(screen,                 COLOR_CYAN,   COLOR_BLUE,   true);
	DLG_COLOR(shadow,                 COLOR_WHITE,  COLOR_BLACK,  false);
	DLG_COLOR(dialog,                 COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(title,                  COLOR_BLACK,  COLOR_WHITE,  true);
	DLG_COLOR(border,                 COLOR_BLUE,   COLOR_WHITE,  true);
	DLG_COLOR(button_active,          COLOR_WHITE,  COLOR_BLUE,   true);
	DLG_COLOR(button_inactive,        COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(button_key_active,      COLOR_WHITE,  COLOR_BLUE,   true);
	DLG_COLOR(button_key_inactive,    COLOR_BLUE,   COLOR_WHITE,  false);
	DLG_COLOR(button_label_active,    COLOR_YELLOW, COLOR_BLUE,   true);
	DLG_COLOR(button_label_inactive,  COLOR_BLACK,  COLOR_WHITE,  true);
	DLG_COLOR(inputbox,               COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(inputbox_border,        COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(searchbox,              COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(searchbox_title,        COLOR_BLACK,  COLOR_WHITE,  true);
	DLG_COLOR(searchbox_border,       COLOR_BLUE,   COLOR_WHITE,  true);
	DLG_COLOR(position_indicator,     COLOR_BLACK,  COLOR_WHITE,  true);
	DLG_COLOR(menubox,                COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(menubox_border,         COLOR_BLUE,   COLOR_WHITE,  true);
	DLG_COLOR(item,                   COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(item_selected,          COLOR_WHITE,  COLOR_BLUE,   true);
	DLG_COLOR(tag,                    COLOR_BLACK,  COLOR_WHITE,  true);
	DLG_COLOR(tag_selected,           COLOR_YELLOW, COLOR_BLUE,   true);
	DLG_COLOR(tag_key,                COLOR_BLUE,   COLOR_WHITE,  true);
	DLG_COLOR(tag_key_selected,       COLOR_YELLOW, COLOR_BLUE,   true);
	DLG_COLOR(check,                  COLOR_BLACK,  COLOR_WHITE,  false);
	DLG_COLOR(check_selected,         COLOR_WHITE,  COLOR_BLUE,   true);
	DLG_COLOR(uarrow,                 COLOR_BLUE,   COLOR_WHITE,  true);
	DLG_COLOR(darrow,                 COLOR_BLUE,   COLOR_WHITE,  true);
}

static void set_blackbg_theme(void)
{
	DLG_COLOR(screen,                 COLOR_CYAN,   COLOR_BLACK,  true);
	DLG_COLOR(shadow,                 COLOR_WHITE,  COLOR_BLACK,  false);
	DLG_COLOR(dialog,                 COLOR_WHITE,  COLOR_BLACK,  false);
	DLG_COLOR(title,                  COLOR_CYAN,   COLOR_BLACK,  false);
	DLG_COLOR(border,                 COLOR_CYAN,   COLOR_BLACK,  true);

	DLG_COLOR(button_active,          COLOR_YELLOW, COLOR_RED,    false);
	DLG_COLOR(button_inactive,        COLOR_YELLOW, COLOR_BLACK,  false);
	DLG_COLOR(button_key_active,      COLOR_YELLOW, COLOR_RED,    true);
	DLG_COLOR(button_key_inactive,    COLOR_CYAN,   COLOR_BLACK,  false);
	DLG_COLOR(button_label_active,    COLOR_WHITE,  COLOR_RED,    false);
	DLG_COLOR(button_label_inactive,  COLOR_WHITE,  COLOR_BLACK,  true);

	DLG_COLOR(inputbox,               COLOR_YELLOW, COLOR_BLACK,  false);
	DLG_COLOR(inputbox_border,        COLOR_CYAN,   COLOR_BLACK,  false);

	DLG_COLOR(searchbox,              COLOR_YELLOW, COLOR_BLACK,  false);
	DLG_COLOR(searchbox_title,        COLOR_YELLOW, COLOR_BLACK,  true);
	DLG_COLOR(searchbox_border,       COLOR_CYAN,   COLOR_BLACK,  true);

	DLG_COLOR(position_indicator,     COLOR_CYAN,   COLOR_BLACK,  false);

	DLG_COLOR(menubox,                COLOR_YELLOW, COLOR_BLACK,  false);
	DLG_COLOR(menubox_border,         COLOR_CYAN,   COLOR_BLACK,  true);

	DLG_COLOR(item,                   COLOR_WHITE,  COLOR_BLACK,  false);
	DLG_COLOR(item_selected,          COLOR_WHITE,  COLOR_RED,    false);

	DLG_COLOR(tag,                    COLOR_CYAN,   COLOR_BLACK,  false);
	DLG_COLOR(tag_selected,           COLOR_YELLOW, COLOR_RED,    true);
	DLG_COLOR(tag_key,                COLOR_CYAN,   COLOR_BLACK,  false);
	DLG_COLOR(tag_key_selected,       COLOR_YELLOW, COLOR_RED,    true);

	DLG_COLOR(check,                  COLOR_YELLOW, COLOR_BLACK,  false);
	DLG_COLOR(check_selected,         COLOR_YELLOW, COLOR_RED,    true);

	DLG_COLOR(uarrow,                 COLOR_CYAN,   COLOR_BLACK,  false);
	DLG_COLOR(darrow,                 COLOR_CYAN,   COLOR_BLACK,  false);
}

static void set_bluetitle_theme(void)
{
	set_classic_theme();
	DLG_COLOR(title,               COLOR_BLUE,   COLOR_WHITE, true);
	DLG_COLOR(button_key_active,   COLOR_YELLOW, COLOR_BLUE,  true);
	DLG_COLOR(button_label_active, COLOR_WHITE,  COLOR_BLUE,  true);
	DLG_COLOR(searchbox_title,     COLOR_BLUE,   COLOR_WHITE, true);
	DLG_COLOR(position_indicator,  COLOR_BLUE,   COLOR_WHITE, true);
	DLG_COLOR(tag,                 COLOR_BLUE,   COLOR_WHITE, true);
	DLG_COLOR(tag_key,             COLOR_BLUE,   COLOR_WHITE, true);

}

/*
 * Select color theme
 */
static int set_theme(const char *theme)
{
	int use_color = 1;
	if (theme && strcmp(theme, "classic") == 0)
		set_classic_theme();
	else if (theme && strcmp(theme, "blackbg") == 0)
		set_blackbg_theme();
	else if (theme && strcmp(theme, "mono") == 0)
		use_color = 0;
	else
		set_bluetitle_theme();

	return use_color;
}

static bool init_dialog_colors(void)
{
	struct dialog_color *colors[] = {
		&dlg.screen,
		&dlg.shadow,
		&dlg.dialog,
		&dlg.title,
		&dlg.border,
		&dlg.button_active,
		&dlg.button_inactive,
		&dlg.button_key_active,
		&dlg.button_key_inactive,
		&dlg.button_label_active,
		&dlg.button_label_inactive,
		&dlg.inputbox,
		&dlg.inputbox_border,
		&dlg.searchbox,
		&dlg.searchbox_title,
		&dlg.searchbox_border,
		&dlg.position_indicator,
		&dlg.menubox,
		&dlg.menubox_border,
		&dlg.item,
		&dlg.item_selected,
		&dlg.tag,
		&dlg.tag_selected,
		&dlg.tag_key,
		&dlg.tag_key_selected,
		&dlg.check,
		&dlg.check_selected,
		&dlg.uarrow,
		&dlg.darrow,
	};
	size_t i, j;
	short next = 1;
	chtype bold = termattrs() & A_BOLD;

	/* Pair zero is reserved. Reuse identical foreground/background pairs
	 * instead of exhausting a terminal's palette with duplicate roles.
	 * A_BOLD can mean a heavier font rather than a brighter palette entry;
	 * never rely on it for foreground/background contrast. */
	if (color_forbids(NCV_BOLD))
		bold = 0;
	if (COLORS < 8 || COLOR_PAIRS < 2)
		return false;
	for (i = 0; i < sizeof(colors) / sizeof(colors[0]); i++) {
		struct dialog_color *color = colors[i];
		short pair;

		for (j = 0; j < i; j++)
			if (colors[j]->fg == color->fg && colors[j]->bg == color->bg)
				break;
		if (j < i)
			pair = PAIR_NUMBER(colors[j]->atr);
		else {
			pair = next++;
			if (pair >= COLOR_PAIRS || PAIR_NUMBER(COLOR_PAIR(pair)) != pair ||
			    init_pair(pair, color->fg, color->bg) == ERR)
				return false;
		}
		color->atr = COLOR_PAIR(pair) | (color->hl ? bold : 0);
	}
	return true;
}

/*
 * Setup for color display
 */
static void color_setup(const char *theme)
{
	color_enabled = set_theme(theme) && has_colors() &&
		start_color() != ERR && init_dialog_colors();
	if (!color_enabled)
		set_mono_theme();
}

/* Clear the entire window with its intended background, without writing
 * through the lower-right cell (which may wrap or return ERR). */
void attr_clear(WINDOW *win, chtype attr)
{
	/* A background attribute is ORed into subsequently drawn cells. */
	wbkgdset(win, ' ' | (attr & A_COLOR));
	werase(win);
	wattrset(win, attr);
}

void dialog_clear(void)
{
	int lines, columns;

	lines = getmaxy(stdscr);
	columns = getmaxx(stdscr);

	attr_clear(stdscr, dlg.screen.atr);
	/* Display background title if it exists ... - SLH */
	if (dlg.backtitle != NULL && lines >= 2 && columns >= 10) {
		int i, len = 0, skip = 0;
		struct subtitle_list *pos;

		wattrset(stdscr, dlg.screen.atr);
		wmove(stdscr, 0, 1);
		dialog_text_put(stdscr, dlg.backtitle, strlen(dlg.backtitle), 0, columns - 2);

		for (pos = dlg.subtitles; pos != NULL; pos = pos->next) {
			/* 3 is for the arrow and spaces */
			len += dialog_text_width(pos->text, strlen(pos->text)) + 3;
		}

		wmove(stdscr, 1, 1);
		if (len > columns - 2) {
			const char *ellipsis = "[...] ";
			waddstr(stdscr, ellipsis);
			skip = len - (columns - 2 - strlen(ellipsis));
		}

		i = skip ? 7 : 1;
		for (pos = dlg.subtitles; pos && i < columns - 1; pos = pos->next) {
			int cells = dialog_text_width(pos->text, strlen(pos->text));

			if (!skip && i < columns - 1) {
				waddch(stdscr, glyphs.rarrow);
				i++;
			} else if (skip)
				skip--;
			if (!skip && i < columns - 1) {
				waddch(stdscr, ' ');
				i++;
			} else if (skip)
				skip--;
			if (skip < cells) {
				i += dialog_text_put(stdscr, pos->text, strlen(pos->text),
						     skip, columns - 1 - i);
				skip = 0;
			} else
				skip -= cells;
			if (!skip && i < columns - 1) {
				waddch(stdscr, ' ');
				i++;
			} else if (skip)
				skip--;
		}
		while (i++ < columns - 1)
			waddch(stdscr, glyphs.hline);
	}
}

/* Compose overlapping windows in a defined order. Subwindows share cells,
 * but curses implementations differ in how their dirty lines propagate.
 * Stage the background, frame and content before one physical update; put the cursor on
 * the input window rather than whichever window happened to draw last. */
int dialog_refresh(WINDOW *frame, WINDOW *content, WINDOW *focus)
{
	int y, x, cy, cx;

	/* The virtual screen can retain cells of a previously larger dialog.
	 * Recompose the background even when it did not itself change.
	 * doupdate still emits only the physical differences. */
	if (frame != stdscr &&
	    (touchwin(stdscr) == ERR || wnoutrefresh(stdscr) == ERR))
		return ERR;
	if (touchwin(frame) == ERR || wnoutrefresh(frame) == ERR)
		return ERR;
	if (content && (touchwin(content) == ERR ||
			wnoutrefresh(content) == ERR))
		return ERR;
	if (focus) {
		getbegyx(focus, y, x);
		getyx(focus, cy, cx);
		setsyx(y + cy, x + cx);
	}
	return doupdate();
}

/*
 * Do some initialization for dialog
 */
static int init_dialog_internal(const char *backtitle, bool require_size)
{
	int height, width;

	SCREEN *screen;

#ifdef PDCURSES
	PDC_VERSION version;
	PDC_get_version(&version);
	if (version.port != PDC_PORT_VT || version.csize != sizeof(chtype) ||
	    version.bsize != sizeof(bool) ||
#ifdef PDC_WIDE
	    !(version.flags & PDC_VFLAG_WIDE)
#else
	    (version.flags & PDC_VFLAG_WIDE)
#endif
	    ) {
		fputs("SeaBIOS menuconfig: use matched PDCursesMod VT headers and library.\n", stderr);
		return -1;
	}
	original_tty_valid = tcgetattr(STDIN_FILENO, &original_tty) == 0;
#endif
	screen = newterm(NULL, stdout, stdin);

	/* Unlike initscr(), newterm() lets the caller report missing terminfo. */
	if (!screen)
		return -1;
	set_term(screen);
	dialog_screen = screen;
	dialog_input_lost = false;
	dialog_interrupted = 0;


	getmaxyx(stdscr, height, width);
	if (require_size && (height < WINDOW_HEIGTH_MIN || width < WINDOW_WIDTH_MIN)) {
		endwin();
		delscreen(screen);
		dialog_screen = NULL;
		return -ERRDISPLAYTOOSMALL;
	}

	dlg.backtitle = backtitle;
	color_setup(getenv("MENUCONFIG_COLOR"));
	glyph_setup();
	text_setup();

	if (keypad(stdscr, TRUE) == ERR || cbreak() == ERR || noecho() == ERR) {
		endwin();
		delscreen(screen);
		dialog_screen = NULL;
		return -1;
	}
	dialog_clear();

	return 0;
}

int init_dialog(const char *backtitle)
{
	return init_dialog_internal(backtitle, true);
}

static const char *diagnostic_env(const char *name)
{
	const char *value = getenv(name);

	return value && *value ? value : "(unset)";
}

/* Report the active provider and locale without opening any Kconfig file.
 * Apple Terminal profiles can change encoding, ANSI colors, and ambiguous
 * character widths without exposing those choices to a child process.
 * Report what the library actually knows rather than guessing the profile. */
int dialog_diagnose(void)
{
	char version[128] = "unknown";
	int rows = 0, cols = 0, colors = -1, pairs = -1, ncv = -1;
	int active_colors = -1, active_pairs = -1;
	int u2500 = -1, u00b7 = -1, u754c = -1;
#ifndef PDCURSES
	int bce = -1, u8 = -2;
	bool acsc = false, smacs = false, rmacs = false;
#endif
	bool graphics = false, utf8 = false, color = false;
	int error = init_dialog_internal(NULL, false);

	if (!error) {
#if defined(NCURSES_VERSION) || defined(PDCURSES)
		snprintf(version, sizeof(version), "%s", curses_version());
#endif
		getmaxyx(stdscr, rows, cols);
#ifdef PDCURSES
		colors = COLORS;
		pairs = COLOR_PAIRS;
#else
		colors = tigetnum("colors");
		pairs = tigetnum("pairs");
		ncv = tigetnum("ncv");
		bce = tigetflag("bce");
		u8 = tigetnum("U8");
		acsc = terminal_frame_valid(terminal_string("acsc"));
		smacs = terminal_string("smacs") != NULL;
		rmacs = terminal_string("rmacs") != NULL;
#endif
		if (color_enabled) {
			active_colors = COLORS;
			active_pairs = COLOR_PAIRS;
		}
		u2500 = curses_cell_width(L'\u2500');
		u00b7 = curses_cell_width(L'\u00b7');
		u754c = curses_cell_width(L'\u754c');
		graphics = glyphs.hline != '-' || glyphs.vline != '|';
		utf8 = unicode_display;
		color = color_enabled;
		end_dialog();
	}
	printf("SeaBIOS menuconfig diagnostics\n");
#ifdef PDCURSES
	printf("Compile-time provider: PDCursesMod %d (chtype %zu bytes)\n",
	       PDC_BUILD, sizeof(chtype));
#elif defined(NCURSES_VERSION)
	printf("Compile-time provider: ncurses %s (chtype %zu bytes)\n",
	       NCURSES_VERSION, sizeof(chtype));
#else
	printf("Compile-time provider: curses (chtype %zu bytes)\n", sizeof(chtype));
#endif
	printf("Runtime provider: %s\n", version);
	printf("TERM: %s\n", diagnostic_env("TERM"));
	printf("TERM_PROGRAM: %s\n", diagnostic_env("TERM_PROGRAM"));
	printf("TERM_PROGRAM_VERSION: %s\n", diagnostic_env("TERM_PROGRAM_VERSION"));
	printf("NCURSES_NO_UTF8_ACS: %s\n", diagnostic_env("NCURSES_NO_UTF8_ACS"));
	printf("TERMINFO: %s\n", diagnostic_env("TERMINFO"));
	printf("TERMINFO_DIRS: %s\n", diagnostic_env("TERMINFO_DIRS"));
	printf("LC_CTYPE: %s\n", setlocale(LC_CTYPE, NULL));
	printf("Locale wcwidth: U+2500=%d U+00B7=%d U+754C=%d\n",
	       wcwidth(L'\u2500'), wcwidth(L'\u00b7'), wcwidth(L'\u754c'));
	if (error) {
		printf("Terminal initialization failed; check TERM and its database.\n");
		return 1;
	}
	printf("Terminal: %d rows x %d columns%s\n", rows, cols,
	       rows < WINDOW_HEIGTH_MIN || cols < WINDOW_WIDTH_MIN ?
	       " (too small for menuconfig)" : "");
	printf("Advertised colors: %d, pairs: %d, ncv: %d\n", colors, pairs, ncv);
	printf("Initialized colors: %d, pairs: %d (negative if color disabled)\n",
	       active_colors, active_pairs);
#ifndef PDCURSES
	printf("Terminfo ACS: frame=%s smacs=%s rmacs=%s; bce=%d U8=%d\n",
	       acsc ? "complete" : "incomplete", smacs ? "yes" : "no",
	       rmacs ? "yes" : "no", bce, u8);
#endif
	printf("Curses cell advance: U+2500=%d U+00B7=%d U+754C=%d\n",
	       u2500, u00b7, u754c);
	printf("Effective graphics: %s\n", graphics ? "terminal ACS" : "ASCII");
	printf("Effective text: %s\n", utf8 ? "multibyte" : "ASCII replacements");
	printf("Effective color: %s\n", color ? "enabled" : "monochrome");
#ifdef __APPLE__
	printf("Terminal profile color/font and ambiguous-width settings are not reported by curses.\n");
#endif
	return 0;
}

void set_dialog_backtitle(const char *backtitle)
{
	dlg.backtitle = backtitle;
}

void set_dialog_subtitles(struct subtitle_list *subtitles)
{
	dlg.subtitles = subtitles;
}

/*
 * End using dialog functions.
 */
void end_dialog(void)
{
	if (!dialog_screen)
		return;
	/* endwin restores the terminal mode and cursor itself. Refreshing
	 * the discarded menu first can block on terminal output or repaint
	 * a screen the user is trying to leave. */
#ifdef PDCURSES
	/* VT endwin() flushes input via select/fgetc, which never drains a
	 * hung-up descriptor. Restore the mode directly if it is still
	 * usable, then free the screen without entering that EOF loop. */
	if (dialog_input_lost) {
		if (original_tty_valid)
			tcsetattr(STDIN_FILENO, TCSANOW, &original_tty);
	} else
#endif
		endwin();
	delscreen(dialog_screen);
	dialog_screen = NULL;
}

/* Print the title of the dialog. Center the title and truncate
 * tile if wider than dialog (- 2 chars).
 **/
void print_title(WINDOW *dialog, const char *title, int width)
{
	if (title && width >= 5) {
		int tlen = MIN(width - 4, dialog_text_width(title, strlen(title)));
		int x = (width - tlen) / 2;

		wattrset(dialog, dlg.title.atr);
		mvwaddch(dialog, 0, x - 1, ' ');
		wmove(dialog, 0, x);
		dialog_text_put(dialog, title, strlen(title), 0, tlen);
		waddch(dialog, ' ');
	}
}

/*
 * Print a string of text in a window, automatically wrap around to the
 * next line if the string is too long to fit on one line. Newline
 * characters '\n' are properly processed. Long words are split only
 * at complete characters, and the prompt never writes through the frame.
 */
void print_autowrap(WINDOW * win, const char *prompt, int width, int y, int x, int bottom)
{
	int cur_x = x, cur_y = y;
	int right = width - x;
	const char *word = prompt;

	bottom = MIN(bottom, getmaxy(win) - 2);
	if (y > bottom || right <= x)
		return;

	if (!strchr(prompt, '\n') &&
	    dialog_text_width(prompt, strlen(prompt)) <= right - x) {
		int cells = dialog_text_width(prompt, strlen(prompt));

		wmove(win, y, (width - cells) / 2);
		dialog_text_put(win, prompt, strlen(prompt), 0, cells);
		return;
	}
	while (*word && cur_y <= bottom && right > x) {
		size_t n = strcspn(word, " \n");
		int cells = dialog_text_width(word, n);
		size_t consumed = 0;

		if (cells > right - cur_x && cur_x > x) {
			cur_y++;
			cur_x = x;
		}
		/* Wrap at byte boundaries of complete characters, not a cell
		 * offset. A horizontal viewport may clip a wide glyph, but a
		 * wrapped prompt must carry it intact onto the next row. */
		while (consumed < n && cur_y <= bottom) {
			size_t chunk = 0;
			int remaining = right - cur_x, used = 0;

			while (chunk < n - consumed) {
				int glyph_cells;
				bool replace;
				size_t bytes = text_cell(word + consumed + chunk,
					n - consumed - chunk, &glyph_cells, &replace);

				if (glyph_cells > remaining - used)
					break;
				used += glyph_cells;
				chunk += bytes;
			}
			if (!chunk && cur_x == x) {
				/* A one-cell viewport cannot hold a wide glyph. */
				int glyph_cells;
				bool replace;

				chunk = text_cell(word + consumed, n - consumed,
						  &glyph_cells, &replace);
				mvwaddch(win, cur_y, cur_x, '?');
				used = 1;
			} else if (chunk) {
				wmove(win, cur_y, cur_x);
				dialog_text_put(win, word + consumed, chunk, 0, used);
			}
			cur_x += used;
			consumed += chunk;
			if (consumed < n) {
				cur_y++;
				cur_x = x;
			}
		}
		word += n;
		if (*word == '\n') {
			cur_y++;
			cur_x = x;
			word++;
		} else if (*word == ' ') {
			if (cur_x < right)
				cur_x++;
			word++;
		}
	}
	wmove(win, MIN(cur_y, bottom), MIN(cur_x, right));
}

/*
 * Print a button
 */
void print_button(WINDOW * win, const char *label, int y, int x, int selected)
{
	int max_label = MIN(8, getmaxx(win) - x - 3);
	int temp, used = 0;
	size_t first;

	if (x < 0 || y < 0 || y >= getmaxy(win) || max_label < 0)
		return;
	temp = MIN(max_label, strspn(label, " "));

	wmove(win, y, x);
	wattrset(win, selected ? dlg.button_active.atr
		 : dlg.button_inactive.atr);
	waddch(win, '<');
	wattrset(win, selected ? dlg.button_label_active.atr
		 : dlg.button_label_inactive.atr);
	while (used < temp) {
		waddch(win, ' ');
		used++;
	}
	label += temp;
	first = dialog_text_cluster(label, strlen(label));
	wattrset(win, selected ? dlg.button_key_active.atr
		 : dlg.button_key_inactive.atr);
	if (first && dialog_text_width(label, first) <= max_label - used) {
		used += dialog_text_put(win, label, first, 0, max_label - used);
		label += first;
	}
	wattrset(win, selected ? dlg.button_label_active.atr
		 : dlg.button_label_inactive.atr);
	dialog_text_put(win, label, strlen(label), 0, max_label - used);
	wattrset(win, selected ? dlg.button_active.atr
		 : dlg.button_inactive.atr);
	waddch(win, '>');
	wmove(win, y, x + temp + 1);
}

/*
 * Draw a rectangular box with line drawing characters
 */
void
draw_box(WINDOW * win, int y, int x, int height, int width,
	 chtype box, chtype border)
{
	int i, rows, cols;

	getmaxyx(win, rows, cols);
	if (y < 0 || x < 0 || y >= rows || x >= cols)
		return;
	height = MIN(height, rows - y);
	width = MIN(width, cols - x);
	if (height < 2 || width < 2)
		return;

	/* Line primitives do not advance across the lower-right cell.
	 * waddch there can wrap or return ERR even after drawing it. */
	wattrset(win, 0);
	for (i = 1; i < height - 1; i++)
		if (width > 2)
			mvwhline(win, y + i, x + 1, box | ' ', width - 2);
	if (width > 2) {
		mvwhline(win, y, x + 1, border | glyphs.hline, width - 2);
		mvwhline(win, y + height - 1, x + 1,
			 border | glyphs.hline, width - 2);
	}
	if (height > 2) {
		mvwvline(win, y + 1, x, border | glyphs.vline, height - 2);
		mvwvline(win, y + 1, x + width - 1,
			 border | glyphs.vline, height - 2);
	}
	mvwhline(win, y, x, border | glyphs.ulcorner, 1);
	mvwhline(win, y, x + width - 1, border | glyphs.urcorner, 1);
	mvwhline(win, y + height - 1, x, border | glyphs.llcorner, 1);
	mvwhline(win, y + height - 1, x + width - 1,
		 border | glyphs.lrcorner, 1);
}

/* Draw a horizontal divider using the same junctions as its frame.
 * Never advance the cursor through the right-hand junction. */
void draw_divider(WINDOW *win, int y, int x, int width, chtype border)
{
	int rows, cols;

	getmaxyx(win, rows, cols);
	if (y < 0 || y >= rows || x < 0 || x >= cols)
		return;
	width = MIN(width, cols - x);
	if (width < 2)
		return;

	wattrset(win, 0);
	mvwhline(win, y, x, border | glyphs.ltee, 1);
	if (width > 2)
		mvwhline(win, y, x + 1, border | glyphs.hline, width - 2);
	mvwhline(win, y, x + width - 1, border | glyphs.rtee, 1);
}

static void draw_scroll_marker(WINDOW *win, int y, int x, bool visible,
			       chtype arrow, const char *label, chtype attr)
{
	int i;

	wattrset(win, 0);
	if (!visible) {
		mvwhline(win, y, x, dlg.menubox_border.atr | glyphs.hline, 4);
		return;
	}
	mvwhline(win, y, x, attr | arrow, 1);
	for (i = 0; i < 3; i++)
		mvwhline(win, y, x + i + 1, attr | (unsigned char)label[i], 1);
}

/* Marker positions are relative to the actual inner box. Clamp them to
 * the horizontal edge so neither the corners nor the outer frame can
 * be overwritten by a centered checklist or a resized window. */
void draw_scroll_markers(WINDOW *win, int y, int x, int height, int width,
			 int marker_x, int count, int scroll)
{
	int rows, cols, cy, cx;

	getmaxyx(win, rows, cols);
	if (height < 1 || width < 6 || y < 0 || x < 0 ||
	    y >= rows || x >= cols || height > rows - y - 2 ||
	    width > cols - x)
		return;
	getyx(win, cy, cx);
	marker_x = MAX(x + 1, MIN(marker_x, x + width - 5));
	draw_scroll_marker(win, y, marker_x, scroll > 0,
			   glyphs.uarrow, "(-)", dlg.uarrow.atr);
	draw_scroll_marker(win, y + height + 1, marker_x,
			   count > height && scroll < count - height,
			   glyphs.darrow, "(+)", dlg.darrow.atr);
	wmove(win, cy, cx);
}

/*
 * Draw shadows along the right and bottom edge to give a more 3D look
 * to the boxes
 */
static void shadow_span(WINDOW *win, int y, int left, int right)
{
	int x;
	chtype attr = dlg.shadow.atr;
	short pair = PAIR_NUMBER(attr);

	for (x = left; x < right; x++) {
		chtype cell = mvwinch(win, y, x);

		/* Preserve alternate-character-set state for line-drawing glyphs. */
		mvwchgat(win, y, x, 1, (attr & ~A_COLOR) |
			 (cell & A_ALTCHARSET), pair, NULL);
	}
}

void draw_shadow(WINDOW *win, int y, int x, int height, int width)
{
	int i, rows, cols, left, right;

	if (!color_enabled)
		return;
	getmaxyx(win, rows, cols);
	/* Change attributes in place instead of overwriting glyphs, and
	 * clip at the edge so drawing cannot wrap into the next line. */
	if (y + height < rows && y + height >= 0) {
		left = MAX(0, x + 2);
		right = MIN(cols, x + width + 2);
		if (right > left)
			shadow_span(win, y + height, left, right);
	}
	left = MAX(0, x + width);
	right = MIN(cols, x + width + 2);
	if (right > left)
		for (i = MAX(0, y + 1); i < MIN(rows, y + height + 1); i++)
			shadow_span(win, i, left, right);
}


/*
 *  Return the position of the first alphabetic character in a string.
 */
int first_alpha(const char *string, const char *exempt)
{
	int i, in_paren = 0, c;

	for (i = 0; string[i]; i++) {
		if ((unsigned char)string[i] >= 128)
			continue;
		c = tolower((unsigned char)string[i]);

		if (strchr("<[(", c))
			++in_paren;
		if (strchr(">])", c) && in_paren > 0)
			--in_paren;

		if ((!in_paren) && isalpha(c) && strchr(exempt, c) == 0)
			return i;
	}

	return i;
}

static bool terminal_available(int timeout)
{
	struct pollfd input = { .fd = STDIN_FILENO, .events = POLLIN };
	int ready = poll(&input, 1, timeout);

	if ((ready > 0 && (input.revents & (POLLHUP | POLLERR | POLLNVAL))) ||
	    (ready < 0 && errno != EINTR))
		dialog_input_lost = true;
	return !dialog_input_lost;
}

/* Let curses decode escape sequences in keypad mode. A single or double Escape
 * cancels a dialog, but another pending key (including KEY_RESIZE) is
 * pushed back exactly once, instead of disabling keypad and draining
 * unrelated keystrokes from the input queue. */
int on_key_esc(WINDOW *win)
{
	int key;

	if (dialog_interrupted || dialog_input_lost)
		return KEY_ESC;
#ifdef PDCURSES
	if (!terminal_available(0))
		return KEY_ESC;
#endif
	wtimeout(win, 0);
	key = wgetch(win);
	wtimeout(win, -1);
#ifdef PDCURSES
	/* VT decodes two ESC bytes as ALT_ESC, unlike ncurses. */
	if (key == ALT_ESC)
		key = KEY_ESC;
#endif
	if (dialog_interrupted || dialog_input_lost || key == KEY_ESC || key == ERR)
		return KEY_ESC;
	if (ungetch(key) == ERR) {
		dialog_input_lost = true;
		return KEY_ESC;
	}
	return -1;
}

/* Use a bounded blocking read to service signals even if one arrives
 * just before wgetch(). Normal keys wake it immediately. ERR may mean
 * a timeout or an interrupted read, not a key; check the terminal
 * descriptor before retrying so disconnect/EOF cannot spin forever. */
int dialog_getch(WINDOW *win)
{
	int key;

#ifdef PDCURSES
	/* Keep VT's decoder out of blocked reads: it interprets fgetc(EOF)
	 * as the start of a UTF-8 sequence. Poll the descriptor ourselves. */
	wtimeout(win, 0);
#else
	wtimeout(win, 250);
#endif
	while (!dialog_interrupted && !dialog_input_lost) {
		int error;

#ifdef PDCURSES
		if (!terminal_available(0))
			break;
#endif
		errno = 0;
		key = wgetch(win);
		error = errno;
		if (dialog_interrupted)
			break;
		if (key != ERR) {
			wtimeout(win, -1);
#ifdef PDCURSES
			if (key == ALT_ESC)
				return KEY_ESC;
#endif
			return key == KEY_ENTER || key == '\r' ? '\n' : key;
		}
		if (error && error != EINTR && error != EAGAIN && error != EWOULDBLOCK) {
			dialog_input_lost = true;
			break;
		}
#ifdef PDCURSES
		terminal_available(250);
#else
		terminal_available(0);
#endif
	}
	wtimeout(win, -1);
	return KEY_ESC;
}

/* A live resize may briefly leave too little room for a dialog. The
 * caller has already deleted its child windows; keep its logical state
 * and wait for enough space rather than treating a resize as Exit.
 * wgetch handles SIGWINCH in normal execution, never in our signal handler. */
bool dialog_resize_wait(int min_rows, int min_cols)
{
	static const char message[] = "Resize terminal to continue";
	int rows, cols;

	while (!dialog_interrupted && !dialog_input_lost) {
		getmaxyx(stdscr, rows, cols);
		clearok(stdscr, TRUE);
		if (rows >= min_rows && cols >= min_cols) {
			dialog_clear();
			return true;
		}

		attr_clear(stdscr, A_NORMAL);
		if (rows > 0 && cols > 1)
			mvwaddnstr(stdscr, 0, 0, message, cols - 1);
		dialog_refresh(stdscr, NULL, stdscr);
		/* Do not interpret incidental keystrokes on an invisible menu. */
		dialog_getch(stdscr);
	}
	return false;
}

struct dialog_list *item_cur;
struct dialog_list item_nil;
struct dialog_list *item_head;

void item_reset(void)
{
	struct dialog_list *p, *next;

	for (p = item_head; p; p = next) {
		next = p->next;
		free(p->node.str);
		free(p);
	}
	item_head = NULL;
	item_cur = &item_nil;
}

/* Do not truncate labels at a byte limit: that can split UTF-8 and
 * discard the prompt following a long string value. Clip only at paint time. */
static void item_vappend(const char *fmt, va_list ap)
{
	va_list copy;
	char *str = item_cur->node.str;
	size_t len = str ? strlen(str) : 0;
	int n;

	va_copy(copy, ap);
	n = vsnprintf(NULL, 0, fmt, copy);
	va_end(copy);
	if (n < 0)
		return;
	if ((size_t)n > (size_t)-1 - len - 1)
		abort();
	str = realloc(str, len + (size_t)n + 1);
	if (!str)
		abort();
	item_cur->node.str = str;
	vsnprintf(str + len, (size_t)n + 1, fmt, ap);
}

void item_make(const char *fmt, ...)
{
	va_list ap;
	struct dialog_list *p = calloc(1, sizeof(*p));

	if (!p)
		abort();
	if (item_head)
		item_cur->next = p;
	else
		item_head = p;
	item_cur = p;

	va_start(ap, fmt);
	item_vappend(fmt, ap);
	va_end(ap);
}

void item_add_str(const char *fmt, ...)
{
	va_list ap;

	va_start(ap, fmt);
	item_vappend(fmt, ap);
	va_end(ap);
}

void item_set_tag(char tag)
{
	item_cur->node.tag = tag;
}
void item_set_data(void *ptr)
{
	item_cur->node.data = ptr;
}

void item_set_selected(int val)
{
	item_cur->node.selected = val;
}

int item_activate_selected(void)
{
	item_foreach()
		if (item_is_selected())
			return 1;
	return 0;
}

void *item_data(void)
{
	return item_cur->node.data;
}

char item_tag(void)
{
	return item_cur->node.tag;
}

int item_count(void)
{
	int n = 0;
	struct dialog_list *p;

	for (p = item_head; p; p = p->next)
		n++;
	return n;
}

void item_set(int n)
{
	int i = 0;
	item_foreach()
		if (i++ == n)
			return;
}

int item_n(void)
{
	int n = 0;
	struct dialog_list *p;

	for (p = item_head; p; p = p->next) {
		if (p == item_cur)
			return n;
		n++;
	}
	return 0;
}

const char *item_str(void)
{
	return item_cur->node.str ? item_cur->node.str : "";
}

int item_is_selected(void)
{
	return (item_cur->node.selected != 0);
}

int item_is_tag(char tag)
{
	return (item_cur->node.tag == tag);
}
