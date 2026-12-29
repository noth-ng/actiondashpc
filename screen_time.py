import ctypes
from ctypes import HRESULT, POINTER, c_int
from ctypes.wintypes import HWND
from datetime import datetime
import functools
import os
import re
import threading
import time

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown
from comtypes.automation import VARIANT
import psutil
import win32gui
import win32process

from usage_log import PRIVATE_SITE_NAME, PRIVATE_SITE_SUFFIX

try:
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
    HAS_PYCAW = True
except ImportError:
    HAS_PYCAW = False


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


PROTECTED_EXES = {
    "explorer.exe",
    "actiondashpc.exe",
    "python.exe",
    "pythonw.exe",
    "taskmgr.exe",
    "csrss.exe",
    "dwm.exe",
    "winlogon.exe",
    "lsass.exe",
    "services.exe",
    "svchost.exe",
    "system",
}

CLSID_CUIAutomation = GUID("{ff48dba4-60ef-4201-aa87-54103eef594e}")
IID_IUIAutomation = GUID("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}")
UIA_ControlTypePropertyId = 30003
UIA_NamePropertyId = 30005
UIA_AutomationIdPropertyId = 30011
UIA_ClassNamePropertyId = 30012
UIA_ValueValuePropertyId = 30045
UIA_LegacyIAccessibleValuePropertyId = 30093
UIA_EditControlTypeId = 50004
TreeScope_Children = 2
TreeScope_Descendants = 4
UIA_IsEnabledPropertyId = 30010


class IUIAutomationCondition(IUnknown):
    _iid_ = GUID("{352ffba8-0973-437c-a61f-f64cafd81df9}")
    _methods_ = []


class IUIAutomationElement(IUnknown):
    _iid_ = GUID("{d22108aa-8835-4d0e-91be-892b5656557d}")


class IUIAutomationElementArray(IUnknown):
    _iid_ = GUID("{14314595-b4bc-4055-95f2-58f242c98555}")
    _methods_ = [
        COMMETHOD([], HRESULT, "get_Length", (["out", "retval"], POINTER(c_int), "length")),
        COMMETHOD(
            [],
            HRESULT,
            "GetElement",
            (["in"], c_int, "index"),
            (["out", "retval"], POINTER(POINTER(IUIAutomationElement)), "element"),
        ),
    ]


IUIAutomationElement._methods_ = [
    COMMETHOD([], HRESULT, "SetFocus"),
    COMMETHOD([], HRESULT, "GetRuntimeId"),
    COMMETHOD(
        [],
        HRESULT,
        "FindFirst",
        (["in"], c_int, "scope"),
        (["in"], POINTER(IUIAutomationCondition), "condition"),
        (["out", "retval"], POINTER(POINTER(IUIAutomationElement)), "found"),
    ),
    COMMETHOD(
        [],
        HRESULT,
        "FindAll",
        (["in"], c_int, "scope"),
        (["in"], POINTER(IUIAutomationCondition), "condition"),
        (["out", "retval"], POINTER(POINTER(IUIAutomationElementArray)), "found"),
    ),
    COMMETHOD([], HRESULT, "FindFirstBuildCache"),
    COMMETHOD([], HRESULT, "FindAllBuildCache"),
    COMMETHOD([], HRESULT, "BuildUpdatedCache"),
    COMMETHOD(
        [],
        HRESULT,
        "GetCurrentPropertyValue",
        (["in"], c_int, "propertyId"),
        (["out", "retval"], POINTER(VARIANT), "retVal"),
    ),
]


class IUIAutomation(IUnknown):
    _iid_ = IID_IUIAutomation
    _methods_ = [
        COMMETHOD([], HRESULT, "CompareElements"),
        COMMETHOD([], HRESULT, "CompareRuntimeIds"),
        COMMETHOD([], HRESULT, "GetRootElement"),
        COMMETHOD(
            [],
            HRESULT,
            "ElementFromHandle",
            (["in"], HWND, "hwnd"),
            (["out", "retval"], POINTER(POINTER(IUIAutomationElement)), "element"),
        ),
        COMMETHOD([], HRESULT, "ElementFromPoint"),
        COMMETHOD([], HRESULT, "GetFocusedElement"),
        COMMETHOD([], HRESULT, "GetRootElementBuildCache"),
        COMMETHOD([], HRESULT, "ElementFromHandleBuildCache"),
        COMMETHOD([], HRESULT, "ElementFromPointBuildCache"),
        COMMETHOD([], HRESULT, "GetFocusedElementBuildCache"),
        COMMETHOD([], HRESULT, "CreateTreeWalker"),
        COMMETHOD([], HRESULT, "get_ControlViewWalker"),
        COMMETHOD([], HRESULT, "get_ContentViewWalker"),
        COMMETHOD([], HRESULT, "get_RawViewWalker"),
        COMMETHOD([], HRESULT, "get_RawViewCondition"),
        COMMETHOD([], HRESULT, "get_ControlViewCondition"),
        COMMETHOD([], HRESULT, "get_ContentViewCondition"),
        COMMETHOD([], HRESULT, "CreateCacheRequest"),
        COMMETHOD([], HRESULT, "CreateTrueCondition"),
        COMMETHOD([], HRESULT, "CreateFalseCondition"),
        COMMETHOD(
            [],
            HRESULT,
            "CreatePropertyCondition",
            (["in"], c_int, "propertyId"),
            (["in"], VARIANT, "value"),
            (["out", "retval"], POINTER(POINTER(IUIAutomationCondition)), "newCondition"),
        ),
        COMMETHOD([], HRESULT, "CreatePropertyConditionEx"),
        COMMETHOD(
            [],
            HRESULT,
            "CreateAndCondition",
            (["in"], POINTER(IUIAutomationCondition), "condition1"),
            (["in"], POINTER(IUIAutomationCondition), "condition2"),
            (["out", "retval"], POINTER(POINTER(IUIAutomationCondition)), "newCondition"),
        ),
        COMMETHOD([], HRESULT, "CreateAndConditionFromArray"),
        COMMETHOD([], HRESULT, "CreateAndConditionFromNativeArray"),
        COMMETHOD(
            [],
            HRESULT,
            "CreateOrCondition",
            (["in"], POINTER(IUIAutomationCondition), "condition1"),
            (["in"], POINTER(IUIAutomationCondition), "condition2"),
            (["out", "retval"], POINTER(POINTER(IUIAutomationCondition)), "newCondition"),
        ),
    ]


_tls = threading.local()
GOOGLE_EDITOR_RE = re.compile(
    r"^(?:https?://)?docs\.google\.com/(?:a/[^/]+/)?(spreadsheets|presentation)(?:[/?#]|$)", re.IGNORECASE
)
URL_HOST_RE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$", re.IGNORECASE)
EMBEDDED_DOMAIN_RE = re.compile(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)


def _make_str_cond(uia, prop_id: int, text_val: str):
    v = VARIANT()
    v.value = text_val
    return uia.CreatePropertyCondition(prop_id, v)


def _get_uia_client():
    if getattr(_tls, "uia_failed", False):
        return None
    uia = getattr(_tls, "uia", None)
    if uia is not None:
        return uia
    try:
        uia = comtypes.CoCreateInstance(CLSID_CUIAutomation, interface=IUIAutomation)
        v_edit = VARIANT()
        v_edit.value = UIA_EditControlTypeId
        edit_cond = uia.CreatePropertyCondition(UIA_ControlTypePropertyId, v_edit)

        c1 = _make_str_cond(uia, UIA_ClassNamePropertyId, "OmniboxViewViews")
        c2 = _make_str_cond(uia, UIA_NamePropertyId, "Address and search bar")
        c3 = _make_str_cond(uia, UIA_NamePropertyId, "Thanh địa chỉ và tìm kiếm")
        c4 = _make_str_cond(uia, UIA_AutomationIdPropertyId, "addressEditBox")
        c5 = _make_str_cond(uia, UIA_AutomationIdPropertyId, "urlbar-input")
        or_addr = uia.CreateOrCondition(
            uia.CreateOrCondition(c1, uia.CreateOrCondition(c2, c3)),
            uia.CreateOrCondition(c4, c5),
        )
        fast_cond = uia.CreateAndCondition(edit_cond, or_addr)

        _tls.uia = uia
        _tls.edit_cond = edit_cond
        _tls.fast_cond = fast_cond
        return uia
    except Exception:
        _tls.uia_failed = True
        return None


def _looks_like_browser_url(text: str) -> bool:
    if not text:
        return False
    s = text.strip()
    if not s or " " in s:
        return False
    low = s.lower()
    if low.startswith(("http://", "https://", "chrome://", "edge://", "brave://", "opera://", "about:", "file://")):
        return True
    host = re.split(r"[/?#:]", low, maxsplit=1)[0]
    return bool(URL_HOST_RE.match(host))


def _read_element_url(el) -> str | None:
    if not el:
        return None
    for prop_id in (UIA_ValueValuePropertyId, UIA_LegacyIAccessibleValuePropertyId):
        try:
            raw_val = el.GetCurrentPropertyValue(prop_id)
            val = raw_val.value if hasattr(raw_val, "value") else raw_val
            if isinstance(val, str) and _looks_like_browser_url(val):
                return val.strip()
        except Exception:
            continue
    return None


# Trình duyệt tự gắn dấu này vào CUỐI tên khung cửa sổ, sau tên trình duyệt, nên tiêu đề trang web không giả được
PRIVATE_WINDOW_RE = re.compile(r"[(\[](?:incognito|inprivate|private|ẩn danh|riêng tư)[^()\[\]]*[)\]]\s*$", re.IGNORECASE)
PRIVATE_TITLE_RE = re.compile(
    r"\[InPrivate\]\s*[-–—]\s*Microsoft.{0,2}Edge\s*$"
    r"|(?:Firefox Private Browsing|Private Browsing|Duyệt web riêng tư)\)?\s*$",
    re.IGNORECASE,
)


def strip_private_suffix(site_name: str) -> str:
    """Tên thật của trang đang mở ẩn danh; chỉ dùng trong RAM để xét giới hạn và Focus Mode."""
    return site_name.strip().removesuffix(PRIVATE_SITE_SUFFIX)


def is_private_window(hwnd: int, raw_title: str) -> bool:
    """Cửa sổ đang ở chế độ ẩn danh / InPrivate / riêng tư?"""
    if PRIVATE_TITLE_RE.search(raw_title):
        return True
    uia = _get_uia_client()
    if uia is None:
        return False
    try:
        enabled = VARIANT()
        enabled.value = True
        cond = uia.CreatePropertyCondition(UIA_IsEnabledPropertyId, enabled)
        children = uia.ElementFromHandle(hwnd).FindAll(TreeScope_Children, cond)
        for idx in range(min(children.get_Length(), 8)):
            raw = children.GetElement(idx).GetCurrentPropertyValue(UIA_NamePropertyId)
            name = raw.value if hasattr(raw, "value") else raw
            if isinstance(name, str) and PRIVATE_WINDOW_RE.search(name):
                return True
    except Exception:
        pass
    return False


def get_browser_url(hwnd: int) -> str | None:
    """Đọc địa chỉ URL trực tiếp từ thanh địa chỉ của trình duyệt đang mở."""
    uia = _get_uia_client()
    if uia is None:
        return None
    try:
        res = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(hwnd, 0x003D, 0, -4, 0x0002, 50, ctypes.byref(res))

        root_el = uia.ElementFromHandle(hwnd)
        if not root_el:
            return None

        addr_el = root_el.FindFirst(TreeScope_Descendants, _tls.fast_cond)
        direct_url = _read_element_url(addr_el)
        if direct_url:
            return direct_url

        edits = root_el.FindAll(TreeScope_Descendants, _tls.edit_cond)
        if not edits:
            return None
        count = edits.get_Length()
        for idx in range(min(count, 8)):
            el = edits.GetElement(idx)
            url = _read_element_url(el)
            if url:
                return url
    except Exception:
        return None
    return None


IGNORED_EXES = {
    "actiondashpc.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "searchapp.exe",
    "startmenuexperiencehost.exe",
    "lockapp.exe",
    "screenclippinghost.exe",
    "applicationframehost.exe",
    "taskmgr.exe",
    "idle",
    "system",
}

BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "coccoc.exe",
    "firefox.exe",
    "opera.exe",
    "opera_gx.exe",
    "vivaldi.exe",
    "arc.exe",
    "browser.exe",
    "chromium.exe",
}

APP_CATALOG = {
    "chrome.exe": ("Google Chrome", "Trình duyệt"),
    "msedge.exe": ("Microsoft Edge", "Trình duyệt"),
    "brave.exe": ("Brave Browser", "Trình duyệt"),
    "coccoc.exe": ("Cốc Cốc", "Trình duyệt"),
    "firefox.exe": ("Mozilla Firefox", "Trình duyệt"),
    "opera.exe": ("Opera", "Trình duyệt"),
    "opera_gx.exe": ("Opera GX", "Trình duyệt"),
    "vivaldi.exe": ("Vivaldi", "Trình duyệt"),
    "arc.exe": ("Arc Browser", "Trình duyệt"),
    "code.exe": ("Visual Studio Code", "Lập trình"),
    "devenv.exe": ("Visual Studio", "Lập trình"),
    "pycharm64.exe": ("PyCharm", "Lập trình"),
    "idea64.exe": ("IntelliJ IDEA", "Lập trình"),
    "windowsterminal.exe": ("Windows Terminal", "Lập trình"),
    "cmd.exe": ("Command Prompt", "Lập trình"),
    "powershell.exe": ("PowerShell", "Lập trình"),
    "winword.exe": ("Microsoft Word", "Văn phòng"),
    "excel.exe": ("Microsoft Excel", "Văn phòng"),
    "powerpnt.exe": ("PowerPoint", "Văn phòng"),
    "onenote.exe": ("OneNote", "Văn phòng"),
    "notepad.exe": ("Notepad", "Văn phòng"),
    "notepad++.exe": ("Notepad++", "Lập trình"),
    "zalo.exe": ("Zalo", "Liên lạc"),
    "discord.exe": ("Discord", "Liên lạc"),
    "telegram.exe": ("Telegram", "Liên lạc"),
    "messenger.exe": ("Messenger", "Liên lạc"),
    "spotify.exe": ("Spotify", "Giải trí"),
    "vlc.exe": ("VLC Media Player", "Giải trí"),
    "photoshop.exe": ("Adobe Photoshop", "Đồ họa"),
    "capcut.exe": ("CapCut", "Đồ họa"),
    "obs64.exe": ("OBS Studio", "Đồ họa"),
    "explorer.exe": ("File Explorer", "Hệ thống"),
    "valorant-win64-shipping.exe": ("VALORANT", "Trò chơi"),
    "league of legends.exe": ("League of Legends", "Trò chơi"),
    "cs2.exe": ("Counter-Strike 2", "Trò chơi"),
    "cities.exe": ("Cities: Skylines", "Trò chơi"),
}

DOMAIN_BRAND_CATALOG = {
    "music.youtube.com": ("YouTube Music", "Giải trí"),
    "youtube.com": ("YouTube", "Giải trí"),
    "youtu.be": ("YouTube", "Giải trí"),
    "facebook.com": ("Facebook", "Mạng xã hội"),
    "fb.com": ("Facebook", "Mạng xã hội"),
    "messenger.com": ("Messenger", "Liên lạc"),
    "gemini.google.com": ("Gemini", "AI & Công cụ"),
    "chatgpt.com": ("ChatGPT", "AI & Công cụ"),
    "chat.openai.com": ("ChatGPT", "AI & Công cụ"),
    "openai.com": ("ChatGPT", "AI & Công cụ"),
    "claude.ai": ("Claude", "AI & Công cụ"),
    "perplexity.ai": ("Perplexity", "AI & Công cụ"),
    "chat.deepseek.com": ("DeepSeek", "AI & Công cụ"),
    "deepseek.com": ("DeepSeek", "AI & Công cụ"),
    "grok.com": ("Grok", "AI & Công cụ"),
    "copilot.microsoft.com": ("Copilot", "AI & Công cụ"),
    "github.com": ("GitHub", "Lập trình"),
    "gitlab.com": ("GitLab", "Lập trình"),
    "stackoverflow.com": ("Stack Overflow", "Lập trình"),
    "leetcode.com": ("LeetCode", "Lập trình"),
    "luyencode.net": ("Luyện Code", "Lập trình"),
    "codeforces.com": ("Codeforces", "Lập trình"),
    "hackerrank.com": ("HackerRank", "Lập trình"),
    "w3schools.com": ("W3Schools", "Lập trình"),
    "geeksforgeeks.org": ("GeeksforGeeks", "Lập trình"),
    "docs.google.com": ("Google Docs", "Làm việc"),
    "sheets.google.com": ("Google Sheets", "Làm việc"),
    "slides.google.com": ("Google Slides", "Làm việc"),
    "drive.google.com": ("Google Drive", "Làm việc"),
    "meet.google.com": ("Google Meet", "Làm việc"),
    "mail.google.com": ("Gmail", "Email"),
    "translate.google.com": ("Google Dịch", "Học tập"),
    "maps.google.com": ("Google Maps", "Tra cứu"),
    "google.com": ("Google", "Tra cứu"),
    "google.com.vn": ("Google", "Tra cứu"),
    "outlook.live.com": ("Outlook", "Email"),
    "outlook.office.com": ("Outlook", "Email"),
    "notion.so": ("Notion", "Làm việc"),
    "figma.com": ("Figma", "Đồ họa"),
    "canva.com": ("Canva", "Đồ họa"),
    "trello.com": ("Trello", "Làm việc"),
    "zoom.us": ("Zoom", "Làm việc"),
    "tiktok.com": ("TikTok", "Giải trí"),
    "netflix.com": ("Netflix", "Giải trí"),
    "twitch.tv": ("Twitch", "Giải trí"),
    "open.spotify.com": ("Spotify", "Giải trí"),
    "spotify.com": ("Spotify", "Giải trí"),
    "soundcloud.com": ("SoundCloud", "Giải trí"),
    "reddit.com": ("Reddit", "Mạng xã hội"),
    "x.com": ("X", "Mạng xã hội"),
    "twitter.com": ("X", "Mạng xã hội"),
    "instagram.com": ("Instagram", "Mạng xã hội"),
    "threads.net": ("Threads", "Mạng xã hội"),
    "linkedin.com": ("LinkedIn", "Mạng xã hội"),
    "pinterest.com": ("Pinterest", "Mạng xã hội"),
    "chat.zalo.me": ("Zalo", "Liên lạc"),
    "zalo.me": ("Zalo", "Liên lạc"),
    "web.telegram.org": ("Telegram", "Liên lạc"),
    "telegram.org": ("Telegram", "Liên lạc"),
    "discord.com": ("Discord", "Liên lạc"),
    "shopee.vn": ("Shopee", "Mua sắm"),
    "lazada.vn": ("Lazada", "Mua sắm"),
    "tiki.vn": ("Tiki", "Mua sắm"),
    "wikipedia.org": ("Wikipedia", "Học tập"),
    "coursera.org": ("Coursera", "Học tập"),
    "udemy.com": ("Udemy", "Học tập"),
    "vnexpress.net": ("VNExpress", "Tin tức"),
    "dantri.com.vn": ("Dân Trí", "Tin tức"),
    "tuoitre.vn": ("Tuổi Trẻ", "Tin tức"),
    "thanhnien.vn": ("Thanh Niên", "Tin tức"),
    "kenh14.vn": ("Kenh14", "Tin tức"),
    "genk.vn": ("GenK", "Tin tức"),
    "tinhte.vn": ("Tinh Tế", "Công nghệ"),
    "voz.vn": ("VOZ", "Diễn đàn"),
    "chess.com": ("Chess.com", "Giải trí"),
    "lichess.org": ("Lichess", "Giải trí"),
}

WEB_SITE_RULES = [
    (["youtube music"], "YouTube Music", "Giải trí"),
    (["youtube"], "YouTube", "Giải trí"),
    (["facebook"], "Facebook", "Mạng xã hội"),
    (["messenger"], "Messenger", "Liên lạc"),
    (["google gemini", "gemini"], "Gemini", "AI & Công cụ"),
    (["chatgpt", "openai"], "ChatGPT", "AI & Công cụ"),
    (["claude"], "Claude", "AI & Công cụ"),
    (["deepseek"], "DeepSeek", "AI & Công cụ"),
    (["perplexity"], "Perplexity", "AI & Công cụ"),
    (["github"], "GitHub", "Lập trình"),
    (["gitlab"], "GitLab", "Lập trình"),
    (["stack overflow", "stackoverflow"], "Stack Overflow", "Lập trình"),
    (["leetcode"], "LeetCode", "Lập trình"),
    (["luyện code", "luyencode"], "Luyện Code", "Lập trình"),
    (["google docs", "google tài liệu"], "Google Docs", "Làm việc"),
    (["google sheets", "google trang tính"], "Google Sheets", "Làm việc"),
    (["google slides", "google trang trình bày"], "Google Slides", "Làm việc"),
    (["google drive"], "Google Drive", "Làm việc"),
    (["google meet"], "Google Meet", "Làm việc"),
    (["gmail", "hộp thư đến"], "Gmail", "Email"),
    (["outlook"], "Outlook", "Email"),
    (["notion"], "Notion", "Làm việc"),
    (["figma"], "Figma", "Đồ họa"),
    (["canva"], "Canva", "Đồ họa"),
    (["tiktok"], "TikTok", "Giải trí"),
    (["netflix"], "Netflix", "Giải trí"),
    (["twitch"], "Twitch", "Giải trí"),
    (["spotify"], "Spotify", "Giải trí"),
    (["reddit"], "Reddit", "Mạng xã hội"),
    (["twitter", " / x"], "X", "Mạng xã hội"),
    (["instagram"], "Instagram", "Mạng xã hội"),
    (["threads"], "Threads", "Mạng xã hội"),
    (["zalo web", "zalo pc", "zalo"], "Zalo", "Liên lạc"),
    (["shopee"], "Shopee", "Mua sắm"),
    (["lazada"], "Lazada", "Mua sắm"),
    (["tiki"], "Tiki", "Mua sắm"),
    (["wikipedia"], "Wikipedia", "Học tập"),
    (["google dịch", "google translate"], "Google Dịch", "Học tập"),
    (["google tìm kiếm", "google search"], "Google", "Tra cứu"),
    (["vnexpress"], "VNExpress", "Tin tức"),
    (["dân trí", "dantri"], "Dân Trí", "Tin tức"),
    (["tuổi trẻ", "tuoitre"], "Tuổi Trẻ", "Tin tức"),
    (["thanh niên", "thanhnien"], "Thanh Niên", "Tin tức"),
    (["tinh tế", "tinhte"], "Tinh Tế", "Công nghệ"),
]

BROWSER_SUFFIX_RE = re.compile(
    r"\s*[-–—]\s*(?:[^-–—]+\s*[-–—]\s*)?"
    r"(?:Google Chrome|Microsoft\s*Edge|Brave|Mozilla Firefox|Cốc Cốc|Opera(?:\s*GX)?|Vivaldi|Arc)\s*$",
    re.IGNORECASE,
)
UNREAD_BADGE_RE = re.compile(r"^\(\d+\+?\)\s*")


def _extract_host_from_url(url: str) -> str | None:
    if not url:
        return None
    s = url.strip().lower()
    if s.startswith(("chrome://", "edge://", "brave://", "opera://", "about:", "file://")):
        return "__internal__"
    s = re.sub(r"^[a-z]+://", "", s)
    host = re.split(r"[/?#:]", s, maxsplit=1)[0].strip(".")
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    if host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return "__internal__"
    return host if "." in host else None


def _host_to_brand(host: str) -> tuple[str, str]:
    if host in DOMAIN_BRAND_CATALOG:
        return DOMAIN_BRAND_CATALOG[host]

    parts = host.split(".")
    for i in range(1, len(parts) - 1):
        suffix = ".".join(parts[i:])
        if suffix in DOMAIN_BRAND_CATALOG:
            return DOMAIN_BRAND_CATALOG[suffix]

    if len(parts) >= 3 and parts[-2] in {"com", "net", "org", "edu", "gov", "co", "ac"}:
        core = parts[-3]
    elif len(parts) >= 2:
        core = parts[-2]
    else:
        core = parts[0]

    brand = core[:1].upper() + core[1:] if core else host
    return brand, "Trang web"


@functools.lru_cache(maxsize=4096)
def canonicalize_website(raw_title: str, url: str | None = None) -> tuple[str, str]:
    # Hàm thuần (cùng đầu vào -> cùng kết quả) nhưng chạy nhiều regex và được gọi mỗi giây
    # (kiểm tra giới hạn) và mỗi 5 giây cho mọi tab (vẽ danh sách) -> lưu đệm kết quả.
    if url:
        host = _extract_host_from_url(url)
        if host == "__internal__":
            return "Tab mới", "Trình duyệt"
        # Sheets và Slides dùng chung tên miền docs.google.com với Docs, chỉ khác đường dẫn
        editor = GOOGLE_EDITOR_RE.match(url.strip())
        if editor:
            is_sheet = editor.group(1).lower() == "spreadsheets"
            return DOMAIN_BRAND_CATALOG["sheets.google.com" if is_sheet else "slides.google.com"]
        if host:
            return _host_to_brand(host)

    if not raw_title:
        return "Tab mới", "Trình duyệt"

    title = UNREAD_BADGE_RE.sub("", raw_title.strip())
    stripped = BROWSER_SUFFIX_RE.sub("", title).strip()
    if not stripped or stripped.lower() in {
        "google chrome",
        "microsoft edge",
        "brave",
        "cốc cốc",
        "mozilla firefox",
        "new tab",
        "tab mới",
        "new incognito tab",
        "tab ẩn danh mới",
        "new inprivate tab",
        "about:blank",
    }:
        return "Tab mới", "Trình duyệt"

    low = stripped.lower()

    for m in EMBEDDED_DOMAIN_RE.finditer(low):
        cand_host = m.group(1)
        for prefix in ("www.", "m.", "mobile."):
            if cand_host.startswith(prefix):
                cand_host = cand_host[len(prefix):]
        if cand_host in DOMAIN_BRAND_CATALOG:
            return DOMAIN_BRAND_CATALOG[cand_host]
        parts = cand_host.split(".")
        for i in range(1, len(parts) - 1):
            suffix = ".".join(parts[i:])
            if suffix in DOMAIN_BRAND_CATALOG:
                return DOMAIN_BRAND_CATALOG[suffix]

    for keywords, canonical, sub_cat in WEB_SITE_RULES:
        for kw in keywords:
            if kw in low:
                return canonical, sub_cat

    parts = [p.strip() for p in re.split(r"\s[-–—|]\s", stripped) if p.strip()]
    if len(parts) >= 2 and 2 <= len(parts[-1]) <= 28:
        return _shorten_label(parts[-1], 32), "Trang web"

    return _shorten_label(stripped, 36), "Trang web"


def get_idle_seconds() -> float:
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        millis = (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF
        return millis / 1000.0
    return 0.0


def is_system_audio_playing() -> bool:
    if not HAS_PYCAW:
        return False
    try:
        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            if session.State == 1:
                try:
                    meter = session._ctl.QueryInterface(IAudioMeterInformation)
                    if meter.GetPeakValue() > 0.0002:
                        return True
                except Exception:
                    return True
    except Exception:
        pass
    return False


def _shorten_label(text: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" -–—|")
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def parse_window_detail(
    exe_name: str, app_name: str, raw_title: str, browser_url: str | None = None
) -> tuple[str | None, str | None]:
    exe_low = exe_name.lower()

    if exe_low in BROWSER_EXES:
        return canonicalize_website(raw_title, url=browser_url)

    if not raw_title:
        return None, None
    title = UNREAD_BADGE_RE.sub("", raw_title.strip())
    if not title:
        return None, None

    if exe_low in {"code.exe", "pycharm64.exe", "devenv.exe", "idea64.exe"}:
        parts = [p.strip() for p in title.split(" - ") if p.strip()]
        if len(parts) >= 3:
            return _shorten_label(parts[-2], 36), "Dự án"
        if len(parts) == 2:
            return _shorten_label(parts[0], 36), "Tệp mã nguồn"

    if exe_low in {"winword.exe", "excel.exe", "powerpnt.exe"}:
        parts = [p.strip() for p in title.split(" - ") if p.strip()]
        if len(parts) >= 2:
            return _shorten_label(parts[0], 38), "Tài liệu"

    if exe_low == "discord.exe":
        parts = [p.strip() for p in title.split(" - ") if p.strip()]
        if len(parts) >= 3:
            return _shorten_label(parts[-2], 36), "Kênh / Máy chủ"
        if len(parts) == 2:
            return _shorten_label(parts[0], 36), "Tin nhắn"

    if exe_low == "explorer.exe":
        clean_dir = re.sub(r"\s*[-–—]\s*File Explorer\s*$", "", title, flags=re.IGNORECASE).strip()
        if clean_dir and clean_dir.lower() != "file explorer":
            return _shorten_label(clean_dir, 36), "Thư mục"

    return None, None


class ScreenTimeTracker:
    BROWSER_CACHE_SEC = 4.0  # Tab không đổi tiêu đề thì chỉ đọc lại địa chỉ sau chừng này giây
    AUDIO_CACHE_SEC = 5.0

    def __init__(
        self,
        db,
        on_limit_exceeded=None,
        idle_threshold: int = 60,
        focus_manager=None,
        startup_delay: float = 0.0,
    ):
        self.db = db
        self.on_limit_exceeded = on_limit_exceeded
        self.idle_threshold = idle_threshold
        self.focus_manager = focus_manager
        self.startup_delay = max(0.0, float(startup_delay))
        self.running = False
        self.current_app = "Đang khởi tạo..."
        self._thread = None
        self._last_alert_ts: dict[str, float] = {}
        self._private_day = ""
        self._private_seconds: dict[str, int] = {}
        self._last_err_log_ts: float = 0.0
        self._close_request_ts: dict[int, float] = {}  # hwnd -> lần gần nhất đã yêu cầu đóng
        self._browser_cache: tuple | None = None  # (cửa sổ + tiêu đề, lúc đọc, địa chỉ, có ẩn danh không)
        self._no_url_key: tuple | None = None
        self._private_windows: set[tuple[int, int]] = set()  # (hwnd, pid): đã mở ẩn danh thì luôn là ẩn danh
        self._audio_cache = (float("-inf"), False)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _close_browser_tab(self, hwnd: int):
        """Chỉ đóng tab trình duyệt đang mở bằng tổ hợp Ctrl + W."""
        try:
            if not hwnd or win32gui.GetForegroundWindow() != hwnd:
                return
            user32 = ctypes.windll.user32
            KEYEVENTF_KEYUP = 0x0002
            VK_SHIFT = 0x10
            VK_CONTROL = 0x11
            VK_MENU = 0x12
            VK_W = 0x57

            user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)

            user32.keybd_event(VK_CONTROL, 0, 0, 0)
            user32.keybd_event(VK_W, 0, 0, 0)
            time.sleep(0.03)
            user32.keybd_event(VK_W, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        except Exception:
            pass

    def _close_target_app(self, exe_name: str, hwnd: int) -> bool:
        """Yêu cầu cửa sổ tự đóng (như bấm nút X). Trả về True nếu vừa gửi yêu cầu.

        KHÔNG kết thúc tiến trình: Word, Excel... cần thời gian hỏi "Lưu không?", tắt cưỡng bức
        sẽ làm mất bài chưa lưu. Ứng dụng không chịu đóng sẽ được yêu cầu lại sau 20 giây.
        """
        target_lower = exe_name.lower().strip()
        if not target_lower or target_lower in PROTECTED_EXES:
            return False

        try:
            if not hwnd or not win32gui.IsWindow(hwnd):
                return False
            # Đang mở hộp thoại (vd. "Lưu không?" / Save As): để yên cho người dùng trả lời,
            # vì gửi WM_CLOSE vào hộp thoại tương đương bấm Hủy.
            if not win32gui.IsWindowEnabled(hwnd):
                return False
            owner = win32gui.GetWindow(hwnd, 4)  # GW_OWNER
            if owner and win32gui.IsWindowVisible(owner):
                return False

            now_ts = time.monotonic()
            self._close_request_ts = {
                h: ts for h, ts in self._close_request_ts.items() if now_ts - ts < 20.0
            }
            if hwnd in self._close_request_ts:
                return False
            self._close_request_ts[hwnd] = now_ts
            win32gui.PostMessage(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            return True
        except Exception:
            return False

    def _check_and_enforce_focus_mode(
        self,
        exe_name: str,
        app_name: str,
        sub_title: str | None,
        raw_title: str,
        browser_url: str | None,
        hwnd: int,
    ) -> bool:
        """Kiểm tra Focus Mode: trả về True nếu đã chặn và đóng đối tượng vi phạm."""
        if self.focus_manager is None:
            return False
        active_sched = self.focus_manager.get_active_schedule()
        if active_sched is None:
            return False

        exe_low = exe_name.lower().strip()
        if exe_low in PROTECTED_EXES:
            return False

        is_browser = exe_low in BROWSER_EXES
        allowed, blocked_name = self.focus_manager.is_allowed(
            exe_name=exe_name,
            app_name=app_name,
            is_browser=is_browser,
            sub_title=sub_title,
            raw_title=raw_title,
            browser_url=browser_url,
        )
        if allowed:
            return False

        if is_browser:
            self._close_browser_tab(hwnd)
        elif not self._close_target_app(exe_name, hwnd):
            return True  # Đang chờ người dùng lưu bài: không bật thêm cảnh báo

        now_ts = time.monotonic()
        alert_key = f"focus::{blocked_name.lower()}"
        if now_ts - self._last_alert_ts.get(alert_key, 0.0) >= 5.0:
            self._last_alert_ts[alert_key] = now_ts
            if self.on_limit_exceeded:
                sched_name = active_sched.get("name", "Focus Mode")
                self.on_limit_exceeded(
                    f"[Focus Mode: {sched_name}] {blocked_name}",
                    alert_key,
                    0,
                    0,
                )
        return True

    def _add_private_seconds(self, today_str: str, web_key: str, seconds: int):
        """Đếm giờ của từng trang ẩn danh chỉ trong RAM: giới hạn vẫn có tác dụng mà không lưu tên trang."""
        if self._private_day != today_str:
            self._private_day, self._private_seconds = today_str, {}
        self._private_seconds[web_key] = self._private_seconds.get(web_key, 0) + seconds

    def _get_private_seconds(self, today_str: str, web_key: str) -> int:
        return self._private_seconds.get(web_key, 0) if self._private_day == today_str else 0

    def _check_and_enforce_limits(
        self, today_str: str, exe_name: str, web_key: str | None, hwnd: int, is_private: bool = False
    ):
        now_ts = time.monotonic()

        # Trang mở ẩn danh chịu cả giới hạn của chính trang đó lẫn giới hạn của mục "Ẩn danh"
        web_keys = [web_key] if web_key else []
        if is_private:
            web_keys.append(f"web::{PRIVATE_SITE_NAME.lower()}")

        for web_key in web_keys:
            web_limit = self.db.get_limit_info(web_key)
            if web_limit:
                limit_name, limit_min = web_limit
                total_web_sec = self._get_private_seconds(today_str, web_key)
                for raw_t, sec in self.db.get_window_titles_seconds(today_str, BROWSER_EXES):
                    b_name, _ = canonicalize_website(raw_t)
                    if f"web::{b_name.strip().lower()}" == web_key:
                        total_web_sec += sec

                if total_web_sec >= limit_min * 60:
                    self._close_browser_tab(hwnd)
                    if now_ts - self._last_alert_ts.get(web_key, 0.0) >= 5.0:
                        self._last_alert_ts[web_key] = now_ts
                        if self.on_limit_exceeded:
                            self.on_limit_exceeded(
                                limit_name, web_key, total_web_sec // 60, limit_min
                            )
                    return

        app_limit = self.db.get_limit_info(exe_name)
        if app_limit:
            limit_name, limit_min = app_limit
            total_app_sec = self.db.get_exe_seconds(today_str, exe_name)
            if total_app_sec >= limit_min * 60:
                if not self._close_target_app(exe_name, hwnd):
                    return
                if now_ts - self._last_alert_ts.get(exe_name, 0.0) >= 5.0:
                    self._last_alert_ts[exe_name] = now_ts
                    if self.on_limit_exceeded:
                        self.on_limit_exceeded(
                            limit_name, exe_name, total_app_sec // 60, limit_min
                        )

    def start(self):
        if self.running and self.is_alive():
            return
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False

    def _read_browser_window(self, hwnd: int, pid: int, raw_title: str) -> tuple[str | None, bool]:
        """(địa chỉ trang, có phải cửa sổ ẩn danh). Hỏi trình duyệt khá tốn CPU nên nhớ lại trong vài giây.

        Đang trong giờ tập trung hoặc có đặt giới hạn thì luôn đọc mới, để không đóng nhầm tab.
        """
        key, now_ts = (hwnd, pid, raw_title), time.monotonic()
        cached = self._browser_cache
        if cached and cached[0] == key and now_ts - cached[1] < self.BROWSER_CACHE_SEC:
            focusing = self.focus_manager is not None and self.focus_manager.get_active_schedule() is not None
            if not focusing and not self.db.get_all_limits():
                return cached[2], cached[3]

        url = get_browser_url(hwnd)
        is_private = (hwnd, pid) in self._private_windows
        if not is_private and is_private_window(hwnd, raw_title):
            is_private = True
            self._private_windows = {w for w in self._private_windows if win32gui.IsWindow(w[0])} | {(hwnd, pid)}
        # Không đọc được địa chỉ (vd. trình duyệt vừa mở) thì giây sau thử lại một lần nữa rồi mới nhớ
        self._browser_cache = (key, now_ts, url, is_private) if url or self._no_url_key == key else None
        self._no_url_key = None if url else key
        return url, is_private

    def _is_audio_playing(self) -> bool:
        now_ts = time.monotonic()
        if now_ts - self._audio_cache[0] >= self.AUDIO_CACHE_SEC:
            self._audio_cache = (now_ts, is_system_audio_playing())
        return self._audio_cache[1]

    def _get_active_window_info(self):
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not pid or pid <= 4:
                return None
            proc = psutil.Process(pid)
            exe_name = proc.name()
            if not exe_name or exe_name.lower() in IGNORED_EXES:
                return None
            try:
                exe_path = proc.exe()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                exe_path = None

            raw_title = win32gui.GetWindowText(hwnd) or ""
            exe_low = exe_name.lower()
            if exe_low in APP_CATALOG:
                app_name, category = APP_CATALOG[exe_low]
            else:
                stem = os.path.splitext(exe_name)[0]
                app_name = stem[:1].upper() + stem[1:] if stem else exe_name
                category = "Ứng dụng"

            browser_url, is_private = None, False
            if exe_low in BROWSER_EXES:
                browser_url, is_private = self._read_browser_window(hwnd, pid, raw_title)
            sub_title, sub_category = parse_window_detail(
                exe_name, app_name, raw_title, browser_url=browser_url
            )
            if is_private:
                sub_title = (sub_title or "Tab mới") + PRIVATE_SITE_SUFFIX
            return exe_name, app_name, category, exe_path, sub_title, sub_category, raw_title, browser_url, hwnd
        except Exception:
            return None

    def _log_loop_error(self, exc: Exception):
        now_ts = time.monotonic()
        if now_ts - self._last_err_log_ts < 30.0:
            return
        self._last_err_log_ts = now_ts
        try:
            import sys
            import traceback
            base_dir = (
                os.path.dirname(os.path.abspath(sys.executable))
                if getattr(sys, "frozen", False)
                else os.path.dirname(os.path.abspath(__file__))
            )
            with open(os.path.join(base_dir, "tracker_error.log"), "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.now()} ---\n{traceback.format_exc()}\n")
        except Exception:
            pass

    def _loop(self):
        ole32 = getattr(ctypes.windll, "ole32", None)
        if ole32:
            try:
                ole32.CoInitialize(None)
            except Exception:
                pass
        try:
            if self.startup_delay > 0:
                end_wait = time.monotonic() + self.startup_delay
                while self.running and time.monotonic() < end_wait:
                    time.sleep(0.25)

            # Trước đây vòng lặp ngủ 1 giây RỒI mới xử lý (đọc URL qua UI Automation, ghi DB...)
            # nhưng luôn cộng đúng 1 giây -> mỗi vòng thực tế dài 1,05–1,3 giây nên thời gian bị
            # ghi THIẾU (nhất là khi dùng trình duyệt). Giờ đo thời gian thực đã trôi qua và cộng
            # dồn phần lẻ, đồng thời bù trừ thời gian xử lý khi tính giấc ngủ kế tiếp.
            MAX_CREDIT_SEC = 3.0  # Máy ngủ/treo lâu hơn mức này thì không cộng phần chênh
            last_tick = time.monotonic()
            carry_sec = 0.0

            while self.running:
                time.sleep(max(0.05, 1.0 - (time.monotonic() - last_tick)))
                if not self.running:
                    break

                now_mono = time.monotonic()
                elapsed = min(now_mono - last_tick, MAX_CREDIT_SEC)
                last_tick = now_mono

                try:
                    now = datetime.now()
                    today_str = now.strftime("%Y-%m-%d")

                    media_active = False
                    if get_idle_seconds() >= self.idle_threshold:
                        if self._is_audio_playing():
                            media_active = True
                        else:
                            self.current_app = "Đang tạm dừng (Không thao tác)"
                            carry_sec = 0.0
                            continue

                    info = self._get_active_window_info()
                    if not info:
                        self.current_app = "Màn hình nền / Hệ thống"
                        carry_sec = 0.0
                        continue

                    (exe_name, app_name, category, exe_path, sub_title,
                     sub_category, raw_title, browser_url, hwnd) = info
                    suffix = " (Đang phát media)" if media_active else ""

                    is_private = bool(sub_title) and sub_title.endswith(PRIVATE_SITE_SUFFIX)
                    if is_private:
                        sub_title = strip_private_suffix(sub_title)
                    # Tên được ghi và hiện ra ngoài: trang ẩn danh nào cũng chỉ là "Ẩn danh"
                    shown_title = PRIVATE_SITE_NAME if is_private else sub_title

                    current_web_key = None
                    if exe_name.lower() in BROWSER_EXES and sub_title:
                        brand_name, _ = canonicalize_website(sub_title)
                        if brand_name and brand_name.strip():
                            current_web_key = f"web::{brand_name.strip().lower()}"

                    if shown_title and shown_title != app_name:
                        self.current_app = f"{app_name} • {shown_title}{suffix}"
                    else:
                        self.current_app = f"{app_name}{suffix}"

                    carry_sec += elapsed
                    credit_sec = int(carry_sec)
                    carry_sec -= credit_sec
                    if credit_sec > 0:
                        self.db.record_tick(
                            date_str=today_str,
                            hour=now.hour,
                            exe_name=exe_name,
                            app_name=app_name,
                            category=category,
                            exe_path=exe_path,
                            sub_title=shown_title,
                            sub_category="Trang web" if is_private else sub_category,
                            seconds=credit_sec,
                            is_web=exe_name.lower() in BROWSER_EXES,
                        )
                        if is_private and current_web_key:
                            self._add_private_seconds(today_str, current_web_key, credit_sec)

                    # Nhớ tên miền để tải được biểu tượng, vì lịch sử chỉ lưu tên rút gọn của trang
                    # (trang mở trong cửa sổ ẩn danh thì không nhớ)
                    site_host = (
                        _extract_host_from_url(browser_url) if browser_url and sub_title and not is_private else None
                    )
                    if site_host and site_host != "__internal__":
                        self.db.save_site_host(canonicalize_website(sub_title)[0], site_host)

                    blocked_by_focus = self._check_and_enforce_focus_mode(
                        exe_name=exe_name,
                        app_name=app_name,
                        sub_title=sub_title,
                        raw_title=raw_title,
                        browser_url=browser_url,
                        hwnd=hwnd,
                    )
                    if blocked_by_focus:
                        continue

                    self._check_and_enforce_limits(today_str, exe_name, current_web_key, hwnd, is_private)
                except Exception as exc:
                    self.current_app = f"Đang khôi phục theo dõi ({type(exc).__name__})..."
                    self._log_loop_error(exc)
        finally:
            if ole32:
                try:
                    ole32.CoUninitialize()
                except Exception:
                    pass