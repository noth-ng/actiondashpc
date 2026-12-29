"""Test sao lưu, khôi phục và gộp dữ liệu.

Chạy:  .venv\\Scripts\\python.exe -m unittest discover tests

Mọi tệp đều nằm trong thư mục tạm, không đụng tới dữ liệu thật của ứng dụng.
"""
from contextlib import closing
import csv
from io import BytesIO
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock
import zipfile

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backup_transfer as bt
import usage_log
from usage_log import UsageDatabase

DAY = "2026-01-05"
OTHER_DAY = "2026-01-06"
real_backup_database = UsageDatabase.backup_database


def png(color="red") -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (32, 32), color).save(buf, "PNG")
    return buf.getvalue()


class TempCase(unittest.TestCase):
    def setUp(self):
        # Mở database sẽ tự sao lưu vào Documents của người dùng: tắt đi khi chạy test
        patcher = mock.patch.object(UsageDatabase, "backup_database", lambda self, **kw: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def path(self, *parts) -> str:
        return os.path.join(self.dir, *parts)

    def open_db(self, name: str) -> UsageDatabase:
        db = UsageDatabase(self.path(name))
        self.addCleanup(db.close)
        return db

    @staticmethod
    def add(db, exe, seconds, day=DAY, hour=9, site=None):
        db.record_tick(
            day, hour, exe, exe.removesuffix(".exe").title(), "Ứng dụng", seconds=seconds,
            sub_title=site, sub_category="Trang web" if site else None, is_web=bool(site),
        )

    @staticmethod
    def rows(db, table):
        return sorted(db.conn.execute(f"SELECT * FROM {table}").fetchall())

    def dump(self, db):
        return {t: self.rows(db, t) for t in (*bt.DAY_TABLES, "app_limits", "app_paths", "site_hosts")}

    @staticmethod
    def seconds(db, day=DAY):
        return dict(db.conn.execute("SELECT exe_name, seconds FROM daily_usage WHERE date = ?", (day,)))


class MergeTest(TempCase):
    def setUp(self):
        super().setUp()
        self.here = self.open_db("may_nay.db")
        self.saved = self.open_db("sao_luu.db")

    def merge(self):
        return bt._merge_database(self.here, self.saved.db_path)

    def test_keeps_app_that_is_only_on_this_computer(self):
        self.add(self.here, "moi.exe", 3000)
        self.add(self.saved, "cu.exe", 5000)
        result = self.merge()
        self.assertEqual(self.seconds(self.here), {"moi.exe": 3000, "cu.exe": 5000})
        self.assertEqual(result, {"restored_days": 1, "kept_days": 0})

    def test_longer_side_wins_for_each_app(self):
        self.add(self.here, "a.exe", 100)
        self.add(self.here, "b.exe", 900)
        self.add(self.saved, "a.exe", 700)
        self.add(self.saved, "b.exe", 200)
        self.merge()
        self.assertEqual(self.seconds(self.here), {"a.exe": 700, "b.exe": 900})

    def test_details_come_from_the_same_side_as_the_total(self):
        self.add(self.here, "chrome.exe", 100, hour=8, site="GitHub")
        self.add(self.saved, "chrome.exe", 400, hour=10, site="YouTube")
        self.add(self.saved, "chrome.exe", 300, hour=11, site="Gemini")
        self.merge()
        for table in bt.DAY_TABLES:
            self.assertEqual(self.rows(self.here, table), self.rows(self.saved, table), table)

    def test_restoring_twice_changes_nothing_more(self):
        self.add(self.here, "a.exe", 100)
        self.add(self.saved, "a.exe", 700, site="YouTube")
        self.add(self.saved, "b.exe", 50, day=OTHER_DAY)
        self.merge()
        once = self.dump(self.here)
        self.assertEqual(self.merge(), {"restored_days": 0, "kept_days": 2})
        self.assertEqual(self.dump(self.here), once)

    def test_keeps_limits_set_on_this_computer(self):
        self.add(self.saved, "a.exe", 10)
        self.here.set_limit("game.exe", "Game", 30)
        self.saved.set_limit("game.exe", "Game", 90)
        self.saved.set_limit("web::youtube", "YouTube", 45)
        self.merge()
        self.assertEqual(self.here.get_all_limits(), {"game.exe": 30, "web::youtube": 45})

    def test_keeps_program_paths_of_this_computer(self):
        for db, folder in ((self.here, "D:"), (self.saved, "C:")):
            db.record_tick(DAY, 9, "a.exe", "A", "Ứng dụng", exe_path=f"{folder}\\a.exe")
        self.merge()
        self.assertEqual(self.here.get_app_path("a.exe"), "D:\\a.exe")

    def test_keeps_details_when_old_backup_has_none(self):
        self.add(self.here, "chrome.exe", 100, site="GitHub")
        self.add(self.saved, "chrome.exe", 400)
        for table in ("window_usage", "web_hourly_usage"):
            self.saved.conn.execute(f"DROP TABLE {table}")
        self.saved.conn.commit()
        self.merge()
        self.assertEqual(self.seconds(self.here), {"chrome.exe": 400})
        self.assertEqual([r[2] for r in self.rows(self.here, "window_usage")], ["GitHub"])

    def test_private_sites_from_old_backup_are_renamed(self):
        self.add(self.saved, "chrome.exe", 60, site="YouTube (Ẩn danh)")
        self.add(self.saved, "chrome.exe", 40, site="GitHub (Ẩn danh)")
        self.merge()
        self.assertEqual([(r[2], r[4]) for r in self.rows(self.here, "window_usage")], [("Ẩn danh", 100)])
        self.assertEqual([(r[3], r[4]) for r in self.rows(self.here, "web_hourly_usage")], [("Ẩn danh", 100)])

    def test_failure_halfway_changes_nothing(self):
        self.add(self.here, "a.exe", 100)
        self.add(self.saved, "a.exe", 700)
        self.here.conn.execute(
            "CREATE TRIGGER hong BEFORE INSERT ON hourly_usage BEGIN SELECT RAISE(ABORT, 'hong'); END"
        )
        before = self.dump(self.here)
        with self.assertRaises(sqlite3.DatabaseError):
            self.merge()
        self.assertEqual(self.dump(self.here), before)


class ZipTest(TempCase):
    def setUp(self):
        super().setUp()
        self.old = self.open_db("may_cu.db")
        self.new = self.open_db("may_moi.db")
        self.zip = self.path("sao_luu.zip")
        self.base = self.path("app_moi")
        os.makedirs(self.base)

    def write_zip(self, files: dict):
        with zipfile.ZipFile(self.zip, "w") as z:
            for name, data in files.items():
                z.writestr(name, data)

    def db_bytes(self, db) -> bytes:
        snap = self.path("chup.db")
        bt._snapshot_db(db, snap)
        with open(snap, "rb") as f:
            return f.read()

    def restore(self):
        return bt.restore_backup_zip(self.new, self.zip, self.base)

    def test_backup_then_restore_on_empty_computer(self):
        self.add(self.old, "chrome.exe", 500, site="YouTube")
        self.add(self.old, "code.exe", 1200, day=OTHER_DAY, hour=14)
        self.old.set_limit("chrome.exe", "Chrome", 60)
        self.old.save_site_host("YouTube", "youtube.com")
        config = self.path("focus_config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({"pomo_focus_min": 40, "is_active": True}, f)
        old_base = self.path("app_cu")
        os.makedirs(os.path.join(old_base, "favicons"))
        with open(os.path.join(old_base, "favicons", "youtube.png"), "wb") as f:
            f.write(png())

        bt.create_backup_zip(self.old, self.zip, old_base, config)
        with zipfile.ZipFile(self.zip) as z:
            self.assertIsNone(z.testzip())
            self.assertLessEqual(
                {"usage_log.db", "Bao_cao_ActionDash.xlsx", "Chi_tiet_theo_ngay.csv", "focus_config.json"},
                set(z.namelist()),
            )
        self.assertFalse(os.path.exists(self.zip + ".tmp"))

        result = self.restore()
        self.assertEqual(self.dump(self.new), self.dump(self.old))
        self.assertEqual(self.new.site_hosts, {"youtube": "youtube.com"})
        self.assertEqual((result["restored_days"], result["kept_days"]), (2, 0))
        # Trạng thái bật/tắt Focus của máy cũ không được mang sang
        self.assertEqual(result["focus"], {"pomo_focus_min": 40})
        self.assertTrue(os.path.isfile(os.path.join(self.base, "favicons", "youtube.png")))

    def test_current_data_is_saved_before_restoring(self):
        self.add(self.new, "a.exe", 100)
        self.add(self.old, "a.exe", 700)
        self.write_zip({"usage_log.db": self.db_bytes(self.old)})
        safety = self.restore()["safety_path"]
        with closing(sqlite3.connect(safety)) as conn:
            self.assertEqual(conn.execute("SELECT exe_name, seconds FROM daily_usage").fetchall(), [("a.exe", 100)])

    def test_bad_files_are_refused_and_change_nothing(self):
        self.add(self.new, "a.exe", 100)
        self.add(self.old, "a.exe", 700)
        before = self.dump(self.new)
        good = self.db_bytes(self.old)
        cases = {
            "không phải zip": None,
            "thiếu database": {"khac.txt": b"x"},
            "database là rác": {"usage_log.db": b"rac" * 5000},
            "database bị cắt": {"usage_log.db": good[: len(good) // 2]},
            "database trống": {"usage_log.db": self.db_bytes(self.open_db("trong.db"))},
        }
        for name, files in cases.items():
            with self.subTest(name):
                if files is None:
                    with open(self.zip, "wb") as f:
                        f.write(b"khong phai zip")
                else:
                    self.write_zip(files)
                with self.assertRaises(bt.BackupError):
                    self.restore()
                self.assertEqual(self.dump(self.new), before)

    def test_icons_cannot_escape_or_overwrite(self):
        self.add(self.old, "a.exe", 10)
        os.makedirs(os.path.join(self.base, "favicons"))
        mine = os.path.join(self.base, "favicons", "co_san.png")
        with open(mine, "wb") as f:
            f.write(png("blue"))
        self.write_zip({
            "usage_log.db": self.db_bytes(self.old),
            "favicons/../../thoat.png": png(),
            "../thoat.png": png(),
            "favicons/con/thoat.png": png(),
            "favicons/chuong_trinh.exe": b"MZ",
            "favicons/gia.png": b"khong phai anh",
            "favicons/co_san.png": png("green"),
            "app_icons/tot.png": png(),
        })
        self.restore()
        found = sorted(
            os.path.relpath(os.path.join(folder, name), self.dir).replace(os.sep, "/")
            for folder, _, names in os.walk(self.dir) for name in names if name.endswith((".png", ".exe"))
        )
        self.assertEqual(found, ["app_moi/app_icons/tot.png", "app_moi/favicons/co_san.png"])
        with open(mine, "rb") as f:
            self.assertEqual(f.read(), png("blue"))

    def test_csv_text_is_not_run_as_formula(self):
        self.add(self.old, "chrome.exe", 60, site='=HYPERLINK("http://x")')
        target = self.path("chi_tiet.csv")
        bt._write_daily_csv(self.old.conn, target)
        with open(target, encoding="utf-8-sig", newline="") as f:
            titles = [row[3] for row in csv.reader(f)]
        self.assertIn('\'=HYPERLINK("http://x")', titles)
        self.assertFalse([t for t in titles if t.startswith("=")])

    def test_failed_backup_keeps_previous_zip(self):
        self.add(self.old, "a.exe", 10)
        with open(self.zip, "wb") as f:
            f.write(b"ban cu")
        with mock.patch.object(bt.os, "replace", side_effect=OSError("day o dia")):
            with self.assertRaises(OSError):
                bt.create_backup_zip(self.old, self.zip, self.base, self.path("khong_co.json"))
        with open(self.zip, "rb") as f:
            self.assertEqual(f.read(), b"ban cu")
        self.assertFalse(os.path.exists(self.zip + ".tmp"))


class DailyBackupTest(TempCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db("usage_log.db")
        self.add(self.db, "a.exe", 100)
        os.makedirs(self.path("Documents"))
        patcher = mock.patch.object(usage_log.os.path, "expanduser", lambda p: self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def backup(self, **kw):
        return real_backup_database(self.db, **kw)

    def saved_seconds(self, path):
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            return conn.execute("SELECT SUM(seconds) FROM daily_usage").fetchone()[0]

    def test_once_a_day_unless_forced(self):
        path = self.backup()
        self.assertTrue(path.startswith(self.dir))
        self.add(self.db, "a.exe", 50)
        self.assertIsNone(self.backup())
        self.assertEqual(self.saved_seconds(path), 100)
        self.backup(force=True)
        self.assertEqual(self.saved_seconds(path), 150)

    def test_failed_backup_keeps_previous_one(self):
        path = self.backup()
        self.add(self.db, "a.exe", 50)
        with mock.patch.object(usage_log.os, "replace", side_effect=OSError("day o dia")):
            with self.assertRaises(OSError):
                self.backup(force=True)
        self.assertEqual(self.saved_seconds(path), 100)
        self.assertEqual(os.listdir(os.path.dirname(path)), [os.path.basename(path)])

    def test_keeps_only_newest_copies(self):
        folder = self.path("Documents", "ActionDashPC_Backups")
        os.makedirs(folder)
        for day in range(1, 10):
            open(os.path.join(folder, f"usage_history_2020-01-0{day}.db"), "wb").close()
        open(os.path.join(folder, "ghi_chu.txt"), "wb").close()
        path = self.backup()
        left = sorted(os.listdir(folder))
        self.assertIn("ghi_chu.txt", left)
        self.assertIn(os.path.basename(path), left)
        self.assertEqual(len([n for n in left if n.endswith(".db")]), 7)
        self.assertNotIn("usage_history_2020-01-03.db", left)

    def test_backups_at_the_same_time(self):
        errors = []

        def run():
            try:
                self.backup(force=True)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.saved_seconds(self.backup(force=True)), 100)


class PrivateSitesTest(TempCase):
    def test_adds_up_and_leaves_documents_alone(self):
        db = self.open_db("usage_log.db")
        self.add(db, "chrome.exe", 60, site="YouTube (Ẩn danh)")
        self.add(db, "chrome.exe", 30, site="Ẩn danh")
        self.add(db, "chrome.exe", 20, site="GitHub")
        # Tên tài liệu của ứng dụng khác tình cờ có đuôi giống
        db.record_tick(DAY, 9, "word.exe", "Word", "Ứng dụng", sub_title="Ghi chú (Ẩn danh)", sub_category="Tệp")
        db.merge_private_sites()
        once = self.dump(db)
        self.assertEqual(
            sorted((r[2], r[4]) for r in once["window_usage"]),
            [("Ghi chú (Ẩn danh)", 1), ("GitHub", 20), ("Ẩn danh", 90)],
        )
        self.assertEqual(sorted((r[3], r[4]) for r in once["web_hourly_usage"]), [("GitHub", 20), ("Ẩn danh", 90)])
        db.merge_private_sites()
        self.assertEqual(self.dump(db), once)


if __name__ == "__main__":
    unittest.main()
