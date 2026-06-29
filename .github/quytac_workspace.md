# Quy Tắc Workspace & Safe Changes

## 1) Workspace hygiene
- artifact tạm phải nằm trong `/working/`
- prefix nên dùng: `temp_`, `test_`, `fix_`, `probe_`
- cuối task dọn artifact tạm nếu không còn cần

## 2) Safe changes
Ưu tiên thay đổi nhỏ, an toàn, dễ review.
- không refactor diện rộng nếu chưa được chấp thuận
- không đổi convention tùy tiện
- không sửa lan rộng chỉ để “đẹp hơn”
- scope nhỏ nhất có thể
- rollback dễ nhất có thể
