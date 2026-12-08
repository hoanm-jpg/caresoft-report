# Báo cáo tổng đài CTV – CareSoft

Mỗi tối 22:30 (giờ Việt Nam) GitHub Actions kéo ticket, chat, cuộc gọi từ API CareSoft, đọc lịch trực CTV trên Google Sheet,
dựng trang báo cáo, khoá bằng mật khẩu rồi đăng lên GitHub Pages.

## Cài đặt một lần

1. **Settings → Secrets and variables → Actions → New repository secret**, tạo 5 secret:
   - `CARESOFT_DOMAIN`: tên miền CareSoft
   - `CARESOFT_API_TOKEN`: token API CareSoft
   - `SCHEDULE_SHEET_ID`: ID của Google Sheet lịch trực (đoạn giữa `/d/` và `/edit` trong link)
   - `SCHEDULE_SHEET_GID`: số sau `gid=` trong link tab lịch trực
   - `REPORT_PASSWORD`: mật khẩu xem báo cáo (tối thiểu 8 ký tự)
2. **Settings → Pages → Build and deployment → Source**: chọn **GitHub Actions**.
3. **Actions → "Cap nhat bao cao CareSoft" → Run workflow** để chạy lần đầu (khoảng 15–20 phút).
   Link trang web hiện trong kết quả lần chạy và ở Settings → Pages.

## Ghi chú

- Không có số liệu hay token nào nằm trong repo. Trang đăng lên chỉ chứa dữ liệu đã mã hoá (AES-256-GCM);
  phải nhập đúng `REPORT_PASSWORD` mới xem được.
- Đổi mật khẩu: sửa secret `REPORT_PASSWORD` rồi chạy lại workflow.
- Đổi giờ chạy: sửa dòng `cron` trong `.github/workflows/report.yml` (giờ UTC = giờ Việt Nam trừ 7).
- Chạy thử trên máy: tạo file `.env` có `CARESOFT_DOMAIN=` và `CARESOFT_API_TOKEN=`, rồi `python3 build.py`.
