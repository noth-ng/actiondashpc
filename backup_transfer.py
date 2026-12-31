"""Sao lưu toàn bộ dữ liệu ra một tệp .zip và khôi phục lại trên máy khác."""
import csv
from contextlib import closing
from datetime import datetime
from io import BytesIO
import json
import os
import re
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace
import zipfile

from PIL import Image

from icons import ICON_SIZE, extract_app_icon, fit_icon

DB_IN_ZIP = "usage_log.db"
CONFIG_IN_ZIP = "focus_config.json"
MAX_DB_BYTES = 1024 * 1024 * 1024
MAX_SMALL_BYTES = 2 * 1024 * 1024
ICON_MEMBER_RE = re.compile(r"^(favicons|app_icons)/([\w.-]+\.png)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Các bảng lưu theo ngày: cột cần đọc và giá trị thay thế nếu bản cũ chưa có cột đó
DAY_TABLES = {
    "daily_usage": (("date", ""), ("exe_name", ""), ("app_name", ""), ("category", "Ứng dụng"), ("seconds", 0)),
    "hourly_usage": (("date", ""), ("hour", 0), ("exe_name", ""), ("seconds", 0)),
    "window_usage": (("date", ""), ("exe_name", ""), ("sub_title", ""), ("sub_category", "Trình duyệt"), ("seconds", 0)),
    "web_hourly_usage": (("date", ""), ("hour", 0), ("exe_name", ""), ("sub_title", ""), ("seconds", 0)),
}
FOCUS_KEYS = (
    "pomo_focus_min", "pomo_short_min", "pomo_long_min", "schedules",
    "allowed_apps", "app_labels", "allowed_webs", "web_labels",
)

README_TEXT = """SAO LƯU ACTIONDASH PC

usage_log.db              Toàn bộ dữ liệu của ứng dụng (dùng để khôi phục)
Bao_cao_ActionDash.xlsx   Báo cáo tổng hợp, mở bằng Excel
Chi_tiet_theo_ngay.csv    Từng ngày đã dùng ứng dụng / trang web nào, bao lâu
focus_config.json         Lịch và danh sách trắng Focus Mode
favicons, app_icons       Biểu tượng trang web và ứng dụng

CHUYỂN SANG MÁY KHÁC
1. Cài/chép ActionDash PC sang máy mới và mở lên.
2. Bấm "Sao lưu" > "Khôi phục từ tệp .zip..." rồi chọn chính tệp .zip này (không cần giải nén).

Tệp này chứa lịch sử sử dụng máy của bạn, đừng chia sẻ công khai.
"""


class BackupError(Exception):
    """Lỗi có nội dung hiển thị được cho người dùng."""


def app_icon_filename(exe_name: str) -> str:
    return re.sub(r"[^\w.-]", "_", exe_name.lower().strip()) + ".png"


def _snapshot_db(db, dst_path: str):
    with closing(sqlite3.connect(dst_path)) as dst:
        with db._lock:
            db.conn.backup(dst)
        # Gộp hết vào một tệp .db duy nhất, không kèm -wal/-shm
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.commit()


def _csv_text(value) -> str:
    # Tiêu đề bắt đầu bằng = + - @ sẽ bị Excel hiểu là công thức
    text = str(value or "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _write_daily_csv(conn, path: str):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["Ngày", "Ứng dụng", "Tệp .exe", "Trang web / Cửa sổ", "Danh mục", "Số giây", "Số phút"])
        details: dict[tuple, list] = {}
        for d, exe, title, cat, sec in conn.execute(
            "SELECT date, exe_name, sub_title, sub_category, seconds FROM window_usage ORDER BY seconds DESC"
        ):
            details.setdefault((d, exe), []).append((title, cat, sec))
        for d, exe, app, cat, sec in conn.execute(
            "SELECT date, exe_name, app_name, category, seconds FROM daily_usage ORDER BY date, seconds DESC"
        ):
            name = _csv_text(app or exe)
            out.writerow([d, name, _csv_text(exe), "(Tổng)", _csv_text(cat), sec, round(sec / 60, 1)])
            for title, s_cat, s_sec in details.get((d, exe), []):
                out.writerow([d, name, _csv_text(exe), _csv_text(title), _csv_text(s_cat), s_sec, round(s_sec / 60, 1)])


def create_backup_zip(db, zip_path: str, base_dir: str, focus_config_path: str) -> str:
    """Tạo tệp .zip gồm database, báo cáo Excel, CSV chi tiết, cấu hình Focus và biểu tượng."""
    tmp_zip = zip_path + ".tmp"
    with tempfile.TemporaryDirectory(prefix="actiondash_") as tmp:
        snap = os.path.join(tmp, DB_IN_ZIP)
        xlsx = os.path.join(tmp, "bao_cao.xlsx")
        csv_path = os.path.join(tmp, "chi_tiet.csv")
        _snapshot_db(db, snap)
        from report_exporter import export_usage_report_excel  # Nạp thư viện Excel tốn RAM nên chỉ nạp khi cần

        export_usage_report_excel(SimpleNamespace(db_path=snap), xlsx)
        with closing(sqlite3.connect(snap)) as conn:
            _write_daily_csv(conn, csv_path)
            app_paths = conn.execute("SELECT exe_name, exe_path FROM app_paths").fetchall()
        try:
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(snap, DB_IN_ZIP)
                z.write(xlsx, "Bao_cao_ActionDash.xlsx")
                z.write(csv_path, "Chi_tiet_theo_ngay.csv")
                z.writestr("DOC_TRUOC.txt", README_TEXT)
                if os.path.isfile(focus_config_path):
                    z.write(focus_config_path, CONFIG_IN_ZIP)

                added: set[str] = set()
                # Lưu icon của ứng dụng để máy mới chưa cài ứng dụng đó vẫn hiện đúng hình
                for exe_name, exe_path in app_paths:
                    img = extract_app_icon(exe_path)
                    member = f"app_icons/{app_icon_filename(exe_name)}"
                    if img is not None and member not in added:
                        buf = BytesIO()
                        fit_icon(img, ICON_SIZE).save(buf, format="PNG")
                        z.writestr(member, buf.getvalue())
                        added.add(member)
                for folder in ("favicons", "app_icons"):
                    src_dir = os.path.join(base_dir, folder)
                    for name in sorted(os.listdir(src_dir)) if os.path.isdir(src_dir) else []:
                        member = f"{folder}/{name}"
                        if ICON_MEMBER_RE.match(member) and member not in added:
                            z.write(os.path.join(src_dir, name), member)
                            added.add(member)
            # Chỉ thay tệp đích khi đã ghi xong, tránh để lại .zip hỏng
            os.replace(tmp_zip, zip_path)
        finally:
            if os.path.exists(tmp_zip):
                os.remove(tmp_zip)
    return zip_path


def _read_day_table(conn, table: str) -> list[tuple]:
    existing = {r[1].lower() for r in conn.execute(f"PRAGMA table_info({table})")}
    if not existing:
        return []
    cols = DAY_TABLES[table]
    picked = [c for c, _ in cols if c in existing]
    rows = []
    for raw in conn.execute(f"SELECT {', '.join(picked)} FROM {table}"):
        found = dict(zip(picked, raw))
        row = []
        for col, default in cols:
            val = found.get(col)
            val = default if val is None else val
            row.append(int(val) if isinstance(default, int) else str(val))
        if DATE_RE.match(row[0]) and row[-1] >= 0:
            rows.append(tuple(row))
    return rows


def _merge_database(db, src_path: str) -> dict:
    with closing(sqlite3.connect(src_path)) as src:
        if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise BackupError("Dữ liệu trong tệp sao lưu đã bị hỏng.")
        data = {t: _read_day_table(src, t) for t in DAY_TABLES}
        if not data["daily_usage"]:
            raise BackupError("Tệp sao lưu không có dữ liệu sử dụng nào.")
        tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        limits = (
            src.execute("SELECT exe_name, app_name, limit_minutes FROM app_limits").fetchall()
            if "app_limits" in tables else []
        )
        paths = (
            src.execute("SELECT exe_name, exe_path FROM app_paths").fetchall()
            if "app_paths" in tables else []
        )
        hosts = (
            src.execute("SELECT site, host FROM site_hosts").fetchall()
            if "site_hosts" in tables else []
        )

    with db._lock:
        try:
            current = {
                (d, exe): sec for d, exe, sec in db.conn.execute("SELECT date, exe_name, seconds FROM daily_usage")
            }
            # Xét từng ứng dụng của từng ngày và giữ bên có nhiều thời gian hơn. Không cộng dồn, nên khôi phục
            # nhiều lần cũng không bị nhân đôi; ứng dụng chỉ có trên máy này thì không bị đụng tới.
            take = {(d, exe) for d, exe, *_, sec in data["daily_usage"] if sec > current.get((d, exe), 0)}
            for table, cols in DAY_TABLES.items():
                names = [c for c, _ in cols]
                exe_at = names.index("exe_name")
                rows = [r for r in data[table] if (r[0], r[exe_at]) in take]
                # Bản cũ có thể thiếu bảng chi tiết: khi đó giữ phần chi tiết đang có thay vì xóa trắng
                db.conn.executemany(
                    f"DELETE FROM {table} WHERE date = ? AND exe_name = ?", list({(r[0], r[exe_at]) for r in rows})
                )
                db.conn.executemany(
                    f"INSERT OR REPLACE INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
                    rows,
                )
            # Giới hạn đang đặt trên máy này luôn được ưu tiên, chỉ thêm những giới hạn chưa có
            db.conn.executemany(
                """
                INSERT INTO app_limits (exe_name, app_name, limit_minutes) VALUES (?, ?, ?)
                ON CONFLICT(exe_name) DO UPDATE SET
                    app_name = excluded.app_name, limit_minutes = excluded.limit_minutes
                WHERE app_limits.limit_minutes <= 0
                """,
                limits,
            )
            # Đường dẫn .exe đang có trên máy này luôn được ưu tiên
            db.conn.executemany("INSERT OR IGNORE INTO app_paths (exe_name, exe_path) VALUES (?, ?)", paths)
            db.conn.executemany("INSERT OR IGNORE INTO site_hosts (site, host) VALUES (?, ?)", hosts)
            db.conn.commit()
            db.merge_private_sites()
            db.load_site_hosts()
        except Exception:
            db.conn.rollback()
            raise
    restored = {d for d, _ in take}
    return {"restored_days": len(restored), "kept_days": len({r[0] for r in data["daily_usage"]} - restored)}


def _restore_icons(z: zipfile.ZipFile, base_dir: str):
    for info in z.infolist():
        m = ICON_MEMBER_RE.match(info.filename)
        if not m or info.file_size > MAX_SMALL_BYTES:
            continue
        target = os.path.join(base_dir, m.group(1), m.group(2))
        if os.path.exists(target):
            continue
        try:
            raw = z.read(info)
            with Image.open(BytesIO(raw)) as img:
                img.verify()
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(raw)
        except Exception:
            continue  # Thiếu một biểu tượng không ảnh hưởng dữ liệu


def restore_backup_zip(db, zip_path: str, base_dir: str) -> dict:
    """Khôi phục dữ liệu từ .zip. Trả về thống kê và cấu hình Focus (để luồng giao diện áp dụng)."""
    try:
        z = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise BackupError("Không mở được tệp. Hãy chọn tệp .zip do ActionDash PC tạo ra.") from exc
    with z, tempfile.TemporaryDirectory(prefix="actiondash_") as tmp:
        names = set(z.namelist())
        if DB_IN_ZIP not in names:
            raise BackupError("Đây không phải tệp sao lưu của ActionDash PC (thiếu usage_log.db).")
        if z.getinfo(DB_IN_ZIP).file_size > MAX_DB_BYTES:
            raise BackupError("Tệp dữ liệu trong bản sao lưu quá lớn.")
        src_path = os.path.join(tmp, DB_IN_ZIP)
        with z.open(DB_IN_ZIP) as fin, open(src_path, "wb") as fout:
            shutil.copyfileobj(fin, fout)

        # Giữ lại dữ liệu hiện tại của máy này trước khi thay đổi
        safety_dir = os.path.join(base_dir, "backups")
        os.makedirs(safety_dir, exist_ok=True)
        safety = os.path.join(safety_dir, f"truoc_khi_khoi_phuc_{datetime.now():%Y%m%d_%H%M%S}.db")
        _snapshot_db(db, safety)

        try:
            result = _merge_database(db, src_path)
        except (sqlite3.DatabaseError, ValueError) as exc:
            raise BackupError(f"Dữ liệu trong tệp sao lưu không hợp lệ ({exc}). Chưa thay đổi gì.") from exc
        _restore_icons(z, base_dir)

        focus = None
        if CONFIG_IN_ZIP in names and z.getinfo(CONFIG_IN_ZIP).file_size <= MAX_SMALL_BYTES:
            try:
                loaded = json.loads(z.read(CONFIG_IN_ZIP).decode("utf-8"))
                if isinstance(loaded, dict):
                    focus = {k: loaded[k] for k in FOCUS_KEYS if k in loaded}
            except ValueError:
                pass
    result.update(safety_path=safety, focus=focus)
    return result
