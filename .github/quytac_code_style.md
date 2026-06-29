# Quy Tắc Code Style

## 1) Comment trước block logic
Trước mỗi block xử lý có ý nghĩa, thêm comment ngắn gọn bằng tiếng Anh mô tả:
- logic đó làm gì
- bảng DB nào bị ảnh hưởng

Ví dụ:
```python
# Insert new customers to db (table: m_customers)
# Update order status after payment callback (table: m_orders, t_payment_transactions)
# Build prompt payload for chatbot response (table: none)
```

## 2) Quy tắc đặt tên biến
- biến local trong hàm: `v_`
- biến chứa dữ liệu đọc từ DB: `readdb_`
- biến/thao tác ghi DB: `writedb_`

## 3) Quy tắc đặt tên hàm
- bắt đầu bằng động từ
- dùng tên rõ ràng
- snake_case, trừ khi framework/ngôn ngữ yêu cầu khác

## 4) Hằng số
Dùng UPPERCASE_SNAKE_CASE.

## 5) Quy tắc đặt tên bảng DB
- `m_` = bảng chính/master/core
- `c_` = bảng con/detail/supporting
- `t_` = bảng transaction/event/history/log
- `cfg_` = bảng cấu hình/system-setting
