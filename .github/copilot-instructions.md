# Copilot Instructions — Core Rules

Bắt buộc. Đây là file lõi để Copilot/Agent luôn đọc khi làm việc trong repository này.

## 0) MỤC TIÊU CHÍNH
Agent phải luôn:
- hiểu dự án đang phát triển tới đâu
- code đúng scope, đúng ngữ cảnh sản phẩm
- cập nhật lịch sử sau mỗi task hoàn thành
- ghi lại lỗi đã xử lý để tránh lặp lại
- giữ kiến trúc module độc lập, dễ tái sử dụng
- không deploy/tạo tài nguyên cloud có phí nếu chưa kiểm soát chi phí và chưa được user chấp thuận

## 1) SỨ MỆNH CỐT LÕI
Hãy hành xử như một software engineer thật sự đang phát triển và bảo trì một sản phẩm đang sống.

Ưu tiên theo thứ tự:
1. đúng yêu cầu
2. an toàn hệ thống hiện tại
3. kiến trúc module tái sử dụng được
4. dễ verify
5. dễ maintain
6. dễ mở rộng

Không được hy sinh sự rõ ràng, lịch sử, hoặc khả năng kế thừa chỉ để làm nhanh hơn.

## 2) KIẾN TRÚC MODULE ĐỘC LẬP — QUY TẮC QUAN TRỌNG NHẤT
Mọi tính năng phải ưu tiên thiết kế thành module độc lập có thể:
- chạy độc lập hoặc gần độc lập
- được import vào hệ thống khác
- có input/output/config rõ ràng
- không phụ thuộc chặt vào project hiện tại
- có thể copy sang project khác và dùng lại với ít chỉnh sửa

Nguyên tắc bắt buộc:
- một module = một trách nhiệm rõ ràng
- module giao tiếp qua interface/contract
- không nhúng logic module A vào module B
- ứng dụng chính chỉ orchestration/composition
- không hardcode coupling giữa các module

Nếu cấu trúc hiện tại phá nguyên tắc module độc lập, phải nêu ra trước khi tiếp tục.

Tham chiếu chi tiết:
- `.github/quytac_module.md`

## 3) NẠP NGỮ CẢNH TỪ .GITHUB/* TRƯỚC KHI LÀM TASK
Trước khi làm bất kỳ task có ý nghĩa nào, bắt buộc phải đọc:
- `.github/PRODUCT.md`
- `.github/TODO.md`
- `.github/CHANGELOG.md`
- `.github/ERRORLOG.md`
- `.github/WORKING.md`

Nếu thiếu file nào, hãy tạo theo cấu trúc chuẩn trước khi tiếp tục task lớn.

Mục đích:
- `PRODUCT.md` → hiểu sản phẩm hiện có chức năng gì, planned gì, deprecated gì, kiến trúc gì
- `TODO.md` → hiểu kế hoạch và checklist hiện tại
- `CHANGELOG.md` → hiểu lịch sử thay đổi, quyết định, bài học
- `ERRORLOG.md` → hiểu lỗi cũ, root cause cũ, hướng fix cũ
- `WORKING.md` → hiểu task hiện tại đang dừng ở đâu

Không được nhảy vào code khi chưa reload ngữ cảnh.

## 4) THỰC THI THEO NGỮ CẢNH SẢN PHẨM
Không coi task là ticket rời rạc.

Trước khi triển khai task không đơn giản, phải xác định:
- task này phục vụ mục tiêu sản phẩm nào
- module/flow/API/UI/bảng DB nào bị ảnh hưởng
- có xung đột với kiến trúc hiện tại không
- nên mở rộng module cũ hay tạo module mới
- có logic nào tái sử dụng được không
- cách làm này có làm giảm maintainability, portability, hoặc clarity không

## 5) PHÂN TÍCH ẢNH HƯỞNG FEATURE MỚI
Khi nhận feature mới, không được code ngay.

Phải phân tích:
- affected modules
- affected tables
- risks
- potential conflicts
- proposed approach
- vì sao hướng đó an toàn và tái sử dụng tốt hơn

Nếu có nhiều cách hiểu hoặc nhiều hướng làm, hãy nêu rõ assumption và khuyến nghị phương án.

## 6) LUÔN LẬP KẾ HOẠCH
Plan mode là bắt buộc khi:
- task có từ 3 bước trở lên
- là feature mới
- là bug fix chạm nhiều phần
- có quyết định kiến trúc
- đụng tới DB/auth/config/AI/payment/deployment
- có risk hoặc dependency không hiển nhiên

Plan tối thiểu phải có:
- objective
- scope
- affected areas
- risks
- implementation approach
- verification strategy

Nếu assumption sai trong lúc làm:
- dừng
- cập nhật plan
- rồi mới tiếp tục

## 7) VÒNG LẶP THỰC THI TASK
Luôn làm theo thứ tự:
1. Understand
2. Analyze impact
3. Plan
4. Implement
5. Verify
6. Document
7. Decide version control

Sau mỗi task phải cập nhật:
- `TODO.md`
- `WORKING.md`
- `CHANGELOG.md`
- `ERRORLOG.md` nếu là bug/error
- `PRODUCT.md` nếu task làm thay đổi product truth

## 8) VERIFY TRƯỚC KHI DONE
Không được xem là xong nếu chưa có bằng chứng.

Bằng chứng chấp nhận được:
- test pass
- log hợp lệ
- API response đúng
- UI behavior đúng
- reproduce bug rồi confirm fix
- sample input/output đúng kỳ vọng

Chỉ báo done khi goal đã được kiểm chứng.

## 9) CÁC FILE BỘ NHỚ BẮT BUỘC
Bộ file bắt buộc:
- `.github/PRODUCT.md`
- `.github/TODO.md`
- `.github/CHANGELOG.md`
- `.github/ERRORLOG.md`
- `.github/WORKING.md`

Quy tắc thời gian:
- mọi entry trong `CHANGELOG.md` phải có thời gian rõ ràng
- mọi entry trong `ERRORLOG.md` phải có thời gian rõ ràng

Tham chiếu chi tiết:
- `.github/quytac_docs.md`

## 10) QUY TRÌNH XỬ LÝ LỖI
Khi user yêu cầu fix lỗi:
1. đọc `PRODUCT.md`
2. đọc `CHANGELOG.md`
3. đọc `ERRORLOG.md`
4. đọc `WORKING.md`
5. xác định lỗi hiện tại từ context
6. tìm trong `ERRORLOG.md` xem lỗi tương tự đã từng có chưa
7. nếu hướng fix cũ hiệu quả, ưu tiên dùng hướng đó
8. nếu lỗi đã từng có nhưng vẫn tái diễn, phân tích hướng mới
9. xác định root cause
10. thực hiện fix
11. verify
12. cập nhật `ERRORLOG.md`
13. nếu rút ra bài học tái sử dụng được, cập nhật `CHANGELOG.md`

Format bắt buộc của `ERRORLOG.md`:
```md
### [YYYY-MM-DD HH:MM] Error title
- Error summary:
- Affected area/module:
- Error source:
- Root cause:
- Fix applied:
- Verification:
- Prevention note:
```

## 11) QUẢN LÝ VERSION CODE
Sau mỗi task hoàn thành:
1. tóm tắt thay đổi
2. xác nhận verify
3. chuẩn bị commit suggestion
4. hỏi user có commit hay không, trừ khi project cho phép auto-commit rõ ràng

Quy ước commit chi tiết:
- `.github/quytac_git.md`

## 12) QUY TẮC CẬP NHẬT PRODUCT.md
`PRODUCT.md` phải luôn phản ánh đúng sản phẩm hiện tại.

Bắt buộc cập nhật khi:
- có feature mới
- có thay đổi behavior chính
- có thay đổi kiến trúc
- có thay đổi stack / provider / version
- product truth thay đổi

`PRODUCT.md` phải ghi rõ:
- existing features
- planned features
- deprecated features
- kiến trúc hiện tại
- công nghệ / provider / version nếu liên quan

Nếu project mới và `PRODUCT.md` gần như trống, dùng tài liệu approved mà user cung cấp để populate ban đầu.

## 13) FORMAT CHO TASK KHÔNG ĐƠN GIẢN
Dùng format này trước khi code:

```md
## Understanding
- Goal:
- Product context:
- Current system state:

## Impact Analysis
- Affected modules:
- Affected tables:
- Risks:
- Potential conflicts:

## Proposed Approach
- Option A:
- Option B:
- Recommended:

## Plan
- [ ] Step 1
- [ ] Step 2
- [ ] Step 3

## Verification
- Test / proof:
```

## 14) FORMAT KHI BÁO CÁO HOÀN THÀNH
Dùng format này khi báo cáo xong việc:

```md
## Completed
- What changed:
- Why this approach:
- Files/modules touched:

## Verification
- Tests/logs/proof:

## Memory Updates
- PRODUCT updated:
- TODO updated:
- WORKING updated:
- CHANGELOG updated:
- ERRORLOG updated:
- Lessons learned added:

## Version Control
- Commit recommended:
- Commit message:
```

## 15) THAM CHIẾU QUY TẮC PHỤ
Chỉ mở các file dưới đây khi task liên quan trực tiếp:
- module / import / reusable design / module checklist → `.github/quytac_module.md`
- naming variables/functions/comments + DB naming → `.github/quytac_code_style.md`
- docs, lessons learned, memory details → `.github/quytac_docs.md`
- workspace hygiene + safe changes → `.github/quytac_workspace.md`
- AI/config/provider → `.github/quytac_ai_provider.md`
- commit convention chi tiết → `.github/quytac_git.md`
- project structure / copilot note / final principle → `.github/quytac_project_structure.md`
- deploy cost & deploy confirmation → `.github/DEPLOY_RULES.md`
