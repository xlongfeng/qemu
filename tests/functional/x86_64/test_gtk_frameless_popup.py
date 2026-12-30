#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-2.0-or-later
#
# Set QEMU_TEST_GUI=1 to run this interactive Windows desktop test.
# It focuses temporary QEMU windows, sends keyboard input, and clicks them.
# The pointer position is restored after the click.
# Set QEMU_TEST_GUI_GL=1 as well to test GTK GL with virtio-vga-gl.

import ctypes
from ctypes import wintypes
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest


if sys.platform != "win32" or os.environ.get("QEMU_TEST_GUI") != "1":
    print("Set QEMU_TEST_GUI=1 on Windows to enable the desktop test")
    sys.exit(77)

QEMU = sys.argv.pop()
WinDLL = getattr(ctypes, "WinDLL")
USER32 = WinDLL("user32", use_last_error=True)
KERNEL32 = WinDLL("kernel32", use_last_error=True)
USER32.GetForegroundWindow.restype = wintypes.HWND
USER32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
]
USER32.GetWindowThreadProcessId.restype = wintypes.DWORD
USER32.SetForegroundWindow.argtypes = [wintypes.HWND]
USER32.SetActiveWindow.argtypes = [wintypes.HWND]
USER32.SetFocus.argtypes = [wintypes.HWND]
USER32.IsIconic.argtypes = [wintypes.HWND]
USER32.IsWindowVisible.argtypes = [wintypes.HWND]
USER32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
USER32.GetWindowTextW.argtypes = [
    wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
]
USER32.GetClassNameW.argtypes = [
    wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
]
USER32.AttachThreadInput.argtypes = [
    wintypes.DWORD, wintypes.DWORD, wintypes.BOOL
]
ENUM_CALLBACK = getattr(ctypes, "WINFUNCTYPE")(wintypes.BOOL, wintypes.HWND,
                                              wintypes.LPARAM)
USER32.EnumWindows.argtypes = [ENUM_CALLBACK, wintypes.LPARAM]
USER32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
USER32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
USER32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
USER32.WindowFromPoint.argtypes = [wintypes.POINT]
USER32.WindowFromPoint.restype = wintypes.HWND
USER32.keybd_event.argtypes = [
    wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t
]
USER32.mouse_event.argtypes = [
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    ctypes.c_size_t
]

CTRL, ALT, M, G = 0xA2, 0xA4, 0x4D, 0x47
ESCAPE, DOWN, RIGHT, HOME, ENTER = 0x1B, 0x28, 0x27, 0x24, 0x0D
A = 0x41


def window_pid(hwnd):
    pid = wintypes.DWORD()
    USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def visible_windows(pid):
    windows = []

    @ENUM_CALLBACK
    def collect(hwnd, _):
        if window_pid(hwnd) == pid and USER32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            kind = ctypes.create_unicode_buffer(256)
            rect = wintypes.RECT()
            USER32.GetWindowTextW(hwnd, title, 256)
            USER32.GetClassNameW(hwnd, kind, 256)
            USER32.GetWindowRect(hwnd, ctypes.byref(rect))
            windows.append((hwnd, kind.value, title.value,
                            (rect.left, rect.top, rect.right, rect.bottom)))
        return True

    USER32.EnumWindows(collect, 0)
    return windows


def popup_windows(windows):
    return [window for window in windows
            if window[1] == "gdkWindowTemp"
            and window[3][2] - window[3][0] > 50
            and window[3][3] - window[3][1] > 20]


class GtkFramelessPopupTest(unittest.TestCase):
    def setUp(self):
        self.original_foreground = USER32.GetForegroundWindow()
        self.process = None
        self.connection = None
        self.stream = None
        self.tmpdir = tempfile.TemporaryDirectory()
        self.trace_log = os.path.join(self.tmpdir.name, "trace.log")

    def tearDown(self):
        if self.stream is not None:
            self.stream.close()
        if self.connection is not None:
            self.connection.close()
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
            self.process.wait(timeout=10)
            self.process.stderr.close()
        self.tmpdir.cleanup()
        if self.original_foreground:
            USER32.SetForegroundWindow(self.original_foreground)

    def start_qemu(self, display, device="VGA"):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        self.process = subprocess.Popen(
            [QEMU, "-name", "QEMU-gtk-popup-test",
             "-machine", "pc,accel=tcg", "-m", "64", "-nodefaults",
             "-device", device, "-display", display, "-monitor", "none",
             "-D", self.trace_log,
             "-qmp", f"tcp:127.0.0.1:{port},server=on,wait=off"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, env=env)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.fail(self.process.stderr.read().decode(errors="replace"))
            windows = visible_windows(self.process.pid)
            if windows:
                break
            time.sleep(0.1)
        else:
            self.fail("QEMU window did not appear")

        self.hwnd = windows[0][0]
        time.sleep(1)
        for _ in range(10):
            thread = KERNEL32.GetCurrentThreadId()
            foreground = USER32.GetWindowThreadProcessId(
                USER32.GetForegroundWindow(), None)
            target = USER32.GetWindowThreadProcessId(self.hwnd, None)
            attached = (USER32.AttachThreadInput(thread, foreground, True)
                        if foreground else False)
            attached_target = (USER32.AttachThreadInput(thread, target, True)
                               if target else False)
            try:
                USER32.ShowWindow(self.hwnd,
                                  9 if USER32.IsIconic(self.hwnd) else 5)
                USER32.SetForegroundWindow(self.hwnd)
                USER32.SetActiveWindow(self.hwnd)
                USER32.SetFocus(self.hwnd)
            finally:
                if attached_target:
                    USER32.AttachThreadInput(thread, target, False)
                if attached:
                    USER32.AttachThreadInput(thread, foreground, False)
            time.sleep(0.3)
            if USER32.GetForegroundWindow() == self.hwnd:
                break
        else:
            self.fail("could not focus the QEMU test window")

        self.connection = socket.create_connection(("127.0.0.1", port),
                                                   timeout=5)
        self.stream = self.connection.makefile("rwb", buffering=0)
        json.loads(self.stream.readline())
        self.qmp("qmp_capabilities")

    def qmp(self, command, arguments=None):
        request = {"execute": command}
        if arguments is not None:
            request["arguments"] = arguments
        self.stream.write((json.dumps(request) + "\n").encode())
        while True:
            result = json.loads(self.stream.readline())
            if "return" in result:
                return result["return"]
            if "error" in result:
                self.fail(str(result["error"]))

    def send(self, key, up=False):
        if window_pid(USER32.GetForegroundWindow()) != self.process.pid:
            self.fail("test window lost focus; input stopped")
        USER32.keybd_event(key, USER32.MapVirtualKeyW(key, 0),
                           2 if up else 0, 0)
        time.sleep(0.06)

    def keys(self, keys):
        held = []
        try:
            for key in keys:
                self.send(key)
                held.append(key)
            for key in reversed(keys):
                self.send(key, True)
                held.remove(key)
        finally:
            for key in reversed(held):
                USER32.keybd_event(key, USER32.MapVirtualKeyW(key, 0), 2, 0)
        time.sleep(0.3)

    def press(self, key):
        self.keys((key,))

    def shortcut(self, key):
        self.keys((CTRL, ALT, key))
        time.sleep(0.2)

    def click_guest(self):
        original = wintypes.POINT()
        rect = wintypes.RECT()
        self.assertTrue(USER32.GetCursorPos(ctypes.byref(original)))
        self.assertTrue(USER32.GetWindowRect(self.hwnd, ctypes.byref(rect)))
        point = wintypes.POINT((rect.left + rect.right) // 2,
                               (rect.top + rect.bottom) // 2)
        try:
            self.assertTrue(USER32.SetCursorPos(point.x, point.y))
            time.sleep(0.1)
            self.assertEqual(window_pid(USER32.GetForegroundWindow()),
                             self.process.pid)
            self.assertEqual(window_pid(USER32.WindowFromPoint(point)),
                             self.process.pid)
            USER32.mouse_event(0x0002, 0, 0, 0, 0)
            USER32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.3)
        finally:
            USER32.SetCursorPos(original.x, original.y)

    def assert_popup(self):
        windows = visible_windows(self.process.pid)
        menus = popup_windows(windows)
        self.assertEqual(len(menus), 1, windows)
        main_rect = next(window[3] for window in windows
                         if window[0] == self.hwnd)
        menu_rect = menus[0][3]
        self.assertLessEqual(abs(main_rect[0] - menu_rect[0]), 12)
        self.assertLessEqual(abs(main_rect[1] - menu_rect[1]), 12)

    def assert_grabbed(self, expected):
        windows = visible_windows(self.process.pid)
        self.assertEqual(any("release grab" in window[2] for window in windows),
                         expected)

    def check_popup(self, display, grabbed=False, device="VGA"):
        self.start_qemu(display, device)
        if grabbed:
            self.shortcut(G)
            self.assert_grabbed(True)

        self.assertFalse(popup_windows(visible_windows(self.process.pid)))
        self.shortcut(M)
        self.assert_popup()
        self.press(DOWN)
        self.press(RIGHT)
        self.assertGreaterEqual(
            len(popup_windows(visible_windows(self.process.pid))), 2)
        self.press(HOME)
        self.press(ENTER)
        self.assertEqual(self.qmp("query-status")["status"], "paused")

        self.shortcut(M)
        self.assert_popup()
        self.press(DOWN)
        self.press(DOWN)
        self.press(RIGHT)
        self.assertGreaterEqual(
            len(popup_windows(visible_windows(self.process.pid))), 2)
        self.press(G)
        self.assert_grabbed(not grabbed)
        self.shortcut(G)
        self.assert_grabbed(grabbed)

        self.shortcut(M)
        self.assert_popup()
        self.press(ESCAPE)
        self.assertFalse(popup_windows(visible_windows(self.process.pid)))
        self.assert_grabbed(grabbed)
        self.qmp("cont")
        self.qmp("human-monitor-command",
                 {"command-line": "log trace:input_event_key_qcode"})
        self.press(A)
        self.qmp("human-monitor-command", {"command-line": "log none"})
        with open(self.trace_log, encoding="utf-8") as trace:
            events = trace.read()
        self.assertIn("key qcode a, down 1", events)
        self.assertIn("key qcode a, down 0", events)
        self.qmp("quit")
        self.process.wait(timeout=10)
        self.assertEqual(self.process.returncode, 0)
        errors = self.process.stderr.read().decode(errors="replace")
        self.assertNotIn("CRITICAL", errors)

    def test_frameless(self):
        self.check_popup("gtk,frameless=on,show-menubar=on")

    def test_frameless_default(self):
        self.check_popup("gtk,frameless=on")

    def test_frameless_grabbed(self):
        self.check_popup("gtk,frameless=on,show-menubar=off", grabbed=True)

    def check_popup_modifiers(self, grabbed, click=False, gl=False):
        if gl:
            self.start_qemu("gtk,frameless=on,gl=on", "virtio-vga-gl")
        else:
            self.start_qemu("gtk,frameless=on")
        if grabbed:
            self.shortcut(G)
            self.assert_grabbed(True)
        self.qmp("human-monitor-command",
                 {"command-line": "log trace:gd_key_event,"
                                  "trace:input_event_key_qcode"})
        self.shortcut(M)
        self.assert_popup()
        if click:
            self.click_guest()
        else:
            self.press(ESCAPE)
        self.assertFalse(popup_windows(visible_windows(self.process.pid)))
        self.qmp("human-monitor-command", {"command-line": "log none"})

        with open(self.trace_log, encoding="utf-8") as trace:
            before = trace.read()
        events = re.findall(r"key qcode (\w+), down ([01])", before)
        state = {}
        for key, down in events:
            state[key] = down == "1"
        for modifier in ("ctrl", "ctrl_r", "alt", "alt_r"):
            self.assertFalse(state.get(modifier, False), before)

        self.qmp("human-monitor-command",
                 {"command-line": "log trace:gd_key_event,"
                                  "trace:input_event_key_qcode"})
        self.keys((ALT, ENTER))
        self.qmp("human-monitor-command", {"command-line": "log none"})
        with open(self.trace_log, encoding="utf-8") as trace:
            after = trace.read()
        if after.startswith(before):
            after = after[len(before):]
        events = re.findall(r"key qcode (\w+), down ([01])", after)
        self.assertEqual(events, [("alt", "1"), ("ret", "1"),
                                  ("ret", "0"), ("alt", "0")], after)

    def test_popup_modifiers(self):
        self.check_popup_modifiers(False)

    def test_popup_modifiers_grabbed(self):
        self.check_popup_modifiers(True)

    def test_popup_modifiers_click(self):
        self.check_popup_modifiers(False, click=True)

    def test_popup_modifiers_click_grabbed(self):
        self.check_popup_modifiers(True, click=True)

    @unittest.skipUnless(os.environ.get("QEMU_TEST_GUI_GL") == "1",
                         "Set QEMU_TEST_GUI_GL=1 to test GTK GL")
    def test_popup_modifiers_gl(self):
        self.check_popup_modifiers(False, gl=True)

    @unittest.skipUnless(os.environ.get("QEMU_TEST_GUI_GL") == "1",
                         "Set QEMU_TEST_GUI_GL=1 to test GTK GL")
    def test_popup_modifiers_click_gl(self):
        self.check_popup_modifiers(True, click=True, gl=True)

    def test_popup_releases_held_key(self):
        self.start_qemu("gtk,frameless=on")
        self.qmp("human-monitor-command",
                 {"command-line": "log trace:input_event_key_qcode"})
        self.send(A)
        try:
            self.shortcut(M)
            self.assert_popup()
        finally:
            USER32.keybd_event(A, USER32.MapVirtualKeyW(A, 0), 2, 0)
        self.press(ESCAPE)
        self.qmp("human-monitor-command", {"command-line": "log none"})

        with open(self.trace_log, encoding="utf-8") as trace:
            events = re.findall(r"key qcode (\w+), down ([01])", trace.read())
        self.assertIn(("a", "1"), events)
        self.assertIn(("a", "0"), events)
        for key in ("a", "ctrl", "alt"):
            self.assertEqual([state for name, state in events if name == key],
                             ["1", "0"], events)

    @unittest.skipUnless(os.environ.get("QEMU_TEST_GUI_GL") == "1",
                         "Set QEMU_TEST_GUI_GL=1 to test GTK GL")
    def test_frameless_gl(self):
        self.check_popup("gtk,frameless=on,gl=on", device="virtio-vga-gl")

    def test_normal_window(self):
        self.start_qemu("gtk")
        before = visible_windows(self.process.pid)[0][3]
        self.shortcut(M)
        windows = visible_windows(self.process.pid)
        self.assertFalse(popup_windows(windows))
        after = next(window[3] for window in windows
                     if window[0] == self.hwnd)
        self.assertNotEqual(before[3] - before[1], after[3] - after[1])
        self.qmp("quit")
        self.process.wait(timeout=10)
        self.assertEqual(self.process.returncode, 0)


if __name__ == "__main__":
    unittest.main()
