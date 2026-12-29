"""Màu chủ đạo của ứng dụng và trang web.

Thứ tự chọn: phần mềm hệ thống của Windows (xám) -> bảng màu chính thức bên dưới -> màu chiếm nhiều nhất
trên icon thật -> màu của phần "Khác" nếu mục đó không có icon riêng.
Mỗi mục chỉ có một màu và luôn là màu có thật (mã màu của hãng hoặc một điểm ảnh trên icon),
không bao giờ lấy trung bình hay pha nhiều màu với nhau.
"""
import functools
import os
import re

import numpy as np

# Chỉ ghi ở đây những thương hiệu biết chắc màu chính thức; còn lại để lấy từ icon thật
BRAND_COLORS: dict[str, str] = {
    # AI & Công cụ
    "gemini": "#3186FF",
    "google gemini": "#3186FF",
    "chatgpt": "#10A37F",
    "claude": "#D97757",
    "deepseek": "#4D6BFE",
    "perplexity": "#20B8CD",

    # Dịch vụ Google
    "google": "#4285F4",
    "google chrome": "#4285F4",
    "google docs": "#4285F4",
    "google sheets": "#34A853",
    "google slides": "#FBBC04",
    "google drive": "#4285F4",
    "google meet": "#00AC47",
    "google maps": "#34A853",
    "google dịch": "#4285F4",
    "gmail": "#EA4335",

    # Giải trí & Game
    "youtube": "#FF0033",
    "youtube music": "#FF0033",
    "valorant": "#FF4655",
    "chess.com": "#81B64C",
    "spotify": "#1DB954",
    "tiktok": "#FE2C55",
    "netflix": "#E50914",
    "twitch": "#9146FF",
    "soundcloud": "#FF5500",
    "vlc media player": "#FF8800",

    # Mạng xã hội & Liên lạc
    "facebook": "#0866FF",
    "messenger": "#0866FF",
    "zalo": "#0068FF",
    "discord": "#5865F2",
    "telegram": "#26A5E4",
    "reddit": "#FF4500",
    "x": "#FFFFFF",
    "threads": "#FFFFFF",
    "instagram": "#FF0069",
    "linkedin": "#0A66C2",
    "pinterest": "#E60023",

    # Lập trình
    "visual studio code": "#007ACC",
    "visual studio": "#5C2D91",
    "pycharm": "#21D789",
    "intellij idea": "#FE315D",
    "github": "#FFFFFF",
    "gitlab": "#FC6D26",
    "stack overflow": "#F48024",
    "leetcode": "#FFA116",
    "hackerrank": "#00EA64",

    # Trình duyệt
    "microsoft edge": "#0078D7",
    "brave browser": "#FB542B",
    "brave": "#FB542B",
    "mozilla firefox": "#FF7139",
    "opera": "#FF1B2D",
    "opera gx": "#FA1E4E",
    "vivaldi": "#EF3939",

    # Văn phòng, Đồ họa & Mua sắm
    "microsoft word": "#185ABD",
    "microsoft excel": "#107C41",
    "microsoft powerpoint": "#C43E1C",
    "powerpoint": "#C43E1C",
    "onenote": "#7719AA",
    "outlook": "#0078D4",
    "notion": "#FFFFFF",
    "figma": "#A259FF",
    "canva": "#00C4CC",
    "adobe photoshop": "#31A8FF",
    "zoom": "#0B5CFF",
    "trello": "#0052CC",
    "shopee": "#EE4D2D",
    "tiki": "#1A94FF",
    "wikipedia": "#FFFFFF",
}

# Tên dài xét trước ("youtube music" trước "youtube"); chỉ khớp nguyên từ để "arc" không dính vào "search"
_NAME_PATTERNS = [
    (re.compile(rf"(?<!\w){re.escape(key)}(?!\w)"), color)
    for key, color in sorted(BRAND_COLORS.items(), key=lambda kv: len(kv[0]), reverse=True)
    if len(key) >= 4
]
WINDOWS_COLOR = "#8B929C"  # Xám cho phần mềm hệ thống và lệnh của Windows
OTHER_COLOR = "#2A7B88"    # Trùng màu phần "Khác" của biểu đồ "Phân tích sử dụng"

WINDOWS_EXES = {
    "applicationframehost", "cleanmgr", "cmd", "conhost", "consent", "control", "credentialuibroker", "cscript",
    "dllhost", "dwm", "fodhelper", "gamebar", "lockapp", "logonui", "mmc", "msiexec", "msinfo32", "mstsc",
    "openconsole", "openwith", "pickerhost", "powershell", "powershell_ise", "pwsh", "regedit", "rundll32",
    "searchapp", "searchhost", "searchui", "securityhealthsystray", "shellexperiencehost", "shellhost", "sihost",
    "startmenuexperiencehost", "svchost", "systemsettings", "taskmgr", "textinputhost", "werfault",
    "windowsterminal", "winver", "wscript", "wt",
}
# Nằm trong thư mục Windows nhưng có icon với màu riêng rất quen nên vẫn lấy màu theo icon
WINDOWS_APPS_WITH_OWN_COLOR = {"explorer", "notepad", "mspaint", "snippingtool", "calc"}

_WINDOWS_NAMES: set[str] = set()   # tên (chữ thường) của các mục thuộc hệ thống Windows
_ICON_COLORS: dict[str, str] = {}  # tên (chữ thường) -> màu lấy từ icon đang hiện


def dominant_color(img) -> str | None:
    """Màu chiếm nhiều nhất trên icon, trả về đúng một điểm ảnh có thật chứ không tính trung bình.

    Nền trắng, đen, xám chỉ được chọn khi icon gần như không có màu nào khác.
    """
    rgba = np.asarray(img.convert("RGBA")).reshape(-1, 4)
    pixels = rgba[rgba[:, 3] >= 250][:, :3].astype(int)  # Bỏ điểm mờ ở mép vì đó là màu đã pha với nền
    if not len(pixels):
        return None
    high, low = pixels.max(axis=1), pixels.min(axis=1)
    chroma = high - low
    colorful = (chroma >= 60) & (high >= 110)

    if colorful.mean() >= 0.04:
        pixels, high, chroma = pixels[colorful], high[colorful], chroma[colorful]
        r, g, b = pixels.T
        hue = np.where(
            high == r, (g - b) / chroma % 6, np.where(high == g, (b - r) / chroma + 2, (r - g) / chroma + 4)
        )
        # Dò từng độ trên vòng màu 360 độ, mỗi tông gồm các màu lệch tối đa 12 độ;
        # màu càng tươi càng được tính nhiều
        degree = np.rint(hue * 60).astype(int) % 360
        counts = np.bincount(degree, weights=chroma, minlength=360)
        best = int(np.argmax(sum(np.roll(counts, shift) for shift in range(-12, 13))))
        in_tone = np.abs((degree - best + 180) % 360 - 180) <= 12
        pixels, weights = pixels[in_tone], chroma[in_tone]
    else:
        # Logo đen trắng: phần đen không nhìn thấy trên nền tối nên lấy phần sáng
        bright = high >= 90
        if bright.mean() < 0.04:
            return "#FFFFFF"
        pixels = pixels[bright]
        weights = np.ones(len(pixels))

    # Trong tông đó lấy nhóm màu gần như giống hệt nhau có nhiều nhất, rồi lấy điểm ảnh hay gặp nhất của nhóm
    group = (pixels >> 4) @ np.array([256, 16, 1])
    pixels = pixels[group == np.argmax(np.bincount(group, weights=weights))]
    colors, times = np.unique(pixels, axis=0, return_counts=True)
    return "#{:02X}{:02X}{:02X}".format(*(int(v) for v in colors[np.argmax(times)]))


def set_icon_color(name: str, img):
    """Ghi nhớ màu của icon đang hiện cho một mục, để cột và vòng tròn cùng màu với icon đó."""
    color = dominant_color(img)
    if name and color:
        _ICON_COLORS[name.strip().lower()] = color


@functools.lru_cache(maxsize=4096)
def _official_color(clean: str) -> str | None:
    # Được gọi cho từng dòng ở mỗi khung hình hiệu ứng nên cần lưu đệm
    if clean in BRAND_COLORS:
        return BRAND_COLORS[clean]
    return next((color for pattern, color in _NAME_PATTERNS if pattern.search(clean)), None)


def mark_windows_program(name: str, exe_name: str, exe_path: str | None = None):
    """Ghi nhớ mục này là phần mềm hệ thống / lệnh của Windows (theo tên tệp hoặc nằm trong thư mục Windows)."""
    stem = os.path.splitext(exe_name.lower())[0]
    if stem in WINDOWS_APPS_WITH_OWN_COLOR:
        return
    windows_dir = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")) + os.sep
    if stem in WINDOWS_EXES or os.path.normcase(exe_path or "").startswith(windows_dir):
        _WINDOWS_NAMES.add(name.strip().lower())


def find_brand_color(name: str) -> str | None:
    """Mã màu Hex chủ đạo, hoặc None nếu chưa biết (mục không có icon riêng)."""
    clean = (name or "").strip().lower()
    if clean in _WINDOWS_NAMES:
        return WINDOWS_COLOR
    return _official_color(clean) or _ICON_COLORS.get(clean)


def get_brand_color(name: str, category: str | None = None) -> str:
    """Mã màu Hex chủ đạo của ứng dụng hoặc trang web."""
    return find_brand_color(name) or OTHER_COLOR


@functools.lru_cache(maxsize=1024)
def _luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def is_light_color(color: str) -> bool:
    """Màu sáng tới mức chữ đặt lên trên phải là chữ đen."""
    return _luminance(color) > 0.45


def visible_on(color: str, background: str) -> str:
    """Logo trắng trên nền trắng (hoặc đen trên nền đen) thì đổi sang bản màu ngược lại của logo."""
    bright, dark = sorted((_luminance(color), _luminance(background)), reverse=True)
    if (bright + 0.05) / (dark + 0.05) >= 1.4:
        return color
    return "#24292F" if _luminance(background) > 0.5 else "#FFFFFF"
