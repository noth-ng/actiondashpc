from collections import defaultdict
from datetime import datetime, timedelta
from io import BytesIO
import os
import re
import sqlite3
import sys
from tkinter import filedialog

import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage, ImageDraw

import dialogs
from icons import private_browsing_icon
from screen_time import PRIVATE_SITE_SUFFIX

try:
    from focus_mode import (
        WEB_DOMAIN_HINTS,
        _extract_exe_pil,
        _find_exe_on_system,
        _make_badge_pil,
    )
except Exception:
    WEB_DOMAIN_HINTS = {
        "google docs": "docs.google.com",
        "google sheets": "sheets.google.com",
        "google slides": "slides.google.com",
        "google drive": "drive.google.com",
        "github": "github.com",
        "stack overflow": "stackoverflow.com",
        "leetcode": "leetcode.com",
        "wikipedia": "wikipedia.org",
        "chatgpt": "chatgpt.com",
        "gemini": "gemini.google.com",
        "youtube": "youtube.com",
        "facebook": "facebook.com",
    }

    def _find_exe_on_system(_exe_name: str):
        return None

    def _extract_exe_pil(_exe_path: str, size=(20, 20)):
        return None

    def _make_badge_pil(label: str, is_web: bool = False, size=(20, 20)) -> PILImage.Image:
        palette = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DC2626", "#0891B2"]
        color = palette[sum(ord(c) for c in (label or "A")) % len(palette)]
        img = PILImage.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        if is_web:
            draw.ellipse((4, 4, 60, 60), fill=color)
        else:
            draw.rounded_rectangle((4, 4, 60, 60), radius=16, fill=color)
        ch = (label.strip()[0].upper()) if (label and label.strip()) else "?"
        draw.text((23, 18), ch, fill="#FFFFFF")
        return img.resize(size, PILImage.Resampling.LANCZOS)


BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "coccoc.exe",
    "brave.exe",
    "firefox.exe",
    "opera.exe",
    "opera_gx.exe",
    "vivaldi.exe",
    "arc.exe",
    "zen.exe",
    "chromium.exe",
    "iexplore.exe",
    "browser.exe",
}

IGNORED_WEB_TITLES = {
    "",
    "tab mới",
    "new tab",
    "about:blank",
    "google chrome",
    "microsoft edge",
    "cốc cốc",
    "brave",
    "mozilla firefox",
    "opera",
}


def _get_app_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _format_duration_vi(total_seconds: int) -> str:
    total_seconds = max(0, int(total_seconds or 0))
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    if hours > 0:
        return f"{hours} giờ {minutes} phút"
    if minutes > 0:
        return f"{minutes} phút {secs} giây"
    return f"{secs} giây"


def _get_db_path_from_db_obj(db) -> str:
    for attr in ("db_path", "path", "filepath", "db_file", "filename"):
        val = getattr(db, attr, None)
        if isinstance(val, str) and val.endswith(".db") and os.path.exists(val):
            return val
    conn = getattr(db, "conn", None)
    if conn is not None:
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            if row and len(row) >= 3 and row[2]:
                return row[2]
        except Exception:
            pass
    for candidate in ("usage_log.db", os.path.join(_get_app_base_dir(), "usage_log.db")):
        if os.path.exists(candidate):
            return os.path.abspath(candidate)
    return os.path.abspath("usage_log.db")


def _extract_usage_rows(db_path: str):
    """
    Đọc dữ liệu từ usage_log.db và tách riêng:
      - daily_totals: dict[date_str -> total_seconds]
      - hourly_totals: dict[hour_int -> total_seconds]
      - app_totals: dict[app_name -> {"seconds": int, "category": str, "exe_name": str, "exe_path": str}]
      - web_totals: dict[web_name -> {"seconds": int, "category": str}]
    """
    daily_totals: dict[str, int] = defaultdict(int)
    hourly_totals: dict[int, int] = defaultdict(int)
    app_totals: dict[str, dict] = {}
    web_totals: dict[str, dict] = {}
    exe_path_map: dict[str, str] = {}
    app_info_map: dict[str, tuple[str, str]] = {}  # exe -> (tên hiển thị, danh mục)

    if not os.path.exists(db_path):
        return daily_totals, hourly_totals, app_totals, web_totals

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]

        table_cols: dict[str, set[str]] = {}
        for t in tables:
            cols = {row[1].lower() for row in cur.execute(f"PRAGMA table_info({t})").fetchall()}
            table_cols[t] = cols

        # 0. Nạp bảng ánh xạ đường dẫn .exe (nếu có) để trích xuất icon chuẩn xác
        for t, cols in table_cols.items():
            if "exe_name" in cols and "exe_path" in cols:
                try:
                    for exe_n, exe_p in cur.execute(f"SELECT exe_name, exe_path FROM {t}").fetchall():
                        if exe_n and exe_p:
                            exe_path_map[str(exe_n).lower().strip()] = str(exe_p).strip()
                except Exception:
                    pass

        # Bảng theo giờ chỉ có exe_name; tên hiển thị và danh mục nằm ở daily_usage
        if {"date", "exe_name", "app_name", "category"} <= table_cols.get("daily_usage", set()):
            for exe_n, app_n, cat_n in cur.execute(
                "SELECT exe_name, app_name, category FROM daily_usage ORDER BY date"
            ).fetchall():
                app_info_map[str(exe_n).lower().strip()] = (str(app_n or "").strip(), str(cat_n or "").strip())

        # 1. Tìm bảng thống kê chính
        best_main_table = None
        best_score = -1
        for t, cols in table_cols.items():
            if any(k in t.lower() for k in ("limit", "setting", "config", "window_title", "sub_", "web_", "site_")):
                continue
            has_date = any(c in cols for c in ("date", "date_str", "log_date", "day"))
            has_sec = any(c in cols for c in ("seconds", "duration", "total_seconds", "time_spent"))
            if has_date and has_sec:
                score = 1
                if "hour" in cols:
                    score += 4
                if any(c in cols for c in ("app_name", "exe_name")):
                    score += 3
                if score > best_score:
                    best_score = score
                    best_main_table = t

        main_has_inline_web = False

        if best_main_table:
            cols = table_cols[best_main_table]
            date_col = next(c for c in ("date", "date_str", "log_date", "day") if c in cols)
            sec_col = next(c for c in ("seconds", "duration", "total_seconds", "time_spent") if c in cols)
            hour_col = "hour" if "hour" in cols else None
            app_col = "app_name" if "app_name" in cols else ("exe_name" if "exe_name" in cols else None)
            exe_col = "exe_name" if "exe_name" in cols else None
            cat_col = "category" if "category" in cols else None
            browser_col = "is_browser" if "is_browser" in cols else None
            sub_col = next((c for c in ("sub_title", "web_name", "site_name", "domain") if c in cols), None)

            select_parts = [date_col, sec_col]
            if hour_col:
                select_parts.append(hour_col)
            if app_col:
                select_parts.append(app_col)
            if exe_col and exe_col != app_col:
                select_parts.append(exe_col)
            if cat_col:
                select_parts.append(cat_col)
            if browser_col:
                select_parts.append(browser_col)
            if sub_col:
                select_parts.append(sub_col)

            rows = cur.execute(f"SELECT {', '.join(select_parts)} FROM {best_main_table}").fetchall()
            for r in rows:
                idx = 0
                d_val = str(r[idx] or "").strip()
                idx += 1
                sec_val = int(r[idx] or 0)
                idx += 1
                h_val = r[idx] if hour_col else None
                if hour_col:
                    idx += 1
                a_val = str(r[idx] or "").strip() if app_col else ""
                if app_col:
                    idx += 1
                if exe_col and exe_col != app_col:
                    e_val = str(r[idx] or "").strip()
                    idx += 1
                else:
                    e_val = a_val if a_val.lower().endswith(".exe") else ""
                c_val = str(r[idx] or "Ứng dụng").strip() if cat_col else "Ứng dụng"
                if cat_col:
                    idx += 1
                is_br = bool(r[idx]) if browser_col else (e_val.lower() in BROWSER_EXES)
                if browser_col:
                    idx += 1
                sub_val = str(r[idx] or "").strip() if sub_col else ""
                if app_col == "exe_name":
                    e_val = a_val
                    known_name, known_cat = app_info_map.get(e_val.lower(), ("", ""))
                    a_val = known_name or a_val
                    if not cat_col:
                        c_val = known_cat or c_val

                if len(d_val) >= 10 and sec_val > 0:
                    d_norm = d_val[:10]
                    daily_totals[d_norm] += sec_val
                    if h_val is not None:
                        try:
                            h_int = int(h_val)
                            if 0 <= h_int <= 23:
                                hourly_totals[h_int] += sec_val
                        except ValueError:
                            pass

                    if is_br and sub_val and sub_val.lower() not in IGNORED_WEB_TITLES:
                        main_has_inline_web = True
                        if sub_val not in web_totals:
                            web_totals[sub_val] = {"seconds": 0, "category": "Trang web"}
                        web_totals[sub_val]["seconds"] += sec_val
                    elif a_val:
                        if a_val not in app_totals:
                            app_totals[a_val] = {
                                "seconds": 0,
                                "category": c_val or "Ứng dụng",
                                "exe_name": e_val or a_val,
                                "exe_path": exe_path_map.get((e_val or a_val).lower(), ""),
                            }
                        app_totals[a_val]["seconds"] += sec_val

        # 2. Tìm bảng phụ lưu chi tiết trang web / tiêu đề tab (sub_usage, window_titles, web_usage...)
        for t, cols in table_cols.items():
            if t == best_main_table:
                continue
            # web_hourly_usage chứa cùng số giây với window_usage, cộng cả hai sẽ bị gấp đôi
            if any(k in t.lower() for k in ("limit", "setting", "config", "path", "hourly")):
                continue
            sub_col = next(
                (c for c in ("sub_title", "web_name", "site_name", "domain", "page_title", "title") if c in cols),
                None,
            )
            sec_col = next((c for c in ("seconds", "duration", "total_seconds", "time_spent") if c in cols), None)
            if sub_col and sec_col:
                # window_usage chứa cả chi tiết của app thường (thư mục Explorer, dự án VS Code,
                # tài liệu Word...). Chỉ lấy các dòng của trình duyệt để mục "Trang web" đúng nghĩa.
                exe_filter_col = "exe_name" if "exe_name" in cols else None
                select_exe = f", {exe_filter_col}" if exe_filter_col else ""
                for row in cur.execute(f"SELECT {sub_col}, {sec_col}{select_exe} FROM {t}").fetchall():
                    sub_val, sec_val = row[0], row[1]
                    if exe_filter_col and str(row[2] or "").lower().strip() not in BROWSER_EXES:
                        continue
                    w_name = str(sub_val or "").strip()
                    s_int = int(sec_val or 0)
                    if s_int > 0 and w_name and w_name.lower() not in IGNORED_WEB_TITLES:
                        if w_name not in web_totals:
                            web_totals[w_name] = {"seconds": 0, "category": "Trang web"}
                        web_totals[w_name]["seconds"] += s_int

        # Nếu trang web được lưu ở bảng phụ riêng, loại bỏ tiến trình trình duyệt thô khỏi danh sách ứng dụng để tránh trùng
        if web_totals and not main_has_inline_web:
            filtered_apps = {
                name: info
                for name, info in app_totals.items()
                if (info.get("exe_name") or "").lower() not in BROWSER_EXES
                and name.lower() not in {"google chrome", "microsoft edge", "cốc cốc", "brave", "firefox", "opera"}
            }
            if filtered_apps:
                app_totals = filtered_apps

        if not hourly_totals:
            for t, cols in table_cols.items():
                if "hour" in cols and any(c in cols for c in ("seconds", "duration", "total_seconds")):
                    sec_col = next(c for c in ("seconds", "duration", "total_seconds") if c in cols)
                    for h_val, sec_val in cur.execute(f"SELECT hour, {sec_col} FROM {t}").fetchall():
                        try:
                            h_int = int(h_val)
                            if 0 <= h_int <= 23:
                                hourly_totals[h_int] += int(sec_val or 0)
                        except (TypeError, ValueError):
                            pass
                    if hourly_totals:
                        break
    finally:
        conn.close()

    return daily_totals, hourly_totals, app_totals, web_totals


def compute_report_metrics(db_path: str) -> dict:
    daily_totals, hourly_totals, app_totals, web_totals = _extract_usage_rows(db_path)

    total_seconds = (
        sum(daily_totals.values())
        if daily_totals
        else (sum(v["seconds"] for v in app_totals.values()) + sum(v["seconds"] for v in web_totals.values()))
    )
    active_days_count = len([d for d, s in daily_totals.items() if s > 0])
    avg_daily_seconds = (total_seconds // active_days_count) if active_days_count > 0 else 0

    # 1. Tuần dùng nhiều thời gian sử dụng thiết bị nhất
    weekly_map: dict[tuple[int, int], dict] = {}
    for d_str, sec in daily_totals.items():
        if sec <= 0:
            continue
        try:
            dt = datetime.strptime(d_str, "%Y-%m-%d")
        except ValueError:
            continue
        iso_year, iso_week, _ = dt.isocalendar()
        week_start = dt - timedelta(days=dt.weekday())
        week_end = week_start + timedelta(days=6)
        key = (iso_year, iso_week)
        if key not in weekly_map:
            weekly_map[key] = {
                "iso_year": iso_year,
                "iso_week": iso_week,
                "start_str": week_start.strftime("%d/%m/%y"),
                "end_str": week_end.strftime("%d/%m/%y"),
                "sort_date": week_start.strftime("%Y-%m-%d"),
                "seconds": 0,
                "days_used": 0,
            }
        weekly_map[key]["seconds"] += sec
        weekly_map[key]["days_used"] += 1

    weekly_list = sorted(weekly_map.values(), key=lambda x: x["sort_date"], reverse=True)
    peak_week = max(weekly_list, key=lambda x: x["seconds"]) if weekly_list else None

    # 2. Danh sách Ứng dụng (All + Top 5)
    sorted_apps = sorted(app_totals.items(), key=lambda item: item[1]["seconds"], reverse=True)
    all_apps = []
    for rank, (name, info) in enumerate(sorted_apps, start=1):
        sec = info["seconds"]
        pct = (sec / total_seconds * 100.0) if total_seconds > 0 else 0.0
        all_apps.append(
            {
                "rank": rank,
                "kind": "app",
                "name": name,
                "exe_name": info.get("exe_name", name),
                "exe_path": info.get("exe_path", ""),
                "category": info["category"],
                "seconds": sec,
                "duration_text": _format_duration_vi(sec),
                "percent": round(pct, 1),
            }
        )

    # 3. Danh sách Trang web (All + Top 5)
    sorted_webs = sorted(web_totals.items(), key=lambda item: item[1]["seconds"], reverse=True)
    all_webs = []
    for rank, (name, info) in enumerate(sorted_webs, start=1):
        sec = info["seconds"]
        pct = (sec / total_seconds * 100.0) if total_seconds > 0 else 0.0
        all_webs.append(
            {
                "rank": rank,
                "kind": "web",
                "name": name,
                "exe_name": "",
                "exe_path": "",
                "category": info.get("category", "Trang web"),
                "seconds": sec,
                "duration_text": _format_duration_vi(sec),
                "percent": round(pct, 1),
            }
        )

    # 4. Nhịp sinh hoạt: Khung giờ dùng nhiều nhất
    peak_hour_info = None
    if hourly_totals:
        best_h, best_h_sec = max(hourly_totals.items(), key=lambda x: x[1])
        next_h = (best_h + 1) % 24
        if 5 <= best_h < 12:
            period_label = "Buổi sáng"
        elif 12 <= best_h < 18:
            period_label = "Buổi chiều"
        elif 18 <= best_h < 23:
            period_label = "Buổi tối"
        else:
            period_label = "Đêm khuya"
        peak_hour_info = {
            "hour": best_h,
            "range_text": f"{best_h:02d}:00 – {next_h:02d}:00 ({period_label})",
            "seconds": best_h_sec,
            "duration_text": _format_duration_vi(best_h_sec),
        }

    # 5. Nhịp sinh hoạt: Số ngày sử dụng liên tục
    valid_dates = sorted(
        datetime.strptime(d, "%Y-%m-%d").date()
        for d, sec in daily_totals.items()
        if sec > 0
    )
    longest_streak = 0
    longest_start = None
    longest_end = None

    if valid_dates:
        cur_streak = 1
        cur_start = valid_dates[0]
        cur_end = valid_dates[0]
        longest_streak = 1
        longest_start = cur_start
        longest_end = cur_end

        for prev_d, curr_d in zip(valid_dates, valid_dates[1:]):
            if (curr_d - prev_d).days == 1:
                cur_streak += 1
                cur_end = curr_d
                if cur_streak >= longest_streak:
                    longest_streak = cur_streak
                    longest_start = cur_start
                    longest_end = cur_end
            else:
                cur_streak = 1
                cur_start = curr_d
                cur_end = curr_d

    streak_info = {
        "days": longest_streak,
        "start_ddmmyy": longest_start.strftime("%d/%m/%y") if longest_start else "--/--/--",
        "end_ddmmyy": longest_end.strftime("%d/%m/%y") if longest_end else "--/--/--",
    }

    return {
        "total_seconds": total_seconds,
        "total_duration_text": _format_duration_vi(total_seconds),
        "active_days_count": active_days_count,
        "avg_daily_text": _format_duration_vi(avg_daily_seconds),
        "peak_week": peak_week,
        "weekly_list": weekly_list,
        "top_5_apps": all_apps[:5],
        "all_apps": all_apps,
        "top_5_webs": all_webs[:5],
        "all_webs": all_webs,
        "peak_hour": peak_hour_info,
        "hourly_totals": hourly_totals,
        "streak": streak_info,
    }


def _resolve_item_pil_icon(item: dict, fav_dir: str, icon_cache: dict) -> PILImage.Image:
    kind = item.get("kind", "app")
    name = item.get("name", "")
    exe_name = item.get("exe_name", "")
    exe_path = item.get("exe_path", "")
    cache_key = (kind, (exe_name or name).lower())
    if cache_key in icon_cache:
        return icon_cache[cache_key]

    pil_img = None
    if kind == "web" and name.endswith(PRIVATE_SITE_SUFFIX):
        pil_img = private_browsing_icon()
    elif kind == "web":
        low = name.lower().strip()
        domain = WEB_DOMAIN_HINTS.get(low) or (low if ("." in low and " " not in low) else "")
        candidates = []
        if domain:
            candidates.append(re.sub(r"[^a-z0-9.-]", "_", domain) + ".png")
        candidates.append(re.sub(r"[^a-z0-9.-]", "_", low) + ".png")

        if os.path.isdir(fav_dir):
            for fn in candidates:
                fp = os.path.join(fav_dir, fn)
                if os.path.exists(fp):
                    try:
                        pil_img = PILImage.open(fp).convert("RGBA")
                        break
                    except Exception:
                        pass
            if pil_img is None:
                slug = re.sub(r"[^a-z0-9]", "", low)
                if len(slug) >= 4:
                    for fn in os.listdir(fav_dir):
                        if fn.endswith(".png") and slug in re.sub(r"[^a-z0-9]", "", fn.lower()):
                            try:
                                pil_img = PILImage.open(os.path.join(fav_dir, fn)).convert("RGBA")
                                break
                            except Exception:
                                pass

        if pil_img is None:
            pil_img = _make_badge_pil(name, is_web=True, size=(20, 20))
    else:
        resolved_path = exe_path if (exe_path and os.path.exists(exe_path)) else _find_exe_on_system(exe_name)
        if resolved_path:
            pil_img = _extract_exe_pil(resolved_path, size=(20, 20))
        if pil_img is None:
            pil_img = _make_badge_pil(name or exe_name, is_web=False, size=(20, 20))

    icon_cache[cache_key] = pil_img
    return pil_img


def _attach_row_icon(ws, row_idx: int, col_letter: str, pil_img: PILImage.Image, image_buffers: list):
    resized = pil_img.convert("RGBA").resize((18, 18), PILImage.Resampling.LANCZOS)
    buf = BytesIO()
    resized.save(buf, format="PNG")
    buf.seek(0)
    image_buffers.append(buf)

    xl_img = XLImage(buf)
    xl_img.width = 18
    xl_img.height = 18
    ws.add_image(xl_img, f"{col_letter}{row_idx}")
    ws.row_dimensions[row_idx].height = 23


def export_usage_report_excel(db, output_path: str) -> str:
    db_path = _get_db_path_from_db_obj(db)
    metrics = compute_report_metrics(db_path)

    fav_dir = os.path.join(_get_app_base_dir(), "favicons")
    icon_cache: dict = {}
    image_buffers: list[BytesIO] = []

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tổng quan báo cáo"

    navy_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    subhdr_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
    tblhdr_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    accent_fill = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    title_font = Font(name="Segoe UI", size=14, bold=True, color="FFFFFF")
    sec_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    bold_font = Font(name="Segoe UI", size=10, bold=True, color="0F172A")
    reg_font = Font(name="Segoe UI", size=10, color="1E293B")
    highlight_font = Font(name="Segoe UI", size=10, bold=True, color="1D4ED8")

    thin_side = Side(style="thin", color="CBD5E1")
    grid_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    try:
        # Tiêu đề chính (A1:E1)
        ws.merge_cells("A1:E1")
        ws["A1"] = "BÁO CÁO THỐNG KÊ THỜI GIAN SỬ DỤNG THIẾT BỊ - ACTIONDASH PC"
        ws["A1"].font = title_font
        ws["A1"].fill = navy_fill
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 32

        ws.merge_cells("A2:E2")
        ws["A2"] = f"Ngày xuất báo cáo: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        ws["A2"].font = Font(name="Segoe UI", size=9, italic=True, color="475569")
        ws["A2"].alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[2].height = 20

        # Mục 1: Tổng quan & Nhịp sinh hoạt
        ws.merge_cells("A4:E4")
        ws["A4"] = "1. TỔNG QUAN SỬ DỤNG & NHỊP SINH HOẠT"
        ws["A4"].font = sec_font
        ws["A4"].fill = subhdr_fill
        ws["A4"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[4].height = 25

        pw = metrics["peak_week"]
        peak_week_str = (
            f"Tuần {pw['iso_week']}/{pw['iso_year']} ({pw['start_str']} – {pw['end_str']}) — {_format_duration_vi(pw['seconds'])}"
            if pw
            else "Chưa có dữ liệu"
        )

        ph = metrics["peak_hour"]
        peak_hour_str = f"{ph['range_text']} — Tổng {ph['duration_text']}" if ph else "Chưa có dữ liệu"

        st = metrics["streak"]
        streak_str = (
            f"{st['days']} ngày liên tục (từ {st['start_ddmmyy']} đến {st['end_ddmmyy']})"
            if st["days"] > 0
            else "0 ngày (Chưa có dữ liệu)"
        )

        summary_rows = [
            (
                "Tổng thời gian sử dụng của cả thiết bị",
                metrics["total_duration_text"],
                f"{round(metrics['total_seconds'] / 3600, 2)} giờ ({metrics['active_days_count']} ngày hoạt động)",
            ),
            ("Trung bình mỗi ngày hoạt động", metrics["avg_daily_text"], "Tính trên các ngày có mở máy"),
            (
                "Tuần dùng có nhiều thời gian sử dụng thiết bị nhất",
                peak_week_str,
                f"{pw['days_used']} ngày hoạt động trong tuần" if pw else "",
            ),
            ("Nhịp sinh hoạt — Khung giờ dùng nhiều nhất", peak_hour_str, "Khung giờ cao điểm trong ngày"),
            ("Nhịp sinh hoạt — Số ngày sử dụng liên tục", streak_str, "Chuỗi ngày sử dụng liên tiếp dài nhất"),
        ]

        cur_row = 5
        for idx, (label, val_main, note) in enumerate(summary_rows):
            ws.row_dimensions[cur_row].height = 28 if idx == 2 else 24
            ws.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=3)
            c1 = ws.cell(row=cur_row, column=1, value=label)
            c4 = ws.cell(row=cur_row, column=4, value=val_main)
            c5 = ws.cell(row=cur_row, column=5, value=note)

            c1.font = bold_font
            c4.font = highlight_font
            c5.font = Font(name="Segoe UI", size=9, italic=True, color="475569")

            fill = accent_fill if idx in (0, 2, 3, 4) else zebra_fill
            for col_i in range(1, 6):
                cell = ws.cell(row=cur_row, column=col_i)
                cell.fill = fill
                cell.border = grid_border
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            cur_row += 1

        def _write_ranked_table(section_title: str, name_col_title: str, items: list[dict], empty_msg: str):
            nonlocal cur_row
            cur_row += 1
            ws.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=5)
            sec_cell = ws.cell(row=cur_row, column=1, value=section_title)
            sec_cell.font = sec_font
            sec_cell.fill = subhdr_fill
            sec_cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            ws.row_dimensions[cur_row].height = 25
            cur_row += 1

            # Header bảng (gộp cột B:C cho tiêu đề Tên để cột B chứa icon gọn gàng bên dưới)
            ws.row_dimensions[cur_row].height = 23
            ws.cell(row=cur_row, column=1, value="Hạng")
            ws.merge_cells(start_row=cur_row, start_column=2, end_row=cur_row, end_column=3)
            ws.cell(row=cur_row, column=2, value=name_col_title)
            ws.cell(row=cur_row, column=4, value="Danh mục")
            ws.cell(row=cur_row, column=5, value="Thời gian sử dụng (Tỷ lệ %)")

            for col_i in range(1, 6):
                h_cell = ws.cell(row=cur_row, column=col_i)
                h_cell.font = bold_font
                h_cell.fill = tblhdr_fill
                h_cell.border = grid_border
                h_cell.alignment = Alignment(horizontal="center" if col_i in (1, 5) else "left", vertical="center")
            cur_row += 1

            if items:
                for item in items:
                    c_rank = ws.cell(row=cur_row, column=1, value=f"#{item['rank']}")
                    c_icon = ws.cell(row=cur_row, column=2, value="")
                    c_name = ws.cell(row=cur_row, column=3, value=item["name"])
                    c_cat = ws.cell(row=cur_row, column=4, value=item["category"])
                    c_dur = ws.cell(row=cur_row, column=5, value=f"{item['duration_text']} ({item['percent']}%)")

                    for col_i, cell in enumerate((c_rank, c_icon, c_name, c_cat, c_dur), start=1):
                        cell.font = bold_font if col_i == 3 else reg_font
                        cell.border = grid_border
                        if item["rank"] % 2 == 0:
                            cell.fill = zebra_fill
                        cell.alignment = Alignment(horizontal="center" if col_i in (1, 2, 5) else "left", vertical="center")

                    pil_icon = _resolve_item_pil_icon(item, fav_dir, icon_cache)
                    _attach_row_icon(ws, cur_row, "B", pil_icon, image_buffers)
                    cur_row += 1
            else:
                ws.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=5)
                c = ws.cell(row=cur_row, column=1, value=empty_msg)
                c.font = reg_font
                c.alignment = Alignment(horizontal="center", vertical="center")
                for col_i in range(1, 6):
                    ws.cell(row=cur_row, column=col_i).border = grid_border
                ws.row_dimensions[cur_row].height = 22
                cur_row += 1

        # Mục 2: Top 5 Ứng dụng
        _write_ranked_table(
            "2. TOP 5 ỨNG DỤNG DÙNG NHIỀU NHẤT",
            "Tên ứng dụng",
            metrics["top_5_apps"],
            "Chưa có dữ liệu sử dụng ứng dụng.",
        )

        # Mục 3: Top 5 Trang web
        _write_ranked_table(
            "3. TOP 5 TRANG WEB TRUY CẬP NHIỀU NHẤT",
            "Tên trang web",
            metrics["top_5_webs"],
            "Chưa có dữ liệu truy cập trang web.",
        )

        # --- Sheet 2: Chi tiết theo tuần & khung giờ 24h ---
        ws2 = wb.create_sheet(title="Chi tiết Tuần & Giờ")
        ws2.merge_cells("A1:D1")
        ws2["A1"] = "CHI TIẾT THỜI GIAN SỬ DỤNG THEO TUẦN"
        ws2["A1"].font = sec_font
        ws2["A1"].fill = navy_fill
        ws2["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws2.row_dimensions[1].height = 26

        w_headers = ["Tuần", "Khoảng ngày (DD/MM/YY)", "Số ngày dùng", "Tổng thời gian"]
        for col_i, h_text in enumerate(w_headers, start=1):
            c = ws2.cell(row=2, column=col_i, value=h_text)
            c.font = bold_font
            c.fill = tblhdr_fill
            c.border = grid_border
            c.alignment = Alignment(horizontal="center", vertical="center")

        r_idx = 3
        for w_item in metrics["weekly_list"]:
            row_vals = [
                f"Tuần {w_item['iso_week']}/{w_item['iso_year']}",
                f"{w_item['start_str']} - {w_item['end_str']}",
                w_item["days_used"],
                _format_duration_vi(w_item["seconds"]),
            ]
            for col_i, v in enumerate(row_vals, start=1):
                c = ws2.cell(row=r_idx, column=col_i, value=v)
                c.font = reg_font
                c.border = grid_border
                c.alignment = Alignment(horizontal="center", vertical="center")
            r_idx += 1

        ws2.merge_cells("F1:H1")
        ws2["F1"] = "NHỊP SINH HOẠT THEO KHUNG GIỜ (0H - 23H)"
        ws2["F1"].font = sec_font
        ws2["F1"].fill = navy_fill
        ws2["F1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)

        h_headers = ["Khung giờ", "Thời gian tích lũy", "Tổng giây"]
        for idx_h, h_text in enumerate(h_headers, start=6):
            c = ws2.cell(row=2, column=idx_h, value=h_text)
            c.font = bold_font
            c.fill = tblhdr_fill
            c.border = grid_border
            c.alignment = Alignment(horizontal="center", vertical="center")

        for h in range(24):
            sec_h = metrics["hourly_totals"].get(h, 0)
            row_h = h + 3
            vals_h = [f"{h:02d}:00 - {(h + 1) % 24:02d}:00", _format_duration_vi(sec_h), sec_h]
            for idx_h, v in enumerate(vals_h, start=6):
                c = ws2.cell(row=row_h, column=idx_h, value=v)
                c.font = reg_font
                c.border = grid_border
                c.alignment = Alignment(horizontal="center", vertical="center")

        # --- Sheet 3: Toàn bộ Ứng dụng & Trang web kèm Icon ---
        ws3 = wb.create_sheet(title="Chi tiết Ứng dụng & Web")
        ws3.merge_cells("A1:F1")
        ws3["A1"] = "DANH SÁCH CHI TIẾT TOÀN BỘ ỨNG DỤNG & TRANG WEB"
        ws3["A1"].font = sec_font
        ws3["A1"].fill = navy_fill
        ws3["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws3.row_dimensions[1].height = 28

        ws3.row_dimensions[2].height = 23
        ws3.cell(row=2, column=1, value="STT")
        ws3.merge_cells("B2:C2")
        ws3.cell(row=2, column=2, value="Tên ứng dụng / Trang web")
        ws3.cell(row=2, column=4, value="Loại")
        ws3.cell(row=2, column=5, value="Danh mục")
        ws3.cell(row=2, column=6, value="Thời gian sử dụng (Tỷ lệ %)")

        for col_i in range(1, 7):
            c = ws3.cell(row=2, column=col_i)
            c.font = bold_font
            c.fill = tblhdr_fill
            c.border = grid_border
            c.alignment = Alignment(horizontal="center" if col_i in (1, 4, 6) else "left", vertical="center")

        combined_items = sorted(
            metrics["all_apps"] + metrics["all_webs"],
            key=lambda x: x["seconds"],
            reverse=True,
        )
        for idx_c, item in enumerate(combined_items, start=1):
            r_c = idx_c + 2
            type_label = "Trang web" if item["kind"] == "web" else "Ứng dụng"
            c1 = ws3.cell(row=r_c, column=1, value=idx_c)
            c2 = ws3.cell(row=r_c, column=2, value="")
            c3 = ws3.cell(row=r_c, column=3, value=item["name"])
            c4 = ws3.cell(row=r_c, column=4, value=type_label)
            c5 = ws3.cell(row=r_c, column=5, value=item["category"])
            c6 = ws3.cell(row=r_c, column=6, value=f"{item['duration_text']} ({item['percent']}%)")

            for col_i, cell in enumerate((c1, c2, c3, c4, c5, c6), start=1):
                cell.font = bold_font if col_i == 3 else reg_font
                cell.border = grid_border
                if idx_c % 2 == 0:
                    cell.fill = zebra_fill
                cell.alignment = Alignment(horizontal="center" if col_i in (1, 2, 4, 6) else "left", vertical="center")

            pil_icon = _resolve_item_pil_icon(item, fav_dir, icon_cache)
            _attach_row_icon(ws3, r_c, "B", pil_icon, image_buffers)

        # Căn độ rộng cột cho cả 3 sheet
        for col_i, width in {1: 7, 2: 4.5, 3: 32, 4: 34, 5: 32}.items():
            ws.column_dimensions[get_column_letter(col_i)].width = width

        for col_i, width in {1: 18, 2: 26, 3: 16, 4: 24, 5: 4, 6: 20, 7: 24, 8: 14}.items():
            ws2.column_dimensions[get_column_letter(col_i)].width = width

        for col_i, width in {1: 7, 2: 4.5, 3: 34, 4: 15, 5: 22, 6: 30}.items():
            ws3.column_dimensions[get_column_letter(col_i)].width = width

        wb.save(output_path)
        return output_path
    finally:
        for buf in image_buffers:
            try:
                buf.close()
            except Exception:
                pass


def prompt_export_excel(parent_root, db):
    default_name = f"Bao_cao_ActionDash_{datetime.now().strftime('%d-%m-%Y')}.xlsx"
    file_path = filedialog.asksaveasfilename(
        parent=parent_root,
        title="Xuất báo cáo thời gian sử dụng ra Excel",
        defaultextension=".xlsx",
        initialfile=default_name,
        filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx")],
    )
    if not file_path:
        return
    try:
        saved_path = export_usage_report_excel(db, file_path)
        if dialogs.askyesno(
            "Xuất báo cáo thành công",
            f"Đã xuất báo cáo Excel tại:\n{saved_path}\n\nBạn có muốn mở tệp ngay bây giờ không?",
            parent=parent_root,
        ):
            os.startfile(saved_path)
    except Exception as exc:
        dialogs.showerror(
            "Lỗi xuất báo cáo",
            f"Không thể tạo tệp Excel:\n{exc}",
            parent=parent_root,
        )