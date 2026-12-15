# Tan Vu Yard Planning Web v2

Bản Web nâng cấp từ Desktop 54: giao diện Streamlit, nguồn snapshot Supabase, tra cứu tồn bãi, thống kê và kiểm tra hàng xuất dạng sơ đồ ô Row/Tier.

## Chạy Windows
- Cài Python 3.10+ (khuyến nghị 3.11/3.12).
- Tạo `.env` ở thư mục gốc theo mẫu `.env.example`:
  `SUPABASE_URL=https://...`
  `SUPABASE_KEY=...`
  `SUPABASE_BUCKET=tos-snapshots`
  `SUPABASE_VESSEL_PLANS_URL`, `SUPABASE_VESSEL_PLANS_KEY` và `SUPABASE_VESSEL_PLANS_BUCKET=tos-vessel-plans` (project/URL, key và bucket riêng cho module Lọc job tàu; không dùng chung URL/KEY/bucket tồn bãi)
- Mở `CHAY_WEB.bat` hoặc CMD:
  `python -m pip install -r requirements.txt`
  `python -m streamlit run web_app.py --server.port 8501`

Không đóng cửa sổ CMD đang chạy server. Mở http://localhost:8501

## Deploy Internet
Deploy repository lên dịch vụ hỗ trợ Python/Streamlit (Render/Railway/Streamlit Community Cloud). Build/install: `pip install -r requirements.txt`; start: `streamlit run web_app.py --server.address 0.0.0.0 --server.port $PORT` (dịch vụ cần cung cấp PORT).
Khai báo SUPABASE_URL, SUPABASE_KEY, SUPABASE_BUCKET cho nguồn tồn bãi. Khai báo riêng SUPABASE_VESSEL_PLANS_URL, SUPABASE_VESSEL_PLANS_KEY và SUPABASE_VESSEL_PLANS_BUCKET cho module Lọc job tàu. Hai nguồn dùng project URL, key và bucket độc lập. Bucket job tàu mặc định tos-vessel-plans. Không commit key vào Git.

## Đã port trong bản v2
- Tổng quan KPI và phân tích theo vùng/hướng/kích cỡ.
- Báo cáo tồn Tân Vũ, bãi vệ tinh, loại trừ cấu hình, bảng chi tiết.
- Tra cứu và tải CSV.
- Kiểm tra hàng xuất theo danh sách paste, tàu hoặc POD; container thiếu; highlight; bảng và CSV.
- Sơ đồ ô vuông theo block/bay/row/tier; hover hiển thị container, tàu, POD, size, F/E, trọng lượng; chọn tiêu chí tô màu.
- Làm mới snapshot, timestamp, cache 5 phút.

## Giới hạn cần biết
Bản web port các workflow dữ liệu chính, chưa phải parity 100% với mọi tiện ích Desktop (email/SMTP, báo cáo tuần, thống kê AV/DL chuyên biệt, Excel header-detection và các tiện ích copy ảnh). Dữ liệu vị trí phải có dạng `BLOCK-BAY-ROW-TIER` hoặc có zone-prefix nhưng vẫn kết thúc bằng 3 thành phần số.
