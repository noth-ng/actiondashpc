"""Bo góc cho giao diện Tkinter: nút bấm, khung và hình vẽ trên Canvas."""
import ctypes
import functools
import tkinter as tk

from PIL import Image, ImageColor, ImageDraw, ImageTk

_SCALE = 4  # Vẽ lớn gấp 4 rồi thu nhỏ để viền cong mịn


@functools.lru_cache(maxsize=512)
def _round_rect_pil(w: int, h: int, radius: int, fill: str, outside: str, border: str) -> Image.Image:
    img = Image.new("RGB", (w * _SCALE, h * _SCALE), outside)
    ImageDraw.Draw(img).rounded_rectangle(
        (0, 0, w * _SCALE - 1, h * _SCALE - 1), radius=radius * _SCALE, fill=fill,
        outline=border or None, width=_SCALE if border else 0,
    )
    return img.resize((w, h), Image.Resampling.LANCZOS)


def _hex(widget, color) -> str:
    """Đổi cả tên màu hệ thống (SystemButtonFace...) sang #RRGGBB để Pillow đọc được."""
    return "#{:02X}{:02X}{:02X}".format(*(c >> 8 for c in widget.winfo_rgb(str(color))))


def _lighten(color: str) -> str:
    rgb = ImageColor.getrgb(color)
    target = 0 if sum(rgb) > 600 else 255  # Nút sáng màu thì tối đi, nút tối thì sáng lên
    return "#{:02X}{:02X}{:02X}".format(*(int(c + (target - c) * 0.12) for c in rgb))


class RoundButton(tk.Label):
    """Dùng thay tk.Button với cùng các tham số thường gặp, nhưng có góc bo tròn."""

    _OWN = ("bg", "background", "padx", "pady", "command", "state")
    _IGNORED = ("relief", "bd", "borderwidth", "activebackground", "activeforeground")

    def __init__(self, parent, radius: int = 8, **options):
        self._opts = {"bg": "#383A40", "padx": 8, "pady": 4, "command": None, "state": "normal"}
        self._radius = radius
        self._hover = self._focused = False
        self._shown = None
        self._photo = None
        super().__init__(parent, bd=0, highlightthickness=0, padx=0, pady=0, compound="center", takefocus=1)
        self.configure(**options)
        self.bind("<Configure>", lambda _e: self._render())
        self.bind("<Enter>", lambda _e: self._set_flag("_hover", True))
        self.bind("<Leave>", lambda _e: self._set_flag("_hover", False))
        self.bind("<FocusIn>", lambda _e: self._set_flag("_focused", True))
        self.bind("<FocusOut>", lambda _e: self._set_flag("_focused", False))
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<space>", lambda _e: self.invoke())

    def configure(self, cnf=None, **kw):
        options = {**(cnf or {}), **kw}
        if not options:
            return super().configure()
        before = dict(self._opts)
        for name in self._IGNORED:
            options.pop(name, None)
        for name in self._OWN:
            if name in options:
                self._opts["bg" if name == "background" else name] = options.pop(name)
        # Giao diện đặt lại màu nút ở từng khung hình: không có gì đổi thì khỏi vẽ lại
        options = {k: v for k, v in options.items() if str(super(RoundButton, self).cget(k)) != str(v)}
        if options:
            super().configure(**options)
        if options or self._opts != before or self._shown is None:
            self._render()

    config = configure

    def cget(self, key):
        key = "bg" if key == "background" else key
        return self._opts[key] if key in self._opts else super().cget(key)

    __getitem__ = cget

    def invoke(self):
        if self._opts["state"] != "disabled" and callable(self._opts["command"]):
            return self._opts["command"]()

    def _on_release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def _set_flag(self, name: str, value: bool):
        setattr(self, name, value)
        self._render()

    def _render(self):
        text, font_spec = str(super().cget("text")), str(super().cget("font"))
        text_w = self.tk.getint(self.tk.call("font", "measure", font_spec, "-displayof", self._w, text))
        text_h = self.tk.getint(self.tk.call("font", "metrics", font_spec, "-displayof", self._w, "-linespace"))
        need_w = text_w + 2 * int(self._opts["padx"]) + 4
        need_h = text_h + 2 * int(self._opts["pady"]) + 2
        # Nút được kéo giãn (fill="x") thì ảnh nền phải rộng theo kích thước thật
        w = self.winfo_width() if self.winfo_width() > 1 else need_w
        h = self.winfo_height() if self.winfo_height() > 1 else need_h
        disabled = self._opts["state"] == "disabled"
        fill = _hex(self, self._opts["bg"])
        if self._hover and not disabled:
            fill = _lighten(fill)
        outside = _hex(self, self.master.cget("bg"))
        border = "#93C5FD" if self._focused else ""
        state = (need_w, need_h, w, h, fill, outside, border)
        if state == self._shown:
            return
        self._shown = state
        self._photo = ImageTk.PhotoImage(
            _round_rect_pil(w, h, min(self._radius, h // 2), fill, outside, border), master=self
        )
        super().configure(image=self._photo, width=need_w, height=need_h, bg=outside)


def round_corners(widget, radius: int = 10):
    """Che 4 góc vuông của một widget bằng góc cong cùng màu nền phía sau."""
    corners = []
    for relx, rely, anchor in ((0, 0, "nw"), (1, 0, "ne"), (0, 1, "sw"), (1, 1, "se")):
        lbl = tk.Label(widget, bd=0, highlightthickness=0, padx=0, pady=0)
        lbl.place(relx=relx, rely=rely, anchor=anchor, bordermode="outside")
        corners.append(lbl)
    widget._round_corners = (radius, corners)
    _paint_corners(widget)


def _paint_corners(widget):
    radius, corners = widget._round_corners
    border = _hex(widget, widget.cget("highlightbackground")) if int(str(widget.cget("highlightthickness"))) else ""
    if border:
        widget.configure(highlightcolor=border)  # Viền không đổi màu khi khung được chọn
    size = radius * 2
    img = _round_rect_pil(
        size, size, radius, _hex(widget, widget.cget("bg")), _hex(widget, widget.master.cget("bg")), border
    )
    boxes = ((0, 0), (radius, 0), (0, radius), (radius, radius))
    for lbl, (x, y) in zip(corners, boxes):
        lbl.photo = ImageTk.PhotoImage(img.crop((x, y, x + radius, y + radius)), master=widget)
        lbl.configure(image=lbl.photo)
        lbl.lift()


def refresh_rounded(widget):
    """Tô lại mọi góc bo bên trong widget sau khi đổi màu giao diện."""
    for child in widget.winfo_children():
        if isinstance(child, RoundButton):
            child._render()
        elif hasattr(child, "_round_corners"):
            _paint_corners(child)
        refresh_rounded(child)


def round_window(win):
    """Bo góc cửa sổ không viền (Windows 11; bản cũ hơn giữ góc vuông)."""
    try:
        win.update_idletasks()
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(win.frame(), 16)), 33, ctypes.byref(value), ctypes.sizeof(value)
        )
    except Exception:
        pass


def canvas_round_rect(canvas, x0, y0, x1, y1, radius, **options):
    """Hình chữ nhật bo góc trên Canvas (nhận fill, outline, width như create_rectangle)."""
    r = max(0.0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
    points = (
        x0 + r, y0, x0 + r, y0, x1 - r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1 - r,
        x1, y1, x1 - r, y1, x1 - r, y1, x0 + r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y1 - r,
        x0, y0 + r, x0, y0 + r, x0, y0,
    )
    return canvas.create_polygon(points, smooth=True, **options)
