/*
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef UI_GTK_WIN32_SHORTCUTS_H
#define UI_GTK_WIN32_SHORTCUTS_H

enum {
    GD_WIN32_MOD_LALT = 1 << 0,
    GD_WIN32_MOD_RALT = 1 << 1,
    GD_WIN32_MOD_CTRL = 1 << 2,
    GD_WIN32_MOD_WIN = 1 << 3,
};

/* The caller must restrict messages to the Space key or character. */
bool gd_win32_shortcut_filter(MSG *msg, bool key_down, bool focused,
                              unsigned int modifiers);

#endif
