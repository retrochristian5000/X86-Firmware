/* Exercise actual curses cell attributes and input, not terminal escape bytes. */
#include "dialog.h"
#include <assert.h>
#include <stdio.h>

int main(int argc, char **argv)
{
	int rows, cols;
	WINDOW *win;
	chtype before, after;
	char empty[] = "";
	int keys[] = { 0 };
	bool mono = argc > 1 && !strcmp(argv[1], "mono");

	assert(init_dialog("SeaBIOS menuconfig regression") == 0);
	assert(dlg.title.hl || mono);
	if (!mono) {
		short fg, bg;

		assert(PAIR_NUMBER(dlg.title.atr) > 0);
		assert(pair_content(PAIR_NUMBER(dlg.title.atr), &fg, &bg) == OK);
		assert(fg == COLOR_BLUE && bg == COLOR_WHITE);
	} else {
		assert(PAIR_NUMBER(dlg.title.atr) == 0);
	}

	win = newwin(5, 12, 0, 0);
	assert(win);
	attr_clear(win, dlg.dialog.atr);
	getmaxyx(win, rows, cols);
	after = mvwinch(win, rows - 1, cols - 1);
	assert((after & A_CHARTEXT) == ' ');
	assert(PAIR_NUMBER(after) == PAIR_NUMBER(dlg.dialog.atr));
	/* The shadow overlaps a line glyph at the bottom edge. */
	assert(mvwaddch(win, 3, 10, ACS_HLINE) == OK);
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
	end_dialog(saved_x, saved_y);
	puts("menuconfig rendering checks passed");
	return 0;
}
