"""Phím tắt toàn cục: dùng được kể cả khi cửa sổ chính đang ẩn dưới khay hệ thống.

Nhờ Windows báo khi phím được bấm (RegisterHotKey) nên luồng này nằm chờ, không tốn CPU và không theo
dõi các phím khác.
"""
import ctypes
from ctypes import wintypes
import threading

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000
WM_QUIT, WM_HOTKEY = 0x0012, 0x0312

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


DEFAULT_HOTKEYS = {"focus": "Ctrl+Alt+F", "pomodoro": "Ctrl+Alt+P"}  # Chuỗi rỗng: tắt phím đó
_MODIFIERS = (("Ctrl", MOD_CONTROL), ("Alt", MOD_ALT), ("Shift", MOD_SHIFT))
_KEY_CODES = {
    **{chr(code): code for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))},  # 0-9, A-Z
    **{f"F{number}": 0x6F + number for number in range(1, 25)},
    "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24,
    "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D,
}
_KEY_NAMES = {code: name for name, code in _KEY_CODES.items()}


def combo_from_key(modifiers: int, key_code: int) -> tuple[str, str]:
    """(tên tổ hợp, lỗi) của phím vừa nhấn; có lỗi thì không dùng được làm phím tắt toàn cục."""
    name = _KEY_NAMES.get(key_code)
    if name is None:
        return "", "Chỉ dùng được chữ, số, F1 - F24, phím mũi tên, Home, End, PageUp, PageDown, Insert."
    held = [label for label, flag in _MODIFIERS if modifiers & flag]
    combo = "+".join([*held, name])
    if not modifiers & (MOD_CONTROL | MOD_ALT):
        return "", "Tổ hợp phải có Ctrl hoặc Alt."
    if len(held) < 2 and (len(name) == 1 or name[0] != "F"):
        # Phím tắt toàn cục chiếm luôn phím đó ở mọi chương trình
        return "", f"{combo} có thể trùng phím sẵn có của chương trình khác. Hãy giữ 2 phím, ví dụ Ctrl+Alt."
    if combo == "Alt+F4":
        return "", "Alt+F4 là phím đóng cửa sổ của Windows."
    return combo, ""


def parse_combo(combo) -> tuple[int, int] | None:
    """'Ctrl+Shift+F9' -> (phím giữ kèm, mã phím); None nếu không hợp lệ."""
    *held, name = str(combo).split("+")
    flags = dict(_MODIFIERS)
    if name not in _KEY_CODES or any(label not in flags for label in held):
        return None
    modifiers = sum(flags[label] for label in set(held))
    return None if combo_from_key(modifiers, _KEY_CODES[name])[0] != combo else (modifiers, _KEY_CODES[name])


def clean_hotkeys(saved) -> dict[str, str]:
    """Phím tắt đọc từ tệp cấu hình: phần sai trở về mặc định, hai phím trùng nhau thì tắt phím sau."""
    saved = saved if isinstance(saved, dict) else {}
    result: dict[str, str] = {}
    for action, default in DEFAULT_HOTKEYS.items():
        combo = saved.get(action, default)
        if combo != "" and parse_combo(combo) is None:
            combo = default
        result[action] = "" if combo in result.values() else combo
    return result


class GlobalHotkeys:
    """actions: {tên việc: hàm gọi khi bấm phím}. Hàm được gọi ở luồng riêng."""

    def __init__(self, actions: dict):
        self._actions = dict(actions)
        self._thread = None
        self._thread_id = 0
        self.failed: list[str] = []  # Tên các việc có phím đang bị chương trình khác giữ

    @property
    def active(self) -> bool:
        return self._thread is not None

    def start(self, combos: dict[str, str]) -> list[str]:
        """Đăng ký {tên việc: tổ hợp phím} thay cho các phím đang có, trả về các việc không đăng ký được."""
        self.stop()
        keys = [(action, *parse_combo(combo)) for action, combo in combos.items() if combo]
        if keys:
            ready = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(keys, ready), daemon=True)
            self._thread.start()
            ready.wait(2)
        return self.failed

    def stop(self):
        thread, self._thread = self._thread, None
        self.failed = []
        if thread is not None:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            thread.join(2)

    def _run(self, keys, ready):
        self._thread_id = _kernel32.GetCurrentThreadId()
        registered = {
            number: action for number, (action, modifiers, code) in enumerate(keys, 1)
            if _user32.RegisterHotKey(None, number, modifiers | MOD_NOREPEAT, code)
        }
        self.failed = [action for action, _modifiers, _code in keys if action not in registered.values()]
        # Hỏi thử một lần để Windows tạo hàng đợi tin nhắn, nhờ đó stop() luôn gửi được lệnh dừng
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        ready.set()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in registered:
                    self._actions[registered[msg.wParam]]()
        finally:
            for number in registered:  # Windows chỉ cho luồng đã đăng ký được hủy
                _user32.UnregisterHotKey(None, number)
