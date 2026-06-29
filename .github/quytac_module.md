# Quy Tắc Module

Áp dụng khi:
- tạo module mới
- refactor theo hướng reusable
- copy module sang project khác
- viết `MODULE.md`

## 1) Tiêu chuẩn module tái sử dụng
Cấu trúc gợi ý:

```txt
module-name/
├── __init__.py
├── config.py
├── interfaces.py
├── service.py
├── models.py
├── exceptions.py
├── utils.py
├── README.md
├── MODULE.md
├── TODO.md
├── CHANGELOG.md
└── tests/
```

## 2) Trách nhiệm từng file
- `config.py` → config
- `interfaces.py` → contract input/output
- `service.py` → business logic chính
- `models.py` → DTO/schema/data models
- `exceptions.py` → lỗi riêng
- `utils.py` → helper thuần
- `README.md` → quick-start
- `MODULE.md` → tài liệu kỹ thuật đầy đủ
- `TODO.md` → roadmap cục bộ
- `CHANGELOG.md` → lịch sử thay đổi cục bộ
- `tests/` → verify ở cấp module

## 3) Kết nối qua import
- module giao tiếp qua import + interface
- không gọi chui vào internals của module khác
- application layer chỉ orchestration

## 4) Checklist tạo module mới
- [ ] một trách nhiệm rõ ràng
- [ ] input/output rõ
- [ ] config tách riêng
- [ ] không hardcode dependency riêng của project
- [ ] docs đầy đủ
- [ ] verify đã chuẩn bị
- [ ] khả năng tái sử dụng đã được cân nhắc

## 5) Checklist copy module sang project khác
- [ ] docs đúng và cập nhật
- [ ] config documented
- [ ] dependencies documented
- [ ] interface rõ
- [ ] không còn hardcoded values
- [ ] integration steps rõ

## 6) Quy tắc MODULE.md
Các mục bắt buộc:
1. Module identity
2. Purpose
3. Responsibilities
4. Non-responsibilities
5. Inputs
6. Outputs
7. Public interfaces
8. Internal flow
9. Dependencies
10. Configuration
11. DB tables affected
12. External services
13. Error handling
14. Logging/observability
15. Security considerations
16. Performance considerations
17. Reuse notes for other projects
18. Integration example
19. Test strategy
20. Known limitations
21. Future improvement ideas
