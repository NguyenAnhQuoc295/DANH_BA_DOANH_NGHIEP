# IMM BDA

Web local để review công ty theo ngành nghề trong `trangvang.db` và xuất báo cáo Excel.

## Chạy app

```powershell
python -m pip install -r requirements.txt
python -m uvicorn trangvang_exporter.main:app --host 127.0.0.1 --port 8010
```

Mở trình duyệt tại:

```text
http://127.0.0.1:8010
```

Có thể chạy nhanh bằng `start_app.bat`.

## Cấu hình

- Database mặc định: `trangvang.db` ở thư mục gốc project.
- Thư mục Excel xuất ra: `working/exports`.
- Có thể đổi database bằng biến môi trường `TRANGVANG_DB`.
- Có thể đổi thư mục xuất bằng biến môi trường `TRANGVANG_EXPORT_DIR`.

## Báo cáo Excel

Excel theo ngành có các cột: `STT`, `Tên Công Ty`, `Địa Chỉ`, `Số Điện Thoại`, `Email`, `Website`, `Ngành Nghề`, `Link`.

Ứng dụng chỉ xuất công ty có số điện thoại hoặc email, chống trùng theo link công ty, giữ một ngành nghề chính cho mỗi dòng.

Nút `Xuất Phone/Email` tạo một file Excel toàn bộ contact không trùng, chỉ gồm hai cột: `Số Điện Thoại` và `Email`.

File này chỉ cần có số điện thoại là lấy; email có thì điền, không có thì để trống. Nếu một record có nhiều số điện thoại thì mỗi số được đưa sang một dòng/ô riêng trong cột `Số Điện Thoại`; nội dung từng số giữ như trong `trangvang.db`, chỉ loại ký tự ẩn không hợp lệ với Excel nếu có.
