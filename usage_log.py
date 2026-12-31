from datetime import datetime, timedelta
import os
import sqlite3
import sys
import threading
import time

# Mọi trang mở trong cửa sổ ẩn danh đều ghi chung dưới một tên, không ghi là trang nào
PRIVATE_SITE_NAME = "Ẩn danh"
PRIVATE_SITE_SUFFIX = f" ({PRIVATE_SITE_NAME})"


def _get_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _resolve_db_path() -> str:
    base_dir = _get_base_dir()
    for name in ("usage_log.db", "usage_history.db", "screen_time.db", "actiondash.db"):
        candidate = os.path.join(base_dir, name)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(base_dir, "usage_log.db")

class UsageDatabase:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or _resolve_db_path()
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute("PRAGMA temp_store=MEMORY;")
        self.conn.execute("PRAGMA cache_size=-2000;")
        self._init_tables()
        self._ensure_schema_columns()
        self._migrate_legacy_if_needed()
        self.merge_private_sites()
        self.load_site_hosts()

        threading.Thread(target=self.backup_database, daemon=True).start()

    def backup_database(self, force: bool = False, keep_last: int = 7) -> str | None:
        docs_dir = os.path.join(os.path.expanduser("~"), "Documents")
        if os.path.isdir(docs_dir):
            backup_dir = os.path.join(docs_dir, "ActionDashPC_Backups")
        else:
            backup_dir = os.path.join(os.path.dirname(self.db_path), "backups")
        os.makedirs(backup_dir, exist_ok=True)

        today_tag = datetime.now().strftime("%Y-%m-%d")
        backup_path = os.path.join(backup_dir, f"usage_history_{today_tag}.db")

        if not force and os.path.exists(backup_path):
            return None

        # Chép ra tệp tạm rồi mới thay: tắt máy hay đầy ổ đĩa giữa chừng thì bản sao lưu cũ vẫn còn nguyên
        tmp_path = f"{backup_path}.{threading.get_ident()}.tmp"
        try:
            with self._lock:
                dst_conn = sqlite3.connect(tmp_path)
                try:
                    self.conn.backup(dst_conn)
                finally:
                    dst_conn.close()
            for attempt in range(20):
                try:
                    os.replace(tmp_path, backup_path)
                    break
                except PermissionError:  # Phần mềm diệt virus hoặc OneDrive có thể đang giữ tệp trong chốc lát
                    if attempt == 19:
                        raise
                    time.sleep(0.15)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

        try:
            backups = sorted(
                f for f in os.listdir(backup_dir)
                if f.startswith("usage_history_") and f.endswith(".db")
            )
            for old_file in backups[:-keep_last]:
                os.remove(os.path.join(backup_dir, old_file))
        except Exception:
            pass

        return backup_path

    def close(self):
        """Gộp nhật ký tạm vào tệp chính rồi đóng, gọi khi thoát hẳn ứng dụng."""
        with self._lock:
            self.conn.close()

    def _init_tables(self):
        with self._lock:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS daily_usage (
                    date TEXT NOT NULL,
                    exe_name TEXT NOT NULL,
                    app_name TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Ứng dụng',
                    seconds INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, exe_name)
                );

                CREATE TABLE IF NOT EXISTS hourly_usage (
                    date TEXT NOT NULL,
                    hour INTEGER NOT NULL,
                    exe_name TEXT NOT NULL,
                    seconds INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, hour, exe_name)
                );

                CREATE TABLE IF NOT EXISTS window_usage (
                    date TEXT NOT NULL,
                    exe_name TEXT NOT NULL,
                    sub_title TEXT NOT NULL,
                    sub_category TEXT NOT NULL DEFAULT 'Trình duyệt',
                    seconds INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, exe_name, sub_title)
                );

                CREATE TABLE IF NOT EXISTS web_hourly_usage (
                    date TEXT NOT NULL,
                    hour INTEGER NOT NULL,
                    exe_name TEXT NOT NULL,
                    sub_title TEXT NOT NULL,
                    seconds INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (date, hour, exe_name, sub_title)
                );

                CREATE TABLE IF NOT EXISTS app_limits (
                    exe_name TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL DEFAULT '',
                    limit_minutes INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS app_paths (
                    exe_name TEXT PRIMARY KEY,
                    exe_path TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS site_hosts (
                    site TEXT PRIMARY KEY,
                    host TEXT NOT NULL
                );
                """
            )
            self.conn.commit()

    def merge_private_sites(self):
        """Gộp các mục "YouTube (Ẩn danh)" do phiên bản trước ghi vào "Ẩn danh" và xóa tên trang đi."""
        like = f"%{PRIVATE_SITE_SUFFIX}"
        # Chỉ xét trình duyệt (chương trình có số liệu web), không đụng tới tên tài liệu của ứng dụng khác
        is_old = "sub_title LIKE ? AND exe_name IN (SELECT DISTINCT exe_name FROM web_hourly_usage)"
        with self._lock:
            if not self.conn.execute(
                f"SELECT EXISTS (SELECT 1 FROM window_usage WHERE {is_old})"
                " OR EXISTS (SELECT 1 FROM web_hourly_usage WHERE sub_title LIKE ?)",
                (like, like),
            ).fetchone()[0]:
                return
            self.conn.execute("PRAGMA secure_delete=ON")  # Ghi đè luôn tên cũ, không để sót trong tệp
            try:
                self.conn.execute(
                    f"""
                    INSERT INTO window_usage (date, exe_name, sub_title, sub_category, seconds)
                    SELECT date, exe_name, ?, 'Trang web', SUM(seconds) FROM window_usage
                    WHERE {is_old} GROUP BY date, exe_name
                    ON CONFLICT(date, exe_name, sub_title) DO UPDATE SET
                        seconds = window_usage.seconds + excluded.seconds
                    """,
                    (PRIVATE_SITE_NAME, like),
                )
                self.conn.execute(f"DELETE FROM window_usage WHERE {is_old}", (like,))
                self.conn.execute(
                    """
                    INSERT INTO web_hourly_usage (date, hour, exe_name, sub_title, seconds)
                    SELECT date, hour, exe_name, ?, SUM(seconds) FROM web_hourly_usage
                    WHERE sub_title LIKE ? GROUP BY date, hour, exe_name
                    ON CONFLICT(date, hour, exe_name, sub_title) DO UPDATE SET
                        seconds = web_hourly_usage.seconds + excluded.seconds
                    """,
                    (PRIVATE_SITE_NAME, like),
                )
                self.conn.execute("DELETE FROM web_hourly_usage WHERE sub_title LIKE ?", (like,))
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()

    def load_site_hosts(self):
        """Tên trang (chữ thường) -> tên miền, giữ sẵn trong RAM để không ghi đĩa lặp lại mỗi giây."""
        self.site_hosts = dict(self.conn.execute("SELECT site, host FROM site_hosts").fetchall())

    def save_site_host(self, site: str, host: str):
        site = site.strip().lower()
        known = self.site_hosts.get(site)
        # Giữ tên miền gốc nếu đã biết, không đổi qua lại giữa các tên miền con
        if not site or known == host or (known and host.endswith("." + known)):
            return
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO site_hosts (site, host) VALUES (?, ?)", (site, host))
            self.conn.commit()
        self.site_hosts[site] = host

    def get_app_path(self, exe_name: str) -> str | None:
        with self._lock:
            row = self.conn.execute("SELECT exe_path FROM app_paths WHERE exe_name = ?", (exe_name,)).fetchone()
        return row[0] if row else None

    def _get_columns(self, table_name: str) -> set[str]:
        return {
            row[1].lower()
            for row in self.conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        }

    def _ensure_schema_columns(self):
        """Tự động bổ sung cột và chỉ mục còn thiếu nếu tệp .db được tạo từ phiên bản cũ."""
        with self._lock:
            d_cols = self._get_columns("daily_usage")
            if "app_name" not in d_cols:
                self.conn.execute("ALTER TABLE daily_usage ADD COLUMN app_name TEXT NOT NULL DEFAULT ''")
                self.conn.execute("UPDATE daily_usage SET app_name = exe_name WHERE app_name = ''")
            if "category" not in d_cols:
                self.conn.execute("ALTER TABLE daily_usage ADD COLUMN category TEXT NOT NULL DEFAULT 'Ứng dụng'")
            if "seconds" not in d_cols:
                self.conn.execute("ALTER TABLE daily_usage ADD COLUMN seconds INTEGER NOT NULL DEFAULT 0")
                for alt in ("total_seconds", "duration", "time_spent"):
                    if alt in d_cols:
                        self.conn.execute(f"UPDATE daily_usage SET seconds = COALESCE({alt}, 0)")
                        break

            h_cols = self._get_columns("hourly_usage")
            if "seconds" not in h_cols:
                self.conn.execute("ALTER TABLE hourly_usage ADD COLUMN seconds INTEGER NOT NULL DEFAULT 0")
                for alt in ("total_seconds", "duration"):
                    if alt in h_cols:
                        self.conn.execute(f"UPDATE hourly_usage SET seconds = COALESCE({alt}, 0)")
                        break

            w_cols = self._get_columns("window_usage")
            if "sub_category" not in w_cols:
                self.conn.execute("ALTER TABLE window_usage ADD COLUMN sub_category TEXT NOT NULL DEFAULT 'Trình duyệt'")
            if "seconds" not in w_cols:
                self.conn.execute("ALTER TABLE window_usage ADD COLUMN seconds INTEGER NOT NULL DEFAULT 0")

            l_cols = self._get_columns("app_limits")
            if "app_name" not in l_cols:
                self.conn.execute("ALTER TABLE app_limits ADD COLUMN app_name TEXT NOT NULL DEFAULT ''")
                self.conn.execute("UPDATE app_limits SET app_name = exe_name WHERE app_name = ''")
            if "limit_minutes" not in l_cols:
                self.conn.execute("ALTER TABLE app_limits ADD COLUMN limit_minutes INTEGER NOT NULL DEFAULT 0")
                for alt in ("limit_min", "minutes", "daily_limit"):
                    if alt in l_cols:
                        self.conn.execute(f"UPDATE app_limits SET limit_minutes = COALESCE({alt}, 0)")
                        break

            p_cols = self._get_columns("app_paths")
            if "exe_path" not in p_cols:
                self.conn.execute("ALTER TABLE app_paths ADD COLUMN exe_path TEXT NOT NULL DEFAULT ''")
                for alt in ("path", "full_path"):
                    if alt in p_cols:
                        self.conn.execute(f"UPDATE app_paths SET exe_path = COALESCE({alt}, '')")
                        break

            for idx_sql in (
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_date_exe ON daily_usage(date, exe_name)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_hourly_date_hour_exe ON hourly_usage(date, hour, exe_name)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_window_date_exe_sub ON window_usage(date, exe_name, sub_title)",
            ):
                try:
                    self.conn.execute(idx_sql)
                except sqlite3.OperationalError:
                    pass

            self.conn.commit()

    def _migrate_legacy_if_needed(self):
        with self._lock:
            cur = self.conn.execute("SELECT COUNT(*) FROM daily_usage")
            if cur.fetchone()[0] > 0:
                return

            tables = {
                row[0]
                for row in self.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for legacy in ("app_usage", "usage_logs", "screen_time", "usage_records"):
                if legacy not in tables:
                    continue
                cols = self._get_columns(legacy)
                if {"date", "exe_name", "seconds"}.issubset(cols):
                    app_col = "app_name" if "app_name" in cols else "exe_name"
                    cat_col = "category" if "category" in cols else "'Khác'"
                    self.conn.execute(
                        f"""
                        INSERT OR IGNORE INTO daily_usage (date, exe_name, app_name, category, seconds)
                        SELECT date, exe_name, COALESCE({app_col}, exe_name), COALESCE({cat_col}, 'Khác'), SUM(seconds)
                        FROM {legacy}
                        GROUP BY date, exe_name
                        """
                    )
                    if "hour" in cols:
                        self.conn.execute(
                            f"""
                            INSERT OR IGNORE INTO hourly_usage (date, hour, exe_name, seconds)
                            SELECT date, hour, exe_name, SUM(seconds)
                            FROM {legacy}
                            GROUP BY date, hour, exe_name
                            """
                        )
                    self.conn.commit()
                    break

    def record_tick(
        self,
        date_str: str,
        hour: int,
        exe_name: str,
        app_name: str,
        category: str,
        exe_path: str | None = None,
        sub_title: str | None = None,
        sub_category: str | None = None,
        seconds: int = 1,
        is_web: bool = False,
    ):
        # "with conn": lưu một lần ở cuối, có lỗi giữa chừng thì hủy cả lượt để các bảng luôn khớp nhau
        with self._lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO daily_usage (date, exe_name, app_name, category, seconds)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(date, exe_name) DO UPDATE SET
                    app_name = excluded.app_name,
                    category = excluded.category,
                    seconds = daily_usage.seconds + excluded.seconds
                """,
                (date_str, exe_name, app_name, category, seconds),
            )

            self.conn.execute(
                """
                INSERT INTO hourly_usage (date, hour, exe_name, seconds)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date, hour, exe_name) DO UPDATE SET
                    seconds = hourly_usage.seconds + excluded.seconds
                """,
                (date_str, hour, exe_name, seconds),
            )

            if sub_title:
                clean_sub = sub_title.strip()
                if clean_sub:
                    self.conn.execute(
                        """
                        INSERT INTO window_usage (date, exe_name, sub_title, sub_category, seconds)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(date, exe_name, sub_title) DO UPDATE SET
                            sub_category = excluded.sub_category,
                            seconds = window_usage.seconds + excluded.seconds
                        """,
                        (date_str, exe_name, clean_sub, sub_category or category, seconds),
                    )
                    if is_web:
                        self.conn.execute(
                            """
                            INSERT INTO web_hourly_usage (date, hour, exe_name, sub_title, seconds)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(date, hour, exe_name, sub_title) DO UPDATE SET
                                seconds = web_hourly_usage.seconds + excluded.seconds
                            """,
                            (date_str, hour, exe_name, clean_sub, seconds),
                        )

            if exe_path:
                self.conn.execute(
                    """
                    INSERT INTO app_paths (exe_name, exe_path)
                    VALUES (?, ?)
                    ON CONFLICT(exe_name) DO UPDATE SET exe_path = excluded.exe_path
                    """,
                    (exe_name, exe_path),
                )

    def save_app_path(self, exe_name: str, exe_path: str):
        if not exe_name or not exe_path:
            return
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO app_paths (exe_name, exe_path)
                VALUES (?, ?)
                ON CONFLICT(exe_name) DO UPDATE SET exe_path = excluded.exe_path
                """,
                (exe_name, exe_path),
            )
            self.conn.commit()

    def set_limit(self, exe_name: str, app_name: str, limit_minutes: int):
        with self._lock:
            if limit_minutes <= 0:
                self.conn.execute("DELETE FROM app_limits WHERE exe_name = ?", (exe_name,))
            else:
                self.conn.execute(
                    """
                    INSERT INTO app_limits (exe_name, app_name, limit_minutes)
                    VALUES (?, ?, ?)
                    ON CONFLICT(exe_name) DO UPDATE SET
                        app_name = excluded.app_name,
                        limit_minutes = excluded.limit_minutes
                    """,
                    (exe_name, app_name, int(limit_minutes)),
                )
            self.conn.commit()

    def get_all_limits(self) -> dict[str, int]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT exe_name, limit_minutes FROM app_limits WHERE limit_minutes > 0"
            ).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    def get_limit_info(self, exe_name: str) -> tuple[str, int] | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT app_name, limit_minutes FROM app_limits WHERE exe_name = ? AND limit_minutes > 0",
                (exe_name,),
            ).fetchone()
        if not row:
            return None
        return str(row[0] or exe_name), int(row[1])

    def get_exe_seconds(self, date_str: str, exe_name: str) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COALESCE(seconds, 0) FROM daily_usage WHERE date = ? AND exe_name = ?",
                (date_str, exe_name),
            ).fetchone()
        return int(row[0]) if row else 0

    def get_window_titles_seconds(self, date_str: str, exe_names) -> list[tuple[str, int]]:
        """Thời gian theo tiêu đề, chỉ tính các tiến trình trong exe_names (chữ thường)."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT exe_name, sub_title, seconds FROM window_usage WHERE date = ?",
                (date_str,),
            ).fetchall()
        return [(str(r[1]), int(r[2])) for r in rows if str(r[0]).lower() in exe_names]

    def get_site_hour_sources(self, date_str: str, end_date: str) -> tuple[list, list, list]:
        """Số liệu để tính giờ dùng của từng trang web, đọc cùng một lúc để ba phần luôn khớp nhau.

        Trả về (ngày, exe, trang, giây), (ngày, giờ, exe, trang, giây) và (ngày, giờ, exe, giây).
        """
        with self._lock:
            return tuple(
                self.conn.execute(f"SELECT {cols} FROM {table} WHERE date BETWEEN ? AND ?", (date_str, end_date)).fetchall()
                for cols, table in (
                    ("date, exe_name, sub_title, seconds", "window_usage"),
                    ("date, hour, exe_name, sub_title, seconds", "web_hourly_usage"),
                    ("date, hour, exe_name, seconds", "hourly_usage"),
                )
            )

    def get_usage_dates(self, exe_name: str) -> set[str]:
        """Mọi ngày có dùng một ứng dụng."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT date FROM daily_usage WHERE exe_name = ? AND seconds > 0", (exe_name,)
            ).fetchall()
        return {str(r[0]) for r in rows}

    def get_title_dates(self) -> list[tuple[str, str, str]]:
        """Các dòng (ngày, exe, tên trang / cửa sổ) đã ghi từ trước tới nay."""
        with self._lock:
            return self.conn.execute(
                "SELECT date, exe_name, sub_title FROM window_usage WHERE seconds > 0"
            ).fetchall()

    def get_daily_summary(self, date_str: str, end_date: str | None = None) -> list[tuple]:
        """Thời gian của từng ứng dụng trong một ngày; có end_date thì cộng dồn đến hết ngày đó."""
        with self._lock:
            return self.conn.execute(
                """
                SELECT
                    d.exe_name,
                    COALESCE(NULLIF(d.app_name, ''), d.exe_name),
                    COALESCE(NULLIF(d.category, ''), 'Ứng dụng'),
                    d.total,
                    l.limit_minutes,
                    p.exe_path
                FROM (
                    -- Có MAX(date) thì SQLite lấy tên và loại của ngày mới nhất
                    SELECT exe_name, app_name, category, SUM(seconds) AS total, MAX(date)
                    FROM daily_usage
                    WHERE date BETWEEN ? AND ? AND seconds > 0
                    GROUP BY exe_name
                ) d
                LEFT JOIN app_limits l ON d.exe_name = l.exe_name
                LEFT JOIN app_paths p ON d.exe_name = p.exe_name
                ORDER BY d.total DESC
                """,
                (date_str, end_date or date_str),
            ).fetchall()

    def get_daily_window_breakdown(
        self, date_str: str, end_date: str | None = None
    ) -> dict[str, list[tuple[str, str, int]]]:
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT exe_name, sub_title, sub_category, SUM(seconds) AS total, MAX(date)
                FROM window_usage
                WHERE date BETWEEN ? AND ? AND seconds > 0
                GROUP BY exe_name, sub_title
                ORDER BY total DESC
                """,
                (date_str, end_date or date_str),
            ).fetchall()

        grouped: dict[str, list[tuple[str, str, int]]] = {}
        for exe_name, sub_title, sub_category, sec, _last_day in rows:
            grouped.setdefault(str(exe_name), []).append(
                (str(sub_title), str(sub_category), int(sec))
            )
        return grouped

    def get_daily_totals(self, start_date: str, end_date: str) -> dict[str, int]:
        """Tổng thời gian dùng máy của từng ngày có dữ liệu."""
        with self._lock:
            return dict(self.conn.execute(
                "SELECT date, SUM(seconds) FROM daily_usage WHERE date BETWEEN ? AND ? AND seconds > 0 GROUP BY date",
                (start_date, end_date),
            ).fetchall())

    def get_app_rows(self, start_date: str, end_date: str, exe_name: str | None = None) -> list[tuple[str, str, int]]:
        """(ngày, exe, số giây) của mọi ứng dụng, hoặc riêng một ứng dụng, trong khoảng ngày."""
        with self._lock:
            return self.conn.execute(
                "SELECT date, exe_name, seconds FROM daily_usage "
                "WHERE date BETWEEN ? AND ? AND seconds > 0 AND (? IS NULL OR exe_name = ?)",
                (start_date, end_date, exe_name, exe_name),
            ).fetchall()

    def get_title_rows(
        self, start_date: str, end_date: str, exe_name: str | None = None
    ) -> list[tuple[str, str, str, int]]:
        """(ngày, exe, tên trang / cửa sổ, số giây) trong khoảng ngày."""
        with self._lock:
            return self.conn.execute(
                "SELECT date, exe_name, sub_title, seconds FROM window_usage "
                "WHERE date BETWEEN ? AND ? AND seconds > 0 AND (? IS NULL OR exe_name = ?)",
                (start_date, end_date, exe_name, exe_name),
            ).fetchall()

    def get_hourly_distribution(
        self, date_str: str, exe_name: str | None = None, end_date: str | None = None
    ) -> dict[int, int]:
        """Số giây dùng trong từng khung giờ của một ngày; có end_date thì cộng dồn mọi ngày đến hết ngày đó."""
        end_date = end_date or date_str
        result = {h: 0 for h in range(24)}
        with self._lock:
            if exe_name:
                rows = self.conn.execute(
                    """
                    SELECT hour, SUM(seconds)
                    FROM hourly_usage
                    WHERE date BETWEEN ? AND ? AND exe_name = ?
                    GROUP BY hour
                    """,
                    (date_str, end_date, exe_name),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    """
                    SELECT hour, SUM(seconds)
                    FROM hourly_usage
                    WHERE date BETWEEN ? AND ?
                    GROUP BY hour
                    """,
                    (date_str, end_date),
                ).fetchall()

        for h, sec in rows:
            if 0 <= int(h) <= 23 and sec:
                result[int(h)] = int(sec)
        return result

    def get_week_range_summary(self, week_offset: int = 0):
        today = datetime.now().date()
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)
        sunday = monday + timedelta(days=6)
        day_names = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

        start_str = monday.strftime("%Y-%m-%d")
        end_str = sunday.strftime("%Y-%m-%d")

        with self._lock:
            rows = self.conn.execute(
                """
                SELECT date, SUM(seconds)
                FROM daily_usage
                WHERE date BETWEEN ? AND ?
                GROUP BY date
                """,
                (start_str, end_str),
            ).fetchall()

        totals_by_date = {r[0]: int(r[1] or 0) for r in rows}
        weekly_rows = []
        for idx in range(7):
            cur_d = monday + timedelta(days=idx)
            d_str = cur_d.strftime("%Y-%m-%d")
            weekly_rows.append((d_str, day_names[idx], totals_by_date.get(d_str, 0)))

        return weekly_rows, monday, sunday

    def get_recent_weeks_summary(self, week_offset: int = 0, count: int = 7) -> list[tuple[int, str, int]]:
        """Tổng thời gian của từng tuần, tuần cũ trước: (độ lệch tuần, ngày thứ Hai, số giây).

        Chia thành từng trang 'count' tuần tính từ tuần này; trả về trang có chứa week_offset.
        """
        newest = -((-week_offset) // count) * count
        today = datetime.now().date()
        this_monday = today - timedelta(days=today.weekday())
        offsets = range(newest - count + 1, newest + 1)
        mondays = [this_monday + timedelta(weeks=o) for o in offsets]
        with self._lock:
            by_date = dict(self.conn.execute(
                "SELECT date, SUM(seconds) FROM daily_usage WHERE date BETWEEN ? AND ? GROUP BY date",
                (mondays[0].isoformat(), (mondays[-1] + timedelta(days=6)).isoformat()),
            ).fetchall())
        return [
            (o, m.isoformat(), sum(int(by_date.get((m + timedelta(days=i)).isoformat()) or 0) for i in range(7)))
            for o, m in zip(offsets, mondays)
        ]
