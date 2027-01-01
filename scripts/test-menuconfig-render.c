/* Exercise actual curses cell attributes and input, not terminal escape bytes. */
#include "dialog.h"
#include <assert.h>
#include <stdio.h>
#include <locale.h>

/* Capture cells, attributes and cursor, rather than escape-sequence timing.
 * With one curses provider these snapshots must match across compilers. */
static void snapshot(const char *name)
{
	const char *path = getenv("WHP_RENDER_SNAPSHOT");
	int y, x, cy, cx, rows, cols;
	FILE *out;

	if (!path)
		return;
	out = fopen(path, "a");
	assert(out);
	getmaxyx(curscr, rows, cols);
	getyx(curscr, cy, cx);
	fprintf(out, "%s %d %d %d %d\n", name, rows, cols, cy, cx);
	for (y = 0; y < rows; y++) {
		for (x = 0; x < cols; x++)
			fprintf(out, "%llx ", (unsigned long long)mvwinch(curscr, y, x));
		fputc('\n', out);
	}
	if (cy >= 0 && cy < rows && cx >= 0 && cx < cols)
		assert(wmove(curscr, cy, cx) == OK);
	assert(fclose(out) == 0);
}

int main(int argc, char **argv)
{
	int rows, cols;
	WINDOW *win, *child;
	int i, scroll = 0;
	chtype before, after;
	char empty[] = "";
	int keys[] = { 0 };
	const char *theme = argc > 1 ? argv[1] : "unknown-theme";
	const char *palette = argc > 3 ? argv[3] : "normal";
	bool mono = !strcmp(theme, "mono") || !strcmp(palette, "fallback");
	bool no_bold = !strcmp(palette, "no-bold");
	const char *mode = argc > 2 ? argv[2] : "native";
	bool ascii = !strcmp(mode, "ascii");

	assert(setlocale(LC_ALL, "") != NULL);
	assert(init_dialog("SeaBIOS menuconfig regression") == 0);
	if (!mono) {
		struct dialog_color *roles[] = {
			&dlg.screen, &dlg.shadow, &dlg.dialog, &dlg.title, &dlg.border,
			&dlg.button_active, &dlg.button_inactive, &dlg.button_key_active,
			&dlg.button_key_inactive, &dlg.button_label_active,
			&dlg.button_label_inactive, &dlg.inputbox, &dlg.inputbox_border,
			&dlg.searchbox, &dlg.searchbox_title, &dlg.searchbox_border,
			&dlg.position_indicator, &dlg.menubox, &dlg.menubox_border,
			&dlg.item, &dlg.item_selected, &dlg.tag, &dlg.tag_selected,
			&dlg.tag_key, &dlg.tag_key_selected, &dlg.check,
			&dlg.check_selected, &dlg.uarrow, &dlg.darrow,
		};
		size_t j, k;

		for (j = 0; j < sizeof(roles) / sizeof(roles[0]); j++) {
			short fg, bg, pair = PAIR_NUMBER(roles[j]->atr);

			assert(pair > 0 && pair < COLOR_PAIRS);
			assert(pair_content(pair, &fg, &bg) == OK);
			assert(fg == roles[j]->fg && bg == roles[j]->bg);
			assert(fg != bg); /* Visible even when bold is just a font. */
			if (no_bold)
				assert(!(roles[j]->atr & A_BOLD));
			for (k = 0; k < j; k++)
				if (roles[k]->fg == fg && roles[k]->bg == bg)
					assert(pair == PAIR_NUMBER(roles[k]->atr));
		}
		if (!strcmp(theme, "blackbg"))
			assert(dlg.title.bg == COLOR_BLACK);
		else if (!strcmp(theme, "classic"))
			assert(dlg.title.fg == COLOR_BLACK && dlg.title.bg == COLOR_WHITE);
		else
			assert(dlg.title.fg == COLOR_BLUE && dlg.title.bg == COLOR_WHITE);
		assert(PAIR_NUMBER(dlg.item_selected.atr) != PAIR_NUMBER(dlg.item.atr));
	} else {
		assert(PAIR_NUMBER(dlg.title.atr) == 0);
		assert(PAIR_NUMBER(dlg.item_selected.atr) == 0);
		assert(dlg.item_selected.atr != dlg.item.atr);
	}

	/* A partial or aliased frame uses a coherent ASCII shape set. */
	if (ascii) {
		assert(glyphs.ulcorner == '+' && glyphs.llcorner == '+');
		assert(glyphs.urcorner == '+' && glyphs.lrcorner == '+');
		assert(glyphs.vline == '|' && glyphs.ltee == '+');
		assert(glyphs.rtee == '+' && glyphs.uarrow == '^');
		assert(glyphs.darrow == 'v' && glyphs.rarrow == '>');
	}
	assert(glyphs.hline == (ascii ? '-' : ACS_HLINE));
	win = newwin(6, 14, 1, 1);
	assert(win);
	attr_clear(win, dlg.dialog.atr);
	draw_box(win, 0, 0, 5, 12, dlg.dialog.atr, dlg.border.atr);
	assert(dialog_refresh(win, NULL, NULL) == OK);
	assert((mvwinch(curscr, 1, 1) & (A_CHARTEXT | A_ALTCHARSET)) ==
	       glyphs.ulcorner);
	assert((mvwinch(curscr, 1, 2) & (A_CHARTEXT | A_ALTCHARSET)) ==
	       glyphs.hline);
	assert((mvwinch(curscr, 2, 1) & (A_CHARTEXT | A_ALTCHARSET)) ==
	       glyphs.vline);
	/* All four edges use the border pair, not the body's foreground. */
	assert(PAIR_NUMBER(mvwinch(curscr, 1, 12)) == PAIR_NUMBER(dlg.border.atr));
	assert(PAIR_NUMBER(mvwinch(curscr, 5, 2)) == PAIR_NUMBER(dlg.border.atr));
	assert(PAIR_NUMBER(mvwinch(curscr, 2, 12)) == PAIR_NUMBER(dlg.border.atr));
	snapshot("frame");
	delwin(win);

	/* Draw all the way to the lower-right cell even when scrolling is
	 * enabled. Character-at-a-time output used to scroll the whole box. */
	win = newwin(5, 12, 0, 0);
	assert(win && scrollok(win, TRUE) == OK);
	draw_box(win, 0, 0, 5, 12, dlg.dialog.atr, dlg.border.atr);
	assert((mvwinch(win, 0, 0) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.ulcorner);
	assert((mvwinch(win, 0, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.urcorner);
	assert((mvwinch(win, 4, 0) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.llcorner);
	assert((mvwinch(win, 4, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.lrcorner);
	assert((mvwinch(win, 2, 5) & A_CHARTEXT) == ' ');
	/* Even a divider ending at the window edge must preserve the
	 * bottom row and its corners with scrolling enabled. */
	draw_divider(win, 2, 0, 12, dlg.border.atr);
	assert((mvwinch(win, 2, 0) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.ltee);
	assert((mvwinch(win, 2, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.rtee);
	assert((mvwinch(win, 2, 6) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.hline);
	assert((mvwinch(win, 4, 0) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.llcorner);
	assert((mvwinch(win, 4, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.lrcorner);

	/* Overlarge arrow positions must be clamped between corners.
	 * When a direction becomes unavailable, erase all four marker cells. */
	draw_scroll_markers(win, 0, 0, 3, 12, 100, 10, 1);
	assert((mvwinch(win, 0, 7) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.uarrow);
	assert((mvwinch(win, 0, 8) & A_CHARTEXT) == '(');
	assert((mvwinch(win, 0, 10) & A_CHARTEXT) == ')');
	assert((mvwinch(win, 4, 7) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.darrow);
	assert((mvwinch(win, 0, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.urcorner);
	assert((mvwinch(win, 4, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.lrcorner);
	draw_scroll_markers(win, 0, 0, 3, 12, 100, 3, 0);
	for (i = 7; i <= 10; i++) {
		assert((mvwinch(win, 0, i) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.hline);
		assert((mvwinch(win, 4, i) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.hline);
	}
	/* Invalid frame bounds cannot paint unrelated cells. */
	draw_scroll_markers(win, -1, 0, 3, 12, 7, 10, 1);
	assert((mvwinch(win, 0, 7) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.hline);

	/* A requested rectangle stretching beyond the window is clipped. */
	draw_box(win, 3, 9, 10, 10, dlg.dialog.atr, dlg.border.atr);
	assert((mvwinch(win, 3, 9) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.ulcorner);
	assert((mvwinch(win, 4, 11) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.lrcorner);
	assert((mvwinch(win, 0, 0) & (A_CHARTEXT | A_ALTCHARSET)) == glyphs.ulcorner);
	delwin(win);

	win = newwin(5, 12, 0, 0);
	assert(win);
	attr_clear(win, dlg.dialog.atr);
	getmaxyx(win, rows, cols);
	after = mvwinch(win, rows - 1, cols - 1);
	assert((after & A_CHARTEXT) == ' ');
	assert(PAIR_NUMBER(after) == PAIR_NUMBER(dlg.dialog.atr));
	/* Setting a background must not leak bold/reverse into future text. */
	attr_clear(win, dlg.item_selected.atr | A_BOLD | A_REVERSE);
	wattrset(win, dlg.item.atr);
	assert(mvwaddch(win, 0, 0, 'x') == OK);
	assert(!(mvwinch(win, 0, 0) & (A_BOLD | A_REVERSE)));
	attr_clear(win, dlg.dialog.atr);
	/* The shadow overlaps a line glyph at the bottom edge. */
	assert(mvwaddch(win, 3, 10, glyphs.hline) == OK);
	before = mvwinch(win, 3, 10);
	draw_shadow(win, 1, 3, 2, 8);
	after = mvwinch(win, 3, 10);
	assert((before & (A_CHARTEXT | A_ALTCHARSET)) ==
	       (after & (A_CHARTEXT | A_ALTCHARSET)));
	if (mono)
		assert(before == after);
	else
		assert(PAIR_NUMBER(after) == PAIR_NUMBER(dlg.shadow.atr));
	delwin(win);

	/* Exercise mixed-width text with both wide and legacy narrow curses.
	 * The provider probe determines whether non-ASCII uses native cells
	 * or the safe single-cell replacement. */
	if (MB_CUR_MAX > 1) {
		const char *wide = "\xe7\x95\x8c"; /* U+754C */
		const char *mixed = "A\xe7\x95\x8c" "B";
		const char *accent = "e\xcc\x81";
		int wide_cells = dialog_text_width(wide, strlen(wide));
		int accent_cells = dialog_text_width(accent, strlen(accent));

		assert(wide_cells == 1 || wide_cells == 2);
		if (getenv("WHP_TEST_REQUIRE_WIDE"))
			assert(wide_cells == 2 && accent_cells == 1);
		if (getenv("MENUCONFIG_TEXT") && !strcmp(getenv("MENUCONFIG_TEXT"), "ascii"))
			assert(wide_cells == 1 && accent_cells == 2);
		assert(dialog_text_next(wide, strlen(wide)) == 3);
		assert(dialog_text_cluster(accent, strlen(accent)) ==
		       (accent_cells == 1 ? 3 : 1));
		assert(dialog_text_width(mixed, strlen(mixed)) == wide_cells + 2);
		assert(dialog_text_width("\t", 1) == 1);
		assert(dialog_text_width("\xff", 1) == 1);
		win = newwin(4, 12, 0, 0);
		assert(win);
		assert(mvwaddch(win, 0, 4, '|') == OK);
		wmove(win, 0, 0);
		assert(dialog_text_put(win, mixed, strlen(mixed), 0, 2) ==
		       (wide_cells == 2 ? 1 : 2));
		assert(getcurx(win) == (wide_cells == 2 ? 1 : 2));
		assert((mvwinch(win, 0, 4) & A_CHARTEXT) == '|');
		wmove(win, 1, 0);
		assert(dialog_text_put(win, mixed, strlen(mixed), 2, 4) ==
		       wide_cells);
		if (wide_cells == 2)
			assert((mvwinch(win, 1, 0) & A_CHARTEXT) == ' ');
		wmove(win, 2, 0);
		assert(dialog_text_put(win, accent, strlen(accent), 0, 2) == accent_cells);
		assert(getcurx(win) == accent_cells);
		wmove(win, 3, 0);
		assert(dialog_text_put(win, "A\tB", 3, 0, 4) == 3);
		assert(getcurx(win) == 3);
		/* A one-column prompt cannot render a wide character intact.
		 * It must still advance to the next byte and keep later text. */
		if (wide_cells == 2) {
			assert(werase(win) == OK);
			print_autowrap(win, "\xe7\x95\x8c" "Z", 3, 0, 1, 2);
			assert((mvwinch(win, 0, 1) & A_CHARTEXT) == '?');
			assert((mvwinch(win, 1, 1) & A_CHARTEXT) == 'Z');
		}
		/* A long label must not cut a UTF-8 sequence at byte 199. */
		item_reset();
		item_make("%0198d%s", 0, wide);
		item_add_str(" Tail");
		assert(strlen(item_str()) == 206);
		assert(!strcmp(item_str() + 198, "\xe7\x95\x8c" " Tail"));
		assert(first_alpha(wide, "") == strlen(wide));
		assert(first_alpha("[]", "") == 2);
		assert(first_alpha("\xe7\x95\x8c" "Z", "") == 3);
		item_reset();

		delwin(win);
		assert(ungetch('\n') == OK);
		assert(ungetch(8) == OK);
		assert(ungetch(KEY_LEFT) == OK);
		assert(dialog_inputbox("Input", "Example", 10, 50, mixed) == 0);
		assert(!strcmp(dialog_input_result, "AB"));
	}

	/* Compare the composed physical screen, not just the shared window
	 * buffers: child-only writes must survive a simultaneous frame update. */
	win = newwin(7, 20, 2, 2);
	assert(win);
	child = subwin(win, 3, 12, 4, 5);
	assert(child);
	attr_clear(win, dlg.dialog.atr);
	attr_clear(child, dlg.menubox.atr);
	assert(mvwaddch(win, 0, 0, 'F') == OK);
	assert(mvwaddstr(child, 0, 0, "old") == OK);
	assert(dialog_refresh(win, child, child) == OK);
	assert((mvwinch(curscr, 2, 2) & A_CHARTEXT) == 'F');
	assert((mvwinch(curscr, 4, 5) & A_CHARTEXT) == 'o');
	assert(mvwaddch(win, 0, 0, 'G') == OK);
	assert(mvwaddstr(child, 0, 0, "new") == OK);
	assert(dialog_refresh(win, child, child) == OK);
	assert((mvwinch(curscr, 2, 2) & A_CHARTEXT) == 'G');
	assert((mvwinch(curscr, 4, 5) & A_CHARTEXT) == 'n');
	snapshot("composition");
	delwin(child);
	delwin(win);

	/* Replacing a large dialog with a smaller one must restore the
	 * uncovered background, even if no new background drawing occurred. */
	assert(mvwaddch(stdscr, 11, 12, 'B') == OK);
	win = newwin(8, 20, 7, 8);
	assert(win);
	assert(mvwaddch(win, 4, 4, 'X') == OK);
	assert(dialog_refresh(win, NULL, win) == OK);
	assert((mvwinch(curscr, 11, 12) & A_CHARTEXT) == 'X');
	delwin(win);
	win = newwin(3, 8, 7, 8);
	assert(win);
	assert(dialog_refresh(win, NULL, win) == OK);
	assert((mvwinch(curscr, 11, 12) & A_CHARTEXT) == 'B');
	delwin(win);

	/* The same input byte position and button focus survive recreation. */
	assert(ungetch('\n') == OK);
	assert(ungetch('X') == OK);
	assert(ungetch(KEY_RESIZE) == OK);
	assert(ungetch(KEY_LEFT) == OK);
	assert(dialog_inputbox("Input", "Example", 10, 50, "ABC") == 0);
	assert(!strcmp(dialog_input_result, "ABXC"));
	snapshot("input");
	assert(ungetch('\n') == OK);
	assert(ungetch(KEY_RESIZE) == OK);
	assert(ungetch(TAB) == OK);
	assert(dialog_yesno("Confirm", "First line\nSecond line", 6, 60) == 1);
	/* 100x30 test screen: centered 60x6 dialog, second line at (14,23),
	 * No button at (16,53) remains selected after the redraw. */
	assert((mvwinch(curscr, 14, 23) & A_CHARTEXT) == 'S');
	assert((mvwinch(curscr, 16, 53) & (A_COLOR | A_REVERSE)) ==
	       (dlg.button_active.atr & (A_COLOR | A_REVERSE)));
	snapshot("yesno");

	/* A help window resize restores the actual page length, not the
	 * taller frame's height. */
	{
		char help[] = "00\n01\n02\n03\n04\n05\n06\n07\n08\n09\n10\n11\n";
		int vscroll = 5, hscroll = 0;

		assert(ungetch('\n') == OK);
		assert(ungetch(KEY_RESIZE) == OK);
		assert(dialog_textbox("Help", help, 8, 40, keys, &vscroll, &hscroll,
				      NULL, NULL) == '\n');
		assert(vscroll == 5);
	}

	/* Scrolling past the old 2048-byte line buffer must reveal the
	 * actual text, not a truncated line or a partial UTF-8 character. */
	{
		char help[MAX_LEN + 24];
		int vscroll = 0, hscroll = MAX_LEN + 2;

		memset(help, 'x', MAX_LEN + 2);
		strcpy(help + MAX_LEN + 2, "TAIL\n");
		assert(ungetch('\n') == OK);
		assert(dialog_textbox("Help", help, 8, 40, keys, &vscroll, &hscroll,
				      NULL, NULL) == '\n');
		assert(hscroll == MAX_LEN + 2);
		/* 30x100 screen, dialog at (11,30), text at (12,32). */
		assert((mvwinch(curscr, 12, 32) & A_CHARTEXT) == 'T');
		snapshot("help");
	}

	/* Page down, resize notification and Return must preserve the
	 * absolute selection and its rendered row. */
	item_reset();
	for (i = 0; i < 32; i++)
		item_make("Entry %02d", i);
	assert(ungetch('\n') == OK);
	assert(ungetch(KEY_RESIZE) == OK);
	assert(ungetch(KEY_NPAGE) == OK);
	dialog_clear();
	assert(dialog_menu("Menu", "Choose", NULL, &scroll) == 0);
	assert(item_activate_selected() && item_n() == 16);
	assert(scroll == 16);
	assert((mvwinch(curscr, 8, 14) & A_CHARTEXT) == 'E');
	assert(PAIR_NUMBER(mvwinch(curscr, 8, 15)) ==
	       PAIR_NUMBER(dlg.item_selected.atr));
	snapshot("menu");
	item_reset();

	/* Scroll a choice list well past its visible rows. */
	for (i = 0; i < 12; i++)
		item_make("Choice %02d", i);
	assert(ungetch('\n') == OK);
	for (i = 0; i < 7; i++)
		assert(ungetch(KEY_DOWN) == OK);
	dialog_clear();
	assert(dialog_checklist("Choice", "Choose", 15, 65, 6) == 0);
	assert(item_activate_selected() && item_n() == 7);
	snapshot("checklist");
	item_reset();

	/* ESC lookahead must neither flush queued typing nor swallow resize.
	 * Keypad decoding remains active, and a signal never enters curses
	 * from its handler. */
	win = newwin(4, 20, 0, 0);
	assert(win && keypad(win, TRUE) == OK);
#ifdef PDCURSES
	assert(ungetch(ALT_ESC) == OK);
	assert(dialog_getch(win) == KEY_ESC);
#endif
	assert(ungetch('b') == OK);
	assert(ungetch('a') == OK);
	assert(on_key_esc(win) == -1);
	assert(dialog_getch(win) == 'a');
	assert(dialog_getch(win) == 'b');
	assert(ungetch(KEY_RESIZE) == OK);
	assert(on_key_esc(win) == -1);
	assert(dialog_getch(win) == KEY_RESIZE);
	assert(ungetch('x') == OK);
	assert(ungetch(KEY_ESC) == OK);
	assert(on_key_esc(win) == KEY_ESC);
	assert(dialog_getch(win) == 'x');
	dialog_interrupted = 1;
	assert(dialog_getch(win) == KEY_ESC);
	assert(on_key_esc(win) == KEY_ESC);
	dialog_interrupted = 0;
	delwin(win);

	/* Terminal control-H backspace, then submit with Return. */
	assert(ungetch('\r') == OK);
	assert(ungetch(8) == OK);
	assert(ungetch('B') == OK);
	assert(dialog_inputbox("Input", "Example", 10, 50, "A") == 0);
	assert(!strcmp(dialog_input_result, "A"));

	/* Empty help must not divide by zero. */
	assert(ungetch('\n') == OK);
	assert(dialog_textbox("Help", empty, 8, 40, keys, NULL, NULL,
			      NULL, NULL) == '\n');
	/* A fixed-width dialog no longer attempts newwin at negative x. */
	assert(dialog_inputbox("Input", "Example", 10, 1000, "") ==
	       -ERRDISPLAYTOOSMALL);
	end_dialog();
	end_dialog(); /* idempotent final teardown */
	puts("menuconfig rendering checks passed");
	return 0;
}
