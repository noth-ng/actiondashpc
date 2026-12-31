from contextlib import closing
from io import BytesIO
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
import winreg

try:
    import winsound
except Exception:
    winsound = None

from PIL import Image, ImageDraw, ImageTk

import dialogs
from hotkeys import (
    DEFAULT_HOTKEYS, MOD_ALT, MOD_CONTROL, MOD_SHIFT, clean_hotkeys, combo_from_key,
)
from rounded import RoundButton, canvas_round_rect, round_corners, round_window

SCROLLBAR_COLORS = {"bg": "#1E1F22", "pill": "#5C6069", "border": "#80848E"}  # Cửa sổ Focus luôn nền tối

try:
    import psutil
except Exception:
    psutil = None

try:
    import win32gui
    try:
        import win32ui
    except ImportError:
        win32ui = None
except Exception:
    win32gui = None
    win32ui = None

try:
    from brand_colors import get_brand_color, is_light_color
except Exception:
    def get_brand_color(name: str, category: str = "") -> str:
        palette = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DC2626", "#0891B2"]
        idx = sum(ord(c) for c in (name or "A")) % len(palette)
        return palette[idx]

    def is_light_color(_color: str) -> bool:
        return False


WEEKDAY_LABELS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

PRESET_APPS = [
    ("code.exe", "Visual Studio Code"),
    ("winword.exe", "Microsoft Word"),
    ("excel.exe", "Microsoft Excel"),
    ("powerpnt.exe", "PowerPoint"),
    ("pycharm64.exe", "PyCharm"),
    ("windowsterminal.exe", "Windows Terminal"),
    ("notepad.exe", "Notepad"),
    ("notepad++.exe", "Notepad++"),
]

PRESET_WEBS = [
    ("google docs", "Google Docs"),
    ("google sheets", "Google Sheets"),
    ("google slides", "Google Slides"),
    ("google drive", "Google Drive"),
    ("github", "GitHub"),
    ("stack overflow", "Stack Overflow"),
    ("leetcode", "LeetCode"),
    ("luyện code", "Luyện Code"),
    ("wikipedia", "Wikipedia"),
    ("google dịch", "Google Dịch"),
    ("chatgpt", "ChatGPT"),
    ("gemini", "Gemini"),
    ("claude", "Claude"),
]

WEB_DOMAIN_HINTS = {
    "google docs": "docs.google.com",
    "google sheets": "sheets.google.com",
    "google slides": "slides.google.com",
    "google drive": "drive.google.com",
    "github": "github.com",
    "stack overflow": "stackoverflow.com",
    "leetcode": "leetcode.com",
    "luyện code": "luyencode.net",
    "wikipedia": "wikipedia.org",
    "google dịch": "translate.google.com",
    "chatgpt": "chatgpt.com",
    "gemini": "gemini.google.com",
    "claude": "claude.ai",
    "youtube": "youtube.com",
    "facebook": "facebook.com",
    "notion": "notion.so",
    "figma": "figma.com",
    "canva": "canva.com",
}



def _get_app_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _parse_hhmm(hhmm: str) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})$", (hhmm or "").strip())
    if not m:
        return None
    h, minute = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= minute <= 59:
        return h * 60 + minute
    return None


def _format_days_summary(days: list[int]) -> str:
    unique_days = sorted(set(d for d in days if 0 <= d <= 6))
    if not unique_days:
        return "Không chọn ngày"
    if unique_days == [0, 1, 2, 3, 4, 5, 6]:
        return "Hàng ngày (T2 – CN)"
    if unique_days == [0, 1, 2, 3, 4]:
        return "Thứ 2 – Thứ 6"
    if unique_days == [5, 6]:
        return "Cuối tuần (T7 – CN)"
    return ", ".join(WEEKDAY_LABELS[d] for d in unique_days)


def _safe_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _url_host(url: str) -> str:
    s = re.sub(r"^[a-z]+://", "", (url or "").strip().lower())
    host = re.split(r"[/?#:]", s, maxsplit=1)[0]
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


def _format_mmss(total_seconds: int) -> str:
    sec = max(0, int(total_seconds))
    mins, rem = divmod(sec, 60)
    return f"{mins:02d}:{rem:02d}"


def _find_exe_on_system(exe_name: str) -> str | None:
    exe_low = (exe_name or "").lower().strip()
    if not exe_low:
        return None
    if os.path.isabs(exe_name) and os.path.exists(exe_name):
        return exe_name

    which_path = shutil.which(exe_low)
    if which_path and os.path.exists(which_path):
        return which_path

    for root_hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for sub_prefix in (
            rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_low}",
            rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{exe_low}",
        ):
            try:
                with winreg.OpenKey(root_hive, sub_prefix) as key:
                    val, _ = winreg.QueryValueEx(key, "")
                    if val:
                        cleaned = str(val).strip().strip('"')
                        if os.path.exists(cleaned):
                            return cleaned
            except Exception:
                continue

    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    win_dir = os.environ.get("WINDIR", r"C:\Windows")

    common_candidates = {
        "code.exe": [
            os.path.join(local_app, "Programs", "Microsoft VS Code", "Code.exe"),
            os.path.join(prog_files, "Microsoft VS Code", "Code.exe"),
        ],
        "winword.exe": [
            os.path.join(prog_files, "Microsoft Office", "root", "Office16", "WINWORD.EXE"),
            os.path.join(prog_x86, "Microsoft Office", "root", "Office16", "WINWORD.EXE"),
        ],
        "excel.exe": [
            os.path.join(prog_files, "Microsoft Office", "root", "Office16", "EXCEL.EXE"),
            os.path.join(prog_x86, "Microsoft Office", "root", "Office16", "EXCEL.EXE"),
        ],
        "powerpnt.exe": [
            os.path.join(prog_files, "Microsoft Office", "root", "Office16", "POWERPNT.EXE"),
            os.path.join(prog_x86, "Microsoft Office", "root", "Office16", "POWERPNT.EXE"),
        ],
        "notepad.exe": [
            os.path.join(win_dir, "System32", "notepad.exe"),
        ],
        "notepad++.exe": [
            os.path.join(prog_files, "Notepad++", "notepad++.exe"),
            os.path.join(prog_x86, "Notepad++", "notepad++.exe"),
        ],
        "windowsterminal.exe": [
            os.path.join(local_app, "Microsoft", "WindowsApps", "wt.exe"),
        ],
    }
    for cand in common_candidates.get(exe_low, []):
        if cand and os.path.exists(cand):
            return cand

    db_path = os.path.join(_get_app_base_dir(), "usage_log.db")
    if os.path.exists(db_path):
        try:
            with closing(sqlite3.connect(db_path, timeout=1.0)) as conn:
                cur = conn.execute(
                    "SELECT exe_path FROM app_paths WHERE LOWER(exe_name) = ? LIMIT 1",
                    (exe_low,),
                )
                row = cur.fetchone()
                if row and row[0] and os.path.exists(row[0]):
                    return row[0]
        except Exception:
            pass

    if psutil is not None:
        for proc in psutil.process_iter(["name", "exe"]):
            try:
                if proc.info["name"] and proc.info["name"].lower() == exe_low and proc.info["exe"]:
                    if os.path.exists(proc.info["exe"]):
                        return proc.info["exe"]
            except Exception:
                continue

    return None


def _extract_exe_pil(exe_path: str, size=(20, 20)) -> Image.Image | None:
    if not exe_path or not os.path.exists(exe_path) or win32gui is None or win32ui is None:
        return None
    large, small = [], []
    try:
        large, small = win32gui.ExtractIconEx(exe_path, 0)
        hicon = large[0] if large else (small[0] if small else None)
        if not hicon:
            return None

        info = win32gui.GetIconInfo(hicon)
        hbm_color = info[4]
        hbm_mask = info[3]
        try:
            if hbm_color:
                bmp = win32ui.CreateBitmapFromHandle(hbm_color)
                bmp_info = bmp.GetInfo()
                w, h = bmp_info["bmWidth"], bmp_info["bmHeight"]
                bits = bmp.GetBitmapBits(True)
                img = Image.frombuffer("RGBA", (w, h), bits, "raw", "BGRA", 0, 1)
                if img.getextrema()[3] == (0, 0) and hbm_mask:
                    mask_bmp = win32ui.CreateBitmapFromHandle(hbm_mask)
                    mask_bits = mask_bmp.GetBitmapBits(True)
                    mask_img = Image.frombuffer("1", (w, h), mask_bits, "raw", "1", 0, 1).convert("L")
                    mask_img = mask_img.point(lambda p: 255 if p == 0 else 0)
                    img.putalpha(mask_img)
                return img.resize(size, Image.Resampling.LANCZOS)
        finally:
            if hbm_color:
                win32gui.DeleteObject(hbm_color)
            if hbm_mask:
                win32gui.DeleteObject(hbm_mask)
    except Exception:
        return None
    finally:
        for h in large + small:
            try:
                win32gui.DestroyIcon(h)
            except Exception:
                pass
    return None


def _make_badge_pil(label: str, is_web: bool = False, size=(20, 20)) -> Image.Image:
    cat = "Trang web" if is_web else "Ứng dụng"
    color = get_brand_color(label, cat)
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if is_web:
        draw.ellipse((4, 4, 60, 60), fill=color)
    else:
        draw.rounded_rectangle((4, 4, 60, 60), radius=16, fill=color)
    ch = (label.strip()[0].upper()) if (label and label.strip()) else "?"
    txt_col = "#1E1F22" if is_light_color(color) else "#FFFFFF"
    draw.text((23, 18), ch, fill=txt_col)
    return img.resize(size, Image.Resampling.LANCZOS)


class _FocusIconResolver:
    """Nạp và lưu cache icon thật (.exe & favicon trang web) kích thước 20x20."""

    def __init__(self, on_async_ready=None):
        self.on_async_ready = on_async_ready
        self.cache: dict[tuple[str, str], ImageTk.PhotoImage] = {}
        self.real_loaded: set[tuple[str, str]] = set()
        # App đã tìm .exe mà không thấy: không tìm lại nữa. Trước đây mỗi lần rê chuột trên
        # danh sách trắng / menu chọn nhanh đều quét registry + toàn bộ tiến trình -> giật lag.
        self.app_lookup_done: set[tuple[str, str]] = set()
        self._in_flight: set[str] = set()
        self._download_failed: set[str] = set()
        self.fav_dir = os.path.join(_get_app_base_dir(), "favicons")
        os.makedirs(self.fav_dir, exist_ok=True)

    def _resolve_domain(self, web_key: str, label: str) -> str | None:
        k = (web_key or "").lower().strip()
        l = (label or "").lower().strip()
        if k in WEB_DOMAIN_HINTS:
            return WEB_DOMAIN_HINTS[k]
        if l in WEB_DOMAIN_HINTS:
            return WEB_DOMAIN_HINTS[l]
        if "." in k and " " not in k:
            return k
        return None

    def get_icon(self, kind: str, key: str, label: str) -> ImageTk.PhotoImage:
        cache_id = (kind, key.lower().strip())
        if cache_id in self.cache and cache_id in self.real_loaded:
            return self.cache[cache_id]

        if kind == "app":
            if cache_id in self.app_lookup_done and cache_id in self.cache:
                return self.cache[cache_id]
            self.app_lookup_done.add(cache_id)
            exe_path = _find_exe_on_system(key)
            pil = _extract_exe_pil(exe_path, size=(20, 20)) if exe_path else None
            if pil is not None:
                tk_img = ImageTk.PhotoImage(pil)
                self.cache[cache_id] = tk_img
                self.real_loaded.add(cache_id)
                return tk_img
            if cache_id not in self.cache:
                self.cache[cache_id] = ImageTk.PhotoImage(_make_badge_pil(label or key, is_web=False))
            return self.cache[cache_id]

        domain = self._resolve_domain(key, label)
        if domain:
            safe_fn = re.sub(r"[^a-z0-9.-]", "_", domain.lower()) + ".png"
            disk_path = os.path.join(self.fav_dir, safe_fn)
            if os.path.exists(disk_path):
                try:
                    pil = Image.open(disk_path).convert("RGBA").resize((20, 20), Image.Resampling.LANCZOS)
                    tk_img = ImageTk.PhotoImage(pil)
                    self.cache[cache_id] = tk_img
                    self.real_loaded.add(cache_id)
                    return tk_img
                except Exception:
                    pass
            elif domain not in self._in_flight and domain not in self._download_failed:
                self._in_flight.add(domain)
                threading.Thread(target=self._download_favicon, args=(domain, disk_path), daemon=True).start()

        if cache_id not in self.cache:
            self.cache[cache_id] = ImageTk.PhotoImage(_make_badge_pil(label or key, is_web=True))
        return self.cache[cache_id]

    def _download_favicon(self, domain: str, disk_path: str):
        ok = False
        try:
            encoded = urllib.parse.quote(domain)
            url = f"https://www.google.com/s2/favicons?domain={encoded}&sz=64"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                raw = resp.read()
            img = Image.open(BytesIO(raw)).convert("RGBA")
            if img.width >= 16 and img.height >= 16:
                img.resize((48, 48), Image.Resampling.LANCZOS).save(disk_path, format="PNG")
                ok = True
                if callable(self.on_async_ready):
                    self.on_async_ready()
        except Exception:
            pass
        finally:
            if not ok:
                self._download_failed.add(domain)
            self._in_flight.discard(domain)


class FocusModeManager:
    def __init__(self, config_path: str | None = None, on_state_changed=None):
        self.config_path = config_path or os.path.join(_get_app_base_dir(), "focus_config.json")
        self.on_state_changed = on_state_changed

        self.enabled: bool = False
        self.force_now: bool = False
        self.hotkeys_enabled: bool = True  # Công tắc chung của phím tắt toàn cục
        self.hotkeys: dict[str, str] = dict(DEFAULT_HOTKEYS)
        self.schedules: list[dict] = []
        self.allowed_apps: list[str] = []
        self.app_labels: dict[str, str] = {}
        self.allowed_webs: list[str] = []
        self.web_labels: dict[str, str] = {}

        # Cấu hình & trạng thái Pomodoro đồng bộ Focus Mode
        self.pomo_focus_min: int = 25
        self.pomo_short_min: int = 5
        self.pomo_long_min: int = 15
        self.pomo_cycles_for_long: int = 4

        self.pomo_phase: str = "idle"      # "idle" | "focus" | "short_break" | "long_break"
        self.pomo_running: bool = False
        self.pomo_remaining_sec: int = self.pomo_focus_min * 60
        self.pomo_completed_cycles: int = 0
        self._pomo_prev_enabled: bool | None = None
        self._pomo_deadline: float | None = None  # time.monotonic() lúc hết hiệp hiện tại
        self._tk_root = None
        self._pomo_after_id = None
        self._pomo_listeners: list = []
        self._mini_widget = None

        self.load()
        self.pomo_remaining_sec = self.pomo_focus_min * 60

    def _default_data(self) -> dict:
        return {
            "enabled": False,
            "force_now": False,
            "hotkeys_enabled": True,
            "hotkeys": dict(DEFAULT_HOTKEYS),
            "pomo_focus_min": 25,
            "pomo_short_min": 5,
            "pomo_long_min": 15,
            "schedules": [
                {
                    "id": "sched_morning",
                    "name": "Tập trung buổi sáng",
                    "start": "08:00",
                    "end": "11:10",
                    "days": [0, 1, 2, 3, 4],
                    "enabled": True,
                },
                {
                    "id": "sched_afternoon",
                    "name": "Tập trung buổi chiều",
                    "start": "14:00",
                    "end": "16:30",
                    "days": [0, 1, 2, 3, 4],
                    "enabled": True,
                },
                {
                    "id": "sched_sleep",
                    "name": "Giờ đi ngủ",
                    "start": "23:00",
                    "end": "05:00",
                    "days": [0, 1, 2, 3, 4, 5, 6],
                    "enabled": True,
                },
            ],
            "allowed_apps": [
                "code.exe",
                "winword.exe",
                "excel.exe",
                "powerpnt.exe",
                "notepad.exe",
            ],
            "app_labels": {
                "code.exe": "Visual Studio Code",
                "winword.exe": "Microsoft Word",
                "excel.exe": "Microsoft Excel",
                "powerpnt.exe": "PowerPoint",
                "notepad.exe": "Notepad",
            },
            "allowed_webs": [
                "google docs",
                "google sheets",
                "google slides",
                "google drive",
                "github",
                "stack overflow",
                "leetcode",
                "luyện code",
                "wikipedia",
                "google dịch",
                "chatgpt",
                "gemini",
            ],
            "web_labels": {
                "google docs": "Google Docs",
                "google sheets": "Google Sheets",
                "google slides": "Google Slides",
                "google drive": "Google Drive",
                "github": "GitHub",
                "stack overflow": "Stack Overflow",
                "leetcode": "LeetCode",
                "luyện code": "Luyện Code",
                "wikipedia": "Wikipedia",
                "google dịch": "Google Dịch",
                "chatgpt": "ChatGPT",
                "gemini": "Gemini",
            },
        }

    def load(self):
        data = self._default_data()
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data.update(loaded)
            except Exception:
                pass
        else:
            self._write_dict(data)

        self.enabled = bool(data.get("enabled", False))
        self.force_now = bool(data.get("force_now", False))
        self.hotkeys_enabled = bool(data.get("hotkeys_enabled", True))
        self.hotkeys = clean_hotkeys(data.get("hotkeys"))
        # Đọc an toàn: tệp focus_config.json sửa tay sai kiểu trước đây làm app crash lúc khởi động
        self.pomo_focus_min = max(1, min(180, _safe_int(data.get("pomo_focus_min"), 25)))
        self.pomo_short_min = max(1, min(60, _safe_int(data.get("pomo_short_min"), 5)))
        self.pomo_long_min = max(1, min(90, _safe_int(data.get("pomo_long_min"), 15)))
        raw_scheds = data.get("schedules", [])
        self.schedules = [s for s in raw_scheds if isinstance(s, dict)] if isinstance(raw_scheds, list) else []
        for s in self.schedules:
            s.setdefault("id", f"sched_{uuid.uuid4().hex[:8]}")
            s.setdefault("name", "Phiên tập trung")
            days = s.get("days")
            s["days"] = [d for d in days if isinstance(d, int)] if isinstance(days, list) else []
        raw_apps = data.get("allowed_apps", [])
        raw_webs = data.get("allowed_webs", [])
        raw_app_labels = data.get("app_labels", {})
        raw_web_labels = data.get("web_labels", {})
        self.allowed_apps = [str(a).lower().strip() for a in (raw_apps if isinstance(raw_apps, list) else []) if a]
        self.app_labels = {
            str(k).lower().strip(): v for k, v in (raw_app_labels if isinstance(raw_app_labels, dict) else {}).items()
        }
        self.allowed_webs = [str(w).lower().strip() for w in (raw_webs if isinstance(raw_webs, list) else []) if w]
        self.web_labels = {
            str(k).lower().strip(): v for k, v in (raw_web_labels if isinstance(raw_web_labels, dict) else {}).items()
        }

    def apply_imported_settings(self, imported: dict):
        """Nhận lịch, danh sách trắng và số phút Pomodoro từ bản sao lưu.

        Giữ nguyên trạng thái bật/tắt hiện tại để không bất ngờ chặn ứng dụng trên máy mới.
        """
        enabled, force_now, prev = self.enabled, self.force_now, self._pomo_prev_enabled
        data = self._default_data()
        data.update(imported)
        data["enabled"] = enabled if prev is None else prev
        data["force_now"] = force_now
        data["hotkeys_enabled"], data["hotkeys"] = self.hotkeys_enabled, self.hotkeys
        self._write_dict(data)
        self.load()
        self.enabled = enabled
        if self.pomo_phase == "idle":
            self.pomo_remaining_sec = self.pomo_focus_min * 60
        self._notify_state_changed()

    def _write_dict(self, data: dict):
        try:
            parent = os.path.dirname(os.path.abspath(self.config_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            # Ghi ra tệp tạm rồi thay thế: nếu tắt máy/crash giữa chừng, cấu hình cũ vẫn còn nguyên
            tmp_path = self.config_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.config_path)
        except Exception:
            pass

    def save(self):
        # Khi Pomodoro đang chạy, self.enabled chỉ là trạng thái tạm. Lưu lựa chọn thật của người
        # dùng để thoát app giữa hiệp/giờ nghỉ không làm Focus Mode bị bật hoặc tắt nhầm.
        saved_enabled = self.enabled if self._pomo_prev_enabled is None else self._pomo_prev_enabled
        data = {
            "enabled": saved_enabled,
            "force_now": self.force_now,
            "hotkeys_enabled": self.hotkeys_enabled,
            "hotkeys": self.hotkeys,
            "pomo_focus_min": self.pomo_focus_min,
            "pomo_short_min": self.pomo_short_min,
            "pomo_long_min": self.pomo_long_min,
            "schedules": self.schedules,
            "allowed_apps": self.allowed_apps,
            "app_labels": self.app_labels,
            "allowed_webs": self.allowed_webs,
            "web_labels": self.web_labels,
        }
        self._write_dict(data)
        self._notify_state_changed()

    def _notify_state_changed(self):
        if callable(self.on_state_changed):
            try:
                self.on_state_changed()
            except Exception:
                pass
        for cb in list(self._pomo_listeners):
            try:
                cb()
            except Exception:
                pass

    # --- Quản lý vòng đời đồng hồ Pomodoro ---
    def attach_tk_root(self, root):
        if root is not None:
            self._tk_root = root
            if self.pomo_running and self._pomo_after_id is None:
                self._schedule_pomo_tick()

    def add_pomo_listener(self, cb):
        if cb not in self._pomo_listeners:
            self._pomo_listeners.append(cb)

    def remove_pomo_listener(self, cb):
        if cb in self._pomo_listeners:
            self._pomo_listeners.remove(cb)

    def update_pomo_durations(self, focus_min: int, short_min: int, long_min: int):
        self.pomo_focus_min = max(1, min(180, int(focus_min)))
        self.pomo_short_min = max(1, min(60, int(short_min)))
        self.pomo_long_min = max(1, min(90, int(long_min)))
        if self.pomo_phase == "idle":
            self.pomo_remaining_sec = self.pomo_focus_min * 60
        self.save()

    def _sync_focus_with_pomo_phase(self):
        if self.pomo_running and self.pomo_phase != "idle":
            if self._pomo_prev_enabled is None:
                self._pomo_prev_enabled = self.enabled
            # Hết hiệp thì tạm mở khóa trong giờ nghỉ giải lao để người dùng thư giãn
            self.enabled = self.pomo_phase == "focus"
        elif self._pomo_prev_enabled is not None:
            # Đã dừng hoặc đang tạm dừng: trả lại lựa chọn Focus Mode của người dùng
            self.enabled = self._pomo_prev_enabled
            self._pomo_prev_enabled = None

    def start_or_resume_pomo(self):
        if self.pomo_phase == "idle":
            self.pomo_phase = "focus"
            self.pomo_remaining_sec = self.pomo_focus_min * 60
        self.pomo_running = True
        self._pomo_deadline = time.monotonic() + self.pomo_remaining_sec
        self._sync_focus_with_pomo_phase()
        self.save()
        self._schedule_pomo_tick()

    def _sync_remaining_from_deadline(self):
        if self._pomo_deadline is not None:
            left = self._pomo_deadline - time.monotonic()
            self.pomo_remaining_sec = max(0, int(math.ceil(left)))

    def pause_pomo(self):
        if self.pomo_running:
            self._sync_remaining_from_deadline()
        self.pomo_running = False
        self._pomo_deadline = None
        if self._pomo_after_id is not None and self._tk_root is not None:
            try:
                self._tk_root.after_cancel(self._pomo_after_id)
            except Exception:
                pass
            self._pomo_after_id = None
        self._sync_focus_with_pomo_phase()
        self._notify_state_changed()

    def toggle_pomo(self):
        """Chạy tiếp nếu đang dừng, tạm dừng nếu đang chạy."""
        if self.pomo_running:
            self.pause_pomo()
        else:
            self.start_or_resume_pomo()

    def stop_pomo(self):
        self.pomo_running = False
        self._pomo_deadline = None
        if self._pomo_after_id is not None and self._tk_root is not None:
            try:
                self._tk_root.after_cancel(self._pomo_after_id)
            except Exception:
                pass
            self._pomo_after_id = None
        self.pomo_phase = "idle"
        self.pomo_remaining_sec = self.pomo_focus_min * 60
        self._sync_focus_with_pomo_phase()
        self.save()

    def skip_pomo_phase(self):
        self._advance_pomo_phase(play_sound=False, show_toast=False)
        # _advance_pomo_phase đặt pomo_running = True; nếu đang tạm dừng/chưa chạy thì trước đây
        # không có nhịp đếm nào được lên lịch -> đồng hồ báo "đang chạy" nhưng đứng yên.
        self._schedule_pomo_tick()

    def _schedule_pomo_tick(self):
        if self._tk_root is None:
            return
        if self._pomo_after_id is not None:
            try:
                self._tk_root.after_cancel(self._pomo_after_id)
            except Exception:
                pass
        # Đếm theo mốc thời gian kết thúc thay vì trừ 1 mỗi lần after(1000): khi luồng giao diện
        # bận vẽ biểu đồ, after() bị trễ và đồng hồ cũ chạy chậm dần (lệch vài chục giây/hiệp).
        self._pomo_after_id = self._tk_root.after(250, self._on_pomo_tick)

    def _on_pomo_tick(self):
        self._pomo_after_id = None
        if not self.pomo_running:
            return
        if self._pomo_deadline is None:
            self._pomo_deadline = time.monotonic() + self.pomo_remaining_sec
        left = self._pomo_deadline - time.monotonic()
        if left > 0:
            new_remaining = int(math.ceil(left))
            if new_remaining != self.pomo_remaining_sec:
                self.pomo_remaining_sec = new_remaining
                for cb in list(self._pomo_listeners):
                    try:
                        cb()
                    except Exception:
                        pass
            self._schedule_pomo_tick()
        else:
            self.pomo_remaining_sec = 0
            self._advance_pomo_phase(play_sound=True, show_toast=True)
            if self.pomo_running:
                self._schedule_pomo_tick()

    def _advance_pomo_phase(self, play_sound: bool = True, show_toast: bool = True):
        if play_sound and winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

        if self.pomo_phase == "focus":
            self.pomo_completed_cycles += 1
            if self.pomo_completed_cycles % self.pomo_cycles_for_long == 0:
                self.pomo_phase = "long_break"
                self.pomo_remaining_sec = self.pomo_long_min * 60
                toast_title = "☕ Hết hiệp tập trung — Nghỉ dài"
                toast_msg = (
                    f"Bạn đã hoàn thành {self.pomo_completed_cycles} hiệp!\n"
                    f"Focus Mode tạm mở khóa trong {self.pomo_long_min} phút nghỉ dài."
                )
            else:
                self.pomo_phase = "short_break"
                self.pomo_remaining_sec = self.pomo_short_min * 60
                toast_title = "☕ Hết hiệp tập trung — Nghỉ ngắn"
                toast_msg = (
                    f"Hoàn thành hiệp {self.pomo_completed_cycles}!\n"
                    f"Focus Mode tạm mở khóa trong {self.pomo_short_min} phút giải lao."
                )
        else:
            self.pomo_phase = "focus"
            self.pomo_remaining_sec = self.pomo_focus_min * 60
            toast_title = "🎯 Hết giờ nghỉ — Bắt đầu hiệp mới"
            toast_msg = (
                f"Bắt đầu hiệp tập trung {self.pomo_focus_min} phút.\n"
                "Focus Mode đã tự động bật lại để chặn app/tab ngoài danh sách trắng."
            )

        self.pomo_running = True
        self._pomo_deadline = time.monotonic() + self.pomo_remaining_sec
        self._sync_focus_with_pomo_phase()
        self.save()

        if show_toast and self._tk_root is not None:
            self.show_toast(toast_title, toast_msg)

    def show_toast(self, title: str, message: str, accent: str | None = None, seconds: float = 6):
        """Thông báo nhỏ ở góc màn hình, hiện được cả khi cửa sổ chính đang ẩn."""
        try:
            old = getattr(self, "_active_toast", None)
            if old is not None and old.winfo_exists():
                old.destroy()
        except Exception:
            pass

        try:
            toast = tk.Toplevel(self._tk_root)
            self._active_toast = toast
            toast.overrideredirect(True)
            toast.attributes("-topmost", True)
            toast.configure(bg="#2B2D31", highlightbackground="#3B82F6", highlightthickness=2)

            accent = accent or ("#059669" if self.pomo_phase == "focus" else "#D97706")
            bar = tk.Frame(toast, bg=accent, height=4)
            bar.pack(fill="x")

            body = tk.Frame(toast, bg="#2B2D31", padx=14, pady=10)
            body.pack(fill="both", expand=True)

            tk.Label(
                body,
                text=title,
                font=("Segoe UI", 10, "bold"),
                bg="#2B2D31",
                fg="#F8FAFC",
                anchor="w",
            ).pack(fill="x")

            tk.Label(
                body,
                text=message,
                font=("Segoe UI", 9),
                bg="#2B2D31",
                fg="#CBD5E1",
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(4, 6))

            RoundButton(
                body,
                text="Đóng",
                font=("Segoe UI", 8, "bold"),
                bg="#383A40",
                fg="#F8FAFC",
                relief="flat",
                padx=10,
                pady=2,
                cursor="hand2",
                command=toast.destroy,
            ).pack(anchor="e")

            toast.update_idletasks()
            w = max(330, toast.winfo_reqwidth() + 10)
            h = max(110, toast.winfo_reqheight() + 6)
            sw = toast.winfo_screenwidth()
            sh = toast.winfo_screenheight()
            toast.geometry(f"{w}x{h}+{sw - w - 20}+{sh - h - 60}")
            round_window(toast)
            toast.after(int(seconds * 1000), lambda: toast.destroy() if toast.winfo_exists() else None)
        except Exception:
            pass

    def open_floating_widget(self):
        if self._tk_root is None:
            return
        if self._mini_widget is not None:
            try:
                if self._mini_widget.winfo_exists():
                    self._mini_widget.lift()
                    return
            except Exception:
                pass
        self._mini_widget = _PomodoroFloatingWidget(self._tk_root, self)

    # --- Quản lý Focus Mode & Lịch ---
    def toggle_enabled(self) -> bool:
        self.set_enabled(not self.enabled)
        return self.enabled

    def set_enabled(self, val: bool):
        self.enabled = bool(val)
        if self._pomo_prev_enabled is not None:
            self._pomo_prev_enabled = self.enabled  # Người dùng tự đổi giữa lúc chạy Pomodoro
        self.save()

    def set_force_now(self, val: bool):
        self.force_now = bool(val)
        self.save()

    def _is_schedule_matching_now(self, sched: dict, now: datetime) -> bool:
        if not sched.get("enabled", True):
            return False
        days = sched.get("days", [])
        if not days:
            return False
        start_min = _parse_hhmm(sched.get("start", ""))
        end_min = _parse_hhmm(sched.get("end", ""))
        if start_min is None or end_min is None or start_min == end_min:
            return False

        now_min = now.hour * 60 + now.minute
        wd = now.weekday()

        if start_min < end_min:
            return (wd in days) and (start_min <= now_min < end_min)
        else:
            if now_min >= start_min:
                return wd in days
            if now_min < end_min:
                prev_wd = (wd - 1) % 7
                return prev_wd in days
            return False

    def get_active_schedule(self, now: datetime | None = None) -> dict | None:
        # 1. Ưu tiên trạng thái Pomodoro đang chạy
        if self.pomo_running:
            if self.pomo_phase == "focus":
                return {
                    "id": "pomo_focus",
                    "name": f"Pomodoro • Hiệp {self.pomo_completed_cycles + 1}",
                    "start": "--:--",
                    "end": "--:--",
                }
            if self.pomo_phase in ("short_break", "long_break"):
                return None

        if not self.enabled:
            return None
        now = now or datetime.now()
        for sched in self.schedules:
            if self._is_schedule_matching_now(sched, now):
                return sched
        if self.force_now:
            return {"id": "manual_now", "name": "Tập trung thủ công", "start": "--:--", "end": "--:--"}
        return None

    def is_focus_active_now(self, now: datetime | None = None) -> bool:
        return self.get_active_schedule(now) is not None

    def is_allowed(
        self,
        exe_name: str,
        app_name: str = "",
        is_browser: bool = False,
        sub_title: str | None = None,
        raw_title: str = "",
        browser_url: str | None = None,
    ) -> tuple[bool, str]:
        exe_low = (exe_name or "").lower().strip()
        app_low = (app_name or "").lower().strip()

        if is_browser:
            sub_low = (sub_title or "").lower().strip()
            if not sub_low or sub_low in {"tab mới", "new tab", "about:blank"}:
                return True, ""

            url_low = (browser_url or "").lower().strip()
            url_host = _url_host(url_low) if url_low else ""

            # Chỉ so khớp với TÊN TRANG đã chuẩn hóa (sub_title) và TÊN MIỀN của URL.
            # Trước đây còn so với toàn bộ tiêu đề tab -> video YouTube có tiêu đề chứa
            # "github"/"chatgpt"... vẫn lọt qua Focus Mode.
            for w_key in self.allowed_webs:
                if not w_key:
                    continue
                if w_key == sub_low or (len(w_key) >= 4 and w_key in sub_low):
                    return True, ""
                if url_host:
                    hint_dom = WEB_DOMAIN_HINTS.get(w_key)
                    if hint_dom and (url_host == hint_dom or url_host.endswith("." + hint_dom)):
                        return True, ""
                    if "." in w_key:
                        key_host = _url_host(w_key)
                        if url_host == key_host or url_host.endswith("." + key_host):
                            if "/" not in w_key or w_key in url_low:
                                return True, ""

            blocked_web = sub_title or app_name or "Trang web ngoài danh sách"
            return False, blocked_web

        if exe_low in self.allowed_apps or (app_low and app_low in self.allowed_apps):
            return True, ""

        blocked_app = app_name or exe_name or "Ứng dụng ngoài danh sách"
        return False, blocked_app

    def add_schedule(self, name: str, start: str, end: str, days: list[int]):
        self.schedules.append(
            {
                "id": f"sched_{uuid.uuid4().hex[:8]}",
                "name": name.strip() or "Phiên tập trung",
                "start": start.strip(),
                "end": end.strip(),
                "days": sorted(set(days)),
                "enabled": True,
            }
        )
        self.save()

    def update_schedule(self, sched_id: str, name: str, start: str, end: str, days: list[int]):
        for s in self.schedules:
            if s.get("id") == sched_id:
                s["name"] = name.strip() or s["name"]
                s["start"] = start.strip()
                s["end"] = end.strip()
                s["days"] = sorted(set(days))
                break
        self.save()

    def toggle_schedule(self, sched_id: str):
        for s in self.schedules:
            if s.get("id") == sched_id:
                s["enabled"] = not s.get("enabled", True)
                break
        self.save()

    def delete_schedule(self, sched_id: str):
        self.schedules = [s for s in self.schedules if s.get("id") != sched_id]
        self.save()


class _PomodoroFloatingWidget(tk.Toplevel):
    """Thanh đồng hồ Pomodoro mini nổi góc màn hình, kéo thả được."""

    def __init__(self, parent_root, focus_manager: FocusModeManager):
        super().__init__(parent_root)
        self.focus_manager = focus_manager
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#1E1F22", highlightbackground="#3B82F6", highlightthickness=1)

        self._drag_x = 0
        self._drag_y = 0

        self.wrap = tk.Frame(self, bg="#1E1F22", padx=10, pady=6)
        self.wrap.pack(fill="both", expand=True)

        self.time_lbl = tk.Label(
            self.wrap,
            text="🍅 25:00",
            font=("Segoe UI", 11, "bold"),
            bg="#1E1F22",
            fg="#34D399",
            cursor="fleur",
        )
        self.time_lbl.pack(side="left")

        self.phase_lbl = tk.Label(
            self.wrap,
            text="• Sẵn sàng",
            font=("Segoe UI", 9, "bold"),
            bg="#1E1F22",
            fg="#CBD5E1",
            cursor="fleur",
        )
        self.phase_lbl.pack(side="left", padx=(6, 10))

        self.play_btn = RoundButton(
            self.wrap,
            text="▶",
            font=("Segoe UI", 9, "bold"),
            bg="#059669",
            fg="#FFFFFF",
            relief="flat",
            padx=7,
            pady=1,
            cursor="hand2",
            command=self._toggle_play,
        )
        self.play_btn.pack(side="left", padx=(0, 4))

        RoundButton(
            self.wrap,
            text="⏭",
            font=("Segoe UI", 9),
            bg="#383A40",
            fg="#F8FAFC",
            relief="flat",
            padx=6,
            pady=1,
            cursor="hand2",
            command=self.focus_manager.skip_pomo_phase,
        ).pack(side="left", padx=(0, 4))

        RoundButton(
            self.wrap,
            text="✕",
            font=("Segoe UI", 9),
            bg="#2B2D31",
            fg="#949BA4",
            relief="flat",
            padx=6,
            pady=1,
            cursor="hand2",
            command=self._close_widget,
        ).pack(side="left")

        for w in (self.wrap, self.time_lbl, self.phase_lbl):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)

        self.focus_manager.add_pomo_listener(self._sync_ui)
        self._sync_ui()

        self.update_idletasks()
        w = max(275, self.winfo_reqwidth() + 8)
        h = max(36, self.winfo_reqheight() + 4)
        sw = self.winfo_screenwidth()
        self.geometry(f"{w}x{h}+{sw - w - 24}+18")
        round_window(self)

    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event):
        x = self.winfo_x() + (event.x - self._drag_x)
        y = self.winfo_y() + (event.y - self._drag_y)
        self.geometry(f"+{x}+{y}")

    def _toggle_play(self):
        if self.focus_manager.pomo_running:
            self.focus_manager.pause_pomo()
        else:
            self.focus_manager.start_or_resume_pomo()

    def _close_widget(self):
        self.focus_manager.remove_pomo_listener(self._sync_ui)
        self.destroy()

    def _sync_ui(self):
        if not self.winfo_exists():
            return
        fm = self.focus_manager
        t_str = _format_mmss(fm.pomo_remaining_sec)
        if fm.pomo_phase == "focus":
            icon_p = "🎯"
            p_txt = f"• Tập trung #{fm.pomo_completed_cycles + 1}"
            t_col = "#34D399" if fm.pomo_running else "#FBBF24"
            border_col = "#10B981"
        elif fm.pomo_phase in ("short_break", "long_break"):
            icon_p = "☕"
            p_txt = "• Nghỉ dài" if fm.pomo_phase == "long_break" else "• Nghỉ ngắn"
            t_col = "#38BDF8"
            border_col = "#38BDF8"
        else:
            icon_p = "🍅"
            p_txt = "• Sẵn sàng"
            t_col = "#E2E8F0"
            border_col = "#3B82F6"

        self.configure(highlightbackground=border_col)
        self.time_lbl.configure(text=f"{icon_p} {t_str}", fg=t_col)
        self.phase_lbl.configure(text=p_txt)
        if fm.pomo_running:
            self.play_btn.configure(text="⏸", bg="#D97706")
        else:
            self.play_btn.configure(text="▶", bg="#059669")


class _ScheduleEditDialog(tk.Toplevel):
    def __init__(self, parent, title_text: str, initial: dict | None = None, on_submit=None):
        super().__init__(parent)
        self.title(title_text)
        self.configure(bg="#2B2D31")
        self.transient(parent)
        self.grab_set()
        self.on_submit = on_submit

        btn_row = tk.Frame(self, bg="#2B2D31")
        btn_row.pack(side="bottom", fill="x", padx=20, pady=(8, 16))

        RoundButton(
            btn_row,
            text="Tạo lịch" if initial is None else "Lưu thay đổi",
            font=("Segoe UI", 10, "bold"),
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=18,
            pady=6,
            cursor="hand2",
            command=self._save,
        ).pack(side="right")

        RoundButton(
            btn_row,
            text="Hủy",
            font=("Segoe UI", 10),
            bg="#383A40",
            fg="#E2E8F0",
            activebackground="#5C6069",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=6,
            cursor="hand2",
            command=self.destroy,
        ).pack(side="right", padx=(0, 10))

        tk.Label(
            self,
            text=title_text,
            font=("Segoe UI", 12, "bold"),
            bg="#2B2D31",
            fg="#F8FAFC",
        ).pack(anchor="w", padx=20, pady=(16, 12))

        frm = tk.Frame(self, bg="#2B2D31")
        frm.pack(fill="both", expand=True, padx=20)

        tk.Label(frm, text="Tên lịch tập trung:", font=("Segoe UI", 10), bg="#2B2D31", fg="#CBD5E1").pack(anchor="w")
        self.name_var = tk.StringVar(value=(initial or {}).get("name", "Tự học / Làm việc"))
        name_entry = tk.Entry(
            frm,
            textvariable=self.name_var,
            font=("Segoe UI", 10),
            bg="#1E1F22",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief="flat",
        )
        name_entry.pack(fill="x", ipady=5, pady=(4, 12))

        time_row = tk.Frame(frm, bg="#2B2D31")
        time_row.pack(fill="x", pady=(0, 12))
        time_row.columnconfigure(0, weight=1)
        time_row.columnconfigure(1, weight=1)

        left_t = tk.Frame(time_row, bg="#2B2D31")
        left_t.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        tk.Label(left_t, text="Giờ bắt đầu (HH:MM):", font=("Segoe UI", 10), bg="#2B2D31", fg="#CBD5E1").pack(anchor="w")
        self.start_var = tk.StringVar(value=(initial or {}).get("start", "08:00"))
        tk.Entry(
            left_t,
            textvariable=self.start_var,
            font=("Segoe UI", 10),
            bg="#1E1F22",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief="flat",
        ).pack(fill="x", ipady=5, pady=(4, 0))

        right_t = tk.Frame(time_row, bg="#2B2D31")
        right_t.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        tk.Label(right_t, text="Giờ kết thúc (HH:MM):", font=("Segoe UI", 10), bg="#2B2D31", fg="#CBD5E1").pack(anchor="w")
        self.end_var = tk.StringVar(value=(initial or {}).get("end", "11:10"))
        tk.Entry(
            right_t,
            textvariable=self.end_var,
            font=("Segoe UI", 10),
            bg="#1E1F22",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief="flat",
        ).pack(fill="x", ipady=5, pady=(4, 0))

        tk.Label(frm, text="Ngày áp dụng trong tuần:", font=("Segoe UI", 10), bg="#2B2D31", fg="#CBD5E1").pack(
            anchor="w", pady=(0, 6)
        )
        days_row = tk.Frame(frm, bg="#2B2D31")
        days_row.pack(fill="x", pady=(0, 10))

        init_days = set((initial or {}).get("days", [0, 1, 2, 3, 4]))
        self.day_vars: list[tk.BooleanVar] = []
        for idx, lbl in enumerate(WEEKDAY_LABELS):
            days_row.columnconfigure(idx, weight=1)
            v = tk.BooleanVar(value=(idx in init_days))
            self.day_vars.append(v)
            cb = tk.Checkbutton(
                days_row,
                text=lbl,
                variable=v,
                font=("Segoe UI", 9, "bold"),
                bg="#2B2D31",
                fg="#E2E8F0",
                selectcolor="#1E1F22",
                activebackground="#2B2D31",
                activeforeground="#38BDF8",
                anchor="w",
            )
            cb.grid(row=0, column=idx, sticky="w", padx=(0, 4))

        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())

        self.update_idletasks()
        w = max(500, self.winfo_reqwidth() + 28)
        h = max(360, self.winfo_reqheight() + 18)
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
        self.minsize(w, h)
        dialogs.style_titlebar(self)
        self._round_entries(self)
        name_entry.focus_set()

    def _save(self):
        name = self.name_var.get().strip()
        start = self.start_var.get().strip()
        end = self.end_var.get().strip()
        days = [i for i, v in enumerate(self.day_vars) if v.get()]

        if _parse_hhmm(start) is None or _parse_hhmm(end) is None:
            dialogs.showerror(
                "Sai định dạng giờ",
                "Vui lòng nhập giờ theo định dạng HH:MM (ví dụ: 08:00 hoặc 23:00).",
                parent=self,
            )
            return
        if _parse_hhmm(start) == _parse_hhmm(end):
            dialogs.showerror(
                "Khung giờ không hợp lệ",
                "Giờ bắt đầu và giờ kết thúc không được trùng nhau.",
                parent=self,
            )
            return
        if not days:
            dialogs.showerror(
                "Thiếu ngày áp dụng",
                "Vui lòng chọn ít nhất 1 ngày trong tuần.",
                parent=self,
            )
            return

        if callable(self.on_submit):
            self.on_submit(name, start, end, days)
        self.destroy()

    def _round_entries(self, parent):
        for child in parent.winfo_children():
            if isinstance(child, tk.Entry):
                round_corners(child, 6)
            else:
                self._round_entries(child)


class _IconPresetDropdown(tk.Frame):
    """Nút chọn nhanh ứng dụng / trang web có hiển thị icon thật và menu thả xuống trực quan."""

    def __init__(self, parent, items: list[tuple[str, str, str]], icon_resolver: _FocusIconResolver):
        super().__init__(parent, bg="#1E1F22", highlightbackground="#383A40", highlightthickness=1)
        self.items = items
        self.icon_resolver = icon_resolver
        self.selected_idx = 0
        self._popup: tk.Toplevel | None = None

        self.configure(cursor="hand2")
        self.icon_lbl = tk.Label(self, bg="#1E1F22", cursor="hand2")
        self.icon_lbl.pack(side="left", padx=(8, 6), pady=5)

        self.text_lbl = tk.Label(
            self,
            text="",
            font=("Segoe UI", 9, "bold"),
            bg="#1E1F22",
            fg="#F8FAFC",
            anchor="w",
            cursor="hand2",
        )
        self.text_lbl.pack(side="left", fill="x", expand=True, pady=5)

        self.arrow_lbl = tk.Label(
            self,
            text="▾",
            font=("Segoe UI", 10, "bold"),
            bg="#1E1F22",
            fg="#949BA4",
            cursor="hand2",
        )
        self.arrow_lbl.pack(side="right", padx=(4, 8), pady=5)

        for w in (self, self.icon_lbl, self.text_lbl, self.arrow_lbl):
            w.bind("<Button-1>", self._toggle_popup)

        self.refresh_display()
        round_corners(self, 7)

    def get_selected(self) -> tuple[str, str, str]:
        return self.items[self.selected_idx]

    def refresh_display(self):
        kind, key, label = self.items[self.selected_idx]
        tk_img = self.icon_resolver.get_icon(kind, key, label)
        self.icon_lbl.configure(image=tk_img)
        self.icon_lbl.image = tk_img
        self.text_lbl.configure(text=label)

    def _close_popup(self):
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None

    def _toggle_popup(self, _event=None):
        if self._popup is not None and self._popup.winfo_exists():
            self._close_popup()
            return

        self.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 2
        w = max(250, self.winfo_width())
        h = 270

        pop = tk.Toplevel(self)
        self._popup = pop
        pop.overrideredirect(True)
        pop.configure(bg="#2B2D31", highlightbackground="#3B82F6", highlightthickness=1)
        pop.geometry(f"{w}x{h}+{x}+{y}")

        canvas = tk.Canvas(pop, bg="#1E1F22", highlightthickness=0)
        sb = ttk.Scrollbar(pop, orient="vertical", command=canvas.yview)
        dialogs.style_scrollbars(sb, prefix="Focus", colors=SCROLLBAR_COLORS)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        row_h = 34
        hovered_idx = [-1]

        def redraw_rows():
            canvas.delete("all")
            cw = max(w - 16, 200)
            for idx, (kind, key, label) in enumerate(self.items):
                y0 = idx * row_h
                y1 = y0 + row_h
                if idx == self.selected_idx:
                    bg = "#1D4ED8"
                elif idx == hovered_idx[0]:
                    bg = "#2B2D31"
                else:
                    bg = "#1E1F22"
                canvas.create_rectangle(0, y0, cw, y1, fill=bg, outline="")
                tk_img = self.icon_resolver.get_icon(kind, key, label)
                canvas.create_image(20, y0 + row_h / 2, image=tk_img)
                canvas.create_text(
                    38,
                    y0 + row_h / 2,
                    text=label,
                    anchor="w",
                    fill="#FFFFFF" if idx == self.selected_idx else "#E2E8F0",
                    font=("Segoe UI", 9, "bold" if idx == self.selected_idx else "normal"),
                )
            canvas.configure(scrollregion=(0, 0, cw, len(self.items) * row_h))

        def on_motion(ev):
            cy = canvas.canvasy(ev.y)
            idx = int(cy // row_h)
            if 0 <= idx < len(self.items) and idx != hovered_idx[0]:
                hovered_idx[0] = idx
                redraw_rows()

        def on_click(ev):
            cy = canvas.canvasy(ev.y)
            idx = int(cy // row_h)
            if 0 <= idx < len(self.items):
                self.selected_idx = idx
                self.refresh_display()
            self._close_popup()

        def on_wheel(ev):
            delta = int(-1 * (ev.delta / 120)) or (-1 if ev.delta > 0 else 1)
            canvas.yview_scroll(delta, "units")

        canvas.bind("<Motion>", on_motion)
        canvas.bind("<Button-1>", on_click)
        canvas.bind("<MouseWheel>", on_wheel)
        pop.bind("<FocusOut>", lambda _e: self._close_popup())
        pop.bind("<Escape>", lambda _e: self._close_popup())

        redraw_rows()
        round_window(pop)
        pop.focus_force()


class _HotkeyBar(tk.Frame):
    """Hàng chỉnh phím tắt: bấm vào ô rồi nhấn tổ hợp mới, ✕ để tắt riêng phím đó.

    app: cửa sổ chính, nơi đăng ký phím với Windows (apply_hotkeys, resume_hotkeys, set_hotkeys_enabled).
    """

    BG = "#2B2D31"
    LABELS = {"focus": "Bật/tắt Focus", "pomodoro": "Chạy/dừng Pomodoro"}
    HINT = "Bấm vào ô rồi nhấn tổ hợp phím mới. Dùng được cả khi app đang ẩn."

    def __init__(self, parent, app, focus_manager: FocusModeManager):
        super().__init__(
            parent, bg=self.BG, highlightbackground="#383A40", highlightthickness=1, padx=16, pady=8
        )
        self.app, self.focus_manager = app, focus_manager
        self._capturing: str | None = None  # Việc đang chờ nhấn phím mới
        self._buttons: dict[str, RoundButton] = {}
        self._clear_buttons: dict[str, RoundButton] = {}

        row = tk.Frame(self, bg=self.BG)
        row.pack(fill="x")
        self._enabled_var = tk.BooleanVar(self, value=focus_manager.hotkeys_enabled)
        tk.Checkbutton(
            row, text="⌨ Phím tắt", variable=self._enabled_var, font=("Segoe UI", 10, "bold"), bg=self.BG, fg="#F8FAFC",
            selectcolor="#1E1F22", activebackground=self.BG, activeforeground="#38BDF8", command=self._on_toggle,
        ).pack(side="left", padx=(0, 14))
        for action, label in self.LABELS.items():
            tk.Label(row, text=label, font=("Segoe UI", 9), bg=self.BG, fg="#949BA4").pack(side="left")
            button = RoundButton(
                row, text="", font=("Segoe UI", 9, "bold"), bg="#1E1F22", fg="#F8FAFC", padx=12, pady=4, cursor="hand2",
                command=lambda a=action: self._begin(a),
            )
            button.pack(side="left", padx=(6, 2))
            button.bind("<KeyPress>", self._on_key)
            button.bind("<FocusOut>", self._on_focus_out, add="+")
            clear = RoundButton(
                row, text="✕", font=("Segoe UI", 8), bg=self.BG, fg="#949BA4", padx=5, pady=4, cursor="hand2",
                command=lambda a=action: self._apply({a: ""}),
            )
            clear.pack(side="left", padx=(0, 14))
            self._buttons[action], self._clear_buttons[action] = button, clear
        RoundButton(
            row, text="↺ Mặc định", font=("Segoe UI", 9, "bold"), bg="#383A40", fg="#F8FAFC", padx=10, pady=4,
            cursor="hand2", command=lambda: self._apply(DEFAULT_HOTKEYS),
        ).pack(side="right")

        self._note = tk.Label(self, text=self.HINT, font=("Segoe UI", 9), bg=self.BG, fg="#949BA4", anchor="w")
        self._note.pack(fill="x", pady=(4, 0))
        self.bind("<Destroy>", self._on_destroy)
        self.refresh()

    def refresh(self):
        manager = self.focus_manager
        self._enabled_var.set(manager.hotkeys_enabled)
        for action, button in self._buttons.items():
            combo = manager.hotkeys[action]
            taken = action in self.app.hotkeys.failed
            if action != self._capturing:
                button.config(
                    text=combo or "Đang tắt", bg="#1E1F22",
                    fg="#FCA5A5" if taken else "#F8FAFC" if combo and manager.hotkeys_enabled else "#949BA4",
                )
            self._clear_buttons[action].config(state="normal" if combo else "disabled")
        failed = [manager.hotkeys[action] for action in self.app.hotkeys.failed]
        if failed:
            self._show_note(f"{', '.join(failed)} đang bị chương trình khác dùng. Hãy chọn tổ hợp khác.", True)
        elif not manager.hotkeys_enabled:
            self._show_note("Phím tắt đang tắt. Đánh dấu ô bên trên để bật lại.")
        else:
            self._show_note(self.HINT)

    def _show_note(self, text: str, is_error: bool = False):
        self._note.config(text=text, fg="#FCA5A5" if is_error else "#949BA4")

    def _on_toggle(self):
        self._end()
        self.app.set_hotkeys_enabled(self._enabled_var.get())

    def _begin(self, action: str):
        if self._capturing == action:  # Bấm lại vào ô đang chờ: thôi không đổi nữa
            self._end()
            return
        self._end()
        self._capturing = action
        # Tạm nhả phím tắt cũ, nếu không Windows giữ luôn tổ hợp đó và ô này không nhận được
        self.app.hotkeys.stop()
        self._buttons[action].config(text="Nhấn tổ hợp phím…", bg="#2563EB", fg="#FFFFFF")
        self._buttons[action].focus_set()
        self._show_note("Đang chờ phím mới. Esc: hủy, Delete: tắt phím này.")

    def _end(self):
        if self._capturing:
            self._capturing = None
            self.app.resume_hotkeys()
            self.refresh()

    def _on_focus_out(self, event):
        # Vừa bấm sang ô kia: ô cũ mất chọn sau khi ô mới đã bắt đầu chờ, không được hủy nhầm ô mới
        if self._capturing and event.widget is self._buttons[self._capturing]:
            self._end()

    def _on_destroy(self, event):
        if event.widget is self and self._capturing:
            self._capturing = None
            self.app.resume_hotkeys()

    def _on_key(self, event):
        action = self._capturing
        if not action:
            return None
        modifiers = sum(
            flag for mask, flag in ((0x4, MOD_CONTROL), (0x20000, MOD_ALT), (0x1, MOD_SHIFT)) if event.state & mask
        )
        if event.keysym == "Escape" and not modifiers:
            self._end()
        elif event.keysym in ("Delete", "BackSpace") and not modifiers:
            self._apply({action: ""})
        elif not event.keysym.startswith(("Control_", "Alt_", "Shift_", "Win_", "Caps_", "Num_Lock")):
            combo, error = combo_from_key(modifiers, event.keycode)
            if error:
                self._show_note(error, True)
            else:
                self._apply({action: combo})
        return "break"

    def _apply(self, changes: dict[str, str]):
        self._capturing = None
        error = self.app.apply_hotkeys({**self.focus_manager.hotkeys, **changes})
        self.refresh()
        if error:
            self._show_note(error, True)


class FocusModeWindow(tk.Toplevel):
    def __init__(self, parent_root, focus_manager: FocusModeManager, app):
        super().__init__(parent_root)
        self.focus_manager = focus_manager
        self.focus_manager.attach_tk_root(parent_root)

        self.title("Chế độ Tập trung & Pomodoro")
        self.configure(bg="#1E1F22")
        self.transient(parent_root)

        self.icon_resolver = _FocusIconResolver(on_async_ready=self._on_async_icons_updated)
        self._wl_items: list[tuple[str, str, str]] = []
        self._wl_selected_idx: int = -1
        self._wl_hovered_idx: int = -1
        self._wl_hover_remove: bool = False

        self._build_header()
        self._build_pomodoro_bar()
        self.hotkey_bar = _HotkeyBar(self, app, focus_manager)
        self.hotkey_bar.pack(fill="x", padx=16, pady=(10, 0))
        round_corners(self.hotkey_bar)
        self._build_body()

        self.focus_manager.add_pomo_listener(self._refresh_pomodoro_ui)
        self._refresh_all()

        self.update_idletasks()
        w = max(960, self.winfo_reqwidth() + 24)
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        h = min(max(690, self.winfo_reqheight() + 24), sh - 90)  # Chừa thanh tiêu đề và thanh tác vụ
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 20)}")
        self.minsize(900, 630)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        dialogs.style_titlebar(self)

    def _on_close(self):
        self.focus_manager.remove_pomo_listener(self._refresh_pomodoro_ui)
        if hasattr(self, "preset_dropdown"):
            self.preset_dropdown._close_popup()
        self.destroy()

    def _on_async_icons_updated(self):
        if not self.winfo_exists():
            return
        self.after(120, self._redraw_all_icons)

    def _redraw_all_icons(self):
        if not self.winfo_exists():
            return
        if hasattr(self, "preset_dropdown"):
            self.preset_dropdown.refresh_display()
        self._draw_whitelist_canvas()

    def _build_header(self):
        hdr = tk.Frame(self, bg="#2B2D31")
        hdr.pack(fill="x")

        right = tk.Frame(hdr, bg="#2B2D31")
        right.pack(side="right", padx=18, pady=12)

        self.master_btn = RoundButton(
            right,
            text="",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=16,
            pady=6,
            cursor="hand2",
            command=self._on_toggle_master,
        )
        self.master_btn.pack(side="right")

        self.force_var = tk.BooleanVar(value=self.focus_manager.force_now)
        self.force_cb = tk.Checkbutton(
            right,
            text="Tập trung ngay (bỏ qua giờ)",
            variable=self.force_var,
            font=("Segoe UI", 9, "bold"),
            bg="#2B2D31",
            fg="#CBD5E1",
            selectcolor="#1E1F22",
            activebackground="#2B2D31",
            activeforeground="#38BDF8",
            command=self._on_toggle_force,
        )
        self.force_cb.pack(side="right", padx=(0, 14))

        left = tk.Frame(hdr, bg="#2B2D31")
        left.pack(side="left", fill="both", expand=True, padx=(18, 10), pady=12)

        tk.Label(
            left,
            text="🎯 CHẾ ĐỘ TẬP TRUNG (FOCUS MODE)",
            font=("Segoe UI", 12, "bold"),
            bg="#2B2D31",
            fg="#F8FAFC",
            anchor="w",
        ).pack(fill="x")

        self.status_lbl = tk.Label(
            left,
            text="",
            font=("Segoe UI", 9),
            bg="#2B2D31",
            fg="#949BA4",
            anchor="w",
        )
        self.status_lbl.pack(fill="x", pady=(2, 0))

    def _build_pomodoro_bar(self):
        pomo_card = tk.Frame(
            self,
            bg="#2B2D31",
            highlightbackground="#383A40",
            highlightthickness=1,
            padx=16,
            pady=10,
        )
        pomo_card.pack(fill="x", padx=16, pady=(12, 0))

        # Cụm nút điều khiển bên phải neo trước
        ctrl_right = tk.Frame(pomo_card, bg="#2B2D31")
        ctrl_right.pack(side="right")

        RoundButton(
            ctrl_right,
            text="📌 Cửa sổ nổi",
            font=("Segoe UI", 9, "bold"),
            bg="#383A40",
            fg="#F8FAFC",
            activebackground="#5C6069",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            command=self.focus_manager.open_floating_widget,
        ).pack(side="right")

        self.pomo_stop_btn = RoundButton(
            ctrl_right,
            text="⏹ Dừng",
            font=("Segoe UI", 9, "bold"),
            bg="#7F1D1D",
            fg="#FECACA",
            activebackground="#991B1B",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            command=self.focus_manager.stop_pomo,
        )
        self.pomo_stop_btn.pack(side="right", padx=(0, 6))

        self.pomo_skip_btn = RoundButton(
            ctrl_right,
            text="⏭ Bỏ qua hiệp",
            font=("Segoe UI", 9, "bold"),
            bg="#383A40",
            fg="#E2E8F0",
            activebackground="#5C6069",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            command=self.focus_manager.skip_pomo_phase,
        )
        self.pomo_skip_btn.pack(side="right", padx=(0, 6))

        self.pomo_start_btn = RoundButton(
            ctrl_right,
            text="▶ Bắt đầu Pomodoro",
            font=("Segoe UI", 9, "bold"),
            bg="#059669",
            fg="#FFFFFF",
            activebackground="#047857",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=14,
            pady=5,
            cursor="hand2",
            command=self._on_pomo_start_pause,
        )
        self.pomo_start_btn.pack(side="right", padx=(0, 6))

        # Cụm đồng hồ & thông tin bên trái
        info_left = tk.Frame(pomo_card, bg="#2B2D31")
        info_left.pack(side="left", fill="both", expand=True)

        top_row = tk.Frame(info_left, bg="#2B2D31")
        top_row.pack(fill="x")

        self.pomo_clock_lbl = tk.Label(
            top_row,
            text="🍅 25:00",
            font=("Segoe UI", 14, "bold"),
            bg="#2B2D31",
            fg="#34D399",
        )
        self.pomo_clock_lbl.pack(side="left")

        self.pomo_phase_lbl = tk.Label(
            top_row,
            text="Pomodoro đồng bộ Focus Mode • Sẵn sàng",
            font=("Segoe UI", 10, "bold"),
            bg="#2B2D31",
            fg="#F8FAFC",
        )
        self.pomo_phase_lbl.pack(side="left", padx=(10, 0))

        # Hàng chỉnh nhanh số phút (Tập trung / Nghỉ ngắn / Nghỉ dài)
        cfg_row = tk.Frame(info_left, bg="#2B2D31")
        cfg_row.pack(fill="x", pady=(4, 0))

        tk.Label(cfg_row, text="Tập trung (phút):", font=("Segoe UI", 9), bg="#2B2D31", fg="#949BA4").pack(side="left")
        self.pomo_focus_var = tk.StringVar(value=str(self.focus_manager.pomo_focus_min))
        tk.Spinbox(
            cfg_row,
            from_=1,
            to=180,
            width=4,
            textvariable=self.pomo_focus_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1E1F22",
            fg="#F8FAFC",
            buttonbackground="#383A40",
            relief="flat",
            command=self._apply_pomo_config,
        ).pack(side="left", padx=(4, 12))

        tk.Label(cfg_row, text="Nghỉ ngắn (phút):", font=("Segoe UI", 9), bg="#2B2D31", fg="#949BA4").pack(side="left")
        self.pomo_short_var = tk.StringVar(value=str(self.focus_manager.pomo_short_min))
        tk.Spinbox(
            cfg_row,
            from_=1,
            to=60,
            width=4,
            textvariable=self.pomo_short_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1E1F22",
            fg="#F8FAFC",
            buttonbackground="#383A40",
            relief="flat",
            command=self._apply_pomo_config,
        ).pack(side="left", padx=(4, 12))

        tk.Label(cfg_row, text="Nghỉ dài (phút):", font=("Segoe UI", 9), bg="#2B2D31", fg="#949BA4").pack(side="left")
        self.pomo_long_var = tk.StringVar(value=str(self.focus_manager.pomo_long_min))
        tk.Spinbox(
            cfg_row,
            from_=1,
            to=90,
            width=4,
            textvariable=self.pomo_long_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1E1F22",
            fg="#F8FAFC",
            buttonbackground="#383A40",
            relief="flat",
            command=self._apply_pomo_config,
        ).pack(side="left", padx=(4, 10))

        RoundButton(
            cfg_row,
            text="Lưu phút",
            font=("Segoe UI", 8, "bold"),
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=8,
            pady=1,
            cursor="hand2",
            command=self._apply_pomo_config,
        ).pack(side="left")
        round_corners(pomo_card)

    def _apply_pomo_config(self):
        try:
            f_m = int(self.pomo_focus_var.get())
            s_m = int(self.pomo_short_var.get())
            l_m = int(self.pomo_long_var.get())
            fm = self.focus_manager
            fm.update_pomo_durations(f_m, s_m, l_m)
            # Số quá lớn hoặc quá nhỏ được đưa về mức cho phép: hiện lại đúng số đã lưu
            self.pomo_focus_var.set(str(fm.pomo_focus_min))
            self.pomo_short_var.set(str(fm.pomo_short_min))
            self.pomo_long_var.set(str(fm.pomo_long_min))
            self._refresh_pomodoro_ui()
        except ValueError:
            dialogs.showerror("Sai giá trị", "Số phút Pomodoro phải là số nguyên hợp lệ.", parent=self)

    def _on_pomo_start_pause(self):
        if self.focus_manager.pomo_running:
            self.focus_manager.pause_pomo()
        else:
            self._apply_pomo_config()
            self.focus_manager.start_or_resume_pomo()

    def _refresh_pomodoro_ui(self):
        if not self.winfo_exists():
            return
        fm = self.focus_manager
        t_str = _format_mmss(fm.pomo_remaining_sec)

        if fm.pomo_phase == "focus":
            self.pomo_clock_lbl.configure(text=f"🎯 {t_str}", fg="#34D399" if fm.pomo_running else "#FBBF24")
            state_txt = "Đang khóa app ngoài whitelist" if fm.pomo_running else "Đang tạm dừng"
            self.pomo_phase_lbl.configure(
                text=f"Hiệp {fm.pomo_completed_cycles + 1} • {state_txt}",
                fg="#34D399" if fm.pomo_running else "#FBBF24",
            )
        elif fm.pomo_phase in ("short_break", "long_break"):
            b_name = "Nghỉ dài" if fm.pomo_phase == "long_break" else "Nghỉ ngắn"
            self.pomo_clock_lbl.configure(text=f"☕ {t_str}", fg="#38BDF8")
            self.pomo_phase_lbl.configure(
                text=f"{b_name} • {'Đã tạm mở khóa tự do' if fm.pomo_running else 'Đang tạm dừng'}",
                fg="#38BDF8",
            )
        else:
            self.pomo_clock_lbl.configure(text=f"🍅 {t_str}", fg="#E2E8F0")
            self.pomo_phase_lbl.configure(
                text=f"Pomodoro đồng bộ Focus • Đã xong {fm.pomo_completed_cycles} hiệp",
                fg="#F8FAFC",
            )

        if fm.pomo_running:
            self.pomo_start_btn.configure(
                text="⏸ Tạm dừng",
                bg="#D97706",
                activebackground="#B45309",
            )
        else:
            lbl = "▶ Tiếp tục" if fm.pomo_phase != "idle" else "▶ Bắt đầu Pomodoro"
            self.pomo_start_btn.configure(
                text=lbl,
                bg="#059669",
                activebackground="#047857",
            )

        # Đồng bộ luôn thanh tiêu đề Focus Mode phía trên
        self._refresh_header_status()

    def _build_body(self):
        body = tk.Frame(self, bg="#1E1F22")
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.columnconfigure(0, weight=1, uniform="focus_cols")
        body.columnconfigure(1, weight=1, uniform="focus_cols")
        body.rowconfigure(0, weight=1)

        # --- CỘT TRÁI: Lịch tập trung ---
        left_col = tk.Frame(body, bg="#2B2D31")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        l_top = tk.Frame(left_col, bg="#2B2D31")
        l_top.pack(fill="x", padx=16, pady=(14, 10))

        RoundButton(
            l_top,
            text="+ Thêm lịch",
            font=("Segoe UI", 9, "bold"),
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=12,
            pady=4,
            cursor="hand2",
            command=self._open_add_schedule,
        ).pack(side="right")

        tk.Label(
            l_top,
            text="📅 Lịch tập trung",
            font=("Segoe UI", 11, "bold"),
            bg="#2B2D31",
            fg="#F8FAFC",
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        self.sched_container = tk.Frame(left_col, bg="#2B2D31")
        self.sched_container.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        round_corners(left_col)

        # --- CỘT PHẢI: Danh sách trắng ---
        right_col = tk.Frame(body, bg="#2B2D31")
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        r_top = tk.Frame(right_col, bg="#2B2D31")
        r_top.pack(fill="x", padx=16, pady=(14, 8))

        tk.Label(
            r_top,
            text="✅ Danh sách trắng (Được phép dùng)",
            font=("Segoe UI", 11, "bold"),
            bg="#2B2D31",
            fg="#F8FAFC",
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            r_top,
            text="Mở ứng dụng hoặc trang web ngoài danh sách này khi đang tập trung sẽ bị nhắc và tự động đóng.",
            font=("Segoe UI", 9),
            bg="#2B2D31",
            fg="#949BA4",
            wraplength=410,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        add_bar = tk.Frame(right_col, bg="#2B2D31")
        add_bar.pack(fill="x", padx=16, pady=(6, 8))

        RoundButton(
            add_bar,
            text="+ Chọn",
            font=("Segoe UI", 9, "bold"),
            bg="#059669",
            fg="#FFFFFF",
            activebackground="#047857",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self._add_selected_preset,
        ).pack(side="right", padx=(8, 0))

        preset_items = [("app", exe, lbl) for exe, lbl in PRESET_APPS] + [
            ("web", key, lbl) for key, lbl in PRESET_WEBS
        ]
        self.preset_dropdown = _IconPresetDropdown(add_bar, preset_items, self.icon_resolver)
        self.preset_dropdown.pack(side="left", fill="x", expand=True)

        custom_bar = tk.Frame(right_col, bg="#2B2D31")
        custom_bar.pack(fill="x", padx=16, pady=(0, 10))

        RoundButton(
            custom_bar,
            text="+ Thêm",
            font=("Segoe UI", 9, "bold"),
            bg="#383A40",
            fg="#F8FAFC",
            activebackground="#5C6069",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self._add_custom_item,
        ).pack(side="right", padx=(8, 0))

        self.custom_entry = tk.Entry(
            custom_bar,
            font=("Segoe UI", 9),
            bg="#1E1F22",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief="flat",
        )
        self.custom_entry.pack(side="left", fill="x", expand=True, ipady=5)
        round_corners(self.custom_entry, 7)
        self.custom_entry.insert(0, "Nhập tên .exe hoặc trang web (vd: obsidian.exe)")
        self.custom_entry.bind("<FocusIn>", self._clear_placeholder)
        self.custom_entry.bind("<Return>", lambda _e: self._add_custom_item())

        RoundButton(
            right_col,
            text="🗑️ Xóa mục đang chọn khỏi danh sách trắng",
            font=("Segoe UI", 9, "bold"),
            bg="#7F1D1D",
            fg="#FECACA",
            activebackground="#991B1B",
            activeforeground="#FFFFFF",
            relief="flat",
            pady=6,
            cursor="hand2",
            command=self._remove_selected_wl,
        ).pack(side="bottom", fill="x", padx=16, pady=(0, 14))

        list_frame = tk.Frame(right_col, bg="#1E1F22", highlightbackground="#383A40", highlightthickness=1)
        list_frame.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        self.wl_canvas = tk.Canvas(list_frame, bg="#1E1F22", highlightthickness=0, cursor="hand2")
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.wl_canvas.yview)
        dialogs.style_scrollbars(sb, prefix="Focus", colors=SCROLLBAR_COLORS)
        self.wl_canvas.configure(yscrollcommand=sb.set)

        sb.pack(side="right", fill="y")
        self.wl_canvas.pack(side="left", fill="both", expand=True)
        round_corners(list_frame, 8)
        round_corners(right_col)

        self.wl_canvas.bind("<Configure>", lambda _e: self._draw_whitelist_canvas())
        self.wl_canvas.bind("<Motion>", self._on_wl_motion)
        self.wl_canvas.bind("<Leave>", self._on_wl_leave)
        self.wl_canvas.bind("<Button-1>", self._on_wl_click)
        self.wl_canvas.bind("<MouseWheel>", self._on_wl_wheel)

    def _clear_placeholder(self, _event=None):
        if "Nhập tên .exe" in self.custom_entry.get():
            self.custom_entry.delete(0, tk.END)

    def _on_toggle_master(self):
        self.focus_manager.toggle_enabled()
        self._refresh_all()

    def _on_toggle_force(self):
        self.focus_manager.set_force_now(self.force_var.get())
        self._refresh_all()

    def _open_add_schedule(self):
        def _on_created(name, start, end, days):
            self.focus_manager.add_schedule(name, start, end, days)
            self._refresh_all()

        _ScheduleEditDialog(self, "Thêm lịch tập trung mới", on_submit=_on_created)

    def _open_edit_schedule(self, sched: dict):
        def _on_updated(name, start, end, days):
            self.focus_manager.update_schedule(sched["id"], name, start, end, days)
            self._refresh_all()

        _ScheduleEditDialog(self, "Chỉnh sửa lịch tập trung", initial=sched, on_submit=_on_updated)

    def _show_schedule_menu(self, widget, sched: dict):
        dialogs.popup_menu(widget, [
            ("✏️ Chỉnh sửa lịch", lambda: self._open_edit_schedule(sched)),
            ("🗑️ Xóa lịch", lambda: self._confirm_delete_schedule(sched)),
        ])

    def _confirm_delete_schedule(self, sched: dict):
        if dialogs.askyesno(
            "Xóa lịch tập trung",
            f"Bạn có chắc muốn xóa lịch '{sched.get('name', '')}' ({sched.get('start')} - {sched.get('end')}) không?",
            parent=self,
        ):
            self.focus_manager.delete_schedule(sched["id"])
            self._refresh_all()

    def _add_selected_preset(self):
        kind, key, lbl = self.preset_dropdown.get_selected()
        if kind == "app":
            exe = key.lower()
            if exe not in self.focus_manager.allowed_apps:
                self.focus_manager.allowed_apps.append(exe)
            self.focus_manager.app_labels[exe] = lbl
        else:
            w_key = key.lower()
            if w_key not in self.focus_manager.allowed_webs:
                self.focus_manager.allowed_webs.append(w_key)
            self.focus_manager.web_labels[w_key] = lbl
        self.focus_manager.save()
        self._refresh_whitelist()

    def _add_custom_item(self):
        raw = self.custom_entry.get().strip()
        if not raw or "Nhập tên .exe" in raw:
            return
        low = raw.lower()
        if low.endswith(".exe"):
            if low not in self.focus_manager.allowed_apps:
                self.focus_manager.allowed_apps.append(low)
            self.focus_manager.app_labels[low] = raw
        else:
            clean_web = re.sub(r"^https?://", "", low).strip("/")
            if clean_web.startswith("www."):
                clean_web = clean_web[4:]
            if not clean_web:
                return
            if clean_web not in self.focus_manager.allowed_webs:
                self.focus_manager.allowed_webs.append(clean_web)
            self.focus_manager.web_labels[clean_web] = raw
        self.focus_manager.save()
        self.custom_entry.delete(0, tk.END)
        self._refresh_whitelist()

    def _remove_wl_at(self, idx: int):
        if 0 <= idx < len(self._wl_items):
            kind, key, _ = self._wl_items[idx]
            if kind == "app":
                self.focus_manager.allowed_apps = [a for a in self.focus_manager.allowed_apps if a != key]
            else:
                self.focus_manager.allowed_webs = [w for w in self.focus_manager.allowed_webs if w != key]
            self.focus_manager.save()
            if self._wl_selected_idx > idx or self._wl_selected_idx >= len(self._wl_items) - 1:
                self._wl_selected_idx -= 1  # Vẫn chọn đúng mục cũ sau khi các dòng dồn lên
            self._refresh_whitelist()

    def _remove_selected_wl(self):
        if 0 <= self._wl_selected_idx < len(self._wl_items):
            self._remove_wl_at(self._wl_selected_idx)

    def _refresh_schedules(self):
        for child in self.sched_container.winfo_children():
            child.destroy()

        if not self.focus_manager.schedules:
            tk.Label(
                self.sched_container,
                text="Chưa có lịch nào. Bấm '+ Thêm lịch' ở trên để tạo.",
                font=("Segoe UI", 9),
                bg="#2B2D31",
                fg="#949BA4",
            ).pack(pady=24)
            return

        for sched in self.focus_manager.schedules:
            is_on = sched.get("enabled", True)
            card = tk.Frame(self.sched_container, bg="#1E1F22", bd=0)
            card.pack(fill="x", pady=5)

            ctrl_box = tk.Frame(card, bg="#1E1F22")
            ctrl_box.pack(side="right", padx=(6, 10), pady=10)

            dots_btn = RoundButton(
                ctrl_box,
                text="⋮",
                font=("Segoe UI", 12, "bold"),
                bg="#1E1F22",
                fg="#CBD5E1",
                activebackground="#2B2D31",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=6,
                pady=0,
                cursor="hand2",
            )
            dots_btn.configure(command=lambda b=dots_btn, s=sched: self._show_schedule_menu(b, s))
            dots_btn.pack(side="right")

            RoundButton(
                ctrl_box,
                text="BẬT" if is_on else "TẮT",
                font=("Segoe UI", 8, "bold"),
                bg="#059669" if is_on else "#383A40",
                fg="#FFFFFF" if is_on else "#949BA4",
                relief="flat",
                padx=10,
                pady=4,
                cursor="hand2",
                command=lambda sid=sched["id"]: (self.focus_manager.toggle_schedule(sid), self._refresh_all()),
            ).pack(side="right", padx=(0, 4))

            info_box = tk.Frame(card, bg="#1E1F22")
            info_box.pack(side="left", fill="both", expand=True, padx=(14, 4), pady=10)

            tk.Label(
                info_box,
                text=sched.get("name", "Lịch tập trung"),
                font=("Segoe UI", 10, "bold"),
                bg="#1E1F22",
                fg="#F8FAFC" if is_on else "#80848E",
                anchor="w",
            ).pack(fill="x")

            tk.Label(
                info_box,
                text=f"⏰ {sched.get('start')} – {sched.get('end')}  •  {_format_days_summary(sched.get('days', []))}",
                font=("Segoe UI", 9),
                bg="#1E1F22",
                fg="#38BDF8" if is_on else "#5C6069",
                anchor="w",
            ).pack(fill="x", pady=(3, 0))
            round_corners(card)

    def _refresh_whitelist(self):
        items: list[tuple[str, str, str]] = []
        for exe in self.focus_manager.allowed_apps:
            lbl = self.focus_manager.app_labels.get(exe, exe)
            items.append(("app", exe, lbl))
        for web in self.focus_manager.allowed_webs:
            lbl = self.focus_manager.web_labels.get(web, web)
            items.append(("web", web, lbl))
        self._wl_items = items
        if self._wl_selected_idx >= len(items):
            self._wl_selected_idx = len(items) - 1
        self._draw_whitelist_canvas()

    def _draw_whitelist_canvas(self):
        c = self.wl_canvas
        c.delete("all")
        w = max(c.winfo_width(), 260)
        h = max(c.winfo_height(), 180)
        row_h = 36

        if not self._wl_items:
            c.create_text(
                w / 2,
                h / 2,
                text="Danh sách trắng đang trống",
                fill="#80848E",
                font=("Segoe UI", 9),
            )
            c.configure(scrollregion=(0, 0, w, h))
            return

        for idx, (kind, key, lbl) in enumerate(self._wl_items):
            y0 = idx * row_h + 2
            y1 = (idx + 1) * row_h - 2
            is_sel = idx == self._wl_selected_idx
            is_hov = idx == self._wl_hovered_idx

            if is_sel:
                canvas_round_rect(c, 4, y0, w - 4, y1, 8, fill="#1D4ED8", outline="#3B82F6", width=1)
            elif is_hov:
                canvas_round_rect(c, 4, y0, w - 4, y1, 8, fill="#2B2D31", outline="")

            tk_img = self.icon_resolver.get_icon(kind, key, lbl)
            c.create_image(24, (y0 + y1) / 2, image=tk_img)

            c.create_text(
                44,
                (y0 + y1) / 2,
                text=lbl,
                anchor="w",
                fill="#FFFFFF" if is_sel else "#E2E8F0",
                font=("Segoe UI", 10, "bold" if is_sel else "normal"),
            )

            if is_hov or is_sel:
                c.create_text(
                    w - 18,
                    (y0 + y1) / 2,
                    text="✕",
                    fill="#FCA5A5" if (is_hov and self._wl_hover_remove) else "#CBD5E1",
                    font=("Segoe UI", 9, "bold"),
                )

        total_h = max(h, len(self._wl_items) * row_h + 6)
        c.configure(scrollregion=(0, 0, w, total_h))

    def _on_wl_motion(self, event):
        cy = self.wl_canvas.canvasy(event.y)
        idx = int(cy // 36)
        w = max(self.wl_canvas.winfo_width(), 260)
        in_remove = event.x >= (w - 34)
        new_idx = idx if 0 <= idx < len(self._wl_items) else -1
        if new_idx != self._wl_hovered_idx or in_remove != self._wl_hover_remove:
            self._wl_hovered_idx = new_idx
            self._wl_hover_remove = in_remove
            self._draw_whitelist_canvas()

    def _on_wl_leave(self, _event):
        if self._wl_hovered_idx != -1:
            self._wl_hovered_idx = -1
            self._wl_hover_remove = False
            self._draw_whitelist_canvas()

    def _on_wl_click(self, event):
        cy = self.wl_canvas.canvasy(event.y)
        idx = int(cy // 36)
        if not (0 <= idx < len(self._wl_items)):
            return
        w = max(self.wl_canvas.winfo_width(), 260)
        if event.x >= (w - 34):
            self._remove_wl_at(idx)
            return
        self._wl_selected_idx = idx
        self._draw_whitelist_canvas()

    def _on_wl_wheel(self, event):
        delta = int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1)
        self.wl_canvas.yview_scroll(delta, "units")

    def _refresh_header_status(self):
        if not self.winfo_exists():
            return
        if self.focus_manager.enabled:
            self.master_btn.configure(text="🟢 ĐANG BẬT", bg="#059669", fg="#FFFFFF")
            active_sched = self.focus_manager.get_active_schedule()
            if active_sched:
                self.status_lbl.configure(
                    text=f"Đang chặn app/tab ngoài whitelist • Phiên: {active_sched.get('name')}",
                    fg="#34D399",
                )
            else:
                self.status_lbl.configure(
                    text="Đã bật lịch tự động • Hiện đang ngoài khung giờ tập trung",
                    fg="#FBBF24",
                )
        else:
            self.master_btn.configure(text="⚪ ĐANG TẮT", bg="#383A40", fg="#E2E8F0")
            if self.focus_manager.pomo_running and self.focus_manager.pomo_phase in ("short_break", "long_break"):
                self.status_lbl.configure(text="Đang trong giờ nghỉ Pomodoro (tạm mở khóa)", fg="#38BDF8")
            else:
                self.status_lbl.configure(text="Chế độ tập trung đang tắt", fg="#949BA4")

    def _refresh_all(self):
        self._refresh_header_status()
        self._refresh_pomodoro_ui()
        self._refresh_schedules()
        self._refresh_whitelist()