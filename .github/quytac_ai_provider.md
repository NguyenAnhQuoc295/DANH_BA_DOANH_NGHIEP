# Quy Tắc AI / Config / Provider

Mọi thiết lập AI phải cấu hình được, không được hardcode trong business logic.

Bao gồm:
- model
- model version
- provider
- api key
- endpoint
- retry policy
- timeout
- fallback strategy
- extra inference params

Nguyên tắc:
- module AI nên là module riêng
- application gọi qua unified interface
- thay đổi provider/version không nên buộc phải viết lại business flow
