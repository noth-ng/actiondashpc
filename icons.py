"""Lấy biểu tượng của ứng dụng Windows và của trang web từ nhiều nguồn khác nhau."""
import ctypes
import functools
import glob
import ipaddress
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from ctypes import wintypes
from io import BytesIO

import win32gui
import win32ui
from PIL import Image, ImageDraw

MAX_DOWNLOAD_BYTES = 1_000_000
ICON_SIZE = 128  # Lưu ở cỡ lớn, chỉ thu nhỏ lúc hiển thị để hình luôn nét
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
# Tên máy nội bộ: không gửi ra dịch vụ bên ngoài
PRIVATE_SUFFIXES = (".local", ".lan", ".internal", ".home", ".localhost", ".test", ".arpa", ".ts.net")
SECOND_LEVEL_LABELS = {"com", "net", "org", "edu", "gov", "co", "ac"}


def fit_icon(img: Image.Image, size: int) -> Image.Image:
    """Đưa icon vào khung vuông, không méo; ảnh nhỏ hơn khung thì chỉ phóng khi cần hiển thị."""
    side = max(img.size)
    if img.width != img.height:
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        img = square
    return img.resize((size, size), Image.Resampling.LANCZOS, reducing_gap=3.0) if side != size else img


# --- Ứng dụng ---
def hicon_to_pil(hicon) -> Image.Image | None:
    info = win32gui.GetIconInfo(hicon)
    hbm_mask, hbm_color = info[3], info[4]
    try:
        if not hbm_color:
            return None
        bmp = win32ui.CreateBitmapFromHandle(hbm_color)
        bmp_info = bmp.GetInfo()
        w, h = bmp_info["bmWidth"], bmp_info["bmHeight"]
        img = Image.frombuffer("RGBA", (w, h), bmp.GetBitmapBits(True), "raw", "BGRA", 0, 1)
        if img.getextrema()[3] == (0, 0) and hbm_mask:
            mask_bits = win32ui.CreateBitmapFromHandle(hbm_mask).GetBitmapBits(True)
            mask = Image.frombuffer("1", (w, h), mask_bits, "raw", "1", 0, 1).convert("L")
            img.putalpha(mask.point(lambda p: 255 if p == 0 else 0))
        return img
    finally:
        for handle in (hbm_color, hbm_mask):
            if handle:
                win32gui.DeleteObject(handle)


def _icon_inside_exe(exe_path: str) -> Image.Image | None:
    # Bản 256px nếu có; ExtractIconEx chỉ trả về cỡ 32px nên để dự phòng
    handles, ids = (wintypes.HANDLE * 1)(), (wintypes.UINT * 1)()
    found = ctypes.windll.user32.PrivateExtractIconsW(exe_path, 0, 256, 256, handles, ids, 1, 0)
    if found not in (0, 0xFFFFFFFF, -1) and handles[0]:
        try:
            img = hicon_to_pil(handles[0])
            if img is not None:
                return img
        finally:
            win32gui.DestroyIcon(handles[0])
    large, small = win32gui.ExtractIconEx(exe_path, 0)
    try:
        handle = large[0] if large else (small[0] if small else None)
        return hicon_to_pil(handle) if handle else None
    finally:
        for h in large + small:
            win32gui.DestroyIcon(h)


def _icon_from_package(exe_path: str) -> Image.Image | None:
    """Ứng dụng kiểu Windows mới (Photos, Phone Link...): icon là tệp .png khai báo trong AppxManifest.xml."""
    folder = os.path.dirname(exe_path)
    for _ in range(4):
        manifest = os.path.join(folder, "AppxManifest.xml")
        if os.path.isfile(manifest):
            break
        folder = os.path.dirname(folder)
    else:
        return None

    apps = [el for el in ET.parse(manifest).iter() if el.tag.endswith("}Application")]
    exe_name = os.path.basename(exe_path).lower()
    apps.sort(key=lambda a: os.path.basename(a.get("Executable", "")).lower() != exe_name)
    for app in apps:
        for el in app.iter():
            logo = el.get("Square44x44Logo")
            if not logo:
                continue
            stem, ext = os.path.splitext(os.path.join(folder, logo))
            # Trong gói chỉ có các biến thể như PhotosAppList.targetsize-48_altform-unplated.png
            files = [f for f in glob.glob(f"{glob.escape(stem)}*{ext}") if "contrast" not in f.lower()]
            best, best_score = None, None
            for path in files:
                with Image.open(path) as img:
                    score = ("unplated" in path.lower(), min(img.width, 256))
                    if best_score is None or score > best_score:
                        best, best_score = img.convert("RGBA"), score
            if best is not None:
                return best
    return None


def _icon_file_beside_exe(exe_path: str) -> Image.Image | None:
    folder, stem = os.path.dirname(exe_path), os.path.splitext(os.path.basename(exe_path))[0]
    for name in (stem, "app", "icon"):
        path = os.path.join(folder, name + ".ico")
        if os.path.isfile(path):
            with Image.open(path) as img:  # Pillow tự chọn cỡ lớn nhất trong tệp .ico
                return img.convert("RGBA")
    return None


def extract_app_icon(exe_path: str | None) -> Image.Image | None:
    """Icon thật của ứng dụng, hoặc None nếu không nguồn nào có."""
    if not exe_path or not os.path.exists(exe_path):
        return None
    for source in (_icon_inside_exe, _icon_from_package, _icon_file_beside_exe):
        try:
            img = source(exe_path)
        except Exception:
            continue
        if img is not None:
            return img
    return None


class _SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HANDLE), ("iIcon", ctypes.c_int), ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260), ("szTypeName", wintypes.WCHAR * 80),
    ]


@functools.lru_cache(maxsize=1)
def generic_app_icon() -> Image.Image | None:
    """Icon chung mà Windows dùng cho tệp .exe không có icon riêng."""
    try:
        info = _SHFILEINFOW()
        # SHGFI_ICON | SHGFI_USEFILEATTRIBUTES: chỉ xét đuôi tệp, tệp không cần tồn tại
        ok = ctypes.windll.shell32.SHGetFileInfoW("app.exe", 0x80, ctypes.byref(info), ctypes.sizeof(info), 0x100 | 0x10)
        if not ok or not info.hIcon:
            return None
        try:
            return hicon_to_pil(info.hIcon)
        finally:
            win32gui.DestroyIcon(info.hIcon)
    except Exception:
        return None


# --- Trang web ---
@functools.lru_cache(maxsize=1)
def private_browsing_icon() -> Image.Image:
    """Chiếc mũ và cặp kính cho trang mở trong cửa sổ ẩn danh."""
    img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    white = "#F1F3F4"
    draw.ellipse((8, 8, 504, 504), fill="#5F6368")
    draw.polygon([(176, 212), (204, 120), (222, 110), (256, 122), (290, 110), (308, 120), (336, 212)], fill=white)
    draw.rounded_rectangle((100, 222, 412, 248), radius=13, fill=white)
    for x in (184, 328):
        draw.ellipse((x - 54, 276, x + 54, 384), outline=white, width=24)
    draw.arc((222, 304, 290, 360), 200, 340, fill=white, width=22)
    return img.resize((ICON_SIZE, ICON_SIZE), Image.Resampling.LANCZOS)


def is_public_host(host: str) -> bool:
    if "." not in host or host.endswith(PRIVATE_SUFFIXES):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return True


def _parent_host(host: str) -> str | None:
    """lop1.truong.edu.vn -> truong.edu.vn; trả về None nếu đã là tên miền gốc."""
    parts = host.split(".")
    keep = 3 if len(parts[-1]) == 2 and len(parts) >= 2 and parts[-2] in SECOND_LEVEL_LABELS else 2
    return ".".join(parts[1:]) if len(parts) > keep else None


def _download(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        return resp.read(MAX_DOWNLOAD_BYTES), resp.geturl()


def _download_image(url: str) -> Image.Image | None:
    try:
        img = Image.open(BytesIO(_download(url)[0])).convert("RGBA")
        return img if img.width >= 16 and img.height >= 16 else None
    except Exception:
        return None


def _icon_from_site(host: str) -> Image.Image | None:
    """Hỏi thẳng trang web: đọc thẻ <link rel="icon"> ở trang chủ rồi tới /favicon.ico."""
    urls = []
    try:
        raw, base = _download(f"https://{host}/")
        for tag in re.findall(r"<link\b[^>]*>", raw.decode("utf-8", "ignore"), re.I):
            rel = re.search(r"""\brel\s*=\s*["']?([^"'>]*)""", tag, re.I)
            href = re.search(r"""\bhref\s*=\s*["']?([^"'\s>]+)""", tag, re.I)
            if rel and href and "icon" in rel.group(1).lower() and "mask" not in rel.group(1).lower():
                urls.append(urllib.parse.urljoin(base, href.group(1)))
    except Exception:
        pass
    best = None
    for url in urls[:5] + [f"https://{host}/favicon.ico"]:
        target = urllib.parse.urlsplit(url)
        if target.scheme in ("http", "https") and is_public_host(target.hostname or ""):
            img = _download_image(url)
            if img is not None and (best is None or img.width > best.width):
                best = img
        if best is not None and best.width >= ICON_SIZE:
            break
    return best


def download_site_icon(host: str, ask_site: bool = False) -> Image.Image | None:
    """Lấy bản nét nhất. ask_site: cho phép hỏi thẳng trang nếu dịch vụ icon không có hoặc chỉ có bản mờ."""
    if not is_public_host(host):
        return None
    best = None
    for name in filter(None, (host, _parent_host(host))):
        quoted = urllib.parse.quote(name)
        for url in (
            f"https://www.google.com/s2/favicons?domain={quoted}&sz=128",
            f"https://icons.duckduckgo.com/ip3/{quoted}.ico",
        ):
            img = _download_image(url)
            if img is not None and (best is None or img.width > best.width):
                best = img
            if best is not None and best.width >= 64:
                return best
        if best is not None:
            break  # Đã có icon của chính trang này, không lấy của tên miền cha
    if ask_site:
        img = _icon_from_site(host)
        if img is not None and (best is None or img.width > best.width):
            best = img
    return best
