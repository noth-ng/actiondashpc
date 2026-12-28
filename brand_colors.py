import colorsys
import functools
import hashlib
import os
import re
import sys

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# Bảng màu chủ đạo (Hex) tối ưu độ tương phản trên nền tối của ActionDash PC
BRAND_COLORS: dict[str, str] = {
    # AI & Công cụ
    "gemini": "#2684FF",          # Xanh nước Gemini
    "google gemini": "#2684FF",
    "chatgpt": "#10A37F",         # Xanh ngọc OpenAI
    "claude": "#D97757",          # Cam đất Anthropic
    "deepseek": "#4D6BFE",        # Xanh dương DeepSeek
    "perplexity": "#20B8CD",      # Xanh cyan Perplexity
    "grok": "#E5E7EB",            # Trắng bạc Grok
    "copilot": "#2563EB",         # Xanh Copilot

    # Tìm kiếm & Dịch vụ Google
    "google": "#F8FAFC",          # Trắng Google
    "google chrome": "#4285F4",   # Xanh Chrome
    "google docs": "#4285F4",
    "google sheets": "#0F9D58",
    "google slides": "#F4B400",
    "google drive": "#34A853",
    "google meet": "#00897B",
    "google maps": "#34A853",
    "google dịch": "#4285F4",
    "gmail": "#EA4335",

    # Giải trí & Game
    "youtube": "#FF0033",         # Đỏ YouTube
    "youtube music": "#FF1744",
    "valorant": "#FF4655",        # Đỏ Valorant (kết hợp viền đen ở get_brand_border_color)
    "chess.com": "#81B64C",       # Xanh lá Chess.com
    "lichess": "#D4D4D8",
    "spotify": "#1DB954",         # Xanh lá Spotify
    "tiktok": "#FE2C55",          # Đỏ hồng TikTok
    "netflix": "#E50914",         # Đỏ Netflix
    "twitch": "#9146FF",          # Tím Twitch
    "soundcloud": "#FF5500",
    "league of legends": "#C89B3C",
    "counter-strike 2": "#DE9B35",
    "cities: skylines": "#38BDF8",
    "vlc media player": "#FF8800",

    # Mạng xã hội & Liên lạc
    "facebook": "#1877F2",        # Xanh dương Facebook
    "messenger": "#0099FF",       # Xanh Messenger
    "zalo": "#0068FF",            # Xanh Zalo
    "discord": "#5865F2",         # Xanh tím Discord
    "telegram": "#26A5E4",
    "reddit": "#FF4500",
    "x": "#E2E8F0",
    "instagram": "#E1306C",
    "threads": "#F1F5F9",
    "linkedin": "#0A66C2",
    "pinterest": "#E60023",

    # Lập trình & Công cụ
    "visual studio code": "#007ACC",
    "visual studio": "#68217A",
    "pycharm": "#21D789",
    "intellij idea": "#FE315D",
    "github": "#E6EDF3",
    "gitlab": "#FC6D26",
    "stack overflow": "#F48024",
    "leetcode": "#FFA116",
    "luyện code": "#22C55E",
    "codeforces": "#3B82F6",
    "hackerrank": "#00EA64",
    "windows terminal": "#38BDF8",
    "powershell": "#2563EB",
    "command prompt": "#94A3B8",
    "notepad++": "#90E59A",

    # Trình duyệt & Hệ thống
    "microsoft edge": "#0078D7",
    "cốc cốc": "#4CAF50",
    "brave browser": "#FB542B",
    "brave": "#FB542B",
    "mozilla firefox": "#FF7139",
    "opera": "#FF1B2D",
    "opera gx": "#FA1E4E",
    "vivaldi": "#EF3939",
    "arc browser": "#60A5FA",
    "file explorer": "#F59E0B",
    "tab mới": "#64748B",

    # Văn phòng, Đồ họa, Mua sắm & Tin tức
    "microsoft word": "#2B579A",
    "microsoft excel": "#217346",
    "microsoft powerpoint": "#D24726",
    "onenote": "#80397B",
    "notion": "#F1F5F9",
    "figma": "#A259FF",
    "canva": "#00C4CC",
    "adobe photoshop": "#31A8FF",
    "capcut": "#F8FAFC",
    "obs studio": "#94A3B8",
    "outlook": "#0078D4",
    "zoom": "#2D8CFF",
    "trello": "#0079BF",
    "shopee": "#EE4D2D",
    "lazada": "#3B5BDB",
    "tiki": "#1A94FF",
    "wikipedia": "#E2E8F0",
    "vnexpress": "#B91C1C",
    "dân trí": "#16A34A",
    "tuổi trẻ": "#DC2626",
    "thanh niên": "#0284C7",
    "tinh tế": "#2563EB",
    "voz": "#3B82F6",
}

# Viền màu phụ cho các thương hiệu có cặp màu đặc trưng (như Valorant đỏ/đen)
BRAND_BORDER_COLORS: dict[str, str] = {
    "valorant": "#0F1923",
}

# Sắp xếp khóa dài trước để tránh khớp nhầm (vd: "youtube music" trước "youtube")
_SORTED_BRAND_KEYS = sorted(BRAND_COLORS.keys(), key=len, reverse=True)
_EXTRACTED_ICON_CACHE: dict[str, str | None] = {}


def _get_default_favicons_dir() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "favicons")


def _extract_color_from_favicon(name: str, favicons_dir: str) -> str | None:
    if not HAS_PIL or not favicons_dir or not os.path.isdir(favicons_dir):
        return None
    slug = re.sub(r"[^a-z0-9.-]+", "_", name.lower()).strip("_")
    if slug in _EXTRACTED_ICON_CACHE:
        return _EXTRACTED_ICON_CACHE[slug]

    candidates = [
        os.path.join(favicons_dir, f"{slug}.png"),
        os.path.join(favicons_dir, f"{slug}.ico"),
        os.path.join(favicons_dir, f"{slug.replace(' ', '')}.png"),
    ]
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with Image.open(path) as img:
                rgba = img.convert("RGBA").resize((24, 24))
                best_rgb = None
                best_score = -1.0
                for r, g, b, a in rgba.getdata():
                    if a < 140:
                        continue
                    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
                    # Ưu tiên điểm ảnh có độ bão hòa cao, không quá tối
                    if l < 0.18:
                        continue
                    score = s * (1.0 - abs(l - 0.55))
                    if score > best_score:
                        best_score = score
                        best_rgb = (r, g, b)
                if best_rgb and best_score > 0.15:
                    hex_col = "#{:02X}{:02X}{:02X}".format(*best_rgb)
                    _EXTRACTED_ICON_CACHE[slug] = hex_col
                    return hex_col
        except Exception:
            continue

    _EXTRACTED_ICON_CACHE[slug] = None
    return None


def _fallback_color(name: str) -> str:
    digest = hashlib.md5(name.lower().encode("utf-8")).hexdigest()
    hue = (int(digest[:6], 16) % 360) / 360.0
    r, g, b = colorsys.hls_to_rgb(hue, 0.58, 0.72)
    return "#{:02X}{:02X}{:02X}".format(int(r * 255), int(g * 255), int(b * 255))


def get_brand_color(name: str, category: str | None = None, favicons_dir: str | None = None) -> str:
    """Trả về mã màu Hex chủ đạo của ứng dụng hoặc trang web."""
    return _get_brand_color_cached((name or "").strip().lower(), favicons_dir)


@functools.lru_cache(maxsize=4096)
def _get_brand_color_cached(clean: str, favicons_dir: str | None) -> str:
    # Hàm này được gọi cho từng dòng danh sách / lát biểu đồ ở MỖI khung hình hiệu ứng
    # (~60 lần/giây) -> lưu đệm để khỏi dò ~100 từ khóa và kiểm tra ổ đĩa lặp lại.
    if not clean:
        return "#3B82F6"

    if clean in BRAND_COLORS:
        return BRAND_COLORS[clean]

    for key in _SORTED_BRAND_KEYS:
        if len(key) >= 4 and key in clean:
            return BRAND_COLORS[key]

    icon_dir = favicons_dir or _get_default_favicons_dir()
    icon_color = _extract_color_from_favicon(clean, icon_dir)
    if icon_color:
        return icon_color

    return _fallback_color(clean)


def get_brand_border_color(name: str, default_bg: str = "#1e222b") -> str:
    """Trả về màu viền phụ nếu ứng dụng có cặp màu riêng (vd: Valorant đỏ/đen)."""
    clean = (name or "").strip().lower()
    return BRAND_BORDER_COLORS.get(clean, default_bg)