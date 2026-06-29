# Quy Tắc Docs & Memory

## 1) Tài liệu kỹ thuật
- tài liệu kỹ thuật toàn dự án nằm ở `root/TaiLieu_KyThuat/`
- tài liệu module gồm `README.md`, `MODULE.md`, `TODO.md`, `CHANGELOG.md`

## 2) Lessons learned
Sau mỗi lần user chỉnh, fix bug, thay đổi kiến trúc, hoặc assumption sai, cập nhật lessons learned trong `.github/CHANGELOG.md`.

Mẫu:
```md
### [YYYY-MM-DD HH:MM] Lesson title
- What was wrong:
- Why it happened:
- New rule:
- Example:
- Preventive action:
```

## 3) Vai trò chi tiết của memory files
- `PRODUCT.md` → sự thật hiện tại của sản phẩm
- `TODO.md` → checklist và plan hiện tại
- `CHANGELOG.md` → lịch sử thay đổi, quyết định, bài học
- `ERRORLOG.md` → lịch sử lỗi, nguyên nhân, cách fix
- `WORKING.md` → trạng thái làm việc hiện tại
