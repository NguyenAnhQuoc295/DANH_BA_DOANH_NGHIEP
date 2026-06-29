# ERRORLOG.md

## Error Fix History
### [YYYY-MM-DD HH:MM] Error title
- Error summary:
- Affected area/module:
- Error source:
- Root cause:
- Fix applied:
- Verification:
- Prevention note:

### [2026-05-29 14:56] passlib bcrypt hashing crash during startup seed
- Error summary: App startup fail khi seed admin user, loi hash password.
- Affected area/module: backend auth bootstrap (`app/core/security.py`, `app/core/bootstrap.py`).
- Error source: passlib bcrypt backend raise `ValueError: password cannot be longer than 72 bytes` trong qua trinh self-check.
- Root cause: Tuong thich khong on dinh giua `passlib` va `bcrypt` runtime.
- Fix applied: Chuyen password hash scheme sang `pbkdf2_sha256` va cap nhat requirement sang `passlib` khong phu thuoc bcrypt extra.
- Verification: `pytest -q` pass (3 tests), login flow va `/me` pass.
- Prevention note: Validate auth hash path bang integration test sau moi thay doi security dependency.

### [2026-05-29 18:16] Frontend runtime error "React is not defined" during local dev
- Error summary: UI vao duoc trang frontend nhung runtime throw `React is not defined`, man hinh khong render day du.
- Affected area/module: frontend build/runtime config (`app/frontend/vite.config.js`, React JSX transform pipeline).
- Error source: Cau hinh Vite khong dung React plugin, de runtime phu thuoc vao React symbol trong mot so tinh huong hot reload/cache.
- Root cause: JSX transform/runtime khong duoc chuan hoa bang `@vitejs/plugin-react`, ket hop cache cua browser/dev server.
- Fix applied: Them `@vitejs/plugin-react`, cap nhat `vite.config.js` voi `plugins: [react()]`, doi port mac dinh frontend sang `5175`, bo sung CORS backend cho 5175/5176.
- Verification: `npm run build` pass, frontend pages moi render duoc va API goi thong qua tab UI.
- Prevention note: Moi thay doi frontend runtime phai verify bang build + smoke test reload cung cache cleared.

### [2026-05-29 22:43] SQLite restore restored wrong snapshot when backups created too quickly
- Error summary: Restore flow co the khong quay ve state mong muon trong test restore.
- Affected area/module: sqlite maintenance service (`app/backend/app/services/sqlite_maintenance_service.py`).
- Error source: Backup ID collision khi backup va pre-restore backup tao trong cung mot giay.
- Root cause: Backup ID format chi co do chinh xac den giay (`%Y%m%d%H%M%S`) khong du unique.
- Fix applied: Tang do chinh xac backup ID len microseconds (`%Y%m%d%H%M%S%f`).
- Verification: `pytest -q` pass (11 tests), bao gom `test_sqlite_restore_flow`.
- Prevention note: Cac ID artifact theo timestamp phai co do phan giai du cao de tranh ghi de ngoai y muon.

### [2026-05-30 12:00] Backup prune test unstable due absolute-count assertion
- Error summary: Test prune backup fail khi so luong backups trong runtime lon hon ky vong.
- Affected area/module: backend tests (`app/backend/tests/test_admin_features.py`).
- Error source: Assertion hardcode `len(backups)==3` trong moi truong co artifact da ton tai.
- Root cause: Test dua vao so luong tuyet doi thay vi baseline delta.
- Fix applied: Doi test sang do baseline truoc/sau va expected delete count tinh theo `count_after_create - keep_last`.
- Verification: `pytest -q` pass (12 tests).
- Prevention note: Integration tests thao tac filesystem phai capture baseline state truoc khi assert.
