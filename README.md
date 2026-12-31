# ActionDash PC

Ứng dụng Windows theo dõi thời gian sử dụng máy tính: mỗi ngày dùng ứng dụng nào, vào trang web nào, trong bao lâu. Có giới hạn thời gian, chế độ tập trung và Pomodoro.

## Tính năng

- **Thống kê theo ngày và theo tuần** cho từng ứng dụng và trang web, kèm biểu đồ theo giờ.
- **Biểu đồ 7 tuần gần nhất:** bấm nút **Hôm nay ▾** và chọn **Tuần này**, mỗi cột là tổng thời gian của một tuần.
- **Xem tổng:** bấm lại vào cột đang chọn để bỏ chọn, mọi phần sẽ hiện tổng của cả tuần (hoặc cả 7 tuần gần nhất).
- **Giới hạn thời gian mỗi ngày** cho ứng dụng hoặc trang web. Khi hết giờ, app cảnh báo và yêu cầu đóng.
- **Focus Mode:** đặt lịch tập trung, chỉ cho phép ứng dụng và trang web trong danh sách trắng.
- **Pomodoro** đồng bộ với Focus Mode, có đồng hồ nổi.
- **Phím tắt toàn cục:** `Ctrl+Alt+F` bật/tắt Focus Mode, `Ctrl+Alt+P` chạy/tạm dừng Pomodoro, dùng được cả khi app đang ẩn. Đổi hoặc tắt riêng từng phím trong **📅 Lịch Focus**.
- **Ảnh tổng kết tuần / tháng:** bấm **🎁 Tổng kết** để lưu ảnh PNG gồm giờ cao điểm, mục dùng nhiều nhất, chuỗi ngày giữ giới hạn, so sánh với kỳ trước và danh hiệu vui. Trang mở ẩn danh không hiện tên trong ảnh.
- **Lọc khoảng ngày:** 30 ngày qua, tháng này hoặc khoảng ngày bất kỳ (tối đa 5 năm), trong nút **Hôm nay ▾**.
- **Tìm kiếm nhanh** trong danh sách ứng dụng và trang web (`Ctrl+F`), gõ không dấu cũng được.
- **Xuất báo cáo Excel.**
- **Sao lưu và khôi phục bằng tệp `.zip`** để chuyển dữ liệu sang máy khác.
- Chạy ngầm ở khay hệ thống, có thể tự khởi động cùng Windows (bản `.exe`).

## Chạy từ mã nguồn

Cần Windows và Python 3.10 trở lên.

```powershell
git clone https://github.com/noth-ng/actiondashpc.git
cd actiondashpc
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Đóng gói thành .exe

Chạy `Build_App.bat`. Kết quả nằm ở `dist\ActionDashPC\ActionDashPC.exe`. Dữ liệu cũ trong thư mục đó được giữ lại.

## Tạo bản để chia sẻ

Chạy `Dong_Goi_Release.bat` và nhập số phiên bản. Tệp `release\ActionDashPC_v<phiên bản>_Win64.zip` không chứa dữ liệu cá nhân, có thể đăng lên GitHub Releases hoặc gửi cho người khác.

## Chuyển dữ liệu sang máy khác

**Trên máy cũ:** bấm **💾 Sao lưu** → **Sao lưu toàn bộ ra tệp .zip...**

**Trên máy mới:** mở ActionDash PC, bấm **💾 Sao lưu** → **Khôi phục từ tệp .zip...** rồi chọn tệp đó, không cần giải nén.

Khi cửa sổ hẹp, nút chỉ hiện biểu tượng 💾.

Trong tệp `.zip` có:

| Tệp | Nội dung |
| --- | --- |
| `usage_log.db` | Toàn bộ dữ liệu, dùng để khôi phục |
| `Bao_cao_ActionDash.xlsx` | Báo cáo tổng hợp |
| `Chi_tiet_theo_ngay.csv` | Từng ngày đã dùng gì, bao lâu (mở được bằng Excel) |
| `focus_config.json` | Lịch và danh sách trắng Focus Mode |
| `favicons`, `app_icons` | Biểu tượng trang web và ứng dụng |

Khi khôi phục:

- Dữ liệu được gộp theo từng ứng dụng của từng ngày. Ứng dụng có ở cả hai máy trong cùng một ngày thì giữ bên có nhiều thời gian hơn, không cộng dồn; ứng dụng chỉ có trên máy mới được giữ nguyên.
- Giới hạn thời gian đang đặt trên máy mới được giữ nguyên, chỉ thêm những giới hạn chưa có.
- Dữ liệu đang có trên máy được sao lưu vào thư mục `backups` trước khi thay đổi.
- Trạng thái bật/tắt Focus Mode của máy mới được giữ nguyên.

## Quyền riêng tư

- Dữ liệu sử dụng chỉ lưu trên máy của bạn, trong `usage_log.db`.
- Để hiện biểu tượng trang web, app gửi **tên miền** của trang tới dịch vụ favicon của Google hoặc DuckDuckGo.
- Trang mở trong cửa sổ ẩn danh được gộp chung thành mục **Ẩn danh**: chỉ ghi thời gian, không ghi tên trang hay tên miền.
- Tệp sao lưu `.zip` chứa lịch sử sử dụng máy, đừng chia sẻ công khai.

## Các tệp chính

| Tệp | Vai trò |
| --- | --- |
| `main.py` | Giao diện chính và khay hệ thống |
| `screen_time.py` | Theo dõi cửa sổ, nhận diện trang web, áp dụng giới hạn |
| `usage_log.py` | Lưu trữ SQLite |
| `focus_mode.py` | Focus Mode và Pomodoro |
| `report_exporter.py` | Báo cáo Excel |
| `backup_transfer.py` | Sao lưu và khôi phục `.zip` |
| `dialogs.py` | Hộp thoại và menu theo màu giao diện |
| `icons.py` | Lấy biểu tượng ứng dụng và trang web |
| `rounded.py` | Nút, khung và hình vẽ bo góc |
| `brand_colors.py` | Màu theo thương hiệu |
| `tests/` | Test sao lưu, khôi phục và gộp dữ liệu, chạy bằng `python -m unittest discover tests` |
