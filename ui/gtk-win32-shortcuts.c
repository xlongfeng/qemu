/*
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "qemu/osdep.h"
#include "gtk-win32-shortcuts.h"

bool gd_win32_shortcut_filter(MSG *msg, bool key_down, bool focused,
                              unsigned int modifiers)
{
    if (!focused) {
        return false;
    }

    if (msg->message == WM_SYSCHAR) {
        return key_down;
    }

    if (msg->message == WM_SYSKEYDOWN &&
        (key_down ||
         ((msg->lParam & (1u << 29)) &&
          (modifiers == GD_WIN32_MOD_LALT ||
           modifiers == GD_WIN32_MOD_RALT ||
           modifiers == (GD_WIN32_MOD_RALT | GD_WIN32_MOD_CTRL))))) {
        msg->message = WM_KEYDOWN;
    } else if (msg->message == WM_SYSKEYUP && key_down) {
        msg->message = WM_KEYUP;
    }
    return false;
}
