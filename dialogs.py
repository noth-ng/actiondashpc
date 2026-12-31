"""Hộp thoại và menu cùng màu với giao diện (thay cho loại nền trắng mặc định của Windows)."""
import ctypes
from datetime import date
import tkinter as tk
from tkinter import ttk

from date_range import MAX_DAYS, parse_day
from rounded import RoundButton, round_corners, round_window

_colors = {
    "bg": "#1E1F22", "card": "#2B2D31", "pill": "#383A40", "fg": "#F2F3F5",
    "sub_fg": "#949BA4", "accent": "#58A6FF", "danger": "#FF4D6D", "border": "#3A3D44",
}
_dark = True


def set_theme(colors: dict, dark: bool):
    global _dark
    _dark = dark
    for key in _colors:
        _colors[key] = colors[key]


def style_titlebar(win):
    """Đổi thanh tiêu đề cửa sổ sang tối/sáng (Windows 10 2004 trở lên, bản cũ hơn bỏ qua)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(ctypes.c_void_p(win.winfo_id()))
        value = ctypes.c_int(1 if _dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)
        )
    except Exception:
        pass


def style_scrollbars(*bars, prefix: str = "App", colors: dict | None = None):
    """Thanh cuộn mặc định của Windows luôn trắng; mượn kiểu 'clam' để tô được màu."""
    style = ttk.Style(bars[0])
    name = f"{prefix}.Vertical.TScrollbar"
    colors = colors or _colors
    if "App.Vertical.Scrollbar.trough" not in style.element_names():
        style.element_create("App.Vertical.Scrollbar.trough", "from", "clam")
        style.element_create("App.Vertical.Scrollbar.thumb", "from", "clam")
    style.layout(name, [("App.Vertical.Scrollbar.trough", {
        "sticky": "ns",
        "children": [("App.Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
    })])
    bg, thumb = colors["bg"], colors["pill"]
    style.configure(name, troughcolor=bg, background=thumb, bordercolor=bg, lightcolor=thumb, darkcolor=thumb, gripcount=0)
    style.map(name, background=[("disabled", bg), ("active", colors["border"])])
    for bar in bars:
        bar.configure(style=name)


def _button(parent, text: str, command, primary: bool = False, color: str | None = None):
    bg = (color or "#2563EB") if primary else _colors["pill"]
    fg = "#FFFFFF" if primary else _colors["fg"]
    return RoundButton(
        parent, text=text, command=command, font=("Segoe UI", 10, "bold" if primary else "normal"),
        bg=bg, fg=fg, activebackground=_colors["border"], activeforeground=_colors["fg"],
        relief="flat", bd=0, padx=18, pady=6, cursor="hand2",
    )


def _run_dialog(title, message, buttons, parent=None, icon="ℹ", icon_color=None, entry=None, fields=(("", ""),)):
    """Hiện hộp thoại và chờ. buttons: [(chữ, giá trị, là nút chính)]; giá trị cuối dùng khi hủy.

    entry: hàm đọc chữ trong các ô nhập, trả về (giá trị, lỗi). fields: [(tên ô, chữ có sẵn)].
    """
    parent = parent or tk._default_root
    owner = parent.winfo_toplevel()
    visible = bool(owner.winfo_viewable())
    prev_grab = owner.grab_current()
    cancel_value = buttons[-1][1]
    result = [cancel_value]

    win = tk.Toplevel(owner)
    win.withdraw()
    win.title(title)
    win.configure(bg=_colors["bg"])
    win.resizable(False, False)
    if visible:
        win.transient(owner)
    else:
        win.attributes("-topmost", True)  # App đang ẩn ở khay: vẫn phải nhìn thấy hộp thoại

    body = tk.Frame(win, bg=_colors["bg"], padx=20, pady=18)
    body.pack(fill="both", expand=True)
    tk.Label(
        body, text=icon, font=("Segoe UI Symbol", 20), bg=_colors["bg"], fg=icon_color or _colors["accent"]
    ).pack(side="left", anchor="n", padx=(0, 14))
    right = tk.Frame(body, bg=_colors["bg"])
    right.pack(side="left", fill="both", expand=True)
    tk.Label(
        right, text=message, font=("Segoe UI", 10), bg=_colors["bg"], fg=_colors["fg"],
        justify="left", anchor="w", wraplength=440,
    ).pack(fill="x")

    entries, err_lbl = [], None
    if entry is not None:
        for label, initial in fields:
            if label:
                tk.Label(
                    right, text=label, font=("Segoe UI", 9), bg=_colors["bg"], fg=_colors["sub_fg"], anchor="w"
                ).pack(fill="x", pady=(10, 0))
            field = tk.Entry(
                right, font=("Segoe UI", 11), bg=_colors["pill"], fg=_colors["fg"],
                insertbackground=_colors["fg"], relief="flat",
            )
            field.insert(0, initial)
            field.select_range(0, "end")
            field.pack(fill="x", ipady=5, pady=(3 if label else 12, 0))
            round_corners(field, 6)
            entries.append(field)
        err_lbl = tk.Label(right, text="", font=("Segoe UI", 9), bg=_colors["bg"], fg=_colors["danger"], anchor="w")
        err_lbl.pack(fill="x")

    def close(value):
        if entry is not None and value is not cancel_value:
            value, err = entry(*(e.get() for e in entries))
            if err:
                err_lbl.config(text=err)
                return
        result[0] = value
        win.destroy()

    bar = tk.Frame(win, bg=_colors["card"], padx=16, pady=10)
    bar.pack(fill="x", side="bottom")
    primary_btn = None
    for text, value, primary in reversed(buttons):
        color = _colors["danger"] if icon == "✖" else None
        btn = _button(bar, text, lambda v=value: close(v), primary, color)
        btn.pack(side="right", padx=(8, 0))
        if primary:
            primary_btn = btn

    primary_value = next(v for _, v, p in buttons if p)
    win.bind("<Return>", lambda _e: close(primary_value))
    win.bind("<Escape>", lambda _e: close(cancel_value))
    win.protocol("WM_DELETE_WINDOW", lambda: close(cancel_value))

    win.update_idletasks()
    w, h = max(360, win.winfo_reqwidth()), win.winfo_reqheight()
    if visible:
        x = owner.winfo_rootx() + (owner.winfo_width() - w) // 2
        y = owner.winfo_rooty() + (owner.winfo_height() - h) // 3
    else:
        x, y = (win.winfo_screenwidth() - w) // 2, (win.winfo_screenheight() - h) // 2
    win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
    style_titlebar(win)
    win.deiconify()
    win.lift()
    win.grab_set()
    (entries[0] if entries else primary_btn).focus_force()
    win.wait_window()
    try:
        if prev_grab is not None and prev_grab.winfo_exists():
            prev_grab.grab_set()
    except (tk.TclError, AttributeError):
        pass
    return result[0]


def showinfo(title, message, parent=None):
    _run_dialog(title, message, [("OK", True, True)], parent)


def showerror(title, message, parent=None):
    _run_dialog(title, message, [("Đóng", True, True)], parent, icon="✖", icon_color=_colors["danger"])


def askyesno(title, message, parent=None) -> bool:
    return _run_dialog(title, message, [("Có", True, True), ("Không", False, False)], parent, icon="?")


def askinteger(title, prompt, minvalue: int, maxvalue: int, parent=None) -> int | None:
    def check(text):
        try:
            number = int(text.strip())
        except ValueError:
            return None, "Vui lòng nhập một số nguyên."
        if not minvalue <= number <= maxvalue:
            return None, f"Vui lòng nhập số từ {minvalue} đến {maxvalue}."
        return number, ""

    return _run_dialog(title, prompt, [("Lưu", True, True), ("Hủy", None, False)], parent, icon="⏱", entry=check)


def askdaterange(start: date, end: date, today: date, parent=None) -> tuple[date, date] | None:
    def check(first_text, last_text):
        first, last = parse_day(first_text, today), parse_day(last_text, today)
        if first is None or last is None:
            return None, "Vui lòng nhập ngày theo dạng ngày/tháng/năm, ví dụ 05/12/2026."
        first, last = min(first, last), min(max(first, last), today)
        if first > today:
            return None, "Khoảng ngày này chưa tới."
        if (last - first).days >= MAX_DAYS:
            return None, "Khoảng ngày dài tối đa 5 năm."
        return (first, last), ""

    return _run_dialog(
        "Chọn khoảng ngày", "Xem tổng thời gian sử dụng trong khoảng ngày bất kỳ.",
        [("Xem", True, True), ("Hủy", None, False)], parent, icon="📅", entry=check,
        fields=(("Từ ngày", f"{start:%d/%m/%Y}"), ("Đến ngày", f"{end:%d/%m/%Y}")),
    )


def popup_menu(button, items: list[tuple[str, object]]):
    """Menu thả xuống dưới một nút. items: [(chữ, hàm gọi khi chọn)]."""
    menu = tk.Toplevel(button)
    menu.withdraw()
    menu.overrideredirect(True)
    menu.attributes("-topmost", True)
    menu.configure(bg=_colors["card"], highlightbackground=_colors["border"], highlightthickness=1)

    def choose(command):
        menu.destroy()
        button.after(1, command)

    for text, command in items:
        row = tk.Label(
            menu, text=text, font=("Segoe UI", 10), bg=_colors["card"], fg=_colors["fg"],
            anchor="w", padx=14, pady=7, cursor="hand2",
        )
        row.pack(fill="x")
        row.bind("<Enter>", lambda _e, r=row: r.configure(bg=_colors["pill"]))
        row.bind("<Leave>", lambda _e, r=row: r.configure(bg=_colors["card"]))
        row.bind("<Button-1>", lambda _e, c=command: choose(c))

    menu.update_idletasks()
    w, h = max(menu.winfo_reqwidth(), button.winfo_width()), menu.winfo_reqheight()
    x = min(button.winfo_rootx(), button.winfo_toplevel().winfo_rootx() + button.winfo_toplevel().winfo_width() - w)
    menu.geometry(f"{w}x{h}+{x}+{button.winfo_rooty() + button.winfo_height() + 2}")
    round_window(menu)
    menu.deiconify()
    menu.bind("<Escape>", lambda _e: menu.destroy())
    menu.bind("<FocusOut>", lambda _e: menu.destroy())
    menu.focus_force()
    return menu
