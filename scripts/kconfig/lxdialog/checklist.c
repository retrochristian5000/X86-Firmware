/*
 *  checklist.c -- implements the checklist box
 *
 *  ORIGINAL AUTHOR: Savio Lam (lam836@cs.cuhk.hk)
 *     Stuart Herbert - S.Herbert@sheffield.ac.uk: radiolist extension
 *     Alessandro Rubini - rubini@ipvvis.unipv.it: merged the two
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

#include "dialog.h"

static int list_width, check_x, item_x;

/*
 * Print list item
 */
static void print_item(WINDOW * win, int choice, int selected)
{
	const char *label = item_str();
	int len = list_width - item_x - 1;
	size_t bytes = strlen(label);
	size_t first = dialog_text_cluster(label, bytes);
	int used = 0;

	/* Clear 'residue' of last item */
	wattrset(win, dlg.menubox.atr);
	wmove(win, choice, 0);
	wclrtoeol(win);

	wmove(win, choice, check_x);
	wattrset(win, selected ? dlg.check_selected.atr
		 : dlg.check.atr);
	if (!item_is_tag(':'))
		wprintw(win, "(%c)", item_is_tag('X') ? 'X' : ' ');

	wattrset(win, selected ? dlg.tag_selected.atr : dlg.tag.atr);
	wmove(win, choice, item_x);
	if (first && dialog_text_width(label, first) <= len) {
		used = dialog_text_put(win, label, first, 0, len);
		label += first;
		bytes -= first;
	}
	wattrset(win, selected ? dlg.item_selected.atr : dlg.item.atr);
	dialog_text_put(win, label, bytes, 0, len - used);
	if (selected) {
		wmove(win, choice, check_x + 1);
	}
}

/*
 * Print the scroll indicators.
 */
static void print_arrows(WINDOW * win, int item_no, int scroll,
	     int y, int x, int height)
{
	wmove(win, y, x);

	if (scroll > 0) {
		wattrset(win, dlg.uarrow.atr);
		waddch(win, glyphs.uarrow);
		waddstr(win, "(-)");
	} else {
		wattrset(win, dlg.menubox_border.atr);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
	}

	y = y + height + 1;
	wmove(win, y, x);

	if ((height < item_no) && (scroll + height < item_no)) {
		wattrset(win, dlg.darrow.atr);
		waddch(win, glyphs.darrow);
		waddstr(win, "(+)");
	} else {
		wattrset(win, dlg.menubox_border.atr);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
		waddch(win, glyphs.hline);
	}
}

/*
 *  Display the termination buttons
 */
static void print_buttons(WINDOW * dialog, int height, int width, int selected)
{
	int x = width / 2 - 11;
	int y = height - 2;

	print_button(dialog, gettext("Select"), y, x, selected == 0);
	print_button(dialog, gettext(" Help "), y, x + 14, selected == 1);

	wmove(dialog, y, x + 1 + 14 * selected);
}

/*
 * Display a dialog box with a list of options that can be turned on or off
 * in the style of radiolist (only one option turned on at a time).
 */
int dialog_checklist(const char *title, const char *prompt, int height,
		     int width, int list_height)
{
	int i, x, y, box_x, box_y;
	int key = 0, button = 0, choice = 0, scroll = 0, max_choice;
	WINDOW *dialog, *list;

	/* which item to highlight */
	item_foreach() {
		if (item_is_tag('X'))
			choice = item_n();
		if (item_is_selected()) {
			choice = item_n();
			break;
		}
	}

do_resize:
	if (getmaxy(stdscr) < (height + CHECKLIST_HEIGTH_MIN))
		return -ERRDISPLAYTOOSMALL;
	if (getmaxx(stdscr) < (width + CHECKLIST_WIDTH_MIN))
		return -ERRDISPLAYTOOSMALL;

	if (height < 8 || width < 32 || list_height < 1 ||
	    list_height > height - 7 || !item_count())
		return -ERRDISPLAYTOOSMALL;
	max_choice = MIN(list_height, item_count());

	/* center dialog box on screen */
	x = (getmaxx(stdscr) - width) / 2;
	y = (getmaxy(stdscr) - height) / 2;

	draw_shadow(stdscr, y, x, height, width);

	dialog = newwin(height, width, y, x);
	if (!dialog)
		return -ERRDISPLAYTOOSMALL;
	keypad(dialog, TRUE);

	draw_box(dialog, 0, 0, height, width,
		 dlg.dialog.atr, dlg.border.atr);
	wattrset(dialog, dlg.border.atr);
	mvwaddch(dialog, height - 3, 0, glyphs.ltee);
	for (i = 0; i < width - 2; i++)
		waddch(dialog, glyphs.hline);
	waddch(dialog, glyphs.rtee);
	wattrset(dialog, dlg.dialog.atr);

	print_title(dialog, title, width);

	wattrset(dialog, dlg.dialog.atr);
	print_autowrap(dialog, prompt, width - 2, 1, 3, height - list_height - 6);

	list_width = width - 6;
	box_y = height - list_height - 5;
	box_x = (width - list_width) / 2 - 1;

	/* create new window for the list */
	list = derwin(dialog, list_height, list_width, box_y + 1, box_x + 1);
	if (!list) {
		delwin(dialog);
		return -ERRDISPLAYTOOSMALL;
	}

	wbkgdset(list, ' ' | (dlg.menubox.atr & A_COLOR));
	keypad(list, TRUE);

	/* draw a box around the list items */
	draw_box(dialog, box_y, box_x, list_height + 2, list_width + 2,
		 dlg.menubox.atr, dlg.menubox_border.atr);

	/* Find length of longest item in order to center checklist */
	check_x = 0;
	item_foreach()
		check_x = MAX(check_x, dialog_text_width(item_str(), strlen(item_str())) + 4);
	check_x = MIN(check_x, list_width);

	check_x = (list_width - check_x) / 2;
	item_x = check_x + 4;

	if (choice >= list_height) {
		scroll = choice - list_height + 1;
		choice -= scroll;
	}

	/* Print the list */
	for (i = 0; i < max_choice; i++) {
		item_set(scroll + i);
		print_item(list, i, i == choice);
	}

	print_arrows(dialog, item_count(), scroll,
		     box_y, box_x + check_x + 5, list_height);

	print_buttons(dialog, height, width, button);

	wmove(list, choice, check_x + 1);
	dialog_refresh(dialog, list, list);

	while (key != KEY_ESC) {
		key = dialog_getch(dialog);

		for (i = 0; i < max_choice; i++) {
			item_set(i + scroll);
			if (key >= 0 && key < 256 &&
			    toupper(key) == toupper((unsigned char)item_str()[0]))
				break;
		}

		if (i < max_choice || key == KEY_UP || key == KEY_DOWN ||
		    key == '+' || key == '-') {
			if (key == KEY_UP || key == '-') {
				if (!choice) {
					if (!scroll)
						continue;
					scroll--;
					for (i = 0; i < max_choice; i++) {
						item_set(scroll + i);
						print_item(list, i, i == choice);
					}
					wmove(list, choice, check_x + 1);
					print_arrows(dialog, item_count(),
						     scroll, box_y, box_x + check_x + 5, list_height);

					dialog_refresh(dialog, list, list);

					continue;	/* wait for another key press */
				} else
					i = choice - 1;
			} else if (key == KEY_DOWN || key == '+') {
				if (choice == max_choice - 1) {
					if (scroll + choice >= item_count() - 1)
						continue;
					scroll++;
					for (i = 0; i < max_choice; i++) {
						item_set(scroll + i);
						print_item(list, i, i == choice);
					}
					wmove(list, choice, check_x + 1);
					print_arrows(dialog, item_count(),
						     scroll, box_y, box_x + check_x + 5, list_height);

					dialog_refresh(dialog, list, list);

					continue;	/* wait for another key press */
				} else
					i = choice + 1;
			}
			if (i != choice) {
				/* De-highlight current item */
				item_set(scroll + choice);
				print_item(list, choice, FALSE);
				/* Highlight new item */
				choice = i;
				item_set(scroll + choice);
				print_item(list, choice, TRUE);
				dialog_refresh(dialog, list, list);
			}
			continue;	/* wait for another key press */
		}
		switch (key) {
		case 'H':
		case 'h':
		case '?':
			button = 1;
			/* fall-through */
		case 'S':
		case 's':
		case ' ':
		case '\n':
			item_foreach()
				item_set_selected(0);
			item_set(scroll + choice);
			item_set_selected(1);
			delwin(list);
			delwin(dialog);
			return button;
		case TAB:
		case KEY_LEFT:
		case KEY_RIGHT:
			button = ((key == KEY_LEFT ? --button : ++button) < 0)
			    ? 1 : (button > 1 ? 0 : button);

			print_buttons(dialog, height, width, button);
			dialog_refresh(dialog, list, dialog);
			break;
		case 'X':
		case 'x':
			key = KEY_ESC;
			break;
		case KEY_ESC:
			key = on_key_esc(dialog);
			break;
		case KEY_RESIZE:
			delwin(list);
			delwin(dialog);
			on_key_resize();
			goto do_resize;
		}

	}
	delwin(list);
	delwin(dialog);
	return key;		/* ESC pressed */
}
