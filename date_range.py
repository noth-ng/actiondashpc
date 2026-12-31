"""Khoảng ngày tùy chọn: 30 ngày qua, cả tháng, hoặc từ ngày nào tới ngày nào."""
from datetime import date, timedelta
import math
import re

WEEKDAYS = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
WEEKDAY_NAMES = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
MAX_DAYS = 366 * 5
MAX_BARS = 31


def format_day(day: date) -> str:
    return f"{WEEKDAY_NAMES[day.weekday()]}, {day:%d/%m/%Y}"


def format_range(start: date, end: date) -> str:
    """'31/12/2026', '21/12 - 27/12/2026' hoặc '28/12/2026 - 03/01/2027' khi vắt qua hai năm."""
    if start == end:
        return f"{end:%d/%m/%Y}"
    return f"{start:%d/%m}{'' if start.year == end.year else f'/{start.year}'} - {end:%d/%m/%Y}"


def last_30_days(today: date) -> tuple[date, date]:
    return today - timedelta(days=29), today


def month_of(day: date) -> tuple[date, date]:
    first = day.replace(day=1)
    return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def is_whole_month(start: date, end: date) -> bool:
    return (start, end) == month_of(start)


def range_name(start: date, end: date, today: date) -> str:
    """Tên dễ đọc của khoảng ngày; khoảng tự chọn thì không có tên (chuỗi rỗng)."""
    if is_whole_month(start, end):
        return "Tháng này" if start <= today <= end else f"Tháng {start.month}/{start.year}"
    return "30 ngày qua" if (start, end) == last_30_days(today) else ""


def shift_range(start: date, end: date, step: int) -> tuple[date, date]:
    """Khoảng liền trước (step=-1) hoặc liền sau (step=1): cả tháng thì sang tháng kề bên."""
    if is_whole_month(start, end):
        return month_of(start - timedelta(days=1) if step < 0 else end + timedelta(days=1))
    span = (end - start + timedelta(days=1)) * step
    return start + span, end + span


def parse_day(text: str, today: date) -> date | None:
    """Đọc '5/12', '05/12/26' hoặc '05-12-2026'. Không ghi năm thì lấy lần gần nhất đã qua."""
    m = re.fullmatch(r"\s*(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?\s*", text)
    if not m:
        return None
    day, month = int(m[1]), int(m[2])
    year = int(m[3]) if m[3] else today.year
    try:
        found = date(year + 2000 if year < 100 else year, month, day)
        return found.replace(year=today.year - 1) if not m[3] and found > today else found
    except ValueError:
        return None


def _next_group(day: date, unit: str) -> date:
    if unit == "day":
        return day + timedelta(days=1)
    if unit == "week":
        return day + timedelta(days=7 - day.weekday())
    if unit == "month":
        return month_of(day)[1] + timedelta(days=1)
    return date(day.year + 1, 1, 1)


def group_days(start: date, end: date, totals: dict[str, int]) -> list[tuple[tuple[date, date], str, int]]:
    """Gộp số liệu từng ngày thành các cột: theo ngày, tuần, tháng hoặc năm, sao cho không quá 31 cột.

    Trả về [((ngày đầu, ngày cuối), nhãn dưới cột, số giây)]; nhãn thưa ra để không dính vào nhau.
    """
    for unit in ("day", "week", "month", "year"):
        groups, day = [], start
        while day <= end and len(groups) <= MAX_BARS:
            following = _next_group(day, unit)
            groups.append((day, min(end, following - timedelta(days=1))))
            day = following
        if len(groups) <= MAX_BARS:
            break

    sums = [0] * len(groups)
    idx = 0
    for day in sorted(date.fromisoformat(d) for d in totals):
        if start <= day <= end:
            while day > groups[idx][1]:
                idx += 1
            sums[idx] += int(totals[day.isoformat()] or 0)

    every, last_parent, rows = math.ceil(len(groups) / 8), None, []
    for number, (group, seconds) in enumerate(zip(groups, sums)):
        label, first = "", group[0]
        if number % every == 0:
            if unit == "year":
                label = str(first.year)
            else:
                main, parent = (f"T{first.month}", str(first.year)) if unit == "month" else (str(first.day), f"{first.month}/{first.year}")
                label = f"{main}\n{parent if parent != last_parent else ''}"
                last_parent = parent
        rows.append((group, label, seconds))
    return rows
