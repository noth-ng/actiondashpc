"""Ảnh tổng kết tuần / tháng để khoe với bạn bè: vẽ thẳng bằng Pillow, chỉ nạp khi bấm nút."""
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from date_range import WEEKDAY_NAMES, WEEKDAYS, format_range, is_whole_month, shift_range
from screen_time import BROWSER_EXES, canonicalize_website
from usage_log import PRIVATE_SITE_NAME

WIDTH, HEIGHT, MARGIN = 1080, 1920, 60
WHITE, SOFT, FAINT = "#FFFFFF", "#C9C6E8", "#4A4580"
CARD = (255, 255, 255, 22)
GOLD, GREEN, ORANGE, VIOLET = "#FFD166", "#5EEAA5", "#FF9F68", "#A78BFA"

NIGHT_HOURS = (22, 23, 0, 1, 2, 3)
EARLY_HOURS = (5, 6, 7)

# (biểu tượng, danh hiệu, các loại hoạt động, tỷ lệ thời gian tối thiểu, lời giải thích)
ACTIVITY_TITLES = (
    ("⚔", "Chiến thần code", {"Lập trình"}, 0.25, "thời gian dành cho lập trình"),
    ("🎮", "Game thủ chính hiệu", {"Trò chơi"}, 0.25, "thời gian dành cho trò chơi"),
    ("🎬", "Thánh giải trí", {"Giải trí"}, 0.30, "thời gian xem phim, nghe nhạc, giải trí"),
    ("💬", "Đại sứ mạng xã hội", {"Mạng xã hội", "Liên lạc", "Diễn đàn"}, 0.25, "thời gian trò chuyện, lướt mạng xã hội"),
    ("🐝", "Ong chăm việc", {"Văn phòng", "Làm việc", "Email"}, 0.25, "thời gian dành cho công việc"),
    ("📚", "Học bá", {"Học tập", "Tra cứu"}, 0.15, "thời gian học tập, tra cứu"),
    ("🎨", "Phù thủy đồ họa", {"Đồ họa"}, 0.15, "thời gian dành cho đồ họa"),
    ("🤖", "Bạn thân của AI", {"AI & Công cụ"}, 0.15, "thời gian làm việc cùng AI"),
)


def format_hours(seconds: int) -> str:
    hours, minutes = divmod(int(seconds) // 60, 60)
    if hours:
        return f"{hours} giờ {minutes} phút" if minutes else f"{hours} giờ"
    return f"{minutes} phút" if minutes else f"{int(seconds)} giây"


# --- Tính số liệu ---
def goal_days(db, days: list[str]) -> tuple[int, int, int]:
    """(chuỗi dài nhất, số ngày giữ được, số ngày có dùng máy): ngày giữ được là không mục nào chạm giới hạn."""
    limits = {key: minutes * 60 for key, minutes in db.get_all_limits().items() if minutes}
    if not limits or not days:
        return 0, 0, 0
    used: dict[tuple[str, str], int] = {}
    for day, exe, sec in db.get_app_rows(days[0], days[-1]):
        used[day, exe] = sec
    if any(key.startswith("web::") for key in limits):
        for day, exe, title, sec in db.get_title_rows(days[0], days[-1]):
            if exe.lower() in BROWSER_EXES:
                key = (day, f"web::{canonicalize_website(title)[0].strip().lower()}")
                used[key] = used.get(key, 0) + sec
    longest = run = kept = 0
    for day in days:
        if all(used.get((day, key), 0) < limit for key, limit in limits.items()):
            run, kept = run + 1, kept + 1
            longest = max(longest, run)
        else:
            run = 0
    return longest, kept, len(days)


def pick_titles(hours: dict[int, int], by_category: dict[str, int], average: int, goals: tuple[int, int, int]) -> list:
    """Danh hiệu [(biểu tượng, tên, lý do)], hợp nhất đứng đầu."""
    total_hours, total = sum(hours.values()) or 1, sum(by_category.values()) or 1
    found = []

    def consider(emoji, title, share, needed, reason):
        if share >= needed:
            found.append((share / needed, emoji, title, f"{share:.0%} {reason}"))

    consider("🦉", "Cú đêm bền bỉ", sum(hours[h] for h in NIGHT_HOURS) / total_hours, 0.25, "thời gian dùng máy sau 22 giờ")
    consider("🌅", "Chim dậy sớm", sum(hours[h] for h in EARLY_HOURS) / total_hours, 0.20, "thời gian dùng máy từ 5 đến 8 giờ sáng")
    for emoji, title, categories, needed, reason in ACTIVITY_TITLES:
        consider(emoji, title, sum(by_category.get(c, 0) for c in categories) / total, needed, reason)
    _longest, kept, days = goals
    if days >= 3 and kept == days:
        found.append((1.6, "🏆", "Bậc thầy kỷ luật", f"Cả {days} ngày đều dùng trong giới hạn đã đặt"))
    if average >= 8 * 3600:
        found.append((average / (8 * 3600), "🔥", "Thợ cày màn hình", f"Trung bình {format_hours(average)} mỗi ngày"))
    elif average <= 2 * 3600:
        found.append((1.0, "🍃", "Người tối giản", f"Trung bình chỉ {format_hours(average)} mỗi ngày"))
    found.sort(key=lambda f: -f[0])
    return [f[1:] for f in found] or [("⚖", "Người cân bằng", "Mỗi thứ một chút, không quá đà việc gì")]


def collect(db, start: date, end: date, today: date, items: list[dict]) -> dict | None:
    """Gom số liệu cho ảnh; None nếu khoảng này chưa có dữ liệu. items: danh sách ứng dụng và trang web đã gộp."""
    last = min(end, today)
    totals = {day: int(sec) for day, sec in db.get_daily_totals(start.isoformat(), last.isoformat()).items()}
    total = sum(totals.values())
    if total <= 0:
        return None

    # Tuần / tháng chưa hết thì so với đúng chừng ấy ngày của kỳ trước
    before_start, before_end = shift_range(start, end, -1)
    if last < end:
        before_end = min(before_end, before_start + (last - start))
    before = sum(db.get_daily_totals(before_start.isoformat(), before_end.isoformat()).values())

    by_category: dict[str, int] = {}
    for item in items:
        category = canonicalize_website(item["name"])[1] if item["is_web"] else item["category"]
        by_category[category] = by_category.get(category, 0) + item["seconds"]

    hours = db.get_hourly_distribution(start.isoformat(), end_date=last.isoformat())
    goals = goal_days(db, sorted(totals))
    average = total // len(totals)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return {
        "start": start, "end": end, "is_month": is_whole_month(start, end), "ongoing": last < end,
        "total": total, "average": average, "before": before,
        "days": [(d, totals.get(d.isoformat(), 0)) for d in days],
        "peak_hour": max(hours, key=hours.get), "peak_seconds": max(hours.values()),
        "goals": goals, "titles": pick_titles(hours, by_category, average, goals),
        # Trang mở ẩn danh thì không đưa vào ảnh để chia sẻ
        "top": [item for item in items if item["name"] != PRIVATE_SITE_NAME][:5],
    }


# --- Vẽ ---
def _font(size: int, *names: str) -> ImageFont.FreeTypeFont:
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _regular(size: int):
    return _font(size, "segoeui.ttf", "arial.ttf")


def _bold(size: int):
    return _font(size, "segoeuib.ttf", "arialbd.ttf")


class _Painter:
    def __init__(self):
        # Nền: vài đốm màu vẽ ở cỡ nhỏ rồi phóng lên, vừa mượt vừa đỡ tốn RAM
        small = Image.new("RGB", (108, 192), "#17123A")
        draw = ImageDraw.Draw(small)
        for (x, y, r), color in (((95, 12, 50), "#5B2A86"), ((5, 80, 42), "#1D3B7A"), ((100, 180, 55), "#7A2A62")):
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
        self.img = small.filter(ImageFilter.GaussianBlur(26)).resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC)
        self.draw = ImageDraw.Draw(self.img)

    def box(self, x0, y0, x1, y1, radius, fill):
        """Hình chữ nhật bo góc, viền mịn; fill có thể trong suốt (r, g, b, a)."""
        w, h = max(1, round(x1 - x0)), max(1, round(y1 - y0))
        alpha = fill[3] if isinstance(fill, tuple) else 255
        mask = Image.new("L", (w * 3, h * 3))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 3 - 1, h * 3 - 1), min(radius, w / 2, h / 2) * 3, fill=alpha)
        color = fill[:3] if isinstance(fill, tuple) else fill
        self.img.paste(color, (round(x0), round(y0), round(x0) + w, round(y0) + h), mask.resize((w, h), Image.Resampling.BOX))

    def text(self, x, y, text, font, fill=WHITE, anchor="ls", width=None):
        if width:
            while len(text) > 1 and font.getlength(text) > width:
                text = text.rstrip("…")[:-1].rstrip() + "…"
        self.draw.text((x, y), text, font=font, fill=fill, anchor=anchor)

    def fitted(self, x, y, text, size, width, fill=WHITE):
        """Chữ đậm to nhất có thể mà vẫn vừa bề rộng."""
        while size > 20 and _bold(size).getlength(text) > width:
            size -= 4
        self.text(x, y, text, _bold(size), fill, width=width)

    def emoji(self, x, y, char, size):
        try:
            font = ImageFont.truetype("seguiemj.ttf", size)
        except OSError:
            return
        self.draw.text((x, y), char, font=font, embedded_color=True, anchor="mm")

    def icon(self, x, y, icon, size):
        icon = icon.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        self.img.paste(icon, (x, y), icon)


def render(data: dict, app_icon: Image.Image, get_icon) -> Image.Image:
    """Vẽ ảnh 1080 x 1920. get_icon(mục) trả về icon của ứng dụng hoặc trang web."""
    p = _Painter()
    left, right = MARGIN, WIDTH - MARGIN
    start, end = data["start"], data["end"]
    period = "tháng" if data["is_month"] else "tuần"

    p.icon(left, 56, app_icon, 60)
    p.text(left + 78, 98, "ActionDash PC", _bold(32))
    p.text(right, 98, format_range(start, end), _regular(30), SOFT, "rs")

    title = f"TỔNG KẾT THÁNG {start:%m/%Y}" if data["is_month"] else f"TỔNG KẾT TUẦN {start.isocalendar()[1]}"
    p.text(left, 200, title, _bold(40), GOLD)
    p.fitted(left, 318, format_hours(data["total"]), 116, right - left)
    _draw_comparison(p, data, left, 382, period)

    # Danh hiệu
    titles = data["titles"]
    p.box(left, 424, right, 654, 36, (255, 209, 102, 38))
    p.emoji(left + 112, 539, titles[0][0], 128)
    p.text(left + 214, 484, "DANH HIỆU CỦA BẠN", _bold(24), GOLD)
    p.fitted(left + 214, 550, titles[0][1], 56, right - left - 250)
    p.text(left + 214, 594, titles[0][2], _regular(27), SOFT, width=right - left - 250)
    if len(titles) > 1:
        p.text(left + 214, 632, "Kèm theo: " + ", ".join(t[1] for t in titles[1:3]), _regular(24), SOFT, width=right - left - 250)

    _draw_days(p, data, left, 684, right, 1014)
    _draw_top(p, data, left, 1044, right, 1572, get_icon)
    _draw_facts(p, data, left, 1602, right, 1806)
    p.text(WIDTH / 2, 1868, f"Trung bình {format_hours(data['average'])} mỗi ngày có dùng máy", _regular(27), SOFT, "ms")
    return p.img


def _draw_comparison(p, data, x, y, period):
    before = data["before"]
    if not before:
        p.text(x, y, f"Chưa có số liệu {period} trước để so sánh", _regular(30), SOFT)
        return
    change = (data["total"] - before) / before
    same_days = "cùng kỳ " if data["ongoing"] else ""
    if abs(change) < 0.005:
        p.text(x, y, f"Ngang với {same_days}{period} trước", _regular(30), SOFT)
        return
    color, up = (ORANGE, True) if change > 0 else (GREEN, False)
    top, bottom = y - 22, y - 2
    p.draw.polygon([(x, bottom), (x + 24, bottom), (x + 12, top)] if up else [(x, top), (x + 24, top), (x + 12, bottom)], fill=color)
    text = f"{'Nhiều' if up else 'Ít'} hơn {abs(change):.0%} so với {same_days}{period} trước"
    p.text(x + 36, y, text, _bold(30), color)


def _draw_days(p, data, x0, y0, x1, y1):
    p.box(x0, y0, x1, y1, 32, CARD)
    p.text(x0 + 32, y0 + 50, "TỪNG NGÀY", _bold(24), SOFT)
    days = data["days"]
    peak = max(sec for _day, sec in days)
    step = (x1 - x0 - 64) / len(days)
    width = min(76, step * 0.66)
    base, full = y1 - 52, y1 - y0 - 160
    for number, (day, sec) in enumerate(days):
        cx = x0 + 32 + step * (number + 0.5)
        top = base - max(6, full * sec / peak) if sec else base - 4
        best = sec == peak
        p.box(cx - width / 2, top, cx + width / 2, base, 12, GOLD if best else VIOLET if sec else FAINT)
        if len(days) <= 7:
            p.text(cx, base + 34, WEEKDAYS[day.weekday()], _bold(24) if best else _regular(24), WHITE if best else SOFT, "ms")
            if sec:
                minutes = sec // 60
                p.text(cx, top - 12, f"{minutes // 60}g{minutes % 60:02d}" if minutes >= 60 else f"{minutes}p", _regular(23), anchor="ms")
        elif day.day == 1 or day.day % 5 == 0:
            p.text(cx, base + 34, str(day.day), _regular(22), SOFT, "ms")


def _draw_top(p, data, x0, y0, x1, y1, get_icon):
    p.box(x0, y0, x1, y1, 32, CARD)
    p.text(x0 + 32, y0 + 50, "DÙNG NHIỀU NHẤT", _bold(24), SOFT)
    top = data["top"]
    for number, item in enumerate(top):
        y = y0 + 76 + number * 88
        p.icon(x0 + 32, y + 6, get_icon(item), 60)
        time_text = format_hours(item["seconds"])
        time_font = _bold(28)
        bar_x0, bar_x1 = x0 + 116, x1 - 32
        p.text(bar_x1, y + 36, time_text, time_font, GOLD if number == 0 else WHITE, "rs")
        p.text(bar_x0, y + 36, item["name"], _bold(30), width=bar_x1 - bar_x0 - time_font.getlength(time_text) - 24)
        p.box(bar_x0, y + 52, bar_x1, y + 62, 5, FAINT)
        share = item["seconds"] / top[0]["seconds"]
        p.box(bar_x0, y + 52, bar_x0 + max(10, (bar_x1 - bar_x0) * share), y + 62, 5, GOLD if number == 0 else VIOLET)


def _draw_facts(p, data, x0, y0, x1, y1):
    used = [(day, sec) for day, sec in data["days"] if sec]
    busiest, busiest_sec = max(used, key=lambda d: d[1])
    lightest, lightest_sec = min(used, key=lambda d: d[1])

    def day_fact(label, day, sec):
        minutes = sec // 60
        short = f"{minutes // 60}g{minutes % 60:02d}" if minutes >= 60 else f"{minutes}p"
        return label, WEEKDAY_NAMES[day.weekday()], f"{day:%d/%m/%Y} • {short}"

    longest, kept, days = data["goals"]
    if days:
        goal = ("GIỮ GIỚI HẠN", f"{longest} ngày liền", f"Giữ được {kept}/{days} ngày")
    else:  # Chưa đặt giới hạn nào
        goal = day_fact("NGÀY NHẸ NHẤT", lightest, lightest_sec)
    hour = data["peak_hour"]
    facts = (
        ("GIỜ CAO ĐIỂM", f"{hour:02d}:00 - {(hour + 1) % 24:02d}:00", f"Tổng {format_hours(data['peak_seconds'])}"),
        goal,
        day_fact("NGÀY CÀY NHẤT", busiest, busiest_sec),
    )
    gap = 20
    width = (x1 - x0 - 2 * gap) / 3
    for number, (label, value, note) in enumerate(facts):
        x = x0 + number * (width + gap)
        p.box(x, y0, x + width, y1, 28, CARD)
        p.text(x + 26, y0 + 54, label, _bold(23), SOFT, width=width - 40)
        p.fitted(x + 26, y0 + 114, value, 38, width - 44)
        p.text(x + 26, y0 + 160, note, _regular(25), SOFT, width=width - 40)
