"""Test khoảng ngày, số liệu theo khoảng, ảnh tổng kết và phím tắt của bản 1.2.

Chạy:  .venv\\Scripts\\python.exe -m unittest discover tests
"""
from datetime import date, timedelta
import threading
import unittest
from unittest import mock

from PIL import Image

from test_backup import TempCase
import date_range as dr
from focus_mode import FocusModeManager
import hotkeys
import main
import recap

TODAY = date(2027, 1, 2)


class DateRangeTest(unittest.TestCase):
    def test_parse_day(self):
        cases = {
            "31/12/2026": date(2026, 12, 31), " 1-1-27 ": date(2027, 1, 1), "5.12": date(2026, 12, 5),
            "2/1": TODAY, "29/2/2027": None, "abc": None, "": None, "1/13/2026": None,
        }
        for text, expected in cases.items():
            self.assertEqual(dr.parse_day(text, TODAY), expected, text)

    def test_names_and_shift(self):
        month = dr.month_of(TODAY)
        self.assertEqual(month, (date(2027, 1, 1), date(2027, 1, 31)))
        self.assertEqual(dr.range_name(*month, TODAY), "Tháng này")
        before = dr.shift_range(*month, -1)
        self.assertEqual(dr.range_name(*before, TODAY), "Tháng 12/2026")
        self.assertEqual(dr.shift_range(*before, 1), month)
        days = dr.last_30_days(TODAY)
        self.assertEqual(dr.range_name(*days, TODAY), "30 ngày qua")
        self.assertEqual(dr.shift_range(*days, -1)[1], days[0] - timedelta(days=1))

    def test_year_is_always_shown(self):
        self.assertEqual(dr.format_range(date(2026, 12, 28), date(2027, 1, 3)), "28/12/2026 - 03/01/2027")
        self.assertEqual(dr.format_range(date(2026, 12, 21), date(2026, 12, 27)), "21/12 - 27/12/2026")
        self.assertEqual(dr.format_range(TODAY, TODAY), "02/01/2027")
        self.assertEqual(dr.format_day(date(2027, 1, 3)), "Chủ nhật, 03/01/2027")

    def test_groups_cover_every_day_once(self):
        for length in (1, 7, 30, 31, 32, 60, 217, 218, 400, 943, 1000, dr.MAX_DAYS):
            start = TODAY - timedelta(days=length - 1)
            totals = {(start + timedelta(days=i)).isoformat(): i + 1 for i in range(length)}
            rows = dr.group_days(start, TODAY, totals)
            self.assertLessEqual(len(rows), dr.MAX_BARS, length)
            self.assertEqual(sum(r[2] for r in rows), sum(totals.values()), length)
            self.assertEqual((rows[0][0][0], rows[-1][0][1]), (start, TODAY))
            for left, right in zip(rows, rows[1:]):
                self.assertEqual(right[0][0] - left[0][1], timedelta(days=1))


class RangeDataTest(TempCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db("a.db")
        for day, site, sec in (("2026-01-05", "YouTube", 100), ("2026-01-06", "YouTube", 50), ("2026-01-06", "GitHub", 70)):
            self.add(self.db, "chrome.exe", sec, day, site=site)
        self.add(self.db, "chrome.exe", 30, "2026-01-06")
        self.add(self.db, "code.exe", 500, "2026-01-05", hour=23)
        self.add(self.db, "code.exe", 300, "2026-01-07", hour=23)
        self.add(self.db, "code.exe", 999, "2026-02-01")

    def items(self, start, end):
        rows = main.build_unified_items(
            self.db.get_daily_summary(start, end), self.db.get_daily_window_breakdown(start, end), {}
        )[0]
        return {item["key"]: item["seconds"] for item in rows}

    def test_range_equals_sum_of_days(self):
        summed = {}
        for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
            for key, sec in self.items(day, day).items():
                summed[key] = summed.get(key, 0) + sec
        self.assertEqual(self.items("2026-01-05", "2026-01-07"), summed)
        self.assertEqual(sum(self.db.get_daily_totals("2026-01-05", "2026-01-07").values()), sum(summed.values()))

    def test_item_days_match_list(self):
        for key, sec in self.items("2026-01-05", "2026-01-07").items():
            days = main.get_item_day_totals(self.db, key, "2026-01-05", "2026-01-07")
            self.assertEqual(sum(days.values()), sec, key)

    def test_recap(self):
        week = (date(2026, 1, 5), date(2026, 1, 11))
        items = main.build_unified_items(
            self.db.get_daily_summary("2026-01-05", "2026-01-11"),
            self.db.get_daily_window_breakdown("2026-01-05", "2026-01-11"), {},
        )[0]
        data = recap.collect(self.db, *week, date(2026, 3, 1), items)
        self.assertEqual((data["total"], data["peak_hour"], data["before"]), (1050, 23, 0))
        image = recap.render(data, Image.new("RGBA", (32, 32)), lambda _item: Image.new("RGBA", (32, 32)))
        self.assertEqual(image.size, (1080, 1920))
        self.assertIsNone(recap.collect(self.db, date(2025, 1, 6), date(2025, 1, 12), TODAY, []))

    def test_goal_streak(self):
        days = ["2026-01-05", "2026-01-06", "2026-01-07"]
        self.assertEqual(recap.goal_days(self.db, days), (0, 0, 0))
        with mock.patch.object(self.db, "get_all_limits", lambda: {"code.exe": 6}):  # 360 giây
            self.assertEqual(recap.goal_days(self.db, days), (2, 2, 3))
        with mock.patch.object(self.db, "get_all_limits", lambda: {"web::youtube": 1}):
            self.assertEqual(recap.goal_days(self.db, days), (2, 2, 3))

    def test_recap_hides_private_sites(self):
        self.add(self.db, "chrome.exe", 5000, "2026-01-05", site="Ẩn danh")
        items = main.build_unified_items(
            self.db.get_daily_summary("2026-01-05"), self.db.get_daily_window_breakdown("2026-01-05"), {}
        )[0]
        self.assertEqual(items[0]["name"], "Ẩn danh")
        data = recap.collect(self.db, date(2026, 1, 5), date(2026, 1, 11), TODAY, items)
        self.assertNotIn("Ẩn danh", [item["name"] for item in data["top"]])


class HotkeyTest(unittest.TestCase):
    def setUp(self):
        # Không giữ phím thật khi chạy test
        self.user32 = mock.Mock(wraps=hotkeys._user32)
        self.user32.RegisterHotKey = mock.Mock(return_value=1)
        self.user32.UnregisterHotKey = mock.Mock(return_value=1)
        patcher = mock.patch.object(hotkeys, "_user32", self.user32)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_press_and_stop(self):
        pressed = threading.Event()
        keys = hotkeys.GlobalHotkeys({"focus": pressed.set})
        self.assertEqual(keys.start({"focus": "Ctrl+Shift+F9"}), [])
        flags = hotkeys.MOD_CONTROL | hotkeys.MOD_SHIFT | hotkeys.MOD_NOREPEAT
        self.user32.RegisterHotKey.assert_called_once_with(None, 1, flags, 0x78)
        thread = keys._thread
        hotkeys._user32.PostThreadMessageW(keys._thread_id, hotkeys.WM_HOTKEY, 1, 0)
        self.assertTrue(pressed.wait(2))
        keys.stop()
        self.assertFalse(thread.is_alive())
        self.user32.UnregisterHotKey.assert_called_once()

    def test_taken_and_disabled_keys(self):
        self.user32.RegisterHotKey.side_effect = [0, 1]
        keys = hotkeys.GlobalHotkeys({"focus": print, "pomodoro": print})
        self.assertEqual(keys.start(hotkeys.DEFAULT_HOTKEYS), ["focus"])
        self.assertEqual(keys.start({"focus": "", "pomodoro": ""}), [])
        self.assertFalse(keys.active)  # Tắt hết thì không cần luồng nào

    def test_combo_rules(self):
        ctrl, alt, shift = hotkeys.MOD_CONTROL, hotkeys.MOD_ALT, hotkeys.MOD_SHIFT
        good = {(ctrl | alt, 0x46): "Ctrl+Alt+F", (ctrl, 0x78): "Ctrl+F9", (alt | shift, 0x31): "Alt+Shift+1"}
        for keys, combo in good.items():
            self.assertEqual(hotkeys.combo_from_key(*keys), (combo, ""))
            self.assertEqual(hotkeys.parse_combo(combo), keys)
        # Ctrl+C, Ctrl+F, phím F, Shift+A, Alt+F4, Ctrl+Home, Ctrl+Alt+Delete
        bad = ((ctrl, 0x43), (ctrl, 0x46), (0, 0x46), (shift, 0x41), (alt, 0x73), (ctrl, 0x24), (ctrl | alt, 0x2E))
        for keys in bad:
            combo, error = hotkeys.combo_from_key(*keys)
            self.assertTrue(error and not combo, keys)

    def test_clean_hotkeys(self):
        default = hotkeys.DEFAULT_HOTKEYS
        for broken in (None, [], {}, {"focus": 5, "pomodoro": "Ctrl+C"}, {"focus": "+"}):
            self.assertEqual(hotkeys.clean_hotkeys(broken), default)
        self.assertEqual(hotkeys.clean_hotkeys({"focus": "Ctrl+Alt+P"}), {"focus": "Ctrl+Alt+P", "pomodoro": ""})
        self.assertEqual(hotkeys.clean_hotkeys({"focus": ""}), {"focus": "", "pomodoro": "Ctrl+Alt+P"})


class HotkeySettingsTest(TempCase):
    def test_saved_and_kept_after_restore(self):
        path = self.path("focus_config.json")
        manager = FocusModeManager(path)
        manager.hotkeys = {"focus": "Ctrl+Shift+F9", "pomodoro": ""}
        manager.save()
        manager = FocusModeManager(path)
        manager.apply_imported_settings({"pomo_focus_min": 40})
        self.assertEqual(FocusModeManager(path).hotkeys, {"focus": "Ctrl+Shift+F9", "pomodoro": ""})
        self.assertEqual(manager.pomo_focus_min, 40)


class SearchTest(unittest.TestCase):
    def test_fold_text(self):
        self.assertEqual(main.fold_text("Tài liệu Đồ án"), "tai lieu do an")


if __name__ == "__main__":
    unittest.main()
