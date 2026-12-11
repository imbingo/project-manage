"""Opt-in Windows input notifications. Never decode or retain input payloads."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
import time

from PySide6.QtCore import QThread, Signal


class WindowsInputListener(QThread):
    activity = Signal(str)
    ready = Signal()
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread_id = 0
        self._guard = threading.Lock()

    def stop(self):
        # Request interruption even if stop races with thread initialization.
        self.requestInterruption()
        with self._guard:
            if self._thread_id and sys.platform == "win32":
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)

    def run(self):
        if sys.platform != "win32":
            self.failed.emit("全局输入反馈仅支持 Windows；当前系统不会启动监听。")
            return
        user = ctypes.WinDLL("user32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        result_type = ctypes.c_ssize_t
        callback_type = ctypes.WINFUNCTYPE(result_type, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user.SetWindowsHookExW.argtypes = [ctypes.c_int, callback_type, wintypes.HINSTANCE, wintypes.DWORD]
        user.SetWindowsHookExW.restype = wintypes.HANDLE
        user.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user.CallNextHookEx.restype = result_type
        user.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel.GetModuleHandleW.restype = wintypes.HMODULE
        hooks = []
        callbacks = []  # Keep ctypes callbacks alive until both hooks are removed.
        last = {"keyboard": 0.0, "mouse": 0.0}

        def callback(kind, accepted):
            def dispatch(code, message, payload):
                # Do not dereference payload (key codes, scan codes, coordinates).
                if code >= 0 and message in accepted and not self.isInterruptionRequested():
                    now = time.monotonic()
                    if now - last[kind] >= 0.035:
                        last[kind] = now
                        self.activity.emit(kind)
                return user.CallNextHookEx(None, code, message, payload)
            return callback_type(dispatch)

        try:
            message = wintypes.MSG()
            # Create a message queue before publishing the thread ID for stop().
            user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
            with self._guard:
                self._thread_id = kernel.GetCurrentThreadId()
            if self.isInterruptionRequested():
                return
            for hook_id, kind, accepted in [(13, "keyboard", {0x0100, 0x0104}),
                                             (14, "mouse", {0x0201, 0x0204, 0x0207, 0x020B})]:
                handler = callback(kind, accepted)
                callbacks.append(handler)
                handle = user.SetWindowsHookExW(hook_id, handler, kernel.GetModuleHandleW(None), 0)
                if not handle:
                    raise ctypes.WinError(ctypes.get_last_error())
                hooks.append(handle)
            self.ready.emit()
            while not self.isInterruptionRequested():
                result = user.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == 0:
                    break
                if result == -1:
                    raise ctypes.WinError(ctypes.get_last_error())
                user.TranslateMessage(ctypes.byref(message))
                user.DispatchMessageW(ctypes.byref(message))
        except Exception as exc:
            self.failed.emit(f"无法启用全局输入反馈：{exc}")
        finally:
            for handle in reversed(hooks):
                user.UnhookWindowsHookEx(handle)
            with self._guard:
                self._thread_id = 0
