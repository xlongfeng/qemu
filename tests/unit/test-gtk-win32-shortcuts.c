/*
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "qemu/osdep.h"
#include "../../ui/gtk-win32-shortcuts.h"

#define ALT_CONTEXT (1u << 29)

static void test_space(void)
{
    const unsigned int modifiers[] = {
        GD_WIN32_MOD_LALT,
        GD_WIN32_MOD_RALT,
        GD_WIN32_MOD_RALT | GD_WIN32_MOD_CTRL,
    };
    MSG msg = { 0 };

    for (size_t i = 0; i < G_N_ELEMENTS(modifiers); i++) {
        msg.message = WM_SYSKEYDOWN;
        msg.wParam = VK_SPACE;
        msg.lParam = ALT_CONTEXT;
        g_assert_false(gd_win32_shortcut_filter(&msg, false, true,
                                               modifiers[i]));
        g_assert_cmpuint(msg.message, ==, WM_KEYDOWN);

        msg.message = WM_SYSCHAR;
        msg.wParam = ' ';
        g_assert_true(gd_win32_shortcut_filter(&msg, true, true,
                                              modifiers[i]));

        msg.message = WM_SYSKEYUP;
        msg.wParam = VK_SPACE;
        msg.lParam = 0;
        g_assert_false(gd_win32_shortcut_filter(&msg, true, true, 0));
        g_assert_cmpuint(msg.message, ==, WM_KEYUP);
    }
}

static void test_exclusions(void)
{
    const unsigned int excluded[] = {
        0,
        GD_WIN32_MOD_LALT | GD_WIN32_MOD_RALT,
        GD_WIN32_MOD_LALT | GD_WIN32_MOD_CTRL,
        GD_WIN32_MOD_LALT | GD_WIN32_MOD_WIN,
        GD_WIN32_MOD_RALT | GD_WIN32_MOD_WIN,
        GD_WIN32_MOD_RALT | GD_WIN32_MOD_CTRL | GD_WIN32_MOD_WIN,
    };
    MSG msg = {
        .message = WM_SYSKEYDOWN,
        .wParam = VK_SPACE,
        .lParam = ALT_CONTEXT,
    };

    for (size_t i = 0; i < G_N_ELEMENTS(excluded); i++) {
        g_assert_false(gd_win32_shortcut_filter(&msg, false, true,
                                               excluded[i]));
        g_assert_cmpuint(msg.message, ==, WM_SYSKEYDOWN);
    }
    g_assert_false(gd_win32_shortcut_filter(&msg, false, false,
                                           GD_WIN32_MOD_LALT));
    g_assert_cmpuint(msg.message, ==, WM_SYSKEYDOWN);
    msg.lParam = 0;
    g_assert_false(gd_win32_shortcut_filter(&msg, false, true,
                                           GD_WIN32_MOD_LALT));
    g_assert_cmpuint(msg.message, ==, WM_SYSKEYDOWN);

    msg.message = WM_SYSCHAR;
    msg.wParam = ' ';
    g_assert_false(gd_win32_shortcut_filter(&msg, false, true,
                                             GD_WIN32_MOD_LALT));
}

static void test_repeat_and_release(void)
{
    MSG msg = {
        .message = WM_SYSKEYDOWN,
        .wParam = VK_SPACE,
        .lParam = ALT_CONTEXT,
    };

    gd_win32_shortcut_filter(&msg, false, true, GD_WIN32_MOD_LALT);
    g_assert_cmpuint(msg.message, ==, WM_KEYDOWN);
    msg.message = WM_SYSKEYDOWN;
    gd_win32_shortcut_filter(&msg, true, true,
                             GD_WIN32_MOD_LALT | GD_WIN32_MOD_CTRL);
    g_assert_cmpuint(msg.message, ==, WM_KEYDOWN);

    msg.message = WM_SYSKEYUP;
    gd_win32_shortcut_filter(&msg, true, true, 0);
    g_assert_cmpuint(msg.message, ==, WM_KEYUP);

    msg.message = WM_SYSKEYUP;
    gd_win32_shortcut_filter(&msg, false, true, 0);
    g_assert_cmpuint(msg.message, ==, WM_SYSKEYUP);

    msg.message = WM_SYSCHAR;
    g_assert_true(gd_win32_shortcut_filter(&msg, true, true, 0));
    g_assert_false(gd_win32_shortcut_filter(&msg, true, false, 0));
}

int main(int argc, char **argv)
{
    g_test_init(&argc, &argv, NULL);
    g_test_add_func("/gtk-win32-shortcuts/space", test_space);
    g_test_add_func("/gtk-win32-shortcuts/exclusions", test_exclusions);
    g_test_add_func("/gtk-win32-shortcuts/repeat-and-release",
                    test_repeat_and_release);
    return g_test_run();
}
