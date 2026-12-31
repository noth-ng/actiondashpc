import os as _os, sys as _sys, datetime as _dt
# numpy mở sẵn một luồng cho mỗi nhân CPU và giữ hơn 600 MB cho chúng; app chỉ vẽ biểu đồ nên một luồng là đủ.
# Phải đặt trước khi bất kỳ tệp nào nạp numpy.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    _os.environ.setdefault(_name, "1")
try:
    _bdir = _os.path.dirname(_os.path.abspath(_sys.executable)) if getattr(_sys, "frozen", False) else _os.path.dirname(_os.path.abspath(__file__))
    _trace_path = _os.path.join(_bdir, "startup_trace.log")
    # Giới hạn kích thước log khởi động (~256 KB) để tệp không phình to mãi
    _trace_mode = "w" if (_os.path.exists(_trace_path) and _os.path.getsize(_trace_path) > 256_000) else "a"
    with open(_trace_path, _trace_mode, encoding="utf-8") as _tf:
        _tf.write(f"[{_dt.datetime.now()}] START argv={_sys.argv}\n")
except Exception:
    pass

from backup_transfer import BackupError, app_icon_filename, create_backup_zip, restore_backup_zip
from focus_mode import FocusModeManager, FocusModeWindow
from date_range import (
    WEEKDAY_NAMES, WEEKDAYS, format_day, format_range, group_days, is_whole_month, last_30_days, month_of, range_name,
    shift_range,
)
import dialogs
from hotkeys import GlobalHotkeys
from icons import ICON_SIZE, download_site_icon, extract_app_icon, fit_icon, generic_app_icon, private_browsing_icon
from rounded import RoundButton, canvas_round_rect, refresh_rounded, round_corners
from brand_colors import find_brand_color, get_brand_color, is_light_color, mark_windows_program, set_icon_color, visible_on
from concurrent.futures import ThreadPoolExecutor
import ctypes
from datetime import date, datetime, timedelta
import functools
import gc
import math
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, font as tkfont
import traceback
import unicodedata
import winreg

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

def _log_boot_crash(prefix, err_text):
    try:
        base = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(base, "boot_crash.log"), "a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now()} [{prefix}] ===\n{err_text}\n")
    except Exception:
        pass

sys.excepthook = lambda et, ev, tb: _log_boot_crash("MAIN", "".join(traceback.format_exception(et, ev, tb)))
if hasattr(threading, "excepthook"):
    threading.excepthook = lambda a: _log_boot_crash("THREAD", "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.figure import Figure
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import Wedge
from matplotlib import rcParams
from matplotlib.patches import FancyBboxPatch
import numpy as np

rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]  # Cùng phông chữ với phần còn lại của app
from PIL import Image, ImageDraw, ImageFont, ImageTk
from PIL.PngImagePlugin import PngInfo
import psutil
import pystray

from screen_time import ScreenTimeTracker, canonicalize_website
from usage_log import PRIVATE_SITE_NAME, UsageDatabase, _get_base_dir

APP_VERSION = "1.2"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "ActionDashPC"
MUTEX_NAME = "Local\\ActionDashPC_SingleInstance"
SHOW_EVENT_NAME = "Local\\ActionDashPC_ShowWindow"

APP_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
try:
    os.chdir(APP_DIR)
except Exception:
    pass

ANIM_DURATION = 1.1          # Thời gian hiệu ứng biểu đồ cột & biểu đồ vòng giờ
DONUT_ANIM_DURATION = 0.65   # Thời gian hiệu ứng biểu đồ tròn "Phân tích sử dụng"
BAR_SLIDE_DURATION = 0.5     # Thời gian đường chấm trượt sang cột vừa chọn
BAR_DIM_ALPHA = 0.42         # Độ mờ của các cột không được chọn
FRAME_INTERVAL_MS = 16       # ~ FPS mượt và tiết kiệm CPU

BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "opera.exe",
    "opera_gx.exe",
    "firefox.exe",
    "coccoc.exe",
    "browser.exe",
    "vivaldi.exe",
    "arc.exe",
    "waterfox.exe",
    "tor.exe",
    "chromium.exe",
}

NOISE_TAB_PREFIXES = (
    "tab mới",
    "new tab",
    "cài đặt",
    "settings",
    "tiện ích mở rộng",
    "extensions",
    "lịch sử",
    "history",
    "tệp đã tải xuống",
    "downloads",
    "dấu trang",
    "bookmarks",
    "about:",
    "chrome://",
    "edge://",
    "brave://",
    "opera://",
    "file://",
    "localhost",
    "127.0.0.1",
    "cửa sổ mới",
    "new window",
    "không có tiêu đề",
    "untitled",
)

LOCAL_FILE_EXTS = (
    ".html", ".htm", ".pdf", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".mp4", ".mkv", ".mp3", ".wav", ".doc", ".docx", ".xls", ".xlsx", ".ppt",
    ".pptx", ".zip", ".rar", ".7z", ".py", ".cpp", ".c", ".js", ".json",
)

SITE_DOMAIN_MAP = {
    "youtube": "youtube.com",
    "youtube music": "music.youtube.com",
    "facebook": "facebook.com",
    "messenger": "messenger.com",
    "chatgpt": "chatgpt.com",
    "openai": "openai.com",
    "gemini": "gemini.google.com",
    "google gemini": "gemini.google.com",
    "claude": "claude.ai",
    "claude ai": "claude.ai",
    "perplexity": "perplexity.ai",
    "deepseek": "chat.deepseek.com",
    "grok": "grok.com",
    "copilot": "copilot.microsoft.com",
    "github": "github.com",
    "gitlab": "gitlab.com",
    "stack overflow": "stackoverflow.com",
    "stackoverflow": "stackoverflow.com",
    "google docs": "docs.google.com",
    "google sheets": "sheets.google.com",
    "google slides": "slides.google.com",
    "google drive": "drive.google.com",
    "google meet": "meet.google.com",
    "google translate": "translate.google.com",
    "google dịch": "translate.google.com",
    "google maps": "maps.google.com",
    "google search": "google.com",
    "google": "google.com",
    "gmail": "mail.google.com",
    "outlook": "outlook.live.com",
    "tiktok": "tiktok.com",
    "netflix": "netflix.com",
    "twitch": "twitch.tv",
    "spotify": "open.spotify.com",
    "soundcloud": "soundcloud.com",
    "zalo web": "chat.zalo.me",
    "zalo": "chat.zalo.me",
    "telegram": "web.telegram.org",
    "discord": "discord.com",
    "reddit": "reddit.com",
    "x": "x.com",
    "twitter": "x.com",
    "instagram": "instagram.com",
    "threads": "threads.net",
    "linkedin": "linkedin.com",
    "pinterest": "pinterest.com",
    "notion": "notion.so",
    "figma": "figma.com",
    "canva": "canva.com",
    "trello": "trello.com",
    "zoom": "zoom.us",
    "wikipedia": "wikipedia.org",
    "shopee": "shopee.vn",
    "lazada": "lazada.vn",
    "tiki": "tiki.vn",
    "vnexpress": "vnexpress.net",
    "dân trí": "dantri.com.vn",
    "dantri": "dantri.com.vn",
    "tuổi trẻ": "tuoitre.vn",
    "tuoitre": "tuoitre.vn",
    "thanh niên": "thanhnien.vn",
    "thanhnien": "thanhnien.vn",
    "kenh14": "kenh14.vn",
    "genk": "genk.vn",
    "tinh tế": "tinhte.vn",
    "tinhte": "tinhte.vn",
    "voz": "voz.vn",
    "chess.com": "chess.com",
    "lichess": "lichess.org",
    "luyện code": "luyencode.net",
    "luyencode": "luyencode.net",
    "leetcode": "leetcode.com",
    "codeforces": "codeforces.com",
    "hackerrank": "hackerrank.com",
    "coursera": "coursera.org",
    "udemy": "udemy.com",
    "w3schools": "w3schools.com",
    "geeksforgeeks": "geeksforgeeks.org",
    "medium": "medium.com",
}


DOMAIN_REGEX = re.compile(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateEventW.restype = ctypes.c_void_p
kernel32.OpenEventW.restype = ctypes.c_void_p
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
kernel32.WaitForSingleObject.restype = ctypes.c_ulong
kernel32.SetEvent.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
kernel32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
kernel32.SetProcessWorkingSetSize.restype = ctypes.c_bool

THEMES = {
    "dark": {
        "bg": "#1E1F22",
        "card": "#2B2D31",
        "pill": "#383A40",
        "sub_card": "#232529",
        "fg": "#F2F3F5",
        "sub_fg": "#949BA4",
        "accent": "#58A6FF",
        "accent_active": "#FFB020",
        "accent2": "#3FB950",
        "accent3": "#A371F7",
        "radar": "#FF2E4C",
        "danger": "#FF4D6D",
        "border": "#3A3D44",
        "row_hover": "#32353B",
        "row_sel": "#363D49",
        "slices": ["#FF2E4C", "#C8963E", "#6A994E", "#4A6FA5", "#845EF7", "#2A7B88"],
    },
    "light": {
        "bg": "#F2F4F8",
        "card": "#FFFFFF",
        "pill": "#E9ECEF",
        "sub_card": "#F8F9FA",
        "fg": "#1A1D20",
        "sub_fg": "#5F6368",
        "accent": "#1971C2",
        "accent_active": "#F59F00",
        "accent2": "#2B8A3E",
        "accent3": "#7048E8",
        "radar": "#E03131",
        "danger": "#E03131",
        "border": "#DEE2E6",
        "row_hover": "#F1F3F5",
        "row_sel": "#E7F5FF",
        "slices": ["#E03131", "#D97706", "#2B8A3E", "#1971C2", "#7048E8", "#0B7285"],
    },
}


def get_resource_path(relative_path: str) -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative_path)


def get_chart_dpi(root_widget: tk.Tk) -> int:
    try:
        scale = root_widget.winfo_fpixels("1i") / 96.0
        return max(115, min(155, int(round(115 * scale))))
    except Exception:
        return 120


def sanitize_tk_text(text: str) -> str:
    if not text:
        return ""
    return "".join(ch for ch in str(text) if ord(ch) <= 0xFFFF)


def truncate_text(text: str, max_chars: int) -> str:
    s = sanitize_tk_text(text)
    if max_chars <= 3 or len(s) <= max_chars:
        return s
    return s[: max_chars - 1].rstrip() + "…"


@functools.lru_cache(maxsize=16)
def _measure_font(font_spec: str) -> tkfont.Font:
    return tkfont.Font(font=font_spec)


def fit_text(label, *choices: str, width: int | None = None) -> str:
    """Câu đầu tiên vừa bề rộng thật của nhãn (đúng cả khi Windows phóng to chữ); không câu nào vừa thì cắt câu cuối."""
    width = width or label.winfo_width() - 2
    measure = _measure_font(str(label.cget("font"))).measure
    for text in map(sanitize_tk_text, choices):
        if width <= 20 or measure(text) <= width:
            return text
    while text and measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def fold_text(text: str) -> str:
    """Chữ thường không dấu, để gõ 'tai lieu' vẫn tìm ra 'Tài liệu'."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def is_browser_app(exe_name: str, category: str = "") -> bool:
    return exe_name.lower() in BROWSER_EXES or category.strip().lower() == "trình duyệt"


@functools.lru_cache(maxsize=4096)
def is_real_website_title(sub_title: str) -> bool:
    s = sanitize_tk_text(sub_title).strip().lower()
    if not s or len(s) < 2:
        return False
    for prefix in NOISE_TAB_PREFIXES:
        if s == prefix or s.startswith(prefix):
            return False
    if s.endswith(LOCAL_FILE_EXTS):
        return False
    return True


@functools.lru_cache(maxsize=4096)
def resolve_site_domain(sub_title: str) -> str | None:
    s = sanitize_tk_text(sub_title).strip().lower()
    if not s:
        return None
    if s in SITE_DOMAIN_MAP:
        return SITE_DOMAIN_MAP[s]
    for key, dom in SITE_DOMAIN_MAP.items():
        if len(key) >= 4 and (s.startswith(key + " ") or s.endswith(" " + key) or f" {key} " in f" {s} "):
            return dom
    m = DOMAIN_REGEX.search(s)
    if m:
        cand = m.group(1).lower()
        if not cand.endswith(LOCAL_FILE_EXTS) and not cand.endswith(".exe"):
            return cand
    return None


def is_mouse_button_down() -> bool:
    # Kiểm cả hai nút vì người thuận tay trái có thể đã đổi nút chuột
    return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02))


def set_widget(widget, **options):
    """Như widget.config() nhưng bỏ qua những gì không đổi, để không vẽ lại vô ích ở từng khung hình."""
    changed = {k: v for k, v in options.items() if str(widget.cget(k)) != str(v)}
    if changed:
        widget.config(**changed)


def set_window_redraw(widget, enabled: bool):
    """Tạm ngừng hoặc cho phép Windows cập nhật hình của widget và mọi thứ bên trong."""
    hwnd = ctypes.c_void_p(widget.winfo_id())
    ctypes.windll.user32.SendMessageW(hwnd, 0x000B, ctypes.c_void_p(int(enabled)), None)  # WM_SETREDRAW
    if enabled:
        # RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW
        ctypes.windll.user32.RedrawWindow(hwnd, None, None, 0x0001 | 0x0080 | 0x0100)


def format_duration(seconds: int) -> str:
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}g {minutes}p"
    if minutes > 0:
        return f"{minutes}p {secs}s"
    return f"{secs}s"


def format_vn_natural(seconds: int) -> str:
    if seconds <= 0:
        return "0 phút"
    if seconds < 60:
        return f"{seconds} giây"
    total_mins = seconds // 60
    hours = total_mins // 60
    mins = total_mins % 60
    if hours > 0:
        return f"{hours} giờ, {mins} phút" if mins > 0 else f"{hours} giờ"
    return f"{mins} phút"


def format_axis_time(seconds: int) -> str:
    """Nhãn ngắn cho cột mốc giờ: 0, 30p, 1g, 1g30, 40g."""
    hours, mins = seconds // 3600, seconds % 3600 // 60
    if not hours:
        return f"{mins}p" if mins else "0"
    return f"{hours}g{mins:02d}" if mins else f"{hours}g"


def format_vn_hour_name(hour: int) -> str:
    if hour == 0:
        return "nửa đêm"
    if hour < 12:
        return f"{hour} Sáng"
    if hour == 12:
        return "giữa trưa"
    return f"{hour - 12} Chiều"


def format_pct_badge(pct_val: float) -> str:
    if 0 < pct_val < 1.0:
        return "<1%"
    return f"{round(pct_val)}%"


def get_site_badge_color(title: str) -> str:
    return get_brand_color(title)


def resolve_visual_brand(name: str, theme_dict: dict) -> str:
    """Màu chủ đạo của một mục; mục không có icon riêng dùng chung màu với phần "Khác" của biểu đồ tròn."""
    return visible_on(find_brand_color(name) or theme_dict["slices"][-1], theme_dict["card"])


def create_fallback_tray_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((4, 4, 60, 60), radius=14, fill="#1971C2")
    draw.ellipse((16, 16, 48, 48), outline="#FFFFFF", width=5)
    draw.line((32, 32, 32, 21), fill="#69DB7C", width=4)
    draw.line((32, 32, 41, 32), fill="#69DB7C", width=4)
    return img


def load_app_icon() -> Image.Image:
    ico_path = get_resource_path("app.ico")
    if os.path.exists(ico_path):
        try:
            return Image.open(ico_path).convert("RGBA")
        except Exception:
            pass
    return create_fallback_tray_image()


@functools.lru_cache(maxsize=1)
def _fallback_letter_font():
    try:
        return ImageFont.truetype("segoeuib.ttf", 68)
    except OSError:
        return ImageFont.load_default(68)


def create_fallback_pil_icon(label_name: str, size=(32, 32), custom_color: str | None = None) -> Image.Image:
    color = custom_color or get_brand_color(label_name)
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((8, 8, 120, 120), radius=36, fill=color)
    letter = label_name[0].upper() if label_name else "?"
    text_col = "#0F172A" if is_light_color(color) else "#FFFFFF"
    draw.text((64, 64), letter, fill=text_col, font=_fallback_letter_font(), anchor="mm")
    return img.resize(size, Image.Resampling.LANCZOS)


class FaviconManager:
    """Tải và lưu bộ nhớ đệm logo trang web (favicon) bất đồng bộ trên đĩa & RAM."""

    def __init__(self, on_ready_callback=None):
        self.cache_dir = os.path.join(_get_base_dir(), "favicons")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.on_ready_callback = on_ready_callback
        self._lock = threading.Lock()
        self._pil_cache: dict[str, Image.Image] = {}
        self._in_flight: set[str] = set()
        self._retry_after: dict[str, float] = {}  # Tải hỏng (vd. mất mạng) thì 10 phút sau thử lại
        self._old_low_res: set[str] = set()       # Icon 48px của phiên bản cũ, cần tải lại bản nét hơn
        self._executor = ThreadPoolExecutor(max_workers=4)

    def _disk_path(self, domain: str) -> str:
        safe_name = re.sub(r"[^a-z0-9.-]", "_", domain.lower())
        return os.path.join(self.cache_dir, f"{safe_name}.png")

    def get_cached_pil(self, domain: str) -> Image.Image | None:
        dom = domain.lower().strip()
        with self._lock:
            if dom in self._pil_cache:
                return self._pil_cache[dom]

        disk_file = self._disk_path(dom)
        if os.path.exists(disk_file):
            try:
                with Image.open(disk_file) as saved:
                    is_old = saved.info.get("ActionDash") != "2"
                    img = saved.convert("RGBA")
                with self._lock:
                    if is_old:
                        self._old_low_res.add(dom)
                    self._pil_cache[dom] = img
                return img
            except Exception:
                pass
        return None

    def request_favicon(self, domain: str | None, ask_site: bool = False):
        if not domain:
            return
        dom = domain.lower().strip()
        with self._lock:
            if dom in self._in_flight or time.monotonic() < self._retry_after.get(dom, 0.0):
                return
            if dom not in self._old_low_res and (dom in self._pil_cache or os.path.exists(self._disk_path(dom))):
                return
            self._in_flight.add(dom)

        self._executor.submit(self._download_worker, dom, ask_site)

    def _download_worker(self, domain: str, ask_site: bool):
        loaded_img = download_site_icon(domain, ask_site)
        if loaded_img is not None:
            # Không phóng to ảnh nhỏ ở đây: phóng rồi thu lại chỉ làm mờ thêm
            loaded_img = fit_icon(loaded_img, min(ICON_SIZE, max(loaded_img.size)))

        with self._lock:
            self._in_flight.discard(domain)
            if loaded_img is not None:
                self._pil_cache[domain] = loaded_img
                self._old_low_res.discard(domain)
            else:
                self._retry_after[domain] = time.monotonic() + 600

        if loaded_img is not None:
            try:
                meta = PngInfo()
                meta.add_text("ActionDash", "2")
                loaded_img.save(self._disk_path(domain), format="PNG", pnginfo=meta)
            except Exception:
                pass
            if self.on_ready_callback:
                self.on_ready_callback(domain)


def site_display_name(raw_sub_title: str) -> tuple[str, str]:
    """Tên và loại của trang để hiện trong danh sách."""
    name, category = canonicalize_website(raw_sub_title)
    return sanitize_tk_text(name).strip(), category


def build_unified_items(
    raw_daily_rows: list[tuple],
    window_breakdown: dict[str, list[tuple[str, str, int]]],
    limits_map: dict[str, int],
) -> tuple[list[dict], dict[str, list[tuple[str, str, int]]]]:
    unified: list[dict] = []
    web_agg: dict[str, dict] = {}
    remaining_sub_map: dict[str, list[tuple[str, str, int]]] = {}

    for exe_name, app_name, category, sec, limit_min, exe_path in raw_daily_rows:
        exe_key = str(exe_name)
        clean_app = sanitize_tk_text(app_name)
        sub_items = window_breakdown.get(exe_key, [])

        if is_browser_app(exe_key, category) and sub_items:
            promoted_sec_total = 0
            non_web_agg: dict[str, list] = {}

            for raw_sub_title, raw_sub_cat, sub_sec in sub_items:
                clean_brand, brand_cat = site_display_name(raw_sub_title)
                is_private = clean_brand == PRIVATE_SITE_NAME

                if is_real_website_title(clean_brand):
                    promoted_sec_total += sub_sec
                    norm_key = f"web::{clean_brand.lower()}"
                    if norm_key not in web_agg:
                        web_agg[norm_key] = {
                            "key": norm_key,
                            "name": clean_brand,
                            "category": brand_cat or "Trang web",
                            "seconds": 0,
                            "limit_min": limits_map.get(norm_key),
                            "exe_path": None,
                            "is_web": True,
                            "domain": None if is_private else resolve_site_domain(clean_brand),
                            "browsers": [],
                            "parent_exe": exe_key,
                        }
                    web_agg[norm_key]["seconds"] += sub_sec
                    if clean_app not in web_agg[norm_key]["browsers"]:
                        web_agg[norm_key]["browsers"].append(clean_app)
                else:
                    lbl = clean_brand or sanitize_tk_text(raw_sub_title)
                    if lbl not in non_web_agg:
                        non_web_agg[lbl] = [lbl, raw_sub_cat, 0]
                    non_web_agg[lbl][2] += sub_sec

            rem_browser_sec = max(0, int(sec) - promoted_sec_total)
            if rem_browser_sec > 0:
                display_browser = f"{clean_app} (Tab khác)" if promoted_sec_total > 0 else clean_app
                unified.append({
                    "key": exe_key,
                    "name": display_browser,
                    "category": category or "Trình duyệt",
                    "seconds": rem_browser_sec,
                    "limit_min": limit_min,
                    "exe_path": exe_path,
                    "is_web": False,
                    "domain": None,
                    "browsers": [],
                    "parent_exe": exe_key,
                })
                if non_web_agg:
                    remaining_sub_map[exe_key] = sorted(
                        (tuple(v) for v in non_web_agg.values()),
                        key=lambda x: x[2],
                        reverse=True,
                    )
        else:
            unified.append({
                "key": exe_key,
                "name": clean_app,
                "category": category or "Ứng dụng",
                "seconds": int(sec),
                "limit_min": limit_min,
                "exe_path": exe_path,
                "is_web": False,
                "domain": None,
                "browsers": [],
                "parent_exe": exe_key,
            })
            if sub_items:
                remaining_sub_map[exe_key] = sub_items

    for w_item in web_agg.values():
        if w_item["seconds"] > 0:
            if w_item["browsers"]:
                w_item["category"] = f"Trang web • {', '.join(w_item['browsers'])}"
            unified.append(w_item)

    unified.sort(key=lambda item: item["seconds"], reverse=True)
    return unified, remaining_sub_map


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            return bool(val and str(val).strip())
    except FileNotFoundError:
        return False


def set_autostart(enable: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            exe_path = f'"{os.path.abspath(sys.executable)}" --minimized'
            winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, exe_path)
        else:
            try:
                winreg.DeleteValue(key, APP_REG_NAME)
            except FileNotFoundError:
                pass


def sync_autostart_path():
    if not getattr(sys, "frozen", False):
        return
    try:
        if is_autostart_enabled():
            expected = f'"{os.path.abspath(sys.executable)}" --minimized'
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                current, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            if str(current).strip().lower() != expected.lower():
                set_autostart(True)
    except Exception:
        pass


def get_item_hourly_map(
    db, date_str: str, item_key: str, end_date: str | None = None
) -> tuple[dict[int, int], bool]:
    """Phân bổ theo giờ của một mục, kèm cờ cho biết có phần nào là ước tính hay không.

    Trước 28/12/2026 app chỉ lưu tổng mỗi ngày của từng trang web. Phần chưa có giờ được chia theo
    các khung giờ trình duyệt đã chạy hôm đó (trừ đi phần đã biết là của trang nào).
    """
    if not item_key.startswith("web::"):
        return db.get_hourly_distribution(date_str, item_key, end_date), False

    def is_item(title: str) -> bool:
        return f"web::{site_display_name(title)[0].lower()}" == item_key

    result = {h: 0 for h in range(24)}
    day_rows, site_rows, browser_rows = db.get_site_hour_sources(date_str, end_date or date_str)

    missing: dict[tuple[str, str], int] = {}  # (ngày, trình duyệt) -> số giây chưa biết thuộc giờ nào
    for day, exe, title, sec in day_rows:
        if is_browser_app(exe, "") and is_item(title):
            missing[(day, exe)] = missing.get((day, exe), 0) + int(sec or 0)

    free: dict[tuple[str, str], dict[int, int]] = {}  # Giờ trình duyệt chạy mà chưa rõ của trang nào
    for day, hour, exe, sec in browser_rows:
        if (day, exe) in missing and 0 <= hour <= 23:
            free.setdefault((day, exe), {})[hour] = int(sec or 0)

    for day, hour, exe, title, sec in site_rows:
        if not 0 <= hour <= 23:
            continue
        hours = free.get((day, exe))
        if hours and hour in hours:
            hours[hour] -= sec
        if is_item(title):
            result[hour] += sec
            if (day, exe) in missing:
                missing[(day, exe)] -= sec

    estimated = False
    for day_exe, sec in missing.items():
        hours = {h: v for h, v in sorted(free.get(day_exe, {}).items()) if v > 0}
        total_free = sum(hours.values())
        if sec <= 0 or not total_free:
            continue
        estimated = True
        seen = given = 0
        for hour, room in hours.items():
            seen += room
            upto = round(sec * seen / total_free)  # Làm tròn dồn để tổng các giờ đúng bằng tổng của ngày
            result[hour] += upto - given
            given = upto
    return result, estimated


def get_item_day_totals(db, item_key: str, start: str, end: str) -> dict[str, int]:
    """Thời gian từng ngày của một mục trong danh sách, tính giống build_unified_items."""
    is_web = item_key.startswith("web::")
    totals = {} if is_web else {day: int(sec) for day, _exe, sec in db.get_app_rows(start, end, item_key)}
    if is_web or is_browser_app(item_key):
        for day, exe, title, sec in db.get_title_rows(start, end, None if is_web else item_key):
            if not is_browser_app(exe):
                continue
            name = site_display_name(title)[0]
            if is_web:
                if f"web::{name.lower()}" == item_key:
                    totals[day] = totals.get(day, 0) + int(sec)
            elif is_real_website_title(name):  # Đã tách thành mục riêng của trang web đó
                totals[day] = max(0, totals.get(day, 0) - int(sec))
    return totals


def sum_by_weekday(rows: list[tuple[str, str, int]]) -> list[tuple]:
    """Nhiều tuần liền nhau (ngày, nhãn thứ, số giây) -> tổng của từng thứ; chỉ một tuần thì giữ nguyên."""
    if len(rows) <= 7:
        return rows
    return [(i, rows[i][1], sum(r[2] for r in rows[i::7])) for i in range(7)]


def get_item_streak(db, item_key: str) -> tuple[int, int, str]:
    """(chuỗi ngày dùng liên tiếp hiện tại, chuỗi dài nhất, ngày dùng gần nhất) của ứng dụng hoặc trang web.

    Hôm nay chưa dùng thì chuỗi tính tới hôm qua vẫn còn, chỉ đứt khi bỏ trọn một ngày.
    """
    if item_key.startswith("web::"):
        used = {
            day for day, exe, title in db.get_title_dates()
            if is_browser_app(exe) and f"web::{site_display_name(title)[0].lower()}" == item_key
        }
    else:
        used = db.get_usage_dates(item_key)
    if not used:
        return 0, 0, ""

    longest = run = 0
    prev = None
    for day in sorted(datetime.strptime(d, "%Y-%m-%d").date() for d in used):
        run = run + 1 if prev and (day - prev).days == 1 else 1
        longest = max(longest, run)
        prev = day
    current = run if (datetime.now().date() - prev).days <= 1 else 0
    return current, longest, prev.isoformat()


# Biểu đồ vòng giờ (bán kính 0 - 1): vòng lưới trong cùng là 0 phút, giờ dùng nhiều nhất gần chạm viền ngoài
RADAR_ZERO_R = 0.2
RADAR_PEAK_R = 0.93


class BarChart:
    """Biểu đồ cột tối giản dùng chung cho tuần này, 7 tuần gần nhất và từng ứng dụng.

    Bên trái là các mốc giờ, nét đứt là mức sử dụng trung bình của những cột có dữ liệu. Số giờ của cột
    đang chọn nằm phía trên cột cao nhất, có đường chấm nối xuống cột đó. Chọn cột khác thì chỉ đổi vị trí
    và độ sáng của các phần có sẵn (không dựng lại biểu đồ) nên hiệu ứng trượt rất nhẹ.

    rows: [(khóa, nhãn dưới cột, số giây)]. previous: biểu đồ đang hiện, để trượt tiếp từ vị trí của nó.
    """

    def __init__(self, ax, t: dict, rows: list, color: str, previous: "BarChart | None" = None):
        self.ax, self.t, self.rows, self.color = ax, t, rows, color
        self.moving: list = []       # Các phần chuyển động, theo thứ tự vẽ từ dưới lên
        self.selected = object()     # Chưa chọn lần nào (None nghĩa là bỏ chọn, mọi cột đều sáng)
        self.shown = None            # (chiều cao, vị trí trượt) đã vẽ lần gần nhất
        self.pose = previous.pose if previous else None  # (vị trí đường chấm, độ sáng từng cột)
        fig = ax.figure
        fig.patch.set_facecolor(t["card"])
        ax.set_facecolor(t["card"])
        for old_text in list(fig.texts):
            old_text.remove()
        if not rows:  # Vừa chọn ứng dụng, dữ liệu tuần chưa tải xong
            ax.axis("off")
            return
        bottom, top = (0.17 if any("\n" in r[1] for r in rows) else 0.13), 0.90

        secs = [r[2] for r in rows]
        peak = max(max(secs), 60)
        fig_w, fig_h = fig.get_size_inches()
        axis_pt = fig_h * 72 * (top - bottom)
        # Chừa chỗ cho chấm tròn và dòng số giờ phía trên cột cao nhất, kể cả khi khung thấp
        y_max = peak * max(1.28, 1 / max(0.3, 1 - 28 / axis_pt))
        ax.set_xlim(-0.5, len(rows) - 0.5)
        ax.set_ylim(0, y_max)
        # Chia vạch theo số tròn, tối đa 5 vạch
        steps = (10, 20, 30, 60, 120, 180, 300, 600, 1200, 2400)
        step = next((m * 60 for m in steps if peak / (m * 60) <= 5), 2400 * 60)
        ticks = range(0, int(peak * 1.1) + 1, step)
        ax.set_yticks(ticks)
        ax.set_yticklabels([format_axis_time(v) for v in ticks])
        ax.tick_params(axis="y", colors=t["sub_fg"], labelsize=8, length=0, pad=4)
        # Lề trái vừa đủ cho mốc giờ dài nhất (vd. "1g40"), nếu không sẽ bị cắt mất số đầu
        renderer, fig_px = fig.canvas.get_renderer(), fig_w * fig.dpi
        label_px = max(lbl.get_window_extent(renderer).width for lbl in ax.get_yticklabels())
        left = max(0.12, (label_px + 6 * fig.dpi / 72) / fig_px)
        fig.subplots_adjust(left=left, right=0.98, bottom=bottom, top=top)
        ax.set_xticks(range(len(rows)))
        ax.set_xticklabels([r[1] for r in rows])
        ax.tick_params(axis="x", colors=t["sub_fg"], labelsize=7.5, length=3, pad=4)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(t["border"])

        used = [s for s in secs if s > 0]
        if len(used) > 1:
            average = sum(used) / len(used)
            ax.axhline(average, color=t["fg"], linewidth=1.0, alpha=0.6, dashes=(6, 5), zorder=1)
            fig.text(
                0.98, 0.98, f"- - -  Trung bình: {format_vn_natural(int(average))}",
                ha="right", va="top", color=t["sub_fg"], fontsize=8,
            )

        # Quy đổi điểm ảnh sang đơn vị trục để góc cột bo tròn đều dù trục ngang và dọc khác tỷ lệ
        x_per_pt = len(rows) / (fig_w * 72 * (0.98 - left))
        y_per_pt = y_max / axis_pt
        self.axis_px = fig_px * (0.98 - left)
        self.bar_w = min(9.0 * x_per_pt, 0.72)  # Nhiều cột (cả tháng) thì cột mảnh lại để không dính nhau
        self.aspect = y_per_pt / x_per_pt
        self.min_height = peak * 0.04  # Có dùng dù chỉ 1 phút vẫn thấy một vạch nhỏ; không dùng thì để trống
        self.bars = [
            (x, ax.add_patch(FancyBboxPatch(
                (x - self.bar_w / 2, 0), self.bar_w, self.min_height, boxstyle=self._bar_shape(self.min_height),
                mutation_aspect=self.aspect, facecolor=color, linewidth=0, zorder=2,
            )), sec)
            for x, (_key, _label, sec) in enumerate(rows) if sec > 0
        ]
        dot_y = peak + 5 * y_per_pt
        # Đường chấm nằm dưới các cột nên chỉ thấy phần từ chấm tròn xuống đỉnh cột đang chọn
        self.pointer, = ax.plot(
            [0, 0], [0, dot_y], color=color, linewidth=1.6, linestyle=(0, (1.2, 1.8)), dash_capstyle="butt",
            marker="o", markersize=5, markeredgewidth=0, markevery=[1], zorder=1.5, snap=False,
        )
        self.label = ax.text(
            0, dot_y + 4.5 * y_per_pt, "", ha="center", va="bottom", color=color, fontsize=10.5, fontweight="bold", zorder=3,
        )

    def _bar_shape(self, height: float) -> str:
        return f"round,pad=0,rounding_size={min(self.bar_w / 2, height / self.aspect / 2)}"

    def select(self, selected):
        """Chọn cột có khóa này (None: không chọn cột nào); vị trí mới được áp dụng dần trong update()."""
        if selected == self.selected:
            return
        self.selected, self.shown = selected, None
        self.origin, self.started = self.pose, time.perf_counter()
        if not self.rows:
            return
        for tick_lbl, row in zip(self.ax.get_xticklabels(), self.rows):
            chosen = row[0] == selected
            tick_lbl.set_color(self.t["fg" if chosen else "sub_fg"])
            tick_lbl.set_fontweight("bold" if chosen else "normal")
        # Ngày không dùng máy thì không có cột, cũng không hiện đường chấm
        self.target_x, self.target_sec = next(((x, sec) for x, _bar, sec in self.bars if self.rows[x][0] == selected), (None, 0))
        self.target_lit = [1.0 if selected is None or row[0] == selected else 0.0 for row in self.rows]
        pointed = []
        self.pointer.set_visible(self.target_x is not None)
        self.label.set_visible(self.target_x is not None)  # Trước khi đo: nhãn đang ẩn luôn có bề rộng 0
        if self.target_x is not None:
            self.label.set_text(format_vn_natural(self.target_sec))
            width_px = self.label.get_window_extent(self.ax.figure.canvas.get_renderer()).width
            self.half_label = width_px / self.axis_px * len(self.rows) / 2
            pointed = [self.pointer, self.label]
        # Danh sách mới -> ảnh nền được lưu lại một lần với nhãn ngày vừa in đậm
        self.moving = [*pointed[:1], *(bar for _x, bar, _sec in self.bars), self.ax.spines["bottom"], *pointed[1:]]

    def update(self, grow: float, animated: bool) -> bool:
        """Đặt chiều cao cột (0 - 1) và vị trí đang trượt tới; trả về False nếu không có gì đổi để khỏi vẽ lại."""
        slide = 1.0
        if animated and self.origin:
            slide = 1.0 - (1.0 - min(1.0, (time.perf_counter() - self.started) / BAR_SLIDE_DURATION)) ** 3
        if self.shown == (grow, slide):
            return False
        grown = self.shown is None or self.shown[0] != grow
        self.shown = (grow, slide)
        if not self.rows:
            return True
        old_x, old_lit = self.origin or (None, self.target_lit)
        if len(old_lit) != len(self.rows):
            old_lit = self.target_lit
        lit = [old + (new - old) * slide for old, new in zip(old_lit, self.target_lit)]
        for x, bar, sec in self.bars:
            bar.set_alpha(BAR_DIM_ALPHA + (1.0 - BAR_DIM_ALPHA) * lit[x])
            if grown:
                height = max(sec * grow, self.min_height)
                bar.set_boxstyle(self._bar_shape(height))
                bar.set_height(height)
        x = self.target_x
        if x is not None:
            if old_x is not None:
                x = old_x + (x - old_x) * slide
            self.pointer.set_xdata([x, x])
            # Dòng số giờ không tràn ra ngoài khung khi chọn cột đầu hoặc cuối
            self.label.set_x(min(max(x, self.half_label - 0.5), len(self.rows) - 0.5 - self.half_label))
            if grown:
                self.label.set_text(format_vn_natural(int(round(self.target_sec * grow))))
        self.pose = (x, lit)
        return True

    @property
    def settled(self) -> bool:
        return self.shown == (1.0, 1.0)


class ActionDashApp:
    def __init__(self, root: tk.Tk, show_event=None):
        self.root = root
        self.show_event = show_event
        self.root.title(f"ActionDash PC {APP_VERSION} — Theo dõi thời gian sử dụng thiết bị")
        self.root.geometry("1260x800")
        self.root.minsize(480, 560)
        self.root.report_callback_exception = self._handle_tk_exception

        app_pil = load_app_icon()
        self.window_icon = ImageTk.PhotoImage(app_pil.resize((32, 32), Image.Resampling.LANCZOS))
        self.root.iconphoto(True, self.window_icon)

        self.theme_name = "dark"
        self.tray_icon = None
        self._layout_mode = None  # "wide" | "medium" | "compact"
        self._resize_after_id = None
        # Nội dung đang hiện của từng biểu đồ, để không dựng lại khi không đổi (None: phải dựng lại)
        self._week_chart_state = None
        self._mid_chart_state = None
        self._donut_state = None
        self._chart_backgrounds: dict = {}  # Khung vẽ -> (các phần chuyển động, ảnh nền không có chúng)
        self._radar_parts = None        # (giao diện + kích thước, các phần cần cập nhật của biểu đồ vòng giờ)
        self._donut_size = None         # Kích thước mà khung biểu đồ tròn đã được canh vừa
        self._part_runs = {}            # Từng phần: (nội dung đang hiện, lượt hiệu ứng đã vẽ nó)
        self._laid_out_size = None      # Kích thước cửa sổ đã sắp xếp nội dung gần nhất
        self._was_zoomed = False
        self._redraw_paused = False     # Đang tạm ngừng cập nhật màn hình để sắp xếp lại
        self._header_layout = (None, False)  # (nút nằm dòng riêng, cửa sổ hẹp)
        self._header_rows: list = []    # Các nút đang nằm trên từng dòng

        self.list_icon_cache: dict[str, ImageTk.PhotoImage] = {}
        self.sub_icon_cache: dict[str, ImageTk.PhotoImage] = {}
        self.donut_icon_cache: dict[str, np.ndarray] = {}
        self._item_pil: dict[str, Image.Image] = {}  # Ảnh gốc của mục, để tạo icon biểu đồ tròn khi cần
        self._icons_to_save: list[tuple[str, str]] = []
        self._icon_files_checked: set[str] = set()
        self.fallback_used: set[str] = set()
        self.favicon_applied: dict[str, Image.Image] = {}  # Mục -> ảnh đang dùng, để thay khi có bản nét hơn
        self._favicon_refresh_scheduled = False
        self._exe_lookup_attempted: set[str] = set()
        self._app_pil_cache: dict[tuple[str, str], Image.Image | None] = {}
        self._proc_exe_map: dict[str, str] | None = None
        self._proc_exe_map_ts = 0.0
        self._day_items_cache: dict[str, tuple[list[dict], dict]] = {}
        self._is_fetching_data = False
        self._load_generation = 0
        self._last_error_dialog_ts = 0.0
        self._bg_tick_counter = 0

        self.favicon_mgr = FaviconManager(on_ready_callback=self._on_favicon_ready)

        self.week_offset = 0
        self.selected_date = datetime.now().strftime("%Y-%m-%d")
        self._today_str = self.selected_date

        self.week_chart_mode = "day"    # "day" (T2 - CN), "weeks" (7 tuần gần nhất) hoặc "range" (khoảng ngày)
        self.custom_range: tuple[date, date] | None = None  # Khoảng ngày đang xem ở chế độ "range"
        self.range_pick: tuple[date, date] | None = None    # Cột đang chọn trong khoảng đó (None: xem tổng)
        self.picked_weekday: int | None = None  # Thứ đang chọn khi biểu đồ giữa cộng dồn 7 tuần
        self.mid_chart_mode = "radar"   # "radar" hoặc "app"
        self.donut_mode = "day"         # "day" hoặc "week"
        self.donut_scope = "all"        # "all" hoặc "web"
        self.list_mode = "day"          # "day" hoặc "week"
        # Bấm lại cột đang chọn thì bỏ chọn: mọi phần hiện tổng của cả tuần (hoặc cả 7 tuần).
        # Khi vẽ luôn dùng snapshot["unselected"] để không lẫn với số liệu cũ trong lúc đang tải.
        self.unselected = False
        self._modes_before_unselect: tuple[str, str] | None = None  # (donut_mode, list_mode)
        self.selected_app_exe = None
        self.selected_app_name = None
        self.selected_parent_exe = None

        self.expanded_apps = set()
        self._list_filter = (None, "", [], {})  # (danh sách gốc, chữ đã lọc, kết quả), để không lọc lại mỗi lần vẽ
        self.list_hitboxes = []
        self._list_drawn = (0.0, 0.0)   # Khoảng cuộn đã vẽ của danh sách (chỉ vẽ các dòng nhìn thấy)
        self._list_progress = 1.0
        self.hovered_target = None

        self.hovered_radar_hour = None
        self._radar_hourly_map = {h: 0 for h in range(24)}
        self._radar_peak_hour = 0
        self._radar_peak_sec = 0
        self._radar_hour_r = np.full(24, RADAR_ZERO_R)
        self._radar_cursor_line = None
        self._radar_cursor_dot = None

        self.hovered_donut_exe = None
        self.donut_slices_meta = []

        self.snapshot = None
        self.is_loading = True
        self._is_animating = False
        self._anim_after_id = None
        self._anim_start_time = 0.0

        self._is_mid_animating = False
        self._mid_anim_after_id = None
        self._mid_anim_start_time = 0.0

        self._is_donut_animating = False
        self._donut_anim_after_id = None
        self._donut_anim_start_time = 0.0

        sync_autostart_path()
        self.db = UsageDatabase()
        self.focus_manager = FocusModeManager(on_state_changed=self._update_focus_btn_style)
        if hasattr(self.focus_manager, "attach_tk_root"):
            self.focus_manager.attach_tk_root(self.root)
        self.tracker = ScreenTimeTracker(
            self.db,
            on_limit_exceeded=self._schedule_limit_alert,
            idle_threshold=60,
            focus_manager=self.focus_manager,
            startup_delay=3.0 if "--minimized" in sys.argv else 0.0,
        )

        self._build_ui()
        self.apply_theme()
        self._setup_tray(app_pil)

        self._render_loading_state()

        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self.tracker.start()
        if self.show_event:
            threading.Thread(target=self._listen_show_signal, daemon=True).start()

        self.request_data_load(animate=True)
        self._auto_refresh()

        self.hotkeys = GlobalHotkeys({
            "focus": lambda: self._post(self._hotkey_focus),
            "pomodoro": lambda: self._post(self._hotkey_pomodoro),
        })
        if self.focus_manager.hotkeys_enabled:
            self._start_hotkeys(quiet="--minimized" in sys.argv)

    def _post(self, callback):
        """Nhờ luồng giao diện chạy callback; bỏ qua nếu cửa sổ vừa bị đóng hẳn."""
        try:
            self.root.after(0, callback)
        except (RuntimeError, tk.TclError):
            pass

    def _handle_tk_exception(self, exc_type, exc_value, exc_tb):
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            base_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
            with open(os.path.join(base_dir, "crash_log.txt"), "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.now()} ---\n{err_msg}\n")
        except Exception:
            pass
        # Chỉ hiện hộp thoại lỗi tối đa 1 lần / 30 giây: lỗi xảy ra trong vòng lặp hiệu ứng
        # (60 khung hình/giây) trước đây làm bật hàng loạt hộp thoại chồng lên nhau.
        now_ts = time.monotonic()
        if now_ts - getattr(self, "_last_error_dialog_ts", 0.0) < 30.0:
            return
        self._last_error_dialog_ts = now_ts
        self._post(lambda: dialogs.showerror("Lỗi giao diện", f"Đã xảy ra lỗi:\n{exc_value}"))

    def _on_favicon_ready(self, _domain: str):
        if self._favicon_refresh_scheduled:
            return
        self._favicon_refresh_scheduled = True
        self.root.after(150, self._apply_downloaded_favicons)

    def _apply_downloaded_favicons(self):
        self._favicon_refresh_scheduled = False
        if not self.snapshot:
            return
        if not self._is_animating:
            self._draw_app_list(1.0)
            if not self._is_donut_animating:
                self._render_donut_section(raw_t=1.0, eased_t=1.0)
            if self.mid_chart_mode == "app" and not self._is_mid_animating:
                self._render_mid_chart(raw_t=1.0, eased_t=1.0)  # Màu cột theo icon vừa tải

    def _ensure_sub_favicon(self, sub_title: str):
        safe_sub = sanitize_tk_text(sub_title).strip()
        cache_key = f"sub::{safe_sub.lower()}"
        if safe_sub == PRIVATE_SITE_NAME:
            if cache_key not in self.sub_icon_cache:
                self.sub_icon_cache[cache_key] = ImageTk.PhotoImage(fit_icon(private_browsing_icon(), 20))
            return
        domain = self._site_domain(safe_sub)

        if domain:
            pil_fav = self.favicon_mgr.get_cached_pil(domain)
            self.favicon_mgr.request_favicon(domain)
            if pil_fav is not None:
                if self.favicon_applied.get(cache_key) is not pil_fav:
                    self.sub_icon_cache[cache_key] = ImageTk.PhotoImage(fit_icon(pil_fav, 20))
                    self.favicon_applied[cache_key] = pil_fav
                return

        if cache_key not in self.sub_icon_cache:
            fb = create_fallback_pil_icon(safe_sub, size=(20, 20), custom_color=get_site_badge_color(safe_sub))
            self.sub_icon_cache[cache_key] = ImageTk.PhotoImage(fb)

    def _ensure_item_icons(self, item: dict):
        key = item["key"]
        label_name = item["name"]

        if item.get("is_web") and label_name == PRIVATE_SITE_NAME:
            if key not in self.list_icon_cache:
                self._set_item_icon(key, label_name, private_browsing_icon())
            return

        if item.get("is_web"):
            domain = item.get("domain") or self._site_domain(label_name)
            if domain:
                pil_fav = self.favicon_mgr.get_cached_pil(domain)
                # Chỉ hỏi thẳng những trang thực sự dùng, không gọi tới các trang quảng cáo tự bật
                self.favicon_mgr.request_favicon(domain, ask_site=item["seconds"] >= 60)
                if pil_fav is not None:
                    if self.favicon_applied.get(key) is not pil_fav:
                        self._set_item_icon(key, label_name, pil_fav)
                        self.favicon_applied[key] = pil_fav
                    return

            if key not in self.list_icon_cache:
                # Chưa biết địa chỉ trang hoặc chưa tải được: tạm dùng icon của trình duyệt đã mở nó
                parent = item.get("parent_exe") or ""
                pil_img = self._load_app_pil(parent, self.db.get_app_path(parent)) or create_fallback_pil_icon(
                    label_name, size=(128, 128), custom_color=get_site_badge_color(label_name)
                )
                self._set_item_icon(key, label_name, pil_img, is_fallback=True)
            return

        if key in self.list_icon_cache and key not in self.fallback_used:
            return

        exe_path = item.get("exe_path")
        mark_windows_program(label_name, key, exe_path)
        if (not exe_path or not os.path.exists(exe_path)) and key not in self._exe_lookup_attempted:
            self._exe_lookup_attempted.add(key)
            found_path = self._get_running_exe_map().get(key.lower())
            if found_path:
                exe_path = found_path
                self.db.save_app_path(key, exe_path)

        pil_img = self._load_app_pil(key, exe_path)
        if pil_img is not None:
            self._set_item_icon(key, label_name, pil_img)
        elif key not in self.list_icon_cache:
            pil_img = generic_app_icon() or create_fallback_pil_icon(
                label_name, size=(128, 128), custom_color=get_brand_color(label_name)
            )
            self._set_item_icon(key, label_name, pil_img, is_fallback=True)

    def _site_domain(self, site_name: str) -> str | None:
        return resolve_site_domain(site_name) or self.db.site_hosts.get(site_name.strip().lower())

    def _set_item_icon(self, key: str, name: str, pil_img: Image.Image, is_fallback: bool = False):
        if not is_fallback:  # Icon mượn tạm của trình duyệt / Windows thì không phải màu của mục này
            set_icon_color(name, pil_img)
        self.list_icon_cache[key] = ImageTk.PhotoImage(fit_icon(pil_img, 28))
        self._item_pil[key] = pil_img
        self.donut_icon_cache.pop(key, None)
        if is_fallback:
            self.fallback_used.add(key)
        else:
            self.fallback_used.discard(key)

    def _donut_icon(self, key: str) -> np.ndarray | None:
        if key not in self.donut_icon_cache and key in self._item_pil:
            self.donut_icon_cache[key] = np.asarray(fit_icon(self._item_pil[key], 96))
        return self.donut_icon_cache.get(key)

    def _request_favicons(self, items: list[dict], sub_maps: list[dict]):
        """Tải trước logo các trang web trong khoảng đang xem (chạy ở luồng nền)."""
        for item in items:
            if item.get("is_web") and item["name"] != PRIVATE_SITE_NAME:
                domain = item.get("domain") or self._site_domain(item["name"])
                # Chỉ hỏi thẳng những trang thực sự dùng, không gọi tới các trang quảng cáo tự bật
                self.favicon_mgr.request_favicon(domain, ask_site=item["seconds"] >= 60)
        for title in {sub[0] for sub_map in sub_maps for subs in sub_map.values() for sub in subs}:
            name = sanitize_tk_text(title).strip()
            if name != PRIVATE_SITE_NAME:
                self.favicon_mgr.request_favicon(self._site_domain(name))

    def _queue_icon_saving(self, items: list[dict]):
        """Ứng dụng chưa có tệp icon: lưu dần lúc rảnh, để gỡ cài đặt rồi vẫn hiện đúng hình trong lịch sử."""
        was_idle = not self._icons_to_save
        for item in items:
            key, path = item["key"], item.get("exe_path")
            if item.get("is_web") or not path or key in self._icon_files_checked:
                continue
            self._icon_files_checked.add(key)
            if not os.path.exists(os.path.join(APP_DIR, "app_icons", app_icon_filename(key))):
                self._icons_to_save.append((key, path))
        if was_idle and self._icons_to_save:
            self.root.after(1500, self._save_next_icon)

    def _save_next_icon(self):
        if not self._icons_to_save:
            return
        if not (self._is_animating or self._is_mid_animating or self._is_donut_animating):
            key, path = self._icons_to_save.pop()
            self._load_app_pil(key, path)
            if key not in self.list_icon_cache:
                self._app_pil_cache.pop((key, path), None)  # Chưa cần hiện: chỉ lưu tệp, không giữ trong RAM
        self.root.after(80, self._save_next_icon)

    def _load_app_pil(self, exe_name: str, exe_path: str | None) -> Image.Image | None:
        """Icon thật của ứng dụng; nhớ cả kết quả "không có" để không dò lại mỗi 5 giây."""
        cache_key = (exe_name, exe_path or "")
        if cache_key in self._app_pil_cache:
            return self._app_pil_cache[cache_key]

        saved_path = os.path.join(APP_DIR, "app_icons", app_icon_filename(exe_name))
        saved_img = None
        try:
            with Image.open(saved_path) as saved:
                saved_img = saved.convert("RGBA")
        except OSError:
            pass

        img = extract_app_icon(exe_path)
        if img is None:
            img = saved_img
        else:
            img = fit_icon(img, ICON_SIZE)
            if saved_img is None or saved_img.width < img.width:
                # Giữ lại để ứng dụng gỡ cài đặt rồi vẫn hiện đúng hình trong lịch sử
                try:
                    os.makedirs(os.path.dirname(saved_path), exist_ok=True)
                    img.save(saved_path, format="PNG")
                except OSError:
                    pass
        self._app_pil_cache[cache_key] = img
        return img

    def _get_running_exe_map(self) -> dict[str, str]:
        """Bản đồ tên .exe -> đường dẫn của các tiến trình đang chạy (quét 1 lần, dùng lại 30 giây)."""
        now_ts = time.monotonic()
        if self._proc_exe_map is None or now_ts - self._proc_exe_map_ts > 30.0:
            exe_map: dict[str, str] = {}
            for proc in psutil.process_iter(["name", "exe"]):
                try:
                    p_name = proc.info.get("name")
                    p_exe = proc.info.get("exe")
                    if p_name and p_exe:
                        exe_map.setdefault(p_name.lower(), p_exe)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            self._proc_exe_map = exe_map
            self._proc_exe_map_ts = now_ts
        return self._proc_exe_map

    def _listen_show_signal(self):
        while self.tracker.running:
            if kernel32.WaitForSingleObject(self.show_event, 5000) == 0:
                self.show_window()

    def _setup_tray(self, app_pil: Image.Image):
        menu = pystray.Menu(
            pystray.MenuItem("Mở ActionDash", self.show_window, default=True),
            pystray.MenuItem("Sao lưu dữ liệu ngay", self.backup_now),
            pystray.MenuItem(
                "Phím tắt toàn cục", self._toggle_hotkeys,
                checked=lambda _item: self.focus_manager.hotkeys_enabled,
            ),
            pystray.MenuItem("Thoát hẳn", self.quit_app),
        )
        tray_img = app_pil.resize((64, 64), Image.Resampling.LANCZOS)
        def _tray_worker():
            if "--minimized" in sys.argv:
                time.sleep(4.0)
            while self.tracker.running:
                try:
                    self.tray_icon = pystray.Icon(
                        "ActionDashPC",
                        tray_img,
                        f"ActionDash PC {APP_VERSION} (Đang theo dõi ngầm)",
                        menu,
                    )
                    self.tray_icon.run()
                    break
                except Exception:
                    _log_boot_crash("TRAY", traceback.format_exc())
                    time.sleep(3.0)
        threading.Thread(target=_tray_worker, daemon=True).start()

    def backup_now(self, icon=None, item=None):
        def worker():
            try:
                path = self.db.backup_database(force=True)
                if path:
                    self._post(
                        lambda: dialogs.showinfo(
                            "Sao lưu thành công",
                            f"Đã sao lưu an toàn cơ sở dữ liệu tại:\n{path}",
                        ),
                    )
            except Exception as exc:
                # Giữ nội dung lỗi lại: Python xóa biến exc ngay khi ra khỏi khối except
                err_text = str(exc)
                self._post(
                    lambda: dialogs.showerror("Lỗi sao lưu", f"Không thể sao lưu dữ liệu:\n{err_text}"),
                )

        threading.Thread(target=worker, daemon=True).start()

    # --- Sao lưu / khôi phục bằng tệp .zip (chuyển máy) ---
    def _show_backup_menu(self):
        dialogs.popup_menu(self.backup_btn, [
            ("Sao lưu toàn bộ ra tệp .zip...", self._export_zip),
            ("Khôi phục từ tệp .zip...", self._import_zip),
        ])

    def _backup_btn_text(self) -> str:
        return "💾" if self._header_layout[1] else "💾 Sao lưu"

    def _recap_btn_text(self) -> str:
        return "🎁" if self._header_layout[1] else "🎁 Tổng kết"

    def _run_job(self, button, idle_text, busy_text: str, error_title: str, job, on_done):
        """Chạy job ở luồng nền để không đứng giao diện, rồi gọi on_done(kết quả) ở luồng chính."""
        button.config(text=busy_text, state="disabled")

        def finish(result, err_text):
            button.config(text=idle_text(), state="normal")
            if err_text:
                dialogs.showerror(error_title, err_text, parent=self.root)
            else:
                on_done(result)

        def worker():
            result, err_text = None, ""
            try:
                result = job()
            except BackupError as exc:
                err_text = str(exc)
            except Exception as exc:
                _log_boot_crash("JOB", traceback.format_exc())
                err_text = f"Không thực hiện được:\n{exc}"
            self._post(lambda: finish(result, err_text))

        threading.Thread(target=worker, daemon=True).start()

    def _run_backup_job(self, busy_text: str, job, on_done):
        self._run_job(self.backup_btn, self._backup_btn_text, busy_text, "Lỗi sao lưu / khôi phục", job, on_done)

    # --- Ảnh tổng kết tuần / tháng ---
    def _show_recap_menu(self):
        today = datetime.now().date()
        monday = today - timedelta(days=today.weekday())
        this_week = (monday, monday + timedelta(days=6))
        periods = (
            ("Tuần này", this_week), ("Tuần trước", shift_range(*this_week, -1)),
            ("Tháng này", month_of(today)), ("Tháng trước", shift_range(*month_of(today), -1)),
        )
        dialogs.popup_menu(self.recap_btn, [
            (f"{name}  ({format_range(*period)})", lambda p=period: self._export_recap(*p)) for name, period in periods
        ])

    def _export_recap(self, start: date, end: date):
        kind = f"Thang_{start:%m-%Y}" if is_whole_month(start, end) else f"Tuan_{start:%d-%m-%Y}"
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Lưu ảnh tổng kết",
            defaultextension=".png",
            initialfile=f"ActionDash_Tong_ket_{kind}.png",
            filetypes=[("Ảnh PNG (*.png)", "*.png")],
        )
        if not path:
            return

        def job():
            import recap  # Chỉ nạp khi cần

            first, last = start.isoformat(), end.isoformat()
            items, _ = build_unified_items(
                self.db.get_daily_summary(first, last), self.db.get_daily_window_breakdown(first, last), {}
            )
            data = recap.collect(self.db, start, end, datetime.now().date(), items)
            if data is None:
                return False
            recap.render(data, load_app_icon(), self._recap_icon).save(path, "PNG")
            return True

        def done(saved: bool):
            if saved:
                os.startfile(path)
            else:
                dialogs.showinfo("Chưa có dữ liệu", f"Chưa có dữ liệu sử dụng trong {format_range(start, end)}.", parent=self.root)

        self._run_job(self.recap_btn, self._recap_btn_text, "⏳ Đang vẽ...", "Lỗi tạo ảnh tổng kết", job, done)

    def _recap_icon(self, item: dict) -> Image.Image:
        name = item["name"]
        if item["is_web"]:
            domain = item["domain"] or self._site_domain(name)
            icon = self.favicon_mgr.get_cached_pil(domain) if domain else None
            return icon or create_fallback_pil_icon(name, (128, 128), get_site_badge_color(name))
        icon = self._load_app_pil(item["key"], item["exe_path"]) or generic_app_icon()
        return icon or create_fallback_pil_icon(name, (128, 128), get_brand_color(name))

    # --- Phím tắt toàn cục ---
    def _start_hotkeys(self, quiet: bool = False):
        combos = self.focus_manager.hotkeys
        failed = self.hotkeys.start(combos)
        if failed and not quiet:
            self.focus_manager.show_toast(
                "Phím tắt chưa dùng được",
                f"{', '.join(combos[action] for action in failed)} đang bị chương trình khác dùng.\n"
                "Đổi phím khác trong Lịch Focus.", "#D97706",
            )

    def resume_hotkeys(self):
        """Đăng ký lại các phím đang lưu, nếu người dùng không tắt phím tắt."""
        if self.focus_manager.hotkeys_enabled:
            self._start_hotkeys(quiet=True)
        else:
            self.hotkeys.stop()

    def apply_hotkeys(self, combos: dict[str, str]) -> str:
        """Đổi phím tắt; phím mới bị trùng thì giữ nguyên các phím cũ và trả về câu báo lỗi."""
        manager = self.focus_manager
        used = [combo for combo in combos.values() if combo]
        if len(set(used)) < len(used):
            self.resume_hotkeys()
            return f"{used[0]} đang dùng cho phím tắt còn lại, vẫn giữ phím cũ."
        taken = [combos[a] for a in self.hotkeys.start(combos) if combos[a] != manager.hotkeys[a]]
        if not taken:
            manager.hotkeys = combos
            manager.save()
        self.resume_hotkeys()
        return f"{', '.join(taken)} đang bị chương trình khác dùng, vẫn giữ phím cũ." if taken else ""

    def set_hotkeys_enabled(self, enabled: bool):
        self.focus_manager.hotkeys_enabled = enabled
        self.focus_manager.save()
        self.resume_hotkeys()
        win = getattr(self, "_focus_win", None)
        if win is not None and win.winfo_exists():
            win.hotkey_bar.refresh()

    def _toggle_hotkeys(self, _icon=None, _item=None):
        """Bật/tắt từ menu khay hệ thống (gọi ở luồng của khay)."""
        enabled = not self.focus_manager.hotkeys_enabled
        self.focus_manager.hotkeys_enabled = enabled  # Đổi ngay để menu khay hiện đúng dấu chọn
        self._post(lambda: self.set_hotkeys_enabled(enabled))

    def _hotkey_focus(self):
        self._toggle_focus_quick()
        manager = self.focus_manager
        if manager.is_focus_active_now():
            note = "Đang chặn ứng dụng và trang web ngoài danh sách trắng."
            if not manager.enabled:
                note = "Pomodoro đang trong hiệp tập trung nên vẫn chặn."
        elif manager.enabled:
            note = "Chưa chặn gì: đang nghỉ Pomodoro hoặc ngoài giờ trong lịch."
        else:
            note = "Không chặn ứng dụng hay trang web nào."
        manager.show_toast(
            f"🎯 Focus Mode: {'BẬT' if manager.enabled else 'TẮT'}", note, "#059669" if manager.enabled else "#80848E", 3
        )

    def _hotkey_pomodoro(self):
        manager = self.focus_manager
        manager.toggle_pomo()
        phase = {"focus": "Hiệp tập trung", "short_break": "Nghỉ ngắn", "long_break": "Nghỉ dài"}.get(manager.pomo_phase, "")
        minutes, seconds = divmod(manager.pomo_remaining_sec, 60)
        manager.show_toast(
            "🍅 Pomodoro đang chạy" if manager.pomo_running else "🍅 Pomodoro tạm dừng",
            f"{phase} • còn {minutes:02d}:{seconds:02d}", None if manager.pomo_running else "#80848E", 3,
        )

    def _export_zip(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Sao lưu toàn bộ dữ liệu ra tệp .zip",
            defaultextension=".zip",
            initialfile=f"ActionDash_SaoLuu_{datetime.now().strftime('%Y-%m-%d')}.zip",
            filetypes=[("Tệp sao lưu (*.zip)", "*.zip")],
        )
        if not path:
            return
        self._run_backup_job(
            "⏳ Đang lưu...",
            lambda: create_backup_zip(self.db, path, APP_DIR, self.focus_manager.config_path),
            lambda saved: dialogs.showinfo(
                "Sao lưu thành công",
                f"Đã lưu tại:\n{saved}\n\nChép tệp này sang máy mới, mở ActionDash PC rồi chọn "
                "Sao lưu > Khôi phục từ tệp .zip.\n\nTệp chứa lịch sử sử dụng máy, đừng chia sẻ công khai.",
                parent=self.root,
            ),
        )

    def _import_zip(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn tệp sao lưu ActionDash PC",
            filetypes=[("Tệp sao lưu (*.zip)", "*.zip")],
        )
        if not path:
            return
        if not dialogs.askyesno(
            "Khôi phục dữ liệu",
            "Dữ liệu trong bản sao lưu sẽ được thêm vào máy này.\n"
            "Ứng dụng nào có ở cả hai nơi trong cùng một ngày thì giữ bên có nhiều thời gian hơn.\n"
            "Giới hạn thời gian đang đặt trên máy này được giữ nguyên.\n"
            "Lịch và danh sách trắng Focus sẽ được thay bằng bản trong tệp.\n\n"
            "Dữ liệu hiện tại được sao lưu lại trước khi thay đổi. Tiếp tục?",
            parent=self.root,
        ):
            return
        self._run_backup_job(
            "⏳ Đang khôi phục...",
            lambda: restore_backup_zip(self.db, path, APP_DIR),
            self._on_zip_restored,
        )

    def _on_zip_restored(self, result: dict):
        if result["focus"]:
            self.focus_manager.apply_imported_settings(result["focus"])
            win = getattr(self, "_focus_win", None)
            if win is not None and win.winfo_exists():
                win._refresh_all()
        self.list_icon_cache.clear()
        self.sub_icon_cache.clear()
        self.donut_icon_cache.clear()
        self._item_pil.clear()
        self.favicon_applied.clear()
        self.fallback_used.clear()
        self.request_data_load(animate=True, force_refresh=True)
        dialogs.showinfo(
            "Khôi phục thành công",
            f"Đã thêm dữ liệu cho {result['restored_days']} ngày"
            f" ({result['kept_days']} ngày khác đã có đủ trên máy này nên giữ nguyên).\n\n"
            f"Dữ liệu trước khi khôi phục được lưu tại:\n{result['safety_path']}",
            parent=self.root,
        )

    def _trim_memory_usage(self):
        if self.root.state() != "withdrawn":
            return
        self._cancel_animations()
        self.snapshot = None
        self._day_items_cache.clear()
        self.list_icon_cache.clear()
        self.sub_icon_cache.clear()
        self.donut_icon_cache.clear()
        self._item_pil.clear()
        self.favicon_applied.clear()
        self.fallback_used.clear()
        self._app_pil_cache.clear()
        self._list_filter = (None, "", [], {})
        with self.favicon_mgr._lock:
            self.favicon_mgr._pil_cache.clear()

        try:
            self.app_canvas.delete("all")
            self._week_chart_state = self._mid_chart_state = self._donut_state = self._radar_parts = None
            self._chart_backgrounds.clear()
            self.ax_week.clear()
            self.fig_mid.clear()
            self._remove_donut_artists()
        except Exception:
            pass

        gc.collect()
        try:
            kernel32.SetProcessWorkingSetSize(
                kernel32.GetCurrentProcess(),
                ctypes.c_size_t(-1),
                ctypes.c_size_t(-1),
            )
        except Exception:
            pass

    def hide_to_tray(self):
        self._was_zoomed = self.root.state() == "zoomed"
        self.root.withdraw()
        self.root.after(150, self._trim_memory_usage)

    def show_window(self, icon=None, item=None):
        self._post(self._restore_window)

    def _roll_over_day(self) -> bool:
        """Khi đã sang ngày mới: chuyển sang hôm nay nếu đang xem 'hôm nay' cũ hoặc đang ẩn."""
        today = datetime.now()
        today_str = today.strftime("%Y-%m-%d")
        if today_str == self._today_str:
            return False
        follow_today = self.selected_date == self._today_str or self.root.state() == "withdrawn"
        if self.custom_range:
            # "30 ngày qua" và "Tháng này" đi theo ngày mới; khoảng tự chọn thì giữ nguyên
            name = range_name(*self.custom_range, date.fromisoformat(self._today_str))
            moved = {"30 ngày qua": last_30_days, "Tháng này": month_of}.get(name, lambda _day: self.custom_range)(today.date())
            if moved != self.custom_range:
                self.custom_range, self.range_pick = moved, None
        self._today_str = today_str
        if follow_today:
            self.week_offset = 0
            self.selected_date = today_str
        else:
            # Vẫn giữ ngày cũ đang xem, chỉ tính lại khoảng cách tuần so với hôm nay
            sel = datetime.strptime(self.selected_date, "%Y-%m-%d").date()
            cur = today.date()
            self.week_offset = (
                (sel.toordinal() - sel.weekday()) - (cur.toordinal() - cur.weekday())
            ) // 7
        # Bỏ kết quả của lần tải đang dở, nếu không nó sẽ đưa màn hình về ngày cũ
        self._load_generation += 1
        self._is_fetching_data = False
        return True

    def _restore_window(self):
        self._roll_over_day()
        if self.root.state() == "withdrawn" and self._was_zoomed:
            self.root.state("zoomed")  # Đang phóng to lúc ẩn thì mở lại cũng phóng to
        elif self.root.state() != "zoomed":
            self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.request_data_load(animate=True, force_refresh=True)

    def quit_app(self, icon=None, item=None):
        self.tracker.stop()
        if self.tray_icon:
            self.tray_icon.stop()
        self._post(self.root.destroy)

    def shutdown(self):
        """Dọn dẹp sau khi cửa sổ đã đóng hẳn: dừng theo dõi rồi mới đóng cơ sở dữ liệu."""
        self.hotkeys.stop()
        self.tracker.stop()
        if self.tracker.is_alive():
            self.tracker._thread.join(timeout=3)
        self.favicon_mgr._executor.shutdown(wait=False, cancel_futures=True)
        self.db.close()

    def _export_excel(self):
        from report_exporter import prompt_export_excel  # Chỉ nạp khi cần: mở app nhanh hơn và đỡ tốn RAM

        prompt_export_excel(self.root, self.db)

    def toggle_autostart(self):
        if not getattr(sys, "frozen", False):
            dialogs.showinfo(
                "Chưa đóng gói .exe",
                "Tính năng tự khởi động cùng Windows chỉ hoạt động sau khi bạn đóng gói thành tệp ActionDashPC.exe.",
            )
            return
        new_state = not is_autostart_enabled()
        set_autostart(new_state)
        self.autostart_btn.config(
            text=f"Cùng Win: {'BẬT' if new_state else 'TẮT'}"
        )

    # --- Tải dữ liệu bất đồng bộ ---
    def request_data_load(self, animate: bool = False, force_refresh: bool = False):
        if self._is_fetching_data and not animate:
            return
        self._is_fetching_data = True
        # Mỗi lần tải có một "thế hệ" riêng: kết quả của lần tải cũ về muộn sẽ bị bỏ qua,
        # tránh việc dữ liệu tuần/ngày trước đè lên màn hình vừa chuyển sang.
        self._load_generation += 1
        generation = self._load_generation

        if force_refresh:
            self._day_items_cache.clear()
            self._exe_lookup_attempted.clear()
            self._app_pil_cache.clear()
            self._proc_exe_map = None

        if animate:
            self.is_loading = True
            self._render_loading_state()

        custom_range, range_pick = self.custom_range, self.range_pick
        week_args = (self.week_offset, self.week_chart_mode == "weeks", self.unselected)
        selected_date = self.selected_date
        app_exe = self.selected_app_exe
        cached_days = dict(self._day_items_cache)

        def worker():
            try:
                new_cache_entries: dict[str, tuple[list[dict], dict]] = {}
                if custom_range:
                    snap = self._read_range_view(*custom_range, range_pick, selected_date)
                else:
                    snap = self._read_week_view(*week_args, selected_date, cached_days, new_cache_entries)
                snap.update(self._read_item_details(app_exe, snap))

                def finish():
                    if generation != self._load_generation:
                        return  # Đã có yêu cầu tải mới hơn, bỏ kết quả cũ
                    self._is_fetching_data = False
                    self._day_items_cache.update(new_cache_entries)
                    self._on_data_loaded(snap, animate=animate)

                self._post(finish)
                if animate:
                    self._request_favicons(
                        snap["daily_items"] + snap["weekly_items"], [snap["window_breakdown"], snap["weekly_window_breakdown"]]
                    )
            except Exception as exc:
                self._handle_tk_exception(type(exc), exc, exc.__traceback__)

                def fail():
                    if generation != self._load_generation:
                        return
                    self.is_loading = False
                    self._is_fetching_data = False

                self._post(fail)

        threading.Thread(target=worker, daemon=True).start()

    def _read_week_view(
        self, week_offset: int, show_weeks: bool, unselected: bool, selected_date: str, cached_days: dict, new_cache: dict
    ) -> dict:
        """Đọc số liệu của một tuần (hoặc 7 tuần gần nhất) ở luồng nền."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        weekly_rows, monday, sunday = self.db.get_week_range_summary(week_offset)
        recent_weeks = self.db.get_recent_weeks_summary(week_offset) if show_weeks else []
        week_dates = [r[0] for r in weekly_rows]
        target_date = selected_date if selected_date in week_dates else week_dates[0]
        # Khoảng ngày của phần "Theo tuần": tuần đang xem, hoặc cả 7 tuần khi không chọn cột nào
        period_rows = weekly_rows
        if unselected and show_weeks:
            period_rows = [r for w in recent_weeks for r in self.db.get_week_range_summary(w[0])[0]]
        limits_map = self.db.get_all_limits()

        daily_items: list[dict] = []
        remaining_sub_map: dict[str, list[tuple[str, str, int]]] = {}
        weekly_agg: dict[str, dict] = {}
        weekly_sub_agg: dict[str, dict[str, list]] = {}
        daily_items_by_date: dict[str, list[dict]] = {}

        for d in [r[0] for r in period_rows]:
            # Chỉ đọc DB cho ngày hôm nay; các ngày cũ lấy từ RAM cache
            if d != today_str and d in cached_days:
                u_items, u_subs = cached_days[d]
            else:
                u_items, u_subs = build_unified_items(
                    self.db.get_daily_summary(d), self.db.get_daily_window_breakdown(d), limits_map
                )
                if d != today_str:
                    new_cache[d] = (u_items, u_subs)

            daily_items_by_date[d] = u_items
            if d == target_date:
                daily_items = u_items
                remaining_sub_map = u_subs

            for it in u_items:
                k = it["key"]
                if k not in weekly_agg:
                    weekly_agg[k] = dict(it)
                    weekly_agg[k]["seconds"] = 0
                weekly_agg[k]["seconds"] += it["seconds"]
                if it.get("exe_path"):
                    weekly_agg[k]["exe_path"] = it["exe_path"]

            for parent_k, sub_list in u_subs.items():
                bucket = weekly_sub_agg.setdefault(parent_k, {})
                for s_title, s_cat, s_sec in sub_list:
                    if s_title not in bucket:
                        bucket[s_title] = [s_title, s_cat, 0]
                    bucket[s_title][2] += s_sec

        overall_hourly_map = self.db.get_hourly_distribution(target_date)
        # Biểu đồ vòng giờ: xem 7 tuần hoặc bỏ chọn cột thì cộng dồn từng khung giờ của cả khoảng
        whole_period = show_weeks or unselected
        radar_range = (period_rows[0][0], period_rows[-1][0]) if whole_period else (target_date, target_date)
        return {
            "range": None,
            "pick": None,
            "range_bars": [],
            "weekly_rows": weekly_rows,
            "recent_weeks": recent_weeks,
            "unselected": unselected,
            "period_rows": period_rows,
            "monday": monday,
            "sunday": sunday,
            "target_date": target_date,
            "daily_items": daily_items,
            "weekly_items": sorted(
                (v for v in weekly_agg.values() if v["seconds"] > 0), key=lambda x: x["seconds"], reverse=True
            ),
            "daily_items_by_date": daily_items_by_date,
            "window_breakdown": remaining_sub_map,
            "weekly_window_breakdown": {
                parent_k: sorted((tuple(v) for v in bucket.values()), key=lambda x: x[2], reverse=True)
                for parent_k, bucket in weekly_sub_agg.items()
            },
            "overall_hourly_map": overall_hourly_map,
            "radar_range": radar_range,
            "radar_hourly_map": (
                self.db.get_hourly_distribution(radar_range[0], end_date=radar_range[1])
                if whole_period
                else overall_hourly_map
            ),
        }

    def _read_range_view(self, start: date, end: date, pick: tuple[date, date] | None, selected_date: str) -> dict:
        """Đọc số liệu của khoảng ngày tùy chọn ở luồng nền.

        SQLite cộng sẵn theo từng mục nên dù xem 30 ngày hay cả năm, RAM chỉ giữ một danh sách.
        """
        totals = self.db.get_daily_totals(start.isoformat(), end.isoformat())
        bars = group_days(start, end, totals)
        first, last = pick or (start, end)
        last = max(first, min(last, datetime.now().date()))  # Không tính những ngày chưa tới
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        period_rows = [(d.isoformat(), WEEKDAYS[d.weekday()], totals.get(d.isoformat(), 0)) for d in days]
        first_str, last_str = period_rows[0][0], period_rows[-1][0]
        target_date = selected_date
        if not first_str <= target_date <= last_str:
            target_date = max((r[0] for r in period_rows if r[2]), default=last_str)

        limits_map = self.db.get_all_limits()

        def read(day_from: str, day_to: str):
            return (
                *build_unified_items(
                    self.db.get_daily_summary(day_from, day_to),
                    self.db.get_daily_window_breakdown(day_from, day_to),
                    limits_map,
                ),
                self.db.get_hourly_distribution(day_from, end_date=day_to),
            )

        items, subs, hours = read(first_str, last_str)
        day_items, day_subs, day_hours = (items, subs, hours) if first == last else read(target_date, target_date)
        return {
            "range": (start, end),
            "pick": pick,
            "range_bars": bars,
            "daily_bars": len(bars) == (end - start).days + 1,  # Mỗi cột là một ngày (không phải tuần, tháng)
            "weekly_rows": period_rows,
            "recent_weeks": [],
            "unselected": True,  # Mọi phần hiện tổng của cả khoảng (hoặc của cột đang chọn)
            "period_rows": period_rows,
            "monday": first,
            "sunday": last,
            "target_date": target_date,
            "daily_items": day_items,
            "weekly_items": items,
            "daily_items_by_date": {},
            "window_breakdown": day_subs,
            "weekly_window_breakdown": subs,
            "overall_hourly_map": day_hours,
            "radar_range": (first_str, last_str),
            "radar_hourly_map": hours,
        }

    def _read_item_details(self, app_exe: str | None, view: dict) -> dict:
        """Số liệu riêng của mục đang chọn trong khoảng đang xem (đọc ở luồng nền)."""
        details = {
            "app_key": app_exe,  # Các số liệu app_* là của mục nào
            "app_hourly_map": view["radar_hourly_map"],
            "app_hourly_estimated": False,
            "app_streak": (0, 0, ""),
            "app_week_rows": [],
            "app_range_bars": [],
        }
        if not app_exe:
            return details
        first, last = view["radar_range"]
        details["app_hourly_map"], details["app_hourly_estimated"] = get_item_hourly_map(self.db, first, app_exe, last)
        details["app_streak"] = get_item_streak(self.db, app_exe)
        if view["range"]:
            start, end = view["range"]
            totals = get_item_day_totals(self.db, app_exe, start.isoformat(), end.isoformat())
            details["app_range_bars"] = group_days(start, end, totals)
        else:
            totals = {
                d: sum(it["seconds"] for it in day_items if it["key"] == app_exe)
                for d, day_items in view["daily_items_by_date"].items()
            }
        details["app_week_rows"] = [(d, label, totals.get(d, 0)) for d, label, _ in view["period_rows"]]
        return details

    def _on_data_loaded(self, snap: dict, animate: bool):
        self.is_loading = False
        if self.root.state() == "withdrawn":
            return  # Đang ẩn dưới khay: không giữ gì trong RAM, lúc mở lại cửa sổ sẽ đọc lại từ đầu
        self.selected_date = snap["target_date"]
        self._sync_modes_with_selection(snap["unselected"])

        # Tự làm mới 5 giây/lần: nếu dữ liệu không đổi (vd. đang xem ngày cũ, hoặc máy đang
        # tạm dừng theo dõi) thì không vẽ lại 3 biểu đồ matplotlib + danh sách -> đỡ tốn CPU.
        if not animate and self.snapshot is not None and snap == self.snapshot:
            return

        self.snapshot = snap
        self._queue_icon_saving(snap["weekly_items"])

        if animate:
            self._start_full_animation()
        elif not self._is_animating and not self._is_mid_animating and not self._is_donut_animating:
            self._render_frame(raw_t=1.0, eased_t=1.0)

        if self.selected_app_exe and snap["app_key"] != self.selected_app_exe:
            # Vừa chọn mục khác trong lúc đang đọc: đọc lại số liệu cho đúng mục đang chọn
            self._load_selected_app_only(animate_mid=False)

    def _render_loading_state(self):
        if self.root.state() == "withdrawn":
            return
        t = THEMES[self.theme_name]
        if not self.selected_app_exe:
            self.cards[0][2].config(text="0.0h")
            self.cards[0][3].config(text="Đang đọc dữ liệu lịch sử...")
        if not self.snapshot:  # Lần đầu mở: tô nền cho hai biểu đồ còn trống
            for fig, ax, canvas in (
                (self.fig_week, self.ax_week, self.canvas_week), (self.fig_mid, self.ax_mid, self.canvas_mid),
            ):
                fig.patch.set_facecolor(t["card"])
                ax.set_facecolor(t["card"])
                canvas.draw_idle()
        self._draw_app_donut_chart(t, [], 0, self.donut_badge.cget("text"), raw_t=0.0, eased_t=0.0)
        set_widget(self.donut_sub_lbl, text="0% • Đang tải...", fg=t["radar"])

    def _show_chart(self, canvas, moving: list, done: bool):
        """Đưa biểu đồ lên màn hình. Đang chạy hiệu ứng thì chỉ vẽ các phần chuyển động (theo thứ tự từ dưới
        lên) đè lên ảnh nền đã lưu, vì vẽ lại cả lưới và nhãn ở mỗi khung hình gây giật."""
        if done or not moving:
            canvas.draw_idle()
            return
        fig, saved = canvas.figure, self._chart_backgrounds.get(canvas)
        if saved is None or saved[0] is not moving:
            shown = [part.get_visible() for part in moving]
            for part in moving:
                part.set_visible(False)
            FigureCanvasAgg.draw(canvas)  # Vẽ vào bộ nhớ, chưa hiện ra màn hình
            for part, visible in zip(moving, shown):
                part.set_visible(visible)
            saved = self._chart_backgrounds[canvas] = (moving, canvas.copy_from_bbox(fig.bbox))
        canvas.restore_region(saved[1])
        renderer = canvas.get_renderer()
        for part in moving:
            part.draw(renderer)
        canvas.blit(fig.bbox)

    def _next_frame(self, frame_start: float, step):
        """Hẹn khung hình kế tiếp, trừ đi thời gian vừa dùng để chuẩn bị khung hình này."""
        spent_ms = int((time.perf_counter() - frame_start) * 1000)
        return self.root.after(max(4, FRAME_INTERVAL_MS - spent_ms), step)

    # --- Animation toàn màn hình ---
    def _start_full_animation(self):
        self._cancel_animations()
        self._is_animating = True
        self._anim_start_time = time.perf_counter()
        self._full_animation_step()

    def _full_animation_step(self):
        if self.root.state() == "withdrawn" or not self.snapshot:
            self._is_animating = False
            return

        elapsed = time.perf_counter() - self._anim_start_time
        raw_t = min(1.0, elapsed / ANIM_DURATION)
        eased_t = 1.0 - (1.0 - raw_t) ** 3

        self._render_frame(raw_t=raw_t, eased_t=eased_t, elapsed=elapsed)

        if raw_t < 1.0:
            self._anim_after_id = self._next_frame(self._anim_start_time + elapsed, self._full_animation_step)
        else:
            self._is_animating = False
            self._anim_after_id = None

    # --- Animation CHỈ cho biểu đồ giữa ---
    def _start_mid_animation(self):
        if self._is_animating:
            return
        if self._mid_anim_after_id is not None:
            try:
                self.root.after_cancel(self._mid_anim_after_id)
            except Exception:
                pass
            self._mid_anim_after_id = None

        self._is_mid_animating = True
        self._mid_anim_start_time = time.perf_counter()
        self._mid_animation_step()

    def _mid_animation_step(self):
        if self.root.state() == "withdrawn" or not self.snapshot or self._is_animating:
            self._is_mid_animating = False
            return

        elapsed = time.perf_counter() - self._mid_anim_start_time
        raw_t = min(1.0, elapsed / ANIM_DURATION)
        eased_t = 1.0 - (1.0 - raw_t) ** 3

        self._render_mid_chart(raw_t=raw_t, eased_t=eased_t)

        if raw_t < 1.0:
            self._mid_anim_after_id = self._next_frame(self._mid_anim_start_time + elapsed, self._mid_animation_step)
        else:
            self._is_mid_animating = False
            self._mid_anim_after_id = None

    # --- Animation CHỈ cho biểu đồ tròn Donut ---
    def _start_donut_animation(self):
        if self._is_animating:
            return
        if self._donut_anim_after_id is not None:
            try:
                self.root.after_cancel(self._donut_anim_after_id)
            except Exception:
                pass
            self._donut_anim_after_id = None

        self._is_donut_animating = True
        self._donut_anim_start_time = time.perf_counter()
        self._donut_animation_step()

    def _donut_animation_step(self):
        if self.root.state() == "withdrawn" or not self.snapshot or self._is_animating:
            self._is_donut_animating = False
            return

        elapsed = time.perf_counter() - self._donut_anim_start_time
        raw_t = min(1.0, elapsed / DONUT_ANIM_DURATION)
        eased_t = 1.0 - (1.0 - raw_t) ** 3

        self._render_donut_section(raw_t=raw_t, eased_t=eased_t)

        if raw_t < 1.0:
            self._donut_anim_after_id = self._next_frame(self._donut_anim_start_time + elapsed, self._donut_animation_step)
        else:
            self._is_donut_animating = False
            self._donut_anim_after_id = None

    def _cancel_animations(self):
        for attr in ("_anim_after_id", "_mid_anim_after_id", "_donut_anim_after_id"):
            aid = getattr(self, attr, None)
            if aid is not None:
                try:
                    self.root.after_cancel(aid)
                except Exception:
                    pass
                setattr(self, attr, None)
        self._is_animating = False
        self._is_mid_animating = False
        self._is_donut_animating = False

    # --- Điều hướng tuần & tương tác ---
    def _show_period_menu(self):
        def label(text, active):
            return ("●  " if active else "○  ") + text

        mode, today = self.week_chart_mode, datetime.now().date()
        name = range_name(*self.custom_range, today) if self.custom_range else ""
        dialogs.popup_menu(self.today_btn, [
            (label("Hôm nay (từng ngày T2 - CN)", mode == "day"), self.go_today),
            (label("Tuần này (7 tuần gần nhất)", mode == "weeks"), self.go_this_week),
            (label("30 ngày qua", name == "30 ngày qua"), lambda: self._show_range(*last_30_days(today))),
            (label("Tháng này", name == "Tháng này"), lambda: self._show_range(*month_of(today))),
            (
                label("Khoảng ngày bất kỳ...", mode == "range" and name not in ("30 ngày qua", "Tháng này")),
                self._ask_range,
            ),
        ])

    def _ask_range(self):
        today = datetime.now().date()
        start, end = self.custom_range or last_30_days(today)
        chosen = dialogs.askdaterange(start, min(end, today), today, parent=self.root)
        if chosen:
            self._show_range(*chosen)

    def _show_range(self, start: date, end: date):
        self._set_period_mode("range")
        self.custom_range = (start, end)
        self.today_btn.config(text=f"{range_name(start, end, datetime.now().date()) or 'Khoảng ngày'} ▾")
        self.request_data_load(animate=True)

    def _shift_shown_range(self, step: int):
        today = datetime.now().date()
        start, end = shift_range(*self.custom_range, step)
        if start <= today:
            if end > today and not is_whole_month(start, end):
                start, end = start - (end - today), today
            self._show_range(start, end)

    def _set_period_mode(self, mode: str):
        """Đổi biểu đồ tuần giữa 'day', 'weeks' và 'range'; biểu đồ tròn và danh sách đi theo cùng."""
        self.week_chart_mode = mode
        self.donut_mode = self.list_mode = "day" if mode == "day" else "week"
        self.unselected = False
        self.custom_range = self.range_pick = self.picked_weekday = None
        self._modes_before_unselect = None
        self.hovered_donut_exe = None
        self.hovered_target = None
        self.today_btn.config(text="Tuần này ▾" if mode == "weeks" else "Hôm nay ▾")
        for button in (self.donut_week_btn, self.list_week_btn):
            button.config(text="Cả khoảng" if mode == "range" else "Theo tuần")
        self.mode_app_btn.config(text="Khoảng này" if mode == "range" else "Tuần này")

    def _sync_modes_with_selection(self, unselected: bool):
        """Bỏ chọn cột thì biểu đồ tròn và danh sách chuyển sang tổng; chọn lại cột thì trở về như trước."""
        if unselected == (self._modes_before_unselect is not None):
            return
        if unselected:
            self._modes_before_unselect = (self.donut_mode, self.list_mode)
            self.donut_mode = self.list_mode = "week"
        else:
            donut_before, list_before = self._modes_before_unselect
            self._modes_before_unselect = None
            # Đã tự bấm "Theo ngày" trong lúc bỏ chọn thì giữ theo ý người dùng
            if self.donut_mode == "week":
                self.donut_mode = donut_before
            if self.list_mode == "week":
                self.list_mode = list_before
        self.hovered_donut_exe = None
        self.hovered_target = None

    def _newest_week_of_page(self) -> int:
        return -(-self.week_offset // 7) * 7

    def prev_week(self):
        if self.custom_range:
            self._shift_shown_range(-1)
        elif self.unselected and self.week_chart_mode == "weeks":
            self._go_to_week(self._newest_week_of_page() - 7)  # Đang xem tổng 7 tuần: lùi cả 7 tuần
        else:
            self._go_to_week(self.week_offset - 1)

    def next_week(self):
        if self.custom_range:
            self._shift_shown_range(1)
        elif self.unselected and self.week_chart_mode == "weeks":
            if self._newest_week_of_page() < 0:
                self._go_to_week(self._newest_week_of_page() + 7)
        elif self.week_offset < 0:
            self._go_to_week(self.week_offset + 1)

    def _go_to_week(self, offset: int):
        self.picked_weekday = None
        self.week_offset = offset
        if self.week_offset == 0:
            self.selected_date = datetime.now().strftime("%Y-%m-%d")
        else:
            rows, _, _ = self.db.get_week_range_summary(self.week_offset)
            best = max(rows, key=lambda r: r[2]) if rows else None
            self.selected_date = best[0] if (best and best[2] > 0) else rows[0][0]
        self.request_data_load(animate=True)

    def go_today(self):
        self._set_period_mode("day")
        self._go_to_week(0)

    def go_this_week(self):
        self._set_period_mode("weeks")
        self._go_to_week(0)

    @staticmethod
    def _clicked_column(event, ax, count: int) -> int | None:
        if event.inaxes != ax or event.xdata is None:
            return None
        idx = int(round(event.xdata))
        return idx if 0 <= idx < count and abs(event.xdata - idx) <= 0.45 else None

    def on_week_chart_click(self, event):
        snap = self.snapshot
        if not snap or bool(snap["range"]) != bool(self.custom_range):
            return  # Đang chuyển sang chế độ khác, biểu đồ trên màn hình là của chế độ cũ
        weeks = snap["recent_weeks"]
        rows = snap["range_bars"] or weeks or snap["weekly_rows"]
        idx = self._clicked_column(event, self.ax_week, len(rows))
        if idx is None:
            return
        key = rows[idx][0]
        if snap["range"]:
            self._pick_range_column(key)
        elif not weeks:
            self._pick_day(key)
        elif key == self.week_offset:
            self._toggle_unselected()
        else:
            self.unselected = False
            self._go_to_week(key)

    def _on_mid_click(self, event):
        """Bấm một cột của biểu đồ giữa: xem số giờ và ngày của cột đó, bấm lại để xem tổng."""
        snap = self.snapshot
        if self.mid_chart_mode != "app" or not snap or bool(snap["range"]) != bool(self.custom_range):
            return
        rows = self._mid_bar_rows()
        idx = self._clicked_column(event, self.ax_mid, len(rows))
        if idx is None:
            return
        key = rows[idx][0]
        if snap["range"]:
            self._pick_range_column(key)
        elif isinstance(key, int):  # Mỗi cột là tổng một thứ trong 7 tuần, không phải một ngày cụ thể
            self.picked_weekday = None if key == self.picked_weekday else key
            self._start_mid_animation()
        elif not snap["recent_weeks"] or key != self.selected_date:
            self._pick_day(key)

    def _pick_day(self, day: str):
        if day == self.selected_date:
            self._toggle_unselected()
        else:
            self.unselected = False
            self.selected_date = day
            self.request_data_load(animate=True)

    def _pick_range_column(self, key: tuple[date, date]):
        self.range_pick = None if key == self.range_pick else key
        self.request_data_load(animate=True)

    def _toggle_unselected(self):
        """Bấm lại cột đang chọn: bỏ chọn, bấm lần nữa: chọn lại."""
        self.unselected = not self.unselected
        self.picked_weekday = None
        self.request_data_load(animate=True)

    def set_donut_mode(self, mode: str):
        if mode == self.donut_mode:
            return
        self.donut_mode = mode
        self.hovered_donut_exe = None
        if self.snapshot:
            self._start_donut_animation()

    def set_donut_scope(self, scope: str):
        if scope == self.donut_scope:
            return
        self.donut_scope = scope
        self.hovered_donut_exe = None
        if self.snapshot:
            self._start_donut_animation()

    def set_list_mode(self, mode: str):
        if mode == self.list_mode:
            return
        self.list_mode = mode
        self.hovered_target = None
        self._update_bottom_header_and_buttons()
        if self.snapshot and not self._is_animating:
            self._draw_app_list(1.0)

    def _get_full_list_data(self) -> tuple[list[dict], dict[str, list[tuple[str, str, int]]]]:
        if not self.snapshot:
            return [], {}
        if self.list_mode == "week":
            return self.snapshot["weekly_items"], self.snapshot["weekly_window_breakdown"]
        return self.snapshot["daily_items"], self.snapshot["window_breakdown"]

    def _get_active_list_data(self) -> tuple[list[dict], dict[str, list[tuple[str, str, int]]]]:
        """Danh sách đang hiện: tất cả, hoặc chỉ các mục khớp với ô tìm kiếm."""
        items, breakdown_map = self._get_full_list_data()
        words = fold_text(self.search_var.get()).split()
        if not words:
            return items, breakdown_map
        query = " ".join(words)
        if self._list_filter[0] is items and self._list_filter[1] == query:
            return self._list_filter[2:]

        def matches(text: str) -> bool:
            folded = fold_text(text)
            return all(word in folded for word in words)

        found, found_subs = [], {}
        for item in items:
            key = item["key"]
            subs = breakdown_map.get(key)
            if matches(item["name"]):
                found.append(item)
            elif subs and (subs := [sub for sub in subs if matches(sub[0])]):
                found.append(item)  # Tên cửa sổ bên trong khớp: chỉ giữ các cửa sổ đó
            else:
                continue
            if subs:
                found_subs[key] = subs
        self._list_filter = (items, query, found, found_subs)
        return found, found_subs

    def _on_search_changed(self, *_args):
        if self.search_var.get():
            self.search_hint.place_forget()
            self.search_clear.pack(side="right", padx=(0, 8), before=self.search_entry)
        else:
            self.search_hint.place(x=0, rely=0.5, anchor="w")
            self.search_clear.pack_forget()
        self.hovered_target = None
        self.app_canvas.yview_moveto(0)
        self._draw_app_list(self._list_progress)

    def _clear_search(self, _event=None):
        self.search_var.set("")
        self.app_canvas.focus_set()

    def _focus_search(self, _event=None):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def _set_table_title(self, *choices: str):
        """Hiện câu dài nhất còn vừa chỗ bên trái các nút."""
        bar = self.bottom_bar
        room = bar.winfo_width() - 8
        if self._layout_mode != "compact":
            room -= sum(w.winfo_reqwidth() + 8 for w in bar.pack_slaves() if w is not self.table_title)
        set_widget(self.table_title, text=fit_text(self.table_title, *choices, width=max(room, 1)))

    def _update_bottom_header_and_buttons(self):
        t = THEMES[self.theme_name]
        by_week = self.list_mode == "week"
        for button, active in ((self.list_week_btn, by_week), (self.list_day_btn, not by_week)):
            button.configure(bg=t["accent"] if active else t["pill"], fg="#FFFFFF" if active else t["fg"])

        hint = " (Bấm vào mục để xem chi tiết)"
        if by_week and not self.snapshot:
            self._set_table_title("Ứng dụng & Trang web theo tuần")
            return
        first = last = date.fromisoformat(self.selected_date)
        if by_week:
            first, last = self._period_bounds()
        if first == last:
            self._set_table_title(
                f"Ứng dụng & Trang web ngày {first:%d/%m/%Y}{hint}",
                f"Ứng dụng & Trang web ngày {first:%d/%m/%Y}",
                f"Ứng dụng & Web ngày {first:%d/%m/%Y}",
            )
            return
        snap = self.snapshot
        if snap["range"]:
            name = "" if snap["pick"] else range_name(*snap["range"], datetime.now().date()).lower()
        elif self._shows_seven_weeks():
            name = self._period_name().lower()
        else:
            name = "tuần này" if self.week_offset == 0 else f"tuần {first.isocalendar()[1]}"
        name = f" {name}" if name else ""
        long = f"Ứng dụng & Trang web{name} (Từ {first:%d/%m/%Y} đến {last:%d/%m/%Y})"
        short = f"Ứng dụng & Web{name}"
        self._set_table_title(long + hint, long, f"{short} ({format_range(first, last)})", short)

    def set_mid_chart_mode(self, mode: str):
        if mode == self.mid_chart_mode:
            return
        if mode == "app" and not self.selected_app_exe and not (self.snapshot and self.snapshot["unselected"]):
            active_items, _ = self._get_full_list_data()
            if active_items:
                first = active_items[0]
                self._ensure_item_icons(first)  # Để biết màu của mục trước khi vẽ cột
                self.selected_app_exe = first["key"]
                self.selected_app_name = first["name"]
                self.selected_parent_exe = first.get("parent_exe", first["key"])
                self._draw_app_list(1.0)
            else:
                dialogs.showinfo("Chưa có dữ liệu", "Chưa có ứng dụng hoặc trang web nào trong khoảng thời gian đang xem.")
                return
        self.hovered_radar_hour = None
        self.mid_chart_mode = mode
        if mode == "app" and self.selected_app_exe:
            self._load_selected_app_only(animate_mid=True)
        else:
            self._start_mid_animation()

    def _load_selected_app_only(self, animate_mid: bool = True):
        if not self.snapshot:
            return
        app_exe = self.selected_app_exe
        snap = self.snapshot  # Giữ lại: cửa sổ có thể bị ẩn (xóa snapshot) trong lúc đang đọc
        radar_range = snap["radar_range"]

        def worker():
            try:
                details = self._read_item_details(app_exe, snap)

                def apply_mid():
                    if not self.snapshot or self.selected_app_exe != app_exe:
                        return  # Đã chọn mục khác, lượt đọc của mục đó sẽ cập nhật
                    if self.snapshot["radar_range"] != radar_range or self.snapshot["range"] != snap["range"]:
                        # Vừa chuyển sang ngày/tuần khác trong lúc đang đọc: đọc lại cho đúng khoảng mới
                        self._load_selected_app_only(animate_mid)
                        return
                    self.snapshot.update(details)
                    self._update_usage_cards(raw_t=1.0, eased_t=1.0)
                    if animate_mid:
                        self._start_mid_animation()
                    elif not self._is_animating and not self._is_mid_animating:
                        self._render_mid_chart(raw_t=1.0, eased_t=1.0)

                self._post(apply_mid)
            except Exception as exc:
                self._handle_tk_exception(type(exc), exc, exc.__traceback__)

        threading.Thread(target=worker, daemon=True).start()

    # --- Di chuột mượt trên biểu đồ vòng giờ ---
    def _update_radar_subtitle_text(self, sec: int, hour: int | None):
        t = THEMES[self.theme_name]
        if hour is not None:
            set_widget(self.mid_sub_val_lbl, text=format_vn_natural(sec), fg=t["radar"])
            is_estimated = self.selected_app_exe and self.snapshot and self.snapshot["app_hourly_estimated"]
            note = " (ước tính)" if is_estimated else ""
            set_widget(self.mid_sub_hour_lbl, text=f"  •  {format_vn_hour_name(hour)}{note}", fg=t["fg"])
        else:
            set_widget(self.mid_sub_val_lbl, text="0 phút", fg=t["sub_fg"])
            set_widget(self.mid_sub_hour_lbl, text="  •  Chưa có dữ liệu", fg=t["sub_fg"])

    def _apply_radar_cursor_visuals(self):
        """Đánh dấu giờ đang rê chuột; không rê thì đánh dấu giờ dùng nhiều nhất."""
        if self._radar_cursor_line is None or self._radar_cursor_dot is None:
            return
        hour = self.hovered_radar_hour
        if hour is None and self._radar_peak_sec > 0:
            hour = self._radar_peak_hour
        self._radar_cursor_line.set_visible(hour is not None)
        self._radar_cursor_dot.set_visible(hour is not None)
        if hour is None:
            self._update_radar_subtitle_text(0, None)
            return
        theta = hour * (2.0 * math.pi / 24.0)
        self._radar_cursor_line.set_data([theta, theta], [0.0, 1.0])
        self._radar_cursor_dot.set_data([theta], [self._radar_hour_r[hour]])
        self._update_radar_subtitle_text(self._radar_hourly_map.get(hour, 0), hour)

    def _on_mid_hover(self, event):
        if (
            self.mid_chart_mode != "radar"
            or self._is_animating
            or self._is_mid_animating
            or not self.snapshot
        ):
            return

        if (
            event.inaxes != self.ax_mid
            or event.xdata is None
            or event.ydata is None
            or float(event.ydata) > 1.15
        ):
            if self.hovered_radar_hour is not None:
                self.hovered_radar_hour = None
                self._apply_radar_cursor_visuals()
                self.canvas_mid.draw_idle()
            return

        theta = float(event.xdata) % (2.0 * math.pi)
        step = (2.0 * math.pi) / 24.0
        hour_idx = int(round(theta / step)) % 24

        if hour_idx != self.hovered_radar_hour:
            self.hovered_radar_hour = hour_idx
            self._apply_radar_cursor_visuals()
            self.canvas_mid.draw_idle()

    def _on_mid_leave(self, _event=None):
        if self.hovered_radar_hour is not None:
            self.hovered_radar_hour = None
            if self.mid_chart_mode == "radar" and not self._is_animating and not self._is_mid_animating:
                self._apply_radar_cursor_visuals()
                self.canvas_mid.draw_idle()

    # --- Sự kiện di chuột trên biểu đồ tròn Donut ---
    def _on_donut_hover(self, event):
        if self._is_animating or self._is_donut_animating or not self.snapshot or not self.donut_slices_meta:
            return
        if event.inaxes != self.ax_donut or event.xdata is None or event.ydata is None:
            if self.hovered_donut_exe is not None:
                self.hovered_donut_exe = None
                self._render_donut_section(raw_t=1.0, eased_t=1.0)
            return

        x, y = float(event.xdata), float(event.ydata)
        found_exe = None

        for meta in self.donut_slices_meta:
            if math.hypot(x - meta["ix"], y - meta["iy"]) <= 0.24:
                found_exe = meta["exe"]
                break

        if found_exe is None:
            r = math.hypot(x, y)
            if 0.72 <= r <= 1.12:
                deg = math.degrees(math.atan2(y, x)) % 360.0
                cw_deg = (90.0 - deg) % 360.0
                for meta in self.donut_slices_meta:
                    if meta["cw_start"] <= cw_deg <= meta["cw_end"]:
                        found_exe = meta["exe"]
                        break

        if found_exe != self.hovered_donut_exe:
            self.hovered_donut_exe = found_exe
            self._render_donut_section(raw_t=1.0, eased_t=1.0)

    def _on_donut_leave(self, _event=None):
        if self.hovered_donut_exe is not None:
            self.hovered_donut_exe = None
            if not self._is_animating and not self._is_donut_animating and self.snapshot:
                self._render_donut_section(raw_t=1.0, eased_t=1.0)

    def _render_donut_section(self, raw_t: float, eased_t: float):
        if self.root.state() == "withdrawn" or not self.snapshot:
            return
        t = THEMES[self.theme_name]
        snap = self.snapshot

        if self.donut_scope == "web":
            self.donut_scope_web_btn.configure(bg=t["radar"], fg="#FFFFFF")
            self.donut_scope_all_btn.configure(bg=t["pill"], fg=t["fg"])
        else:
            self.donut_scope_all_btn.configure(bg=t["radar"], fg="#FFFFFF")
            self.donut_scope_web_btn.configure(bg=t["pill"], fg=t["fg"])

        if self.donut_mode == "week":
            self.donut_week_btn.configure(bg=t["accent"], fg="#FFFFFF")
            self.donut_day_btn.configure(bg=t["pill"], fg=t["fg"])
            base_items = snap["weekly_items"]
            badge_text = self._period_tag()
        else:
            self.donut_day_btn.configure(bg=t["accent"], fg="#FFFFFF")
            self.donut_week_btn.configure(bg=t["pill"], fg=t["fg"])
            base_items = snap["daily_items"]
            today_str = datetime.now().strftime("%Y-%m-%d")
            badge_text = "HÔM NAY" if self.selected_date == today_str else self._selected_day_text()

        items = [it for it in base_items if it.get("is_web")] if self.donut_scope == "web" else base_items
        total_sec = sum(it["seconds"] for it in items)
        self._draw_app_donut_chart(t, items, total_sec, badge_text, raw_t=raw_t, eased_t=eased_t)

    # --- Xây dựng giao diện đáp ứng (Responsive + Scroll Down toàn trang) ---
    def _build_ui(self):
        chart_dpi = get_chart_dpi(self.root)

        # Khung cuộn dọc tổng của toàn ứng dụng
        self.main_scroll_wrap = tk.Frame(self.root)
        self.main_scroll_wrap.pack(fill="both", expand=True)

        self.main_canvas = tk.Canvas(self.main_scroll_wrap, highlightthickness=0)
        self.main_scrollbar = ttk.Scrollbar(
            self.main_scroll_wrap, orient="vertical", command=self.main_canvas.yview
        )
        self.main_canvas.configure(yscrollcommand=self.main_scrollbar.set)

        self.main_scrollbar.pack(side="right", fill="y")
        self.main_canvas.pack(side="left", fill="both", expand=True)

        self.content_frame = tk.Frame(self.main_canvas)
        self.content_window_id = self.main_canvas.create_window(
            (0, 0), window=self.content_frame, anchor="nw"
        )

        self.content_frame.bind("<Configure>", self._sync_main_scrollregion)
        self.main_canvas.bind("<Configure>", self._on_main_canvas_resize)
        self.root.bind_all("<MouseWheel>", self._on_global_mousewheel)

        # --- Header ---
        self.header = tk.Frame(self.content_frame, pady=10, padx=16)
        self.header.pack(fill="x")

        self.header_left = tk.Frame(self.header)
        self.header_left.pack(side="left", fill="x", expand=True)

        self.title_lbl = tk.Label(
            self.header_left, text="ActionDash Desktop", font=("Segoe UI", 16, "bold")
        )
        self.title_lbl.pack(side="left")

        self.status_lbl = tk.Label(
            self.header_left, text="● Đang theo dõi: ...", font=("Segoe UI", 10), anchor="w"
        )
        self.status_lbl.pack(side="left", padx=14)

        self.header_right = tk.Frame(self.header)
        self.header_right.pack(side="right")
        self.header_row_frames = [tk.Frame(self.header_right) for _ in range(5)]

        self.theme_btn = RoundButton(
            self.header_right,
            text="☀ Chế độ Sáng",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_theme,
        )

        autostart_text = f"Cùng Win: {'BẬT' if is_autostart_enabled() else 'TẮT'}"
        self.autostart_btn = RoundButton(
            self.header_right,
            text=autostart_text,
            font=("Segoe UI", 9),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_autostart,
        )

        self.refresh_btn = RoundButton(
            self.header_right,
            text="↻ Làm mới",
            font=("Segoe UI", 9),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: self.request_data_load(animate=True, force_refresh=True),
        )

        # Nút Xuất báo cáo Excel
        self.export_btn = RoundButton(
            self.header_right,
            text="📊 Xuất Excel",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._export_excel,
        )

        # Nút xuất ảnh tổng kết tuần / tháng
        self.recap_btn = RoundButton(
            self.header_right,
            text="🎁 Tổng kết",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._show_recap_menu,
        )

        # Nút sao lưu / khôi phục toàn bộ dữ liệu bằng tệp .zip
        self.backup_btn = RoundButton(
            self.header_right,
            text="💾 Sao lưu",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._show_backup_menu,
        )

        # Nút mở cài đặt Lịch & Whitelist Focus Mode
        self.focus_schedule_btn = RoundButton(
            self.header_right,
            text="📅 Lịch Focus",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._open_focus_window,
        )

        # Nút Bật / Tắt nhanh Focus Mode
        self.focus_toggle_btn = RoundButton(
            self.header_right,
            text="🎯 Focus: TẮT",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._toggle_focus_quick,
        )
        self.header_buttons = [
            self.focus_toggle_btn, self.focus_schedule_btn, self.backup_btn, self.recap_btn,
            self.export_btn, self.refresh_btn, self.autostart_btn, self.theme_btn,
        ]
        self._update_focus_btn_style()

        # --- 4 Thẻ KPI ---
        self.kpi_frame = tk.Frame(self.content_frame, padx=16, pady=4)
        self.kpi_frame.pack(fill="x")

        self.cards = []
        kpi_titles = [
            ("THỜI GIAN MÀN HÌNH", "0.0h", "Đang tải dữ liệu..."),
            ("TRUNG BÌNH TUẦN (T2 - CN)", "0.0h", "So với ngày đang xem"),
            ("GIỜ SỬ DỤNG NHIỀU NHẤT", "--:--", "Khung giờ cao điểm"),
            ("SỬ DỤNG NHIỀU NHẤT NGÀY", "Chưa có", "Ứng dụng / trang web đứng đầu"),
        ]
        for idx, (title, val, sub) in enumerate(kpi_titles):
            card = tk.Frame(self.kpi_frame, padx=12, pady=9, highlightthickness=1)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))
            self.kpi_frame.columnconfigure(idx, weight=1, uniform="col")

            # width=1: thẻ rộng theo lưới, chữ dài ngắn thế nào cũng không làm các thẻ xê dịch
            lbl_t = tk.Label(card, text=title, font=("Segoe UI", 8, "bold"), anchor="w", width=1)
            lbl_t.pack(fill="x")
            lbl_v = tk.Label(card, text=val, font=("Segoe UI", 15, "bold"), pady=2, anchor="w", width=1)
            lbl_v.pack(fill="x")
            lbl_s = tk.Label(card, text=sub, font=("Segoe UI", 8), anchor="w", width=1)
            lbl_s.pack(fill="x")
            self.cards.append((card, lbl_t, lbl_v, lbl_s))

        # --- Khu vực 3 Biểu đồ ---
        self.charts_frame = tk.Frame(self.content_frame, padx=16, pady=8)
        self.charts_frame.pack(fill="x", expand=False)

        # Cột 1: Biểu đồ tuần T2 -> CN
        self.week_box = tk.Frame(self.charts_frame, padx=10, pady=8, highlightthickness=1)

        self.week_header = tk.Frame(self.week_box)
        self.week_header.pack(fill="x")

        self.week_title = tk.Label(self.week_header, text="Tuần này (T2 - CN)", font=("Segoe UI", 10, "bold"))
        self.week_title.pack(side="left")

        self.next_week_btn = RoundButton(
            self.week_header, text="▶", font=("Segoe UI", 8, "bold"), relief="flat", padx=6, pady=2, cursor="hand2",
            command=self.next_week,
        )
        self.next_week_btn.pack(side="right")

        self.today_btn = RoundButton(
            self.week_header, text="Hôm nay ▾", font=("Segoe UI", 8, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
            command=self._show_period_menu,
        )
        self.today_btn.pack(side="right", padx=3)

        self.prev_week_btn = RoundButton(
            self.week_header, text="◀", font=("Segoe UI", 8, "bold"), relief="flat", padx=6, pady=2, cursor="hand2",
            command=self.prev_week,
        )
        self.prev_week_btn.pack(side="right")

        self.week_sub_bar = tk.Frame(self.week_box)
        self.week_sub_bar.pack(fill="x", pady=(3, 1))

        self.week_sub_lbl = tk.Label(
            self.week_sub_bar, text="Bấm vào cột ngày để xem chi tiết", font=("Segoe UI", 9), anchor="w"
        )
        self.week_sub_lbl.pack(side="left", fill="x", expand=True)

        # Hàng đệm giữ 3 khung biểu đồ cao đều nhau
        self.week_spacer_bar = tk.Frame(self.week_box, height=22)
        self.week_spacer_bar.pack(fill="x", pady=(2, 0))

        self.fig_week = Figure(figsize=(4.1, 2.35), dpi=chart_dpi)
        self.ax_week = self.fig_week.add_subplot(111)
        self.canvas_week = FigureCanvasTkAgg(self.fig_week, master=self.week_box)
        w_widget = self.canvas_week.get_tk_widget()
        w_widget.configure(cursor="hand2")
        w_widget.pack(fill="both", expand=True)
        self.canvas_week.mpl_connect("button_press_event", self.on_week_chart_click)

        # Cột 2: Biểu đồ giữa ("Tỷ lệ sử dụng theo giờ" / "Tuần này")
        self.mid_box = tk.Frame(self.charts_frame, padx=10, pady=8, highlightthickness=1)

        self.mid_header = tk.Frame(self.mid_box)
        self.mid_header.pack(fill="x")

        self.mid_title = tk.Label(self.mid_header, text="Tỷ lệ sử dụng theo giờ", font=("Segoe UI", 10, "bold"), anchor="w")
        self.mid_title.pack(side="left", fill="x", expand=True)

        # Tách riêng dòng hiển thị thông số và dòng nút chuyển chế độ để không bao giờ đè chữ
        self.mid_info_bar = tk.Frame(self.mid_box)
        self.mid_info_bar.pack(fill="x", pady=(3, 1))

        self.mid_sub_val_lbl = tk.Label(self.mid_info_bar, text="0 phút", font=("Segoe UI", 9, "bold"))
        self.mid_sub_val_lbl.pack(side="left")

        self.mid_sub_hour_lbl = tk.Label(self.mid_info_bar, text="  •  --", font=("Segoe UI", 9, "bold"))
        self.mid_sub_hour_lbl.pack(side="left")

        self.mid_btn_bar = tk.Frame(self.mid_box)
        self.mid_btn_bar.pack(fill="x", pady=(2, 2))

        self.mode_radar_btn = RoundButton(
            self.mid_btn_bar, text="Theo giờ", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=2, cursor="hand2",
            command=lambda: self.set_mid_chart_mode("radar"),
        )
        self.mode_radar_btn.pack(side="left")

        self.mode_app_btn = RoundButton(
            self.mid_btn_bar, text="Tuần này", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=2, cursor="hand2",
            command=lambda: self.set_mid_chart_mode("app"),
        )
        self.mode_app_btn.pack(side="left", padx=(4, 0))

        self.fig_mid = Figure(figsize=(3.6, 2.35), dpi=chart_dpi)
        self.ax_mid = self.fig_mid.add_subplot(111, projection="polar")
        self.canvas_mid = FigureCanvasTkAgg(self.fig_mid, master=self.mid_box)
        m_widget = self.canvas_mid.get_tk_widget()
        m_widget.configure(cursor="crosshair")
        m_widget.pack(fill="both", expand=True)
        m_widget.bind("<Leave>", self._on_mid_leave)
        self.canvas_mid.mpl_connect("button_press_event", self._on_mid_click)
        self.canvas_mid.mpl_connect("motion_notify_event", self._on_mid_hover)
        self.canvas_mid.mpl_connect("axes_leave_event", self._on_mid_leave)

        # Cột 3: Biểu đồ vòng Donut "Phân tích sử dụng"
        self.donut_box = tk.Frame(self.charts_frame, padx=10, pady=8, highlightthickness=1)

        self.donut_header = tk.Frame(self.donut_box)
        self.donut_header.pack(fill="x")

        self.donut_title = tk.Label(self.donut_header, text="Phân tích sử dụng", font=("Segoe UI", 10, "bold"))
        self.donut_title.pack(side="left")

        self.donut_badge = tk.Label(
            self.donut_header, text="HÔM NAY", font=("Segoe UI", 8, "bold"), padx=6, pady=1
        )
        self.donut_badge.pack(side="right")

        # Dòng hiển thị phần trăm + tên mục đang chọn (không bị nút bấm chen ngang)
        self.donut_info_bar = tk.Frame(self.donut_box)
        self.donut_info_bar.pack(fill="x", pady=(3, 1))

        self.donut_sub_lbl = tk.Label(self.donut_info_bar, text="0% • Chưa có", font=("Segoe UI", 9, "bold"), anchor="w")
        self.donut_sub_lbl.pack(side="left", fill="x", expand=True)

        # Dòng nút điều khiển riêng: [Tất cả] [Trang web] | [Theo ngày] [Theo tuần]
        self.donut_btn_bar = tk.Frame(self.donut_box)
        self.donut_btn_bar.pack(fill="x", pady=(2, 2))

        self.donut_scope_all_btn = RoundButton(
            self.donut_btn_bar, text="Tất cả", font=("Segoe UI", 8, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
            command=lambda: self.set_donut_scope("all"),
        )
        self.donut_scope_all_btn.pack(side="left")

        self.donut_scope_web_btn = RoundButton(
            self.donut_btn_bar, text="Trang web", font=("Segoe UI", 8, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
            command=lambda: self.set_donut_scope("web"),
        )
        self.donut_scope_web_btn.pack(side="left", padx=(3, 0))

        self.donut_week_btn = RoundButton(
            self.donut_btn_bar, text="Theo tuần", font=("Segoe UI", 8, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
            command=lambda: self.set_donut_mode("week"),
        )
        self.donut_week_btn.pack(side="right")

        self.donut_day_btn = RoundButton(
            self.donut_btn_bar, text="Theo ngày", font=("Segoe UI", 8, "bold"), relief="flat", padx=7, pady=2, cursor="hand2",
            command=lambda: self.set_donut_mode("day"),
        )
        self.donut_day_btn.pack(side="right", padx=(0, 3))

        self.fig_donut = Figure(figsize=(3.6, 2.35), dpi=chart_dpi)
        self.ax_donut = self.fig_donut.add_subplot(111)
        self.canvas_donut = FigureCanvasTkAgg(self.fig_donut, master=self.donut_box)
        d_widget = self.canvas_donut.get_tk_widget()
        d_widget.configure(cursor="hand2")
        d_widget.pack(fill="both", expand=True)
        d_widget.bind("<Leave>", self._on_donut_leave)
        self.canvas_donut.mpl_connect("motion_notify_event", self._on_donut_hover)
        self.canvas_donut.mpl_connect("axes_leave_event", self._on_donut_leave)

        # --- Danh sách ứng dụng & trang web bên dưới ---
        self.bottom_frame = tk.Frame(self.content_frame, padx=16, pady=6)
        self.bottom_frame.pack(fill="both", expand=True)

        self.bottom_bar = tk.Frame(self.bottom_frame)
        self.bottom_bar.pack(fill="x", pady=(0, 6))

        self.table_title = tk.Label(
            self.bottom_bar,
            text="Ứng dụng & Trang web ngày 07/12 (Bấm vào mục để xem chi tiết)",
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        )
        self.table_title.pack(side="left", fill="x", expand=True)

        self.limit_btn = RoundButton(
            self.bottom_bar,
            text="⏱ Đặt / Xóa giới hạn",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.set_selected_app_limit,
        )
        self.limit_btn.pack(side="right")

        self.list_week_btn = RoundButton(
            self.bottom_bar,
            text="Theo tuần",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: self.set_list_mode("week"),
        )
        self.list_week_btn.pack(side="right", padx=(0, 8))

        self.list_day_btn = RoundButton(
            self.bottom_bar,
            text="Theo ngày",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: self.set_list_mode("day"),
        )
        self.list_day_btn.pack(side="right", padx=(0, 4))

        # Ô tìm kiếm: cửa sổ rộng thì nằm cùng hàng với các nút, hẹp thì xuống hàng riêng
        self.search_box = tk.Frame(self.bottom_frame, highlightthickness=1)
        self.search_icon = tk.Label(self.search_box, text="🔍", font=("Segoe UI", 9), cursor="xterm")
        self.search_icon.pack(side="left", padx=(8, 4))
        self.search_var = tk.StringVar(self.root)
        self.search_entry = tk.Entry(
            self.search_box, textvariable=self.search_var, font=("Segoe UI", 10), relief="flat", bd=0, width=22
        )
        self.search_entry.pack(side="left", fill="both", expand=True, pady=3)
        self.search_hint = tk.Label(
            self.search_entry, text="Tìm ứng dụng, trang web", font=("Segoe UI", 9), bd=0, pady=0, cursor="xterm"
        )
        self.search_hint.place(x=0, rely=0.5, anchor="w")
        self.search_clear = tk.Label(self.search_box, text="✕", font=("Segoe UI", 9), cursor="hand2")
        for part in (self.search_icon, self.search_hint):
            part.bind("<Button-1>", self._focus_search)
        self.search_clear.bind("<Button-1>", self._clear_search)
        self.search_entry.bind("<Escape>", self._clear_search)
        self.root.bind("<Control-f>", self._focus_search)

        self.list_container = tk.Frame(self.bottom_frame, highlightthickness=1, height=280)
        self.list_container.pack(fill="both", expand=True)
        self.list_container.pack_propagate(False)

        self.app_canvas = tk.Canvas(self.list_container, highlightthickness=0, cursor="hand2")
        self.app_scrollbar = ttk.Scrollbar(self.list_container, orient="vertical", command=self._scroll_app_list)
        self.app_canvas.configure(yscrollcommand=self.app_scrollbar.set)

        self.app_scrollbar.pack(side="right", fill="y")
        self.app_canvas.pack(side="left", fill="both", expand=True)

        self.search_var.trace_add("write", self._on_search_changed)
        self.app_canvas.bind("<Button-1>", self._on_app_list_click)
        self.app_canvas.bind("<Motion>", self._on_app_list_hover)
        self.app_canvas.bind("<Leave>", self._on_app_list_leave)
        self.app_canvas.bind("<Configure>", self._on_app_list_resize)

        for box in (self.week_box, self.mid_box, self.donut_box, self.list_container):
            round_corners(box, 12)
        round_corners(self.search_box, 8)
        for card in self.cards:
            round_corners(card[0], 12)
        round_corners(self.donut_badge, 5)

        self._apply_responsive_layout(1260)

    def _sync_main_scrollregion(self, _event=None):
        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))

    def _on_main_canvas_resize(self, _event=None):
        """Đang kéo cửa sổ thì giữ nguyên nội dung, chỉ sắp xếp lại khi người dùng dừng tay.

        Vẽ lại mọi biểu đồ mất khoảng 0,25 giây; làm việc đó ở từng pixel kéo sẽ gây xé hình.
        """
        if self._resize_after_id is not None:
            self.root.after_cancel(self._resize_after_id)
        delay = 120 if is_mouse_button_down() else 1  # Phóng to/thu nhỏ bằng nút thì áp dụng ngay
        self._resize_after_id = self.root.after(delay, self._relayout_to_window)

    def _relayout_to_window(self):
        self._resize_after_id = None
        size = (max(440, self.main_canvas.winfo_width()), max(480, self.main_canvas.winfo_height()))
        if size == self._laid_out_size:
            return
        self._laid_out_size = size
        if not self._redraw_paused:
            self._redraw_paused = True
            set_window_redraw(self.main_scroll_wrap, False)
            # Chờ một nhịp để các khung con nhận kích thước mới rồi mới vẽ và hiện ra
            self.root.after(1, self._reveal_after_relayout)
        self.main_canvas.itemconfigure(self.content_window_id, width=size[0])
        self._apply_responsive_layout(*size)
        self.root.update_idletasks()

    def _reveal_after_relayout(self):
        """Vẽ xong toàn bộ ở kích thước mới rồi mới cho màn hình cập nhật một lần."""
        try:
            if self.snapshot and not self._is_animating:
                self._render_frame(raw_t=1.0, eased_t=1.0)
            else:
                self._draw_app_list(1.0)
            self.root.update_idletasks()
        finally:
            self._redraw_paused = False
            set_window_redraw(self.main_scroll_wrap, True)
            self.root.update_idletasks()

    def _on_app_list_resize(self, _event=None):
        if not self._redraw_paused:
            self._draw_app_list(1.0)

    def _layout_header(self, width: int, narrow: bool):
        """Không đủ chỗ thì hàng nút nằm riêng dưới tiêu đề, hẹp nữa thì tự xuống dòng để không nút nào bị cắt."""
        stacked = width < 1460
        if self._header_layout != (stacked, narrow):
            self._header_layout = (stacked, narrow)
            for btn in self.header_buttons:
                btn.configure(padx=4 if narrow else 10)
            for btn, btn_text in ((self.backup_btn, self._backup_btn_text), (self.recap_btn, self._recap_btn_text)):
                if str(btn["state"]) == "normal":
                    btn.config(text=btn_text())
            self.title_lbl.config(font=("Segoe UI", 14 if narrow else 16, "bold"))
            self.header_left.pack_forget()
            self.header_right.pack_forget()
            if stacked:
                self.header_left.pack(fill="x", anchor="w")
                self.header_right.pack(anchor="w", pady=(6, 0))
            else:
                self.header_right.pack(side="right")
                self.header_left.pack(side="left", fill="x", expand=True)

        rows, used = [[]], 0
        for btn in self.header_buttons:
            btn_width = btn.winfo_reqwidth() + 6
            if stacked and rows[-1] and used + btn_width > width - 32:
                rows.append([])
                used = 0
            rows[-1].append(btn)
            used += btn_width
        if rows == self._header_rows:
            return
        self._header_rows = rows
        for frame in self.header_row_frames:
            frame.pack_forget()
        for frame, buttons in zip(self.header_row_frames, rows):
            frame.pack(anchor="w", pady=(0, 4 if buttons is not rows[-1] else 0))
            for btn in buttons:
                btn.pack(in_=frame, side="left", padx=(0, 6))

    def _apply_responsive_layout(self, width: int, height: int = 800):
        if width >= 1140:
            mode = "wide"
        elif width >= 760:
            mode = "medium"
        else:
            mode = "compact"

        # Điều chỉnh chiều cao khung danh sách dưới cùng cho vừa khít màn hình lớn hoặc thoáng khi thu nhỏ
        self._layout_header(width, narrow=mode != "wide")
        header_stacked = self._header_layout[0]
        if mode == "wide":
            list_h = max(230, height - (520 if header_stacked else 475))
        else:
            list_h = 320
        self.list_container.configure(height=list_h)

        if mode == self._layout_mode:
            return

        self._layout_mode = mode
        if mode == "wide":
            self.search_box.pack(in_=self.bottom_bar, side="right", padx=(8, 10), fill="y")
        else:
            self.search_box.pack(in_=self.bottom_frame, side="top", fill="x", pady=(0, 6), before=self.list_container)
        if mode == "compact":  # Tiêu đề nằm riêng một dòng, nếu không chỉ còn chỗ cho vài chữ
            self.table_title.pack(side="top", fill="x", expand=False, pady=(0, 4), before=self.limit_btn)
        else:
            self.table_title.pack(side="left", fill="x", expand=True, pady=0, before=self.limit_btn)

        # 2. Lưới 4 thẻ KPI: 4x1 (wide), 2x2 (medium), 1x4 (compact)
        # "uniform" giữ các cột theo tỷ lệ cố định; nếu không, chữ dài ngắn khác nhau sẽ đẩy các thẻ xê dịch và để lại vệt
        for c_idx in range(4):
            self.kpi_frame.columnconfigure(c_idx, weight=0, uniform="")
        for idx, (card, _, _, _) in enumerate(self.cards):
            card.grid_forget()
            if mode == "wide":
                card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0), pady=0)
                self.kpi_frame.columnconfigure(idx, weight=1, uniform="col")
            elif mode == "medium":
                r, col = divmod(idx, 2)
                card.grid(row=r, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0), pady=(0 if r == 0 else 8, 0))
                self.kpi_frame.columnconfigure(col, weight=1, uniform="col")
            else:
                card.grid(row=idx, column=0, sticky="nsew", padx=0, pady=(0 if idx == 0 else 6, 0))
                self.kpi_frame.columnconfigure(0, weight=1, uniform="col")

        # 3. Lưới 3 biểu đồ: 3 cột (wide), 2 trên + 1 dưới (medium), 1 cột dọc (compact)
        for c_idx in range(3):
            self.charts_frame.columnconfigure(c_idx, weight=0, uniform="")
        for box in (self.week_box, self.mid_box, self.donut_box):
            box.grid_forget()

        if mode == "wide":
            self.charts_frame.columnconfigure(0, weight=11, uniform="col")
            self.charts_frame.columnconfigure(1, weight=10, uniform="col")
            self.charts_frame.columnconfigure(2, weight=10, uniform="col")
            self.week_box.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=0)
            self.mid_box.grid(row=0, column=1, sticky="nsew", padx=(0, 8), pady=0)
            self.donut_box.grid(row=0, column=2, sticky="nsew", padx=0, pady=0)
            self.fig_week.set_size_inches(4.1, 2.35, forward=True)
            self.fig_mid.set_size_inches(3.6, 2.35, forward=True)
            self.fig_donut.set_size_inches(3.6, 2.35, forward=True)
        elif mode == "medium":
            self.charts_frame.columnconfigure(0, weight=1, uniform="col")
            self.charts_frame.columnconfigure(1, weight=1, uniform="col")
            self.week_box.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=0)
            self.mid_box.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
            self.donut_box.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=0, pady=(8, 0))
            self.fig_week.set_size_inches(4.2, 2.35, forward=True)
            self.fig_mid.set_size_inches(4.2, 2.35, forward=True)
            self.fig_donut.set_size_inches(6.2, 2.35, forward=True)
        else:
            self.charts_frame.columnconfigure(0, weight=1, uniform="col")
            self.week_box.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
            self.mid_box.grid(row=1, column=0, sticky="nsew", padx=0, pady=(8, 0))
            self.donut_box.grid(row=2, column=0, sticky="nsew", padx=0, pady=(8, 0))
            self.fig_week.set_size_inches(4.6, 2.3, forward=True)
            self.fig_mid.set_size_inches(4.6, 2.35, forward=True)
            self.fig_donut.set_size_inches(4.6, 2.35, forward=True)

        self._update_bottom_header_and_buttons()

    def _is_descendant_of(self, widget, ancestor) -> bool:
        cur = widget
        while cur is not None:
            if cur == ancestor:
                return True
            cur = getattr(cur, "master", None)
        return False

    def _on_global_mousewheel(self, event):
        if self.root.state() == "withdrawn":
            return
        delta_units = int(-1 * (event.delta / 120))
        if delta_units == 0:
            delta_units = -1 if event.delta > 0 else 1

        # Nếu con trỏ đang nằm trên danh sách ứng dụng: cuộn danh sách trước, chạm biên thì cuộn cả trang
        if self._is_descendant_of(event.widget, self.list_container):
            first, last = self.app_canvas.yview()
            can_scroll_list = (last - first) < 0.999
            if can_scroll_list:
                if (delta_units < 0 and first > 0.001) or (delta_units > 0 and last < 0.999):
                    self._scroll_app_list("scroll", delta_units, "units")
                    return

        # Cuộn khung trang chính
        m_first, m_last = self.main_canvas.yview()
        if (m_last - m_first) < 0.999:
            self.main_canvas.yview_scroll(delta_units, "units")

    def _scroll_app_list(self, *args):
        """Cuộn danh sách rồi vẽ ngay các dòng vừa lộ ra, để không có khoảnh khắc nào bị trống."""
        self.app_canvas.yview(*args)
        top = self.app_canvas.canvasy(0)
        bottom = top + self.app_canvas.winfo_height()
        if self.list_hitboxes and (top - 4 < self._list_drawn[0] or bottom + 4 > self._list_drawn[1]):
            self._draw_app_list(self._list_progress)

    def _hit_test_app_list(self, canvas_y: float):
        for item in self.list_hitboxes:
            if item[0] <= canvas_y < item[1]:
                return item[2:]
        return None

    def _on_app_list_hover(self, event):
        items, _ = self._get_active_list_data()
        if not items:
            return
        y = self.app_canvas.canvasy(event.y)
        new_hover = self._hit_test_app_list(y)
        if new_hover != self.hovered_target:
            self.hovered_target = new_hover
            if not self._is_animating:
                self._draw_app_list(1.0)
                if new_hover is not None and not self._is_donut_animating:
                    app_idx = new_hover[1]
                    if 0 <= app_idx < len(items):
                        item_key = items[app_idx]["key"]
                        meta_exes = {m["exe"] for m in self.donut_slices_meta}
                        if item_key in meta_exes:
                            target_donut = item_key
                        elif self.donut_mode == self.list_mode and "__other__" in meta_exes:
                            target_donut = "__other__"
                        else:
                            target_donut = None
                        if target_donut != self.hovered_donut_exe:
                            self.hovered_donut_exe = target_donut
                            self._render_donut_section(raw_t=1.0, eased_t=1.0)
                elif self.hovered_donut_exe is not None and not self._is_donut_animating:
                    self.hovered_donut_exe = None
                    self._render_donut_section(raw_t=1.0, eased_t=1.0)

    def _on_app_list_leave(self, _event):
        if self.hovered_target is not None:
            self.hovered_target = None
            if not self._is_animating:
                self._draw_app_list(1.0)
        if self.hovered_donut_exe is not None:
            self.hovered_donut_exe = None
            if not self._is_animating and not self._is_donut_animating and self.snapshot:
                self._render_donut_section(raw_t=1.0, eased_t=1.0)

    def _on_app_list_click(self, event):
        self.app_canvas.focus_set()  # Rời ô tìm kiếm
        items, breakdown_map = self._get_active_list_data()
        if not items:
            return
        y = self.app_canvas.canvasy(event.y)
        hit = self._hit_test_app_list(y)
        if hit is None:
            return

        kind = hit[0]
        idx = hit[1]
        if not (0 <= idx < len(items)):
            return

        item = items[idx]
        item_key = item["key"]
        item_name = item["name"]
        parent_exe = item.get("parent_exe", item_key)
        has_subs = bool(breakdown_map.get(item_key))

        if kind == "sub":
            if self.selected_app_exe != item_key:
                self.selected_app_exe = item_key
                self.selected_app_name = item_name
                self.selected_parent_exe = parent_exe
                self._draw_app_list(1.0)
                self._load_selected_app_only(animate_mid=True)
            return

        if self.selected_app_exe == item_key:
            if has_subs and item_key not in self.expanded_apps:
                self.expanded_apps.add(item_key)
                self._draw_app_list(1.0)
                return
            self.expanded_apps.discard(item_key)
            self.selected_app_exe = None
            self.selected_app_name = None
            self.selected_parent_exe = None
            if self.mid_chart_mode == "app" and not self.snapshot["unselected"]:
                self.mid_chart_mode = "radar"
            self._draw_app_list(1.0)
            self._update_usage_cards(raw_t=1.0, eased_t=1.0)
            self._start_mid_animation()
            return

        self.selected_app_exe = item_key
        self.selected_app_name = item_name
        self.selected_parent_exe = parent_exe
        if has_subs:
            self.expanded_apps.add(item_key)
        self._draw_app_list(1.0)
        self._load_selected_app_only(animate_mid=True)

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.theme_btn.config(
            text="🌙 Chế độ Tối" if self.theme_name == "light" else "☀ Chế độ Sáng"
        )
        self.apply_theme()
        if self.snapshot:
            self._render_frame(raw_t=1.0, eased_t=1.0)

    def apply_theme(self):
        t = THEMES[self.theme_name]
        dialogs.set_theme(t, dark=self.theme_name == "dark")
        dialogs.style_titlebar(self.root)
        dialogs.style_scrollbars(self.main_scrollbar, self.app_scrollbar)
        self.root.configure(bg=t["bg"])
        self.main_scroll_wrap.configure(bg=t["bg"])
        self.main_canvas.configure(bg=t["bg"])
        self.content_frame.configure(bg=t["bg"])

        self.header.configure(bg=t["bg"])
        self.header_left.configure(bg=t["bg"])
        for frame in (self.header_right, *self.header_row_frames):
            frame.configure(bg=t["bg"])
        self.title_lbl.configure(bg=t["bg"], fg=t["fg"])
        self.status_lbl.configure(bg=t["bg"], fg=t["accent2"])

        for btn in (
            self.theme_btn,
            self.autostart_btn,
            self.refresh_btn,
            self.limit_btn,
            self.export_btn,
            self.recap_btn,
            self.backup_btn,
            self.focus_schedule_btn,
        ):
            btn.configure(bg=t["card"], fg=t["fg"], activebackground=t["pill"], activeforeground=t["fg"])
        self._update_focus_btn_style()

        for btn in (
            self.prev_week_btn,
            self.today_btn,
            self.next_week_btn,
            self.mode_radar_btn,
            self.mode_app_btn,
            self.donut_day_btn,
            self.donut_week_btn,
            self.donut_scope_all_btn,
            self.donut_scope_web_btn,
            self.list_day_btn,
            self.list_week_btn,
        ):
            btn.configure(bg=t["pill"], fg=t["fg"], activebackground=t["border"], activeforeground=t["fg"])

        self.kpi_frame.configure(bg=t["bg"])
        for card, lbl_t, lbl_v, lbl_s in self.cards:
            card.configure(bg=t["card"], highlightbackground=t["border"])
            lbl_t.configure(bg=t["card"], fg=t["sub_fg"])
            lbl_v.configure(bg=t["card"], fg=t["accent"])
            lbl_s.configure(bg=t["card"], fg=t["sub_fg"])

        self.charts_frame.configure(bg=t["bg"])
        for box, hdr, ttl in (
            (self.week_box, self.week_header, self.week_title),
            (self.mid_box, self.mid_header, self.mid_title),
            (self.donut_box, self.donut_header, self.donut_title),
        ):
            box.configure(bg=t["card"], highlightbackground=t["border"])
            hdr.configure(bg=t["card"])
            ttl.configure(bg=t["card"], fg=t["fg"])

        self.week_sub_bar.configure(bg=t["card"])
        self.week_spacer_bar.configure(bg=t["card"])
        self.mid_info_bar.configure(bg=t["card"])
        self.mid_btn_bar.configure(bg=t["card"])
        self.donut_info_bar.configure(bg=t["card"])
        self.donut_btn_bar.configure(bg=t["card"])

        self.week_sub_lbl.configure(bg=t["card"], fg=t["sub_fg"])
        self.mid_sub_val_lbl.configure(bg=t["card"], fg=t["radar"])
        self.mid_sub_hour_lbl.configure(bg=t["card"], fg=t["fg"])
        self.donut_badge.configure(bg=t["pill"], fg=t["accent"])
        self.donut_sub_lbl.configure(bg=t["card"], fg=t["radar"])

        self.bottom_frame.configure(bg=t["bg"])
        self.bottom_bar.configure(bg=t["bg"])
        self.table_title.configure(bg=t["bg"], fg=t["fg"])
        self.search_box.configure(bg=t["card"], highlightbackground=t["border"])
        self.search_entry.configure(bg=t["card"], fg=t["fg"], insertbackground=t["fg"], selectbackground=t["accent"])
        for part in (self.search_icon, self.search_hint, self.search_clear):
            part.configure(bg=t["card"], fg=t["sub_fg"])
        self.list_container.configure(bg=t["card"], highlightbackground=t["border"])
        self.app_canvas.configure(bg=t["card"])
        self._update_bottom_header_and_buttons()
        refresh_rounded(self.root)

    # --- Vẽ toàn bộ khung hình ---
    def _render_frame(self, raw_t: float, eased_t: float, elapsed: float | None = None):
        if self.root.state() == "withdrawn" or not self.snapshot:
            return

        t = THEMES[self.theme_name]
        snap = self.snapshot
        weekly_rows = snap["weekly_rows"]
        daily_items = snap["daily_items"]
        overall_hourly_map = snap["overall_hourly_map"]

        unselected = snap["unselected"]
        if unselected:  # Các thẻ số liệu cũng tính cho cả khoảng thay vì một ngày
            daily_items = snap["weekly_items"]
            overall_hourly_map = snap["radar_hourly_map"]
            no_data_note = "Chưa có dữ liệu trong khoảng này"
            top_tag = self._period_tag()
        else:
            top_tag = self._selected_day_text()
            no_data_note = f"Chưa có dữ liệu ngày {top_tag}"
        total_day_sec = sum(it["seconds"] for it in daily_items)

        recent_weeks, shown_range = snap["recent_weeks"], snap["range"]
        today = datetime.now().date()
        if shown_range:
            set_widget(self.week_title, text=range_name(*shown_range, today) or "Khoảng ngày")
            hint = "Bấm cột để xem ngày" if snap["daily_bars"] else "Bấm cột để xem riêng"
            set_widget(self.week_sub_lbl, text=f"{format_range(*shown_range)} • {hint}")
            at_newest = shown_range[1] >= today
        elif recent_weeks:
            first = date.fromisoformat(recent_weeks[0][1])
            last = date.fromisoformat(recent_weeks[-1][1]) + timedelta(days=6)
            set_widget(self.week_title, text="7 tuần gần nhất" if recent_weeks[-1][0] == 0 else "7 tuần trước đó")
            set_widget(self.week_sub_lbl, text=f"{format_range(first, last)} • Bấm cột để xem tuần")
            at_newest = (recent_weeks[-1][0] if unselected else self.week_offset) >= 0
        else:
            set_widget(self.week_title, text=f"{self._week_prefix()} (T2 - CN)")
            set_widget(self.week_sub_lbl, text=f"{format_range(snap['monday'], snap['sunday'])} • Bấm cột để xem ngày")
            at_newest = self.week_offset >= 0
        set_widget(self.next_week_btn, state="disabled" if at_newest else "normal")

        # 1. KPI Cards
        self._update_usage_cards(raw_t=raw_t, eased_t=eased_t)

        overall_peak_hour = max(overall_hourly_map, key=overall_hourly_map.get)
        overall_peak_sec = overall_hourly_map[overall_peak_hour]
        if overall_peak_sec > 0:
            set_widget(self.cards[2][2], text=f"{overall_peak_hour:02d}:00 - {overall_peak_hour + 1:02d}:00")
            set_widget(self.cards[2][3], text=fit_text(self.cards[2][3], f"{format_vn_natural(overall_peak_sec)} ({format_vn_hour_name(overall_peak_hour)})"))
        else:
            set_widget(self.cards[2][2], text="--:--")
            set_widget(self.cards[2][3], text=fit_text(self.cards[2][3], no_data_note))

        if daily_items and total_day_sec > 0:
            top_item = daily_items[0]
            top_pct = top_item["seconds"] / total_day_sec * 100
            set_widget(self.cards[3][1], text=fit_text(self.cards[3][1], f"DÙNG NHIỀU NHẤT ({top_tag})", f"NHIỀU NHẤT {top_tag}", top_tag))
            set_widget(self.cards[3][2], text=fit_text(self.cards[3][2], top_item["name"]))
            set_widget(self.cards[3][3], text=fit_text(
                self.cards[3][3], f"{format_vn_natural(top_item['seconds'])} ({top_pct:.0f}%) • {top_item['category']}"
            ))
        else:
            set_widget(self.cards[3][1], text=fit_text(self.cards[3][1], f"DÙNG NHIỀU NHẤT ({top_tag})", f"NHIỀU NHẤT {top_tag}", top_tag))
            set_widget(self.cards[3][2], text="Chưa có")
            set_widget(self.cards[3][3], text="Không có hoạt động" if unselected else "Không có hoạt động trong ngày")

        # 2. Biểu đồ cột Tuần
        shown_bars = ("range", *shown_range) if shown_range else (
            ("weeks", recent_weeks[0][1]) if recent_weeks else ("days", snap["monday"])
        )
        week_t = self._progress_for("week", shown_bars, eased_t, self._anim_start_time)
        if shown_range:
            self._draw_weekly_bar_chart(t, snap["range_bars"], week_t, snap["pick"], eased_t < 1.0)
        elif recent_weeks:
            week_bars, last_month = [], None
            for off, day, sec in recent_weeks:
                monday = date.fromisoformat(day)
                month = f"{monday.month}/{monday.year}"
                # Chỉ ghi tháng khi sang tháng mới để các nhãn không dính nhau
                label = f"{monday.day}\n" + (month if month != last_month else "")
                last_month = month
                week_bars.append((off, label, sec))
            self._draw_weekly_bar_chart(t, week_bars, week_t, None if unselected else self.week_offset, eased_t < 1.0)
        else:
            self._draw_weekly_bar_chart(t, weekly_rows, week_t, None if unselected else self.selected_date, eased_t < 1.0)

        # 3. Biểu đồ giữa
        self._render_mid_chart(raw_t=raw_t, eased_t=eased_t)

        # 4. Biểu đồ tròn "Phân tích sử dụng"
        if elapsed is not None:
            donut_raw_t = min(1.0, elapsed / DONUT_ANIM_DURATION)
            donut_eased_t = 1.0 - (1.0 - donut_raw_t) ** 3
        else:
            donut_raw_t = raw_t
            donut_eased_t = eased_t
        self._render_donut_section(raw_t=donut_raw_t, eased_t=donut_eased_t)

        # 5. Danh sách ứng dụng & trang web bên dưới
        self._update_bottom_header_and_buttons()
        self._draw_app_list(eased_t)

    def _update_usage_cards(self, raw_t: float, eased_t: float):
        """Hai thẻ đầu: số liệu chung của máy, hoặc của riêng mục đang chọn trong danh sách."""
        if self.root.state() == "withdrawn" or not self.snapshot:
            return
        snap = self.snapshot
        app_key = self.selected_app_exe
        if app_key and snap["app_key"] != app_key:
            return  # Số liệu của mục vừa chọn đang được đọc, giữ nguyên thẻ để không hiện nhầm

        # Con số trung bình chỉ chạy hiệu ứng khi đổi tuần, không chạy khi đổi ngày hay chọn mục khác
        period_rows = snap["period_rows"]
        app_rows = snap["app_week_rows"]
        vs_range = bool(snap["pick"] and snap["daily_bars"])
        if vs_range:  # Chọn một ngày thì vẫn tính trung bình của cả khoảng
            period_rows, app_rows = snap["range_bars"], snap["app_range_bars"]
        avg_t = self._progress_for(
            "average", (app_key, period_rows[0][0], len(period_rows)), eased_t, self._anim_start_time
        )
        def average(rows):
            used = [r[2] for r in rows if r[2] > 0]
            return int(sum(used) / len(used)) if used else 0, len(used)

        if app_key:
            name = truncate_text(self.selected_app_name or app_key, 14)
            current, longest, last_day = snap["app_streak"]
            avg_sec, days = average(app_rows)
            dates = format_range(*self._period_bounds())
            week = {0: "TUẦN NÀY", -1: "TUẦN TRƯỚC"}.get(self.week_offset, dates)
            unused_note = "Không dùng tuần này" if self.week_offset == 0 else "Không dùng tuần đó"
            if snap["range"]:
                week, unused_note = self._period_tag(), "Không dùng trong khoảng này"
                if vs_range:
                    week = dates = format_range(*snap["range"])
            elif self._shows_seven_weeks():
                week = "7 TUẦN" if self._period_is_current() else dates
                unused_note = "Không dùng trong 7 tuần"
            streak_note = f"Dài nhất {longest} ngày" if current else (
                f"Dùng gần nhất {date.fromisoformat(last_day):%d/%m/%Y}" if last_day else "Chưa có dữ liệu"
            )
            texts = (
                ("CHUỖI SỬ DỤNG LIÊN TIẾP HIỆN TẠI", f"{current} ngày", f"{name} • {streak_note}"),
                (
                    f"{'TRUNG BÌNH' if week == dates else 'MỨC SỬ DỤNG TRUNG BÌNH'} {week}",
                    format_duration(int(round(avg_sec * avg_t))),
                    f"{name} • {f'{days} ngày có dùng' if days else unused_note}",
                ),
            )
        elif snap["unselected"]:
            items = snap["weekly_items"]
            total_sec = sum(it["seconds"] for it in items)
            web_count = sum(1 for it in items if it.get("is_web"))
            avg_sec, days = average(period_rows)
            avg_note = f"{days} ngày có dùng • {format_range(*self._period_bounds())}"
            if vs_range:
                diff_pct = (total_sec - avg_sec) / avg_sec * 100 if avg_sec > 0 else 0
                avg_note = f"{self._period_name()}: {diff_pct:+.0f}% so với TB"
            texts = (
                (
                    f"THỜI GIAN MÀN HÌNH ({self._period_tag()})",
                    "0.0h" if raw_t == 0 else format_duration(int(round(total_sec * eased_t))),
                    f"{len(items) - web_count} ứng dụng & {web_count} trang web",
                ),
                (
                    "TRUNG BÌNH MỖI NGÀY (7 TUẦN)" if self._shows_seven_weeks()
                    else "TRUNG BÌNH MỖI NGÀY" if snap["range"] else "TRUNG BÌNH TUẦN (T2 - CN)",
                    format_duration(int(round(avg_sec * avg_t))) if avg_t > 0 else "0.0h",
                    avg_note,
                ),
            )
        else:
            items = snap["daily_items"]
            sel_short = self._selected_day_text()
            is_today = self.selected_date == datetime.now().strftime("%Y-%m-%d")
            total_sec = sum(it["seconds"] for it in items)
            web_count = sum(1 for it in items if it.get("is_web"))
            avg_sec, _ = average(snap["weekly_rows"])
            diff_pct = (total_sec - avg_sec) / avg_sec * 100 if avg_sec > 0 else 0
            texts = (
                (
                    f"THỜI GIAN MÀN HÌNH ({'HÔM NAY' if is_today else sel_short})",
                    "0.0h" if raw_t == 0 else format_duration(int(round(total_sec * eased_t))),
                    f"{len(items) - web_count} ứng dụng & {web_count} trang web",
                ),
                (
                    "TRUNG BÌNH TUẦN (T2 - CN)",
                    format_duration(int(round(avg_sec * avg_t))) if avg_t > 0 else "0.0h",
                    f"{sel_short}: {diff_pct:+.0f}% so với TB tuần",
                ),
            )
        for (_, *labels), (title, value, sub) in zip(self.cards, texts):
            for label, text in zip(labels, (title, value, sub)):
                # Khoảng ngày vắt qua hai năm rất dài: bỏ bớt phần chữ đầu để vẫn thấy đủ năm
                choices = (text, text.replace("THỜI GIAN MÀN HÌNH", "TỔNG")) if label is labels[0] else (text,)
                set_widget(label, text=fit_text(label, *choices))

    def _week_prefix(self) -> str:
        if self.week_offset == 0:
            return "Tuần này"
        return "Tuần trước" if self.week_offset == -1 else f"Cách đây {abs(self.week_offset)} tuần"

    def _shows_seven_weeks(self) -> bool:
        """Đang ở chế độ 7 tuần và không chọn cột nào: số liệu là tổng của cả 7 tuần."""
        return bool(self.snapshot and self.snapshot["unselected"] and self.snapshot["recent_weeks"])

    def _period_is_current(self) -> bool:
        return self.snapshot["recent_weeks"][-1][0] == 0 if self._shows_seven_weeks() else self.week_offset == 0

    def _period_name(self) -> str:
        """Tên của khoảng đang cộng dồn, vd. "Tuần này", "30 ngày qua"; không có tên thì ghi ngày tháng năm."""
        snap = self.snapshot
        if snap["range"]:
            name = "" if snap["pick"] else range_name(*snap["range"], datetime.now().date())
            return name or format_range(*self._period_bounds())
        if self._shows_seven_weeks():
            return "7 tuần gần nhất" if self._period_is_current() else "7 tuần trước đó"
        return self._week_prefix()

    def _period_tag(self) -> str:
        """Nhãn ngắn viết hoa cho thẻ số liệu: tên khoảng nếu là khoảng hiện tại, còn lại ghi ngày tháng năm."""
        if self.snapshot["range"] or self._period_is_current():
            return self._period_name().upper()
        return format_range(*self._period_bounds())

    def _period_bounds(self) -> tuple[date, date]:
        rows = self.snapshot["period_rows"]
        return date.fromisoformat(rows[0][0]), date.fromisoformat(rows[-1][0])

    def _selected_day_text(self) -> str:
        return f"{date.fromisoformat(self.selected_date):%d/%m/%Y}"

    def _render_mid_chart(self, raw_t: float, eased_t: float):
        if self.root.state() == "withdrawn" or not self.snapshot:
            return
        t = THEMES[self.theme_name]
        snap = self.snapshot

        if self.mid_chart_mode == "app":
            app_col = self._mid_bar_color(t)
            self.mode_app_btn.configure(bg=app_col, fg="#0F172A" if is_light_color(app_col) else "#FFFFFF")
            self.mode_radar_btn.configure(bg=t["pill"], fg=t["fg"])
            set_widget(self.canvas_mid.get_tk_widget(), cursor="hand2")
            self._draw_app_weekly_bar_chart(t, eased_t)
        else:
            self.mode_radar_btn.configure(bg=t["radar"], fg="#FFFFFF")
            self.mode_app_btn.configure(bg=t["pill"], fg=t["fg"])
            set_widget(self.canvas_mid.get_tk_widget(), cursor="crosshair")

            # Đang xem 7 tuần thì số giờ là tổng của cả tuần, ghi rõ tuần nào ở tiêu đề
            period = f" • {self._period_name()}" if snap["recent_weeks"] or snap["unselected"] else ""
            if self.selected_app_exe:
                h_map = snap["app_hourly_map"]
                safe_app = truncate_text(self.selected_app_name or self.selected_app_exe, 24)
                set_widget(self.mid_title, text=f"Theo giờ • {safe_app}{period}")
            else:
                h_map = snap["radar_hourly_map"]
                set_widget(self.mid_title, text=f"Tỷ lệ sử dụng theo giờ{period}")

            peak_hour = max(h_map, key=h_map.get)
            peak_sec = h_map[peak_hour]
            self._draw_hourly_radar_chart(t, h_map, peak_hour, peak_sec, raw_t)

    def _progress_for(self, part: str, content, eased_t: float, run_id: float) -> float:
        """Tiến độ hiệu ứng (0 - 1) của một phần: chỉ chạy khi nội dung phần đó đổi (vd. sang tuần khác).

        Bấm qua lại các ngày trong cùng tuần thì nội dung không đổi nên luôn trả về 1 (đứng yên),
        kể cả khi bấm lúc hiệu ứng trước còn đang chạy dở. run_id là thời điểm bắt đầu lượt hiệu ứng.
        """
        if part not in self._part_runs or self._part_runs[part][0] != content:
            self._part_runs[part] = (content, run_id)
        return eased_t if self._part_runs[part][1] == run_id else 1.0

    def _draw_bars(self, canvas, state, new_axes, t: dict, rows: list, selected, color: str, grow: float, animated: bool):
        """Vẽ biểu đồ cột lên canvas, dùng lại biểu đồ đang có nếu số liệu không đổi. Trả về trạng thái để lưu."""
        content = ("bars", tuple(map(tuple, rows)), color, self.theme_name, tuple(canvas.figure.get_size_inches()))
        chart = state[2] if state and state[0][0] == "bars" else None
        if chart is None or state[0] != content:
            chart = BarChart(new_axes(), t, rows, color, previous=chart)
        chart.select(selected)
        if chart.update(grow, animated):
            # Khi đứng yên, ảnh nền đã lưu cộng với các phần chuyển động là đủ, không cần vẽ lại cả biểu đồ
            saved = self._chart_backgrounds.get(canvas)
            self._show_chart(canvas, chart.moving, done=chart.settled and (saved is None or saved[0] is not chart.moving))
        return content, None, chart

    def _draw_weekly_bar_chart(self, t: dict, rows: list, grow: float, selected, animated: bool):
        def new_axes():
            self.ax_week.clear()
            return self.ax_week

        self._week_chart_state = self._draw_bars(
            self.canvas_week, self._week_chart_state, new_axes, t, rows, selected, t["accent"], grow, animated
        )

    def _draw_hourly_radar_chart(self, t: dict, hourly_map: dict, peak_hour: int, peak_sec: int, raw_t: float):
        """Vòng tròn 24 giờ: vòng lưới trong cùng là mức 0, càng dùng nhiều đường càng nhô ra ngoài."""
        self._radar_hourly_map = hourly_map
        self._radar_peak_hour = peak_hour
        self._radar_peak_sec = peak_sec

        if raw_t < 0.99:
            if peak_sec > 0:
                self._update_radar_subtitle_text(peak_sec, peak_hour)
            else:
                self._update_radar_subtitle_text(0, None)
        look = (self.theme_name, tuple(self.fig_mid.get_size_inches()))
        content = ("radar", look, tuple(hourly_map[h] for h in range(24)), self.hovered_radar_hour)
        if self._mid_chart_state and self._mid_chart_state[:2] == (content, raw_t):
            if raw_t >= 0.99:
                self._apply_radar_cursor_visuals()
            return
        self._mid_chart_state = (content, raw_t)
        if self._radar_parts is None or self._radar_parts[0] != look:
            self._radar_parts = (look, *self._build_radar(t))
        _look, outline, shade, line, moving = self._radar_parts

        vals = np.array([hourly_map[h] for h in range(24)], dtype=float)
        radii = RADAR_ZERO_R + (RADAR_PEAK_R - RADAR_ZERO_R) * vals / max(vals.max(), 1.0)

        # Hai giờ chênh nhau thì nối bằng đường thẳng, gần bằng nhau thì đi theo cung tròn;
        # sau đó chỉ bo nhẹ các góc để đỉnh vẫn nhọn và đúng giờ
        steps = 30
        angles = np.linspace(0, 2 * np.pi, 24 * steps + 1)
        part = np.arange(steps) / steps
        hour_angle = 2 * np.pi / 24
        start, end = radii[:, None], np.roll(radii, -1)[:, None]
        arc = start + (end - start) * part
        straight = start * end * np.sin(hour_angle) / (
            start * np.sin(hour_angle * part) + end * np.sin(hour_angle * (1 - part))
        )
        weight = np.abs(start - end) / np.maximum(start, end)
        curve = (weight * straight + (1 - weight) * arc).ravel()
        kernel = np.hanning(9)[1:-1]
        half = len(kernel) // 2
        curve = np.convolve(np.concatenate((curve[-half:], curve, curve[:half])), kernel / kernel.sum(), mode="valid")
        curve = np.append(curve, curve[0])
        self._radar_hour_r = curve[:-1:steps]  # Chấm tròn nằm đúng trên đường vẽ

        visible = angles <= raw_t * 2 * np.pi + 1e-9
        vis_angles, vis_radii = angles[visible], curve[visible]
        shade.set_visible(len(vis_angles) > 1)
        line.set_data(vis_angles, vis_radii)
        if len(vis_angles) > 1:
            outline.set_xy(np.column_stack((
                np.concatenate(([0.0], vis_angles, [vis_angles[-1]])), np.concatenate(([0.0], vis_radii, [0.0])),
            )))
            shade.set_clip_path(outline)

        if raw_t >= 0.99:
            self._apply_radar_cursor_visuals()
        else:
            self._radar_cursor_line.set_visible(False)
            self._radar_cursor_dot.set_visible(False)
        self._show_chart(self.canvas_mid, moving, done=raw_t >= 0.99)

    def _build_radar(self, t: dict) -> tuple:
        """Dựng khung của biểu đồ vòng giờ; hiệu ứng và số liệu mới chỉ cập nhật các phần được trả về."""
        self.fig_mid.clear()
        self.fig_mid.patch.set_facecolor(t["card"])
        ax = self.fig_mid.add_subplot(111, projection="polar")
        self.ax_mid = ax
        ax.set_facecolor(t["card"])

        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        ax.set_axisbelow("line")  # Lưới nằm trên phần tô màu nhưng dưới đường biểu đồ

        outline, = ax.fill([0.0, 0.0, 0.0], [0.0, 0.0, 0.0], facecolor="none", edgecolor="none")
        # Màu nhạt ở tâm, đậm dần ra ngoài, chỉ tô trong phần nằm dưới đường biểu đồ
        # (dùng màu đục đã pha sẵn với màu nền, vì màu trong suốt sẽ lộ các đường ghép)
        grid_angle, grid_r = np.meshgrid(np.linspace(0, 2 * np.pi, 73), np.linspace(0, 1.0, 11))
        card, red = np.array(to_rgba(t["card"])), np.array(to_rgba(t["radar"]))
        shade = ax.pcolormesh(
            grid_angle, grid_r, grid_r, vmin=0.0, vmax=1.0, shading="gouraud", zorder=0.8,
            cmap=LinearSegmentedColormap.from_list("radar", [card + (red - card) * 0.05, card + (red - card) * 0.70]),
        )
        line, = ax.plot([], [], color=t["radar"], linewidth=1.3, solid_joinstyle="round", zorder=4)

        self._radar_cursor_line, = ax.plot(
            [0.0, 0.0],
            [0.0, 1.0],
            color=t["radar"],
            linestyle=(0, (1.2, 2.6)),
            linewidth=1.5,
            zorder=6,
            visible=False,
        )
        self._radar_cursor_dot, = ax.plot(
            [0.0],
            [0.0],
            marker="o",
            markersize=8.5,
            color=t["radar"],
            markeredgecolor=t["card"],
            markeredgewidth=2.0,
            zorder=7,
            visible=False,
        )

        tick_angles = np.linspace(0, 2 * np.pi, 12, endpoint=False)
        tick_labels = [
            "nửa đêm", "2 Sáng", "4 Sáng", "6 Sáng", "8 Sáng", "10 Sáng",
            "giữa trưa", "2 Chiều", "4 Chiều", "6 Chiều", "8 Chiều", "10 Chiều",
        ]
        ax.set_xticks(tick_angles)
        ax.set_xticklabels(tick_labels, color=t["sub_fg"], fontsize=7.5)
        ax.tick_params(axis="x", pad=2)

        ax.set_ylim(0, 1.0)
        ax.set_yticks([0.2, 0.4, 0.6, 0.8])
        ax.set_yticklabels([])
        ax.grid(True, color=t["border"], linewidth=0.7, alpha=0.85)
        ax.spines["polar"].set_color(t["border"])
        ax.spines["polar"].set_linewidth(0.8)

        try:
            for _ in range(3):  # Kích thước nhãn phụ thuộc vị trí, canh vài lần để đứng yên hẳn
                self.fig_mid.tight_layout(pad=0.5)
        except Exception:
            pass
        grid_lines = [tick.gridline for axis in (ax.xaxis, ax.yaxis) for tick in axis.get_major_ticks()]
        return outline, shade, line, [shade, *grid_lines, line]

    def _mid_bar_color(self, t: dict) -> str:
        if self.selected_app_exe:
            return resolve_visual_brand(self.selected_app_name or self.selected_app_exe, t)
        return t["accent"]  # Tổng của cả máy: cùng màu với biểu đồ tuần bên trái

    def _mid_bar_rows(self) -> list[tuple]:
        """Các cột của biểu đồ giữa: của mục đang chọn, hoặc của cả máy nếu không chọn mục nào."""
        snap, has_app = self.snapshot, bool(self.selected_app_exe)
        if snap["range"]:
            return snap["app_range_bars" if has_app else "range_bars"]
        return sum_by_weekday(snap["app_week_rows" if has_app else "period_rows"])

    def _draw_app_weekly_bar_chart(self, t: dict, eased_t: float):
        """Thời gian theo từng ngày của mục đang chọn; chọn một cột thì hiện ngày và số giờ của cột đó."""
        snap = self.snapshot
        bar_rows = self._mid_bar_rows()
        span = snap["range"] or self._period_bounds()
        # Cột chỉ mọc lại khi đổi ứng dụng hoặc đổi tuần; bấm sang ngày khác thì chỉ đường chấm trượt đi
        run_id, animated = max(self._anim_start_time, self._mid_anim_start_time), eased_t < 1.0
        eased_t = self._progress_for("app_week", (self.selected_app_exe, *span), eased_t, run_id)
        bar_col = self._mid_bar_color(t)
        name = truncate_text(self.selected_app_name or self.selected_app_exe or "Tổng thiết bị", 24)
        if snap["range"]:
            period, selected = range_name(*span, datetime.now().date()) or "Khoảng ngày", snap["pick"]
        else:
            period = self._period_name()
            selected = self.picked_weekday if snap["unselected"] else self.selected_date
        set_widget(self.mid_title, text=f"{period} • {name}")

        def day_text(start: date, end: date) -> str:
            return format_day(start) if start == end else format_range(start, end)

        when, shown_sec = day_text(*span), sum(r[2] for r in bar_rows)
        picked = next((r for r in bar_rows if r[0] == selected), None)
        if picked:
            key, _label, shown_sec = picked
            if isinstance(key, int):
                when = f"{WEEKDAY_NAMES[key]} (cộng 7 tuần)"
            elif isinstance(key, str):
                when = format_day(date.fromisoformat(key))
            else:
                when = day_text(*key)
        set_widget(self.mid_sub_val_lbl, text=when, fg=bar_col)
        set_widget(self.mid_sub_hour_lbl, text=f"  •  {format_vn_natural(int(shown_sec * eased_t))}", fg=t["fg"])

        def new_axes():
            self._radar_parts = None
            self.fig_mid.clear()
            self.ax_mid = self.fig_mid.add_subplot(111)
            return self.ax_mid

        self._mid_chart_state = self._draw_bars(
            self.canvas_mid, self._mid_chart_state, new_axes, t, bar_rows, selected, bar_col, eased_t, animated
        )

    def _draw_app_donut_chart(
        self,
        t: dict,
        items: list[dict],
        total_sec: int,
        badge_text: str,
        raw_t: float,
        eased_t: float,
    ):
        set_widget(self.donut_badge, text=badge_text)

        slices = []
        if items and total_sec > 0:
            # Xem tổng khi không chọn cột: gộp các mục dưới 4% vào "Khác"; còn lại vẫn là 5%
            show_total = self.snapshot["unselected"] and self.donut_mode == "week"
            min_share_sec = total_sec * (0.04 if show_total else 0.05)
            for it in items:
                if it["seconds"] >= min_share_sec:
                    self._ensure_item_icons(it)
                    slices.append((it["key"], it["name"], it["seconds"], resolve_visual_brand(it["name"], t), False))
            other_sec = sum(it["seconds"] for it in items if it["seconds"] < min_share_sec)
            if other_sec > 0:
                slices.append(("__other__", "Khác", other_sec, t["slices"][-1], True))

        size = tuple(self.fig_donut.get_size_inches())
        hovered = self.hovered_donut_exe if raw_t >= 0.99 else None
        icons = [None if sl[4] else self._donut_icon(sl[0]) for sl in slices]
        content = (self.theme_name, size, tuple(slices), tuple(map(id, icons)), hovered)
        shown = self._donut_state
        if shown and shown[0] == content:
            if shown[1] == (raw_t, eased_t):
                return
            sweep = shown[2]
        else:
            sweep = self._build_donut(t, slices, icons, total_sec, hovered)
        callout = sweep(raw_t, eased_t)
        self._donut_state = (content, (raw_t, eased_t), sweep)

        if callout is not None:
            pct_str = format_pct_badge(callout["sec"] / total_sec * 100.0)
            sub_text, sub_color = f"{pct_str}  •  {callout['name']}", callout["color"]
        elif slices:
            top_pct = int(round(items[0]["seconds"] / total_sec * 100 * eased_t))
            sub_text, sub_color = f"{top_pct}%  •  {items[0]['name']}", resolve_visual_brand(items[0]["name"], t)
        else:
            sub_text = "0%  •  Chưa có trang web" if self.donut_scope == "web" else "0%  •  Chưa có dữ liệu"
            sub_color = t["sub_fg"]
        set_widget(self.donut_sub_lbl, text=truncate_text(sub_text, 34), fg=sub_color)

        self.canvas_donut.draw_idle()

    def _remove_donut_artists(self):
        ax = self.ax_donut
        for artist in [*ax.patches, *ax.lines, *ax.texts, *ax.artists]:
            artist.remove()

    def _build_donut(self, t: dict, slices: list, icons: list, total_sec: int, hovered: str | None):
        """Dựng các phần của biểu đồ tròn, trả về hàm sweep(raw_t, eased_t) để quét dần khi chạy hiệu ứng.

        sweep trả về phần đang được chú thích (đang rê chuột, hoặc phần lớn nhất), hoặc None.
        """
        ax = self.ax_donut
        self._remove_donut_artists()
        self.fig_donut.patch.set_facecolor(t["card"])
        ax.set_facecolor(t["card"])
        ax.set_aspect("equal")
        ax.set_xlim(-1.75, 1.75)
        ax.set_ylim(-1.72, 1.56)
        ax.axis("off")
        size = tuple(self.fig_donut.get_size_inches())
        if self._donut_size != size:
            self._donut_size = size
            try:
                self.fig_donut.tight_layout(pad=0.15)
            except Exception:
                pass
        ax.apply_aspect()
        ax.add_patch(Wedge((0, 0), 1.0, 0, 360, width=0.17, facecolor=t["pill"], edgecolor="none"))

        self.donut_slices_meta = []
        callout = None
        parts = []  # (cung tròn, icon hoặc chữ, góc đầu, độ rộng, góc giữa), tính theo chiều kim đồng hồ từ đỉnh
        gap = 1.8 if len(slices) > 1 else 0.0
        cw_start = 0.0
        for (key, name, sec, color, is_other), icon in zip(slices, icons):
            full_span = sec / total_sec * 360.0
            cw_mid = cw_start + full_span / 2.0
            rad = math.radians(90.0 - cw_mid)
            ix, iy = 1.24 * math.cos(rad), 1.22 * math.sin(rad)
            is_hovered = hovered == key
            meta = {
                "exe": key, "name": name, "sec": sec, "color": color, "is_other": is_other,
                "cw_start": cw_start, "cw_end": cw_start + full_span, "ix": ix, "iy": iy,
            }
            self.donut_slices_meta.append(meta)
            if is_hovered or (hovered is None and callout is None):
                callout = meta

            wedge = ax.add_patch(Wedge(
                (0, 0), 1.05 if is_hovered else 1.0, 0, 1, width=0.20 if is_hovered else 0.17,
                facecolor=color, edgecolor="none", linewidth=0.0,
            ))
            mark = None
            if full_span >= 12.0 or (is_other and full_span >= 2.0) or is_hovered:
                if is_other:
                    mark = ax.text(
                        ix, iy, "Khác", ha="center", va="center", color=t["fg"] if is_hovered else t["sub_fg"],
                        fontsize=8.5 if is_hovered else 8.0, fontweight="bold", zorder=6,
                    )
                elif icon is not None:
                    # Phần nhỏ (dưới khoảng 6%) thì icon nhỏ theo để không đè lên icon bên cạnh
                    zoom = (0.58 if is_hovered else 0.50 * min(1.0, full_span / 22.0)) * 36 / icon.shape[0]
                    mark = ax.add_artist(AnnotationBbox(
                        OffsetImage(icon, zoom=zoom, interpolation="lanczos", resample=True),
                        (ix, iy), frameon=False, zorder=6,
                    ))
            parts.append((wedge, mark, cw_start, full_span, cw_mid))
            cw_start += full_span

        callout_artists = []
        if callout is not None:
            ix, iy = callout["ix"], callout["iy"]
            label = ax.text(
                ix + 0.19, iy - 0.30, format_pct_badge(callout["sec"] / total_sec * 100.0),
                ha="left", va="center", color=t["fg"], fontsize=8.5, fontweight="bold",
                bbox=dict(
                    boxstyle="round,pad=0.14,rounding_size=0.2", facecolor=t["card"], edgecolor=callout["color"],
                    linewidth=1.0,
                ),
                zorder=11,
            )
            # Sát mép phải thì chỉ lùi nhãn vào cho đủ chỗ, vòng tròn đứng yên
            renderer = self.fig_donut.canvas.get_renderer()
            label.update_bbox_position_size(renderer)
            overflow_px = label.get_bbox_patch().get_window_extent(renderer).x1 + 3 - self.fig_donut.bbox.width
            shift = max(0.0, overflow_px) * 3.5 / ax.bbox.width
            label.set_x(ix + 0.19 - shift)
            callout_artists = [label, *ax.plot(
                [ix, ix, ix + 0.16 - shift], [iy - 0.14, iy - 0.30, iy - 0.30],
                color=callout["color"], linewidth=1.6, solid_capstyle="round", zorder=10,
            )]
        center = ax.text(
            0, 0, "", ha="center", va="center", color=t["fg"], fontsize=10.5, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.45,rounding_size=0.35", facecolor=t["pill"], edgecolor="none"), zorder=4,
        )

        def sweep(raw_t: float, eased_t: float):
            sweep_deg = raw_t * 360.0
            for wedge, mark, start, full_span, cw_mid in parts:
                span = min(full_span, max(0.0, sweep_deg - start))
                wedge.set_visible(span > gap)
                if span > gap:
                    wedge.set_theta1(90.0 - start - span + gap / 2.0)
                    wedge.set_theta2(90.0 - start - gap / 2.0)
                if mark is not None:
                    mark.set_visible(sweep_deg >= cw_mid)
            for artist in callout_artists:
                artist.set_visible(raw_t >= 0.99)
            text = "0.0h" if raw_t < 0.03 else format_vn_natural(int(round(total_sec * eased_t)))
            center.set_text(text)
            center.set_fontsize(9.5 if len(text) >= 12 else 10.5)
            return callout if raw_t >= 0.99 else None

        return sweep

    def _draw_app_list(self, eased_t: float):
        """Vẽ danh sách. Chỉ tạo hình cho các dòng đang nhìn thấy (và lân cận), dù có hàng trăm mục."""
        t = THEMES[self.theme_name]
        c = self.app_canvas
        c.delete("all")
        self.list_hitboxes = []
        self._list_progress = eased_t

        w = max(c.winfo_width(), 420)
        h = max(c.winfo_height(), 180)

        items, breakdown_map = self._get_active_list_data()
        if not self.snapshot or not items:
            empty_period = "ngày này" if self.list_mode == "day" else "khoảng này" if self.custom_range else (
                "7 tuần này" if self._shows_seven_weeks() else "tuần này"
            )
            msg = "Đang tải dữ liệu..." if self.is_loading else f"Chưa có dữ liệu sử dụng trong {empty_period}"
            if self._get_full_list_data()[0]:
                msg = f"Không tìm thấy mục nào khớp với “{truncate_text(self.search_var.get().strip(), 40)}”"
            c.create_text(w / 2, h / 2, text=msg, fill=t["sub_fg"], font=("Segoe UI", 10))
            c.configure(scrollregion=(0, 0, w, h))
            return

        total_period_sec = sum(it["seconds"] for it in self._get_full_list_data()[0])

        row_h = 56
        sub_row_h = 44
        cur_y = 0

        # Đặt chiều dài vùng cuộn trước: danh sách ngắn lại thì vị trí cuộn tự lùi về cho đúng
        open_rows = [len(breakdown_map.get(it["key"], ())) for it in items if it["key"] in self.expanded_apps]
        total_h = max(h, len(items) * row_h + sum(n * sub_row_h + 8 for n in open_rows if n) + 6)
        set_widget(c, scrollregion=f"0 0 {w} {total_h}")
        view_top = c.canvasy(0) - row_h
        view_bottom = view_top + h + 2 * row_h
        self._list_drawn = (view_top, view_bottom)
        max_name_chars = max(16, int((w - 220) / 7.5))

        for idx, item in enumerate(items):
            item_key = item["key"]
            raw_name = item["name"]
            safe_name = truncate_text(raw_name, max_name_chars)
            category = item["category"]
            sec = item["seconds"]
            limit_min = item.get("limit_min")

            sub_items = breakdown_map.get(item_key, [])
            is_expanded = bool(sub_items) and (item_key in self.expanded_apps)
            is_selected = item_key == self.selected_app_exe
            is_hovered = self.hovered_target == ("app", idx)

            y0 = cur_y
            y1 = y0 + row_h
            self.list_hitboxes.append((y0, y1, "app", idx))
            cur_y = y1
            group_bottom = cur_y + len(sub_items) * sub_row_h + 4 if is_expanded else y1
            if group_bottom < view_top or y0 > view_bottom:
                if is_expanded:
                    for s_idx in range(len(sub_items)):
                        sy0 = cur_y + 3 + s_idx * sub_row_h
                        self.list_hitboxes.append((sy0, sy0 + sub_row_h, "sub", idx, s_idx))
                    cur_y = group_bottom + 4
                continue
            self._ensure_item_icons(item)

            if is_selected:
                canvas_round_rect(c, 4, y0 + 2, w - 4, y1 - 2, 10, fill=t["row_sel"], outline=t["accent"], width=1)
            elif is_hovered:
                canvas_round_rect(c, 4, y0 + 2, w - 4, y1 - 2, 10, fill=t["row_hover"], outline="")

            if sub_items:
                chevron = "▾" if is_expanded else "▸"
                chev_col = t["accent"] if (is_expanded or is_selected) else t["sub_fg"]
                c.create_text(14, y0 + row_h / 2, text=chevron, fill=chev_col, font=("Segoe UI", 10, "bold"))

            icon_tk = self.list_icon_cache.get(item_key)
            if icon_tk:
                c.create_image(36, y0 + row_h / 2, image=icon_tk)

            name_id = c.create_text(
                62, y0 + 18, text=safe_name, anchor="w", fill=t["fg"], font=("Segoe UI", 10, "bold")
            )
            name_bbox = c.bbox(name_id)
            meta_x = (name_bbox[2] + 12) if name_bbox else (62 + len(safe_name) * 9 + 14)

            meta_text = f"{category}"
            if sub_items:
                meta_text += f"  •  {len(sub_items)} tab/cửa sổ"

            is_over_limit = False
            if limit_min:
                if self.list_mode == "day":
                    rem_sec = limit_min * 60 - sec
                    if rem_sec > 0:
                        meta_text += f"  •  Giới hạn: {limit_min}p (còn {format_duration(rem_sec)})"
                    else:
                        meta_text += f"  •  ⚠ Vượt giới hạn {limit_min}p"
                        is_over_limit = True
                else:
                    meta_text += f"  •  Giới hạn: {limit_min}p/ngày"

            meta_color = t["danger"] if is_over_limit else t["sub_fg"]
            avail_meta_px = (w - 135) - meta_x
            if avail_meta_px > 75:
                c.create_text(
                    meta_x,
                    y0 + 19,
                    text=truncate_text(meta_text, max(10, int(avail_meta_px / 7.5))),
                    anchor="w",
                    fill=meta_color,
                    font=("Segoe UI", 9),
                )

            anim_sec = int(round(sec * eased_t))
            dur_str = "0.0h" if eased_t < 0.03 else format_vn_natural(anim_sec)
            share_val = (sec / total_period_sec * 100.0 * eased_t) if total_period_sec > 0 else 0.0
            share_str = f"{share_val:.1f}%".replace(".", ",")

            c.create_text(w - 18, y0 + 17, text=dur_str, anchor="e", fill=t["fg"], font=("Segoe UI", 10, "bold"))
            c.create_text(w - 18, y0 + 38, text=share_str, anchor="e", fill=t["sub_fg"], font=("Segoe UI", 9))

            bar_x0 = 62
            bar_x1 = max(bar_x0 + 60, w - 125)
            bar_y0 = y0 + 36
            bar_y1 = bar_y0 + 5
            canvas_round_rect(c, bar_x0, bar_y0, bar_x1, bar_y1, 3, fill=t["pill"], outline="")

            fill_ratio = min(1.0, max(0.0, share_val / 100.0))
            if fill_ratio > 0:
                fill_w = max(4.0, (bar_x1 - bar_x0) * fill_ratio)
                bar_col = t["danger"] if is_over_limit else resolve_visual_brand(raw_name, t)
                canvas_round_rect(
                    c,
                    bar_x0,
                    bar_y0,
                    bar_x0 + fill_w,
                    bar_y1,
                    3,
                    fill=bar_col,
                    outline="",
                    width=0,
                )

            if is_expanded:
                parent_total = max(sec, sum(s[2] for s in sub_items), 1)
                tree_x = 36
                group_top = cur_y + 2

                canvas_round_rect(
                    c, 52, group_top, w - 10, group_bottom, 10,
                    fill=t["sub_card"], outline=t["border"], width=1
                )

                for s_idx, (sub_title, sub_cat, sub_sec) in enumerate(sub_items):
                    sy0 = cur_y + 3 + s_idx * sub_row_h
                    sy1 = sy0 + sub_row_h
                    self.list_hitboxes.append((sy0, sy1, "sub", idx, s_idx))
                    if sy1 < view_top or sy0 > view_bottom:
                        continue
                    self._ensure_sub_favicon(sub_title)

                    is_sub_hover = self.hovered_target == ("sub", idx, s_idx)
                    if is_sub_hover:
                        canvas_round_rect(
                            c, 54, sy0 + 1, w - 12, sy1 - 1, 8,
                            fill=t["row_hover"], outline=""
                        )

                    mid_sy = (sy0 + sy1) / 2
                    line_end_y = mid_sy if s_idx == len(sub_items) - 1 else sy1
                    c.create_line(tree_x, sy0 - 3, tree_x, line_end_y, fill=t["border"], width=1.5)
                    c.create_line(tree_x, mid_sy, 52, mid_sy, fill=t["border"], width=1.5)

                    raw_sub = sanitize_tk_text(sub_title)
                    safe_sub = truncate_text(raw_sub, max(14, int((w - 230) / 7.0)))
                    sub_cache_key = f"sub::{raw_sub.strip().lower()}"
                    sub_icon = self.sub_icon_cache.get(sub_cache_key)
                    badge_col = resolve_visual_brand(raw_sub, t)

                    if sub_icon:
                        c.create_image(73, mid_sy, image=sub_icon)
                    else:
                        badge_letter = safe_sub[0].upper() if safe_sub else "•"
                        letter_col = "#0F172A" if is_light_color(badge_col) else "#FFFFFF"
                        c.create_oval(
                            64,
                            mid_sy - 9,
                            82,
                            mid_sy + 9,
                            fill=badge_col,
                            outline="",
                        )
                        c.create_text(73, mid_sy, text=badge_letter, fill=letter_col, font=("Segoe UI", 8, "bold"))

                    c.create_text(
                        92, sy0 + 14, text=safe_sub,
                        anchor="w", fill=t["fg"], font=("Segoe UI", 9, "bold")
                    )

                    sub_name_px = len(safe_sub) * 6 + 104
                    avail_sub_meta = (w - 135) - sub_name_px
                    if avail_sub_meta > 80:
                        c.create_text(
                            sub_name_px, sy0 + 14,
                            text=truncate_text(f"•  {sanitize_tk_text(sub_cat)}", int(avail_sub_meta / 6.0)),
                            anchor="w", fill=t["sub_fg"], font=("Segoe UI", 8)
                        )

                    anim_sub_sec = int(round(sub_sec * eased_t))
                    sub_dur_str = "0s" if eased_t < 0.03 else format_vn_natural(anim_sub_sec)
                    sub_pct = (sub_sec / parent_total) * 100.0 * eased_t
                    sub_pct_str = f"{sub_pct:.1f}%".replace(".", ",")

                    c.create_text(
                        w - 22, sy0 + 14, text=sub_dur_str,
                        anchor="e", fill=t["fg"], font=("Segoe UI", 9, "bold")
                    )
                    c.create_text(
                        w - 22, sy0 + 30, text=sub_pct_str,
                        anchor="e", fill=t["sub_fg"], font=("Segoe UI", 8)
                    )

                    sbar_x0 = 92
                    sbar_x1 = max(sbar_x0 + 60, w - 125)
                    sbar_y0 = sy0 + 29
                    sbar_y1 = sbar_y0 + 4
                    canvas_round_rect(c, sbar_x0, sbar_y0, sbar_x1, sbar_y1, 2, fill=t["pill"], outline="")

                    s_ratio = min(1.0, max(0.0, sub_pct / 100.0))
                    if s_ratio > 0:
                        s_fill_w = max(3.0, (sbar_x1 - sbar_x0) * s_ratio)
                        canvas_round_rect(
                            c,
                            sbar_x0,
                            sbar_y0,
                            sbar_x0 + s_fill_w,
                            sbar_y1,
                            2,
                            fill=badge_col,
                            outline="",
                            width=0,
                        )

                cur_y = group_bottom + 4

    def _toggle_focus_quick(self):
        self.focus_manager.toggle_enabled()
        self._update_focus_btn_style()
        win = getattr(self, "_focus_win", None)
        if win is not None and win.winfo_exists():
            win._refresh_header_status()

    def _update_focus_btn_style(self):
        if threading.current_thread() is not threading.main_thread():
            self._post(self._update_focus_btn_style)
            return
        if not hasattr(self, "focus_toggle_btn"):
            return
        t = THEMES[self.theme_name]
        if self.focus_manager.enabled:
            self.focus_toggle_btn.configure(
                text="🎯 Focus: BẬT",
                bg="#059669",
                fg="#FFFFFF",
                activebackground="#047857",
                activeforeground="#FFFFFF",
            )
        else:
            self.focus_toggle_btn.configure(
                text="🎯 Focus: TẮT",
                bg=t["card"],
                fg=t["fg"],
                activebackground=t["pill"],
                activeforeground=t["fg"],
            )

    def _open_focus_window(self):
        win = getattr(self, "_focus_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            return
        self._focus_win = FocusModeWindow(self.root, self.focus_manager, self)

    def set_selected_app_limit(self):
        if not self.selected_app_exe:
            dialogs.showinfo(
                "Chưa chọn mục nào",
                "Hãy bấm chọn một ứng dụng hoặc trang web trong danh sách bên dưới để đặt giới hạn.",
            )
            return
        exe_name = self.selected_app_exe
        app_name = self.selected_app_name or exe_name

        minutes = dialogs.askinteger(
            "Giới hạn sử dụng hàng ngày",
            f"Nhập số phút tối đa/ngày cho {app_name}:\n"
            f"(Khi hết giờ sẽ cảnh báo và tự động đóng • Nhập 0 để xóa giới hạn)",
            minvalue=0,
            maxvalue=1440,
        )
        if minutes is not None:
            self.db.set_limit(exe_name, app_name, minutes)
            self.request_data_load(animate=False, force_refresh=True)

    def _schedule_limit_alert(self, app_name: str, exe_name: str, used_min: int, limit_min: int):
        self._post(lambda: self._show_limit_popup(app_name, used_min, limit_min))

    def _show_limit_popup(self, app_name: str, used_min: int, limit_min: int):
        old_win = getattr(self, "_active_limit_popup", None)
        if old_win is not None:
            try:
                old_win.destroy()
            except Exception:
                pass

        t = THEMES[self.theme_name]
        popup = tk.Toplevel(self.root)
        self._active_limit_popup = popup
        popup.title("Cảnh báo giới hạn thời gian")
        popup.configure(bg=t["card"])
        popup.resizable(False, False)
        popup.attributes("-topmost", True)

        dialogs.style_titlebar(popup)

        wrap = tk.Frame(popup, bg=t["card"], highlightbackground=t["danger"], highlightthickness=2, padx=18, pady=14)
        wrap.pack(fill="both", expand=True)

        # Focus Mode gọi cùng hàm này với limit_min = 0 -> hiển thị nội dung riêng
        is_focus_block = limit_min <= 0
        tk.Label(
            wrap,
            text="🎯 Đang trong giờ tập trung" if is_focus_block else "⛔ Đã vượt qua giới hạn cho phép",
            font=("Segoe UI", 13, "bold"),
            bg=t["card"],
            fg=t["danger"],
            anchor="w",
        ).pack(fill="x")

        safe_name = truncate_text(app_name, 42 if is_focus_block else 36)
        if is_focus_block:
            body_text = (
                f"{safe_name}\n"
                f"Mục này không nằm trong danh sách trắng của Focus Mode.\n"
                f"Đã yêu cầu đóng mục này. Hãy lưu bài nếu được hỏi."
            )
        else:
            body_text = (
                f"Mục tiêu: {safe_name}\n"
                f"Thời gian đã dùng: {used_min} phút / Giới hạn: {limit_min} phút/ngày.\n"
                f"Đã yêu cầu đóng mục này. Hãy lưu bài nếu được hỏi."
            )
        tk.Label(
            wrap,
            text=body_text,
            font=("Segoe UI", 10),
            bg=t["card"],
            fg=t["fg"],
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(10, 14))

        def close_popup():
            if getattr(self, "_active_limit_popup", None) == popup:
                self._active_limit_popup = None
            try:
                popup.destroy()
            except Exception:
                pass

        ok_btn = RoundButton(
            wrap,
            text="Đã hiểu (6s)",
            font=("Segoe UI", 10, "bold"),
            bg=t["danger"],
            fg="#FFFFFF",
            activebackground=t["danger"],
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=5,
            cursor="hand2",
            command=close_popup,
        )
        ok_btn.pack(side="right")

        popup.update_idletasks()
        w, h = max(420, popup.winfo_reqwidth()), max(210, popup.winfo_reqheight())
        popup.geometry(f"{w}x{h}+{(popup.winfo_screenwidth() - w) // 2}+{(popup.winfo_screenheight() - h) // 2}")

        popup.protocol("WM_DELETE_WINDOW", close_popup)
        popup.bind("<Return>", lambda _e: close_popup())
        popup.bind("<Escape>", lambda _e: close_popup())
        popup.lift()
        popup.focus_force()

        def countdown(sec_left: int):
            if not popup.winfo_exists():
                return
            if sec_left <= 0:
                close_popup()
                return
            ok_btn.config(text=f"Đã hiểu ({sec_left}s)")
            popup.after(1000, lambda: countdown(sec_left - 1))

        popup.after(1000, lambda: countdown(5))

    def _auto_refresh(self):
        try:
            self._refresh_tick()
        finally:
            self.root.after(5000, self._auto_refresh)  # Một lần lỗi không được làm dừng hẳn việc làm mới

    def _view_needs_refresh(self) -> bool:
        """Chỉ đọc lại số liệu khi khoảng đang xem có ngày hôm nay; quá khứ thì không đổi nữa."""
        if self.snapshot is None:
            return True
        if self.custom_range:
            start, end = self.custom_range
            return start <= datetime.now().date() <= end and self._bg_tick_counter % 6 == 0
        return (self._newest_week_of_page() if self.week_chart_mode == "weeks" else self.week_offset) == 0

    def _refresh_tick(self):
        self._bg_tick_counter += 1
        t_obj = getattr(self.tracker, "_thread", None)
        if self.tracker.running and (t_obj is None or not t_obj.is_alive()):
            self.tracker.start()
        if self._bg_tick_counter % 720 == 0:
            threading.Thread(target=self.db.backup_database, daemon=True).start()

        state = self.root.state()
        if self._roll_over_day() and state != "withdrawn":
            self.request_data_load(animate=True)
        if state not in ("withdrawn", "iconic"):
            is_focused = self.root.focus_displayof() is not None
            if is_focused or (self._bg_tick_counter % 3 == 0):
                self.status_lbl.config(
                    text=f"● Đang theo dõi: {sanitize_tk_text(self.tracker.current_app)}"
                )
                animating = self._is_animating or self._is_mid_animating or self._is_donut_animating
                if not animating and self._view_needs_refresh():
                    self.request_data_load(animate=False, force_refresh=False)


if __name__ == "__main__":
    try:
        _mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if ctypes.get_last_error() == 183:
            # Một bản đang chạy rồi. Chỉ bật cửa sổ của bản đó khi người dùng tự mở app;
            # lần khởi động cùng Windows bị lặp (--minimized) thì thoát im lặng, không bật cửa sổ.
            if "--minimized" not in sys.argv:
                evt = kernel32.OpenEventW(0x0002, False, SHOW_EVENT_NAME)
                if evt:
                    kernel32.SetEvent(evt)
                    kernel32.CloseHandle(evt)
            sys.exit(0)

        _show_event = kernel32.CreateEventW(None, False, False, SHOW_EVENT_NAME)

        root = tk.Tk()
        app = ActionDashApp(root, show_event=_show_event)
        if "--minimized" in sys.argv:
            app.hide_to_tray()
        root.mainloop()
        app.shutdown()
    except Exception:
        _log_boot_crash("BOOT", traceback.format_exc())
