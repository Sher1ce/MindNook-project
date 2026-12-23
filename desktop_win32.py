"""Windows desktop integration via pure ctypes (zero external dependencies).

Provides:
- SingleInstanceGuard: named mutex preventing duplicate MindNook instances,
  waking the existing window when launched again.
- GlobalHotkey: registers Ctrl+Shift+M on the hidden message window.
- TrayController: native Win32 system tray icon + context menu + wake listener.

On non-Windows platforms all classes degrade safely to no-ops.
"""
from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes
import logging
from pathlib import Path
import sys
import threading

logger = logging.getLogger("mindnook.desktop.win32")

IS_WINDOWS = sys.platform == "win32"

MUTEX_NAME = r"Local\MindNookDesktopSingleInstance_v1"
WAKE_MESSAGE_NAME = "MindNook_WakeWindow_v1"
DEFAULT_WINDOW_TITLE = "MindNook · 智能学习助手"
DEFAULT_TRAY_TOOLTIP = "MindNook · 智能学习助手（Ctrl+Shift+M 唤起）"
TRAY_CLASS_NAME = "MindNookTrayMessageWindow_v1"

# Win32 constants
_ERROR_ALREADY_EXISTS = 183
_ERROR_CLASS_ALREADY_EXISTS = 1410
_HWND_BROADCAST = 0xFFFF
_ASFW_ANY = 0xFFFFFFFF

_SW_SHOW = 5
_SW_RESTORE = 9

_WM_NULL = 0x0000
_WM_DESTROY = 0x0002
_WM_CLOSE = 0x0010
_WM_CONTEXTMENU = 0x007B
_WM_LBUTTONUP = 0x0202
_WM_LBUTTONDBLCLK = 0x0203
_WM_RBUTTONUP = 0x0205
_WM_HOTKEY = 0x0312
_WM_TRAYICON = 0x0400 + 20

_WS_OVERLAPPED = 0x00000000
_NIM_ADD = 0x00000000
_NIM_DELETE = 0x00000002
_NIF_MESSAGE = 0x00000001
_NIF_ICON = 0x00000002
_NIF_TIP = 0x00000004

_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x00000010
_LR_DEFAULTSIZE = 0x00000040
_IDI_APPLICATION = 32512

_MF_STRING = 0x00000000
_MF_SEPARATOR = 0x00000800
_TPM_FLAGS = 0x0000 | 0x0020 | 0x0002 | 0x0100 | 0x0080  # LEFT|BOTTOM|RIGHTBTN|RETURNCMD|NONOTIFY
_MENU_ID_SHOW = 1001
_MENU_ID_QUIT = 1002

_HOTKEY_ID = 1
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_NOREPEAT = 0x4000
_VK_M = ord("M")


if IS_WINDOWS:
    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(
        _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    def _bind(dll: ctypes.WinDLL, name: str, argtypes: list[object], restype: object) -> None:
        fn = getattr(dll, name)
        fn.argtypes = argtypes
        fn.restype = restype

    # 64-bit safe Win32 prototypes
    _bind(_kernel32, "CreateMutexW", [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE)
    _bind(_kernel32, "CloseHandle", [wintypes.HANDLE], wintypes.BOOL)
    _bind(_kernel32, "GetModuleHandleW", [wintypes.LPCWSTR], wintypes.HMODULE)

    _bind(_user32, "RegisterWindowMessageW", [wintypes.LPCWSTR], wintypes.UINT)
    _bind(_user32, "PostMessageW", [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL)
    _bind(_user32, "FindWindowW", [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND)
    _bind(_user32, "ShowWindow", [wintypes.HWND, ctypes.c_int], wintypes.BOOL)
    _bind(_user32, "SetForegroundWindow", [wintypes.HWND], wintypes.BOOL)
    _bind(_user32, "AllowSetForegroundWindow", [wintypes.DWORD], wintypes.BOOL)
    _bind(_user32, "GetForegroundWindow", [], wintypes.HWND)
    _bind(_user32, "IsWindowVisible", [wintypes.HWND], wintypes.BOOL)
    _bind(_user32, "IsIconic", [wintypes.HWND], wintypes.BOOL)
    _bind(_user32, "IsWindow", [wintypes.HWND], wintypes.BOOL)
    _bind(_user32, "RegisterClassW", [ctypes.POINTER(_WNDCLASSW)], wintypes.ATOM)
    _bind(_user32, "UnregisterClassW", [wintypes.LPCWSTR, wintypes.HINSTANCE], wintypes.BOOL)
    _bind(
        _user32,
        "CreateWindowExW",
        [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
        ],
        wintypes.HWND,
    )
    _bind(_user32, "DestroyWindow", [wintypes.HWND], wintypes.BOOL)
    _bind(_user32, "DefWindowProcW", [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], _LRESULT)
    _bind(_user32, "GetMessageW", [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT], wintypes.BOOL)
    _bind(_user32, "TranslateMessage", [ctypes.POINTER(wintypes.MSG)], wintypes.BOOL)
    _bind(_user32, "DispatchMessageW", [ctypes.POINTER(wintypes.MSG)], _LRESULT)
    _bind(_user32, "PostQuitMessage", [ctypes.c_int], None)
    _bind(
        _user32,
        "LoadImageW",
        [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT],
        wintypes.HANDLE,
    )
    _bind(_user32, "LoadIconW", [wintypes.HINSTANCE, ctypes.c_void_p], wintypes.HICON)
    _bind(_user32, "DestroyIcon", [wintypes.HICON], wintypes.BOOL)
    _bind(_user32, "CreatePopupMenu", [], wintypes.HMENU)
    _bind(_user32, "AppendMenuW", [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR], wintypes.BOOL)
    _bind(
        _user32,
        "TrackPopupMenu",
        [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p],
        wintypes.UINT,
    )
    _bind(_user32, "DestroyMenu", [wintypes.HMENU], wintypes.BOOL)
    _bind(_user32, "GetCursorPos", [ctypes.POINTER(wintypes.POINT)], wintypes.BOOL)
    _bind(_user32, "RegisterHotKey", [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT], wintypes.BOOL)
    _bind(_user32, "UnregisterHotKey", [wintypes.HWND, ctypes.c_int], wintypes.BOOL)
    _bind(_shell32, "Shell_NotifyIconW", [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)], wintypes.BOOL)


def bring_window_to_front(hwnd: int) -> bool:
    """Restore (if minimized/hidden) and bring a Win32 window to the foreground."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, _SW_RESTORE)
        elif not _user32.IsWindowVisible(hwnd):
            _user32.ShowWindow(hwnd, _SW_SHOW)
        _user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def is_window_visible(hwnd: int) -> bool:
    """Return True if the Win32 window is currently visible."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(_user32.IsWindowVisible(hwnd))
    except Exception:
        return False


def is_window_iconic(hwnd: int) -> bool:
    """Return True if the Win32 window is currently minimized."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(_user32.IsIconic(hwnd))
    except Exception:
        return False


def is_window_foreground(hwnd: int) -> bool:
    """Return True if the Win32 window is currently the active foreground window."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        fg = _user32.GetForegroundWindow()
        return bool(fg and int(fg) == int(hwnd))
    except Exception:
        return False


class SingleInstanceGuard:
    """Prevent duplicate MindNook desktop instances via a Win32 named mutex."""

    def __init__(
        self,
        mutex_name: str = MUTEX_NAME,
        window_title: str = DEFAULT_WINDOW_TITLE,
        wake_message: str = WAKE_MESSAGE_NAME,
    ) -> None:
        self._mutex_name = mutex_name
        self._window_title = window_title
        self._wake_message = wake_message
        self._handle: int | None = None
        self.is_primary = True

        if not IS_WINDOWS:
            return

        ctypes.set_last_error(0)
        handle = _kernel32.CreateMutexW(None, False, self._mutex_name)
        last_err = ctypes.get_last_error()
        if not handle:
            logger.warning("CreateMutexW failed (err=%s); continuing without single-instance lock", last_err)
            return

        if last_err == _ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
            self.is_primary = False
            self._wake_existing_instance()
        else:
            self._handle = int(handle)
            self.is_primary = True

    def _wake_existing_instance(self) -> None:
        if not IS_WINDOWS:
            return
        try:
            _user32.AllowSetForegroundWindow(_ASFW_ANY)
            wake_msg = _user32.RegisterWindowMessageW(self._wake_message)
            if wake_msg:
                _user32.PostMessageW(wintypes.HWND(_HWND_BROADCAST), wake_msg, 0, 0)
            hwnd = _user32.FindWindowW(None, self._window_title)
            if hwnd:
                _user32.ShowWindow(hwnd, _SW_RESTORE)
                _user32.SetForegroundWindow(hwnd)
        except Exception:
            logger.debug("Failed to wake existing MindNook window", exc_info=True)

    def release(self) -> None:
        if not IS_WINDOWS or self._handle is None:
            return
        handle = self._handle
        self._handle = None
        try:
            _kernel32.CloseHandle(handle)
        except Exception:
            pass


class GlobalHotkey:
    """Register a system-wide Ctrl+Shift+M hotkey on a Win32 message window."""

    def __init__(
        self,
        hotkey_id: int = _HOTKEY_ID,
        modifiers: int = _MOD_CONTROL | _MOD_SHIFT | _MOD_NOREPEAT,
        vk: int = _VK_M,
    ) -> None:
        self.hotkey_id = hotkey_id
        self.modifiers = modifiers
        self.vk = vk
        self._hwnd: int | None = None
        self._registered = False

    @property
    def is_registered(self) -> bool:
        return self._registered

    def register(self, hwnd: int) -> bool:
        if not IS_WINDOWS or not hwnd:
            return False
        ctypes.set_last_error(0)
        ok = bool(_user32.RegisterHotKey(hwnd, self.hotkey_id, self.modifiers, self.vk))
        if ok:
            self._hwnd = int(hwnd)
            self._registered = True
            return True
        err = ctypes.get_last_error()
        logger.warning("Global hotkey Ctrl+Shift+M unavailable (err=%s); continuing without hotkey", err)
        return False

    def unregister(self) -> None:
        if not IS_WINDOWS or not self._registered or not self._hwnd:
            return
        hwnd = self._hwnd
        self._registered = False
        self._hwnd = None
        try:
            _user32.UnregisterHotKey(hwnd, self.hotkey_id)
        except Exception:
            pass


class TrayController:
    """Native Win32 system tray icon with context menu, wake listener, and hotkey."""

    def __init__(
        self,
        icon_path: Path | str | None = None,
        tooltip: str = DEFAULT_TRAY_TOOLTIP,
        on_show: Callable[[], None] | None = None,
        on_toggle: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        wake_message: str = WAKE_MESSAGE_NAME,
    ) -> None:
        self._icon_path = Path(icon_path) if icon_path else None
        self._tooltip = (tooltip or DEFAULT_TRAY_TOOLTIP)[:127]
        self._on_show = on_show
        self._on_toggle = on_toggle
        self._on_quit = on_quit
        self._wake_message_name = wake_message

        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._hwnd: int = 0
        self._hicon: int = 0
        self._owns_icon = False
        self._icon_added = False
        self._running = False
        self._stopped = False
        self._wm_wake: int = 0
        self._wm_taskbar_created: int = 0
        self._wndproc_ref: object | None = None
        self._hotkey = GlobalHotkey()

    @property
    def is_running(self) -> bool:
        return self._running and not self._stopped

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        with self._lock:
            if self._thread is not None or self._stopped:
                return self.is_running
            self._ready.clear()
            self._thread = threading.Thread(
                target=self._run_message_loop,
                name="mindnook-win32-tray",
                daemon=True,
            )
            self._thread.start()
        self._ready.wait(timeout=2.0)
        return self.is_running

    def stop(self) -> None:
        if not IS_WINDOWS:
            return
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            hwnd = self._hwnd
            thread = self._thread
        if hwnd:
            try:
                _user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
            except Exception:
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._running = False

    def _dispatch_async(self, callback: Callable[[], None] | None, label: str) -> None:
        if callback is None:
            return

        def _runner() -> None:
            try:
                callback()
            except Exception:
                logger.debug("Tray callback %s raised an error", label, exc_info=True)

        threading.Thread(target=_runner, name=f"mindnook-tray-{label}", daemon=True).start()

    def _load_icon(self) -> tuple[int, bool]:
        if self._icon_path and self._icon_path.is_file():
            handle = _user32.LoadImageW(
                None, str(self._icon_path), _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE | _LR_DEFAULTSIZE
            )
            if handle:
                return int(handle), True
        fallback = _user32.LoadIconW(None, ctypes.c_void_p(_IDI_APPLICATION))
        return int(fallback) if fallback else 0, False

    def _add_tray_icon(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = _NIF_MESSAGE | _NIF_ICON | _NIF_TIP
        nid.uCallbackMessage = _WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = self._tooltip
        ok = bool(_shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(nid)))
        if ok:
            self._icon_added = True
        return ok

    def _delete_tray_icon(self) -> None:
        if not self._icon_added or not self._hwnd:
            return
        self._icon_added = False
        try:
            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            _shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass

    def _show_context_menu(self, hwnd: int) -> None:
        hmenu = _user32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            _user32.AppendMenuW(hmenu, _MF_STRING, _MENU_ID_SHOW, "打开 MindNook")
            _user32.AppendMenuW(hmenu, _MF_SEPARATOR, 0, None)
            _user32.AppendMenuW(hmenu, _MF_STRING, _MENU_ID_QUIT, "退出 MindNook")

            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            _user32.SetForegroundWindow(hwnd)
            cmd = _user32.TrackPopupMenu(hmenu, _TPM_FLAGS, pt.x, pt.y, 0, hwnd, None)
            _user32.PostMessageW(hwnd, _WM_NULL, 0, 0)

            if cmd == _MENU_ID_SHOW:
                self._dispatch_async(self._on_show, "show")
            elif cmd == _MENU_ID_QUIT:
                self._dispatch_async(self._on_quit, "quit")
        finally:
            _user32.DestroyMenu(hmenu)

    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == _WM_TRAYICON:
            event = lparam & 0xFFFF
            if event in (_WM_LBUTTONUP, _WM_LBUTTONDBLCLK):
                self._dispatch_async(self._on_show, "show")
                return 0
            if event in (_WM_RBUTTONUP, _WM_CONTEXTMENU):
                self._show_context_menu(hwnd)
                return 0
        elif msg == _WM_HOTKEY and wparam == self._hotkey.hotkey_id:
            self._dispatch_async(self._on_toggle, "toggle")
            return 0
        elif self._wm_wake and msg == self._wm_wake:
            self._dispatch_async(self._on_show, "wake")
            return 0
        elif self._wm_taskbar_created and msg == self._wm_taskbar_created:
            self._add_tray_icon(hwnd)
            return 0
        elif msg == _WM_CLOSE:
            _user32.DestroyWindow(hwnd)
            return 0
        elif msg == _WM_DESTROY:
            self._hotkey.unregister()
            self._delete_tray_icon()
            _user32.PostQuitMessage(0)
            return 0
        return int(_user32.DefWindowProcW(hwnd, msg, wparam, lparam))

    def _run_message_loop(self) -> None:
        hinstance = _kernel32.GetModuleHandleW(None)
        class_registered = False
        try:
            self._wm_wake = int(_user32.RegisterWindowMessageW(self._wake_message_name))
            self._wm_taskbar_created = int(_user32.RegisterWindowMessageW("TaskbarCreated"))
            self._wndproc_ref = _WNDPROC(self._wndproc)

            wc = _WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinstance
            wc.lpszClassName = TRAY_CLASS_NAME

            ctypes.set_last_error(0)
            atom = _user32.RegisterClassW(ctypes.byref(wc))
            if atom:
                class_registered = True
            elif ctypes.get_last_error() != _ERROR_CLASS_ALREADY_EXISTS:
                logger.warning("RegisterClassW failed (err=%s)", ctypes.get_last_error())
                return

            # Hidden top-level window (not HWND_MESSAGE) so HWND_BROADCAST wake messages arrive.
            hwnd = _user32.CreateWindowExW(
                0, TRAY_CLASS_NAME, "MindNookTrayHost", _WS_OVERLAPPED,
                0, 0, 0, 0, None, None, hinstance, None,
            )
            if not hwnd:
                logger.warning("CreateWindowExW failed (err=%s)", ctypes.get_last_error())
                return

            self._hwnd = int(hwnd)
            self._hicon, self._owns_icon = self._load_icon()
            if not self._add_tray_icon(self._hwnd):
                logger.warning("Shell_NotifyIconW(NIM_ADD) failed")
                return

            self._hotkey.register(self._hwnd)
            self._running = True
            self._ready.set()

            msg = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            logger.warning("Win32 tray thread encountered an error", exc_info=True)
        finally:
            self._hotkey.unregister()
            self._delete_tray_icon()
            if self._hwnd and _user32.IsWindow(self._hwnd):
                try:
                    _user32.DestroyWindow(self._hwnd)
                except Exception:
                    pass
            self._hwnd = 0
            if class_registered:
                try:
                    _user32.UnregisterClassW(TRAY_CLASS_NAME, hinstance)
                except Exception:
                    pass
            if self._owns_icon and self._hicon:
                try:
                    _user32.DestroyIcon(self._hicon)
                except Exception:
                    pass
            self._hicon = 0
            self._owns_icon = False
            self._running = False
            self._ready.set()
