from datetime import datetime
import os
import sqlite3
import sys

from screen_time import BROWSER_EXES, canonicalize_website
from usage_log import PRIVATE_SITE_NAME, PRIVATE_SITE_SUFFIX

# Thêm từ khóa của các tiêu đề cũ không chứa tên trang web vào đây (chữ thường):
CUSTOM_OLD_TITLE_MAP = {
    "tạo action": ("Gemini", "AI & Công cụ"),
    "actiondash": ("Gemini", "AI & Công cụ"),
    "#shorts": ("YouTube", "Giải trí"),
}

EXACT_OLD_TITLE_MAP = {
    "open": ("YouTube", "Giải trí"),
}


def map_old_title(raw_title: str) -> tuple[str, str]:
    if raw_title == PRIVATE_SITE_NAME or (raw_title or "").endswith(PRIVATE_SITE_SUFFIX):
        return PRIVATE_SITE_NAME, "Trang web"
    low = (raw_title or "").strip().lower()
    if low in EXACT_OLD_TITLE_MAP:
        return EXACT_OLD_TITLE_MAP[low]
    for kw, (brand, cat) in CUSTOM_OLD_TITLE_MAP.items():
        if kw in low:
            return brand, cat
    return canonicalize_website(raw_title)


# (Đã xóa bản định nghĩa map_old_title thứ hai ở đây: nó ghi đè bản trên và làm
#  EXACT_OLD_TITLE_MAP không bao giờ được dùng.)
DB_NAMES = ("usage_log.db", "usage_history.db", "screen_time.db", "actiondash.db")


def _has_window_usage_table(db_path: str) -> bool:
    try:
        conn = sqlite3.connect(db_path, timeout=5.0)
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='window_usage'"
        ).fetchone()
        conn.close()
        return row is not None
    except Exception:
        return False


def find_db_files() -> list[str]:
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return [os.path.abspath(sys.argv[1])]

    base = os.path.dirname(os.path.abspath(__file__))
    user_home = os.path.expanduser("~")
    search_dirs = [
        base,
        os.path.join(base, "dist"),
        os.path.dirname(base),
        os.path.join(user_home, "Desktop"),
        os.path.join(user_home, "Documents"),
        os.path.join(user_home, "Downloads"),
    ]

    found: list[str] = []
    seen: set[str] = set()

    for folder in search_dirs:
        if not os.path.isdir(folder):
            continue
        for name in DB_NAMES:
            candidate = os.path.normcase(os.path.abspath(os.path.join(folder, name)))
            if candidate not in seen and os.path.isfile(candidate) and _has_window_usage_table(candidate):
                seen.add(candidate)
                found.append(os.path.abspath(os.path.join(folder, name)))

    # Quét sâu thêm 2 cấp trong thư mục dự án và Desktop nếu vẫn chưa thấy
    if not found:
        for root_scan in (base, os.path.join(user_home, "Desktop")):
            if not os.path.isdir(root_scan):
                continue
            base_depth = root_scan.rstrip(os.sep).count(os.sep)
            for cur_root, dirs, files in os.walk(root_scan):
                if cur_root.count(os.sep) - base_depth >= 2:
                    dirs[:] = []
                for f in files:
                    if f.lower() in DB_NAMES:
                        full_p = os.path.abspath(os.path.join(cur_root, f))
                        norm_p = os.path.normcase(full_p)
                        if norm_p not in seen and _has_window_usage_table(full_p):
                            seen.add(norm_p)
                            found.append(full_p)

    return found


def migrate_db(db_path: str):
    print(f"\n=== Đang xử lý: {db_path} ===")
    backup_path = f"{db_path}.bak_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    # Dùng API sao lưu của SQLite: chép tệp .db đơn thuần sẽ thiếu dữ liệu mới còn nằm trong -wal
    src_conn = sqlite3.connect(db_path, timeout=15.0)
    dst_conn = sqlite3.connect(backup_path)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    print(f"[1] Đã sao lưu dữ liệu gốc tại: {backup_path}")

    conn = sqlite3.connect(db_path, timeout=15.0)
    try:
        cur = conn.cursor()
        # Khóa ghi từ trước khi đọc để app đang chạy không ghi xen vào rồi bị xóa mất
        cur.execute("BEGIN IMMEDIATE")
        rows = cur.execute(
            "SELECT date, exe_name, sub_title, sub_category, seconds FROM window_usage"
        ).fetchall()

        merged: dict[tuple[str, str, str], list] = {}
        renamed_rows = 0

        for date_str, exe_name, sub_title, sub_cat, sec in rows:
            if exe_name.lower() in BROWSER_EXES:
                new_title, new_cat = map_old_title(sub_title)
            else:
                new_title, new_cat = sub_title, sub_cat

            if new_title != sub_title:
                renamed_rows += 1

            key = (date_str, exe_name, new_title)
            if key not in merged:
                merged[key] = [new_cat or sub_cat, 0]
            merged[key][1] += int(sec or 0)

        cur.execute("DELETE FROM window_usage")
        cur.executemany(
            """
            INSERT INTO window_usage (date, exe_name, sub_title, sub_category, seconds)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (d, exe, title, info[0], info[1])
                for (d, exe, title), info in merged.items()
            ],
        )
        conn.commit()
        print(f"[2] Đã gộp {len(rows)} dòng cũ thành {len(merged)} dòng chuẩn (đổi tên {renamed_rows} dòng).")

        remaining = cur.execute(
            """
            SELECT sub_title, SUM(seconds) AS total_s
            FROM window_usage
            WHERE LOWER(exe_name) IN ({})
            GROUP BY sub_title
            ORDER BY total_s DESC
            """.format(",".join("?" for _ in BROWSER_EXES)),
            tuple(BROWSER_EXES),
        ).fetchall()

        print("[3] Danh sách trang web/tab sau khi gộp:")
        for title, total_s in remaining:
            print(f"    - {title}: {total_s // 60}p {total_s % 60}s")
    finally:
        conn.close()


if __name__ == "__main__":
    db_files = find_db_files()
    if not db_files:
        print("Vẫn chưa tự tìm thấy tệp .db. Hãy truyền đường dẫn trực tiếp theo mẫu:")
        print('python fix_old_data.py "C:\\duong\\dan\\toi\\usage_log.db"')
    else:
        for path in db_files:
            migrate_db(path)