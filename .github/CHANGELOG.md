# CHANGELOG.md

## Session Log Template
### [YYYY-MM-DD HH:MM] Task title
- Summary:
- Files touched:
- Modules affected:
- DB tables affected:
- Decisions:
- Verification:
- Commit suggestion:

---

### [2026-05-29 14:56] Scaffold MVP foundation from DANHBA.md
- Summary: Khoi tao full stack MVP foundation gom backend FastAPI, frontend React/Vite, canonical schema + Alembic, docker-compose, test flow co ban.
- Files touched: `app/backend/*`, `app/frontend/*`, `app/docker-compose.yml`, `.github/PRODUCT.md`, `.github/TODO.md`, `.github/WORKING.md`, `.github/CHANGELOG.md`, `.github/ERRORLOG.md`.
- Modules affected: backend-api, frontend-dashboard, deployment-compose.
- DB tables affected: m_users, m_companies, m_categories, c_company_categories, c_company_contacts, c_company_branches, c_company_products_services, cfg_scrape_settings, t_scrape_jobs, t_scrape_job_items, t_scrape_logs, t_data_update_suggestions.
- Decisions: Uu tien architecture module-based chay duoc ngay; de migration tu sqlite va worker full implementation sang phase tiep theo.
- Verification:
  - `python -m compileall app` pass.
  - `pytest -q` pass (3 tests).
  - `npm run build` pass.
- Commit suggestion: `feat(mvp): scaffold danhba backend frontend schema and docker stack`

### [2026-05-29 15:06] Switch runtime database to existing trangvang.db (SQLite)
- Summary: Chuyen toan bo runtime config sang su dung truc tiep file `trangvang.db`, bo phu thuoc PostgreSQL service trong docker stack.
- Files touched: `app/backend/app/core/config.py`, `app/backend/requirements.txt`, `app/docker-compose.yml`, `app/.env.example`, `app/backend/README.md`, `app/backend/MODULE.md`, `app/backend/TODO.md`, `.github/PRODUCT.md`, `.github/TODO.md`, `.github/WORKING.md`.
- Modules affected: backend-api, deployment-compose.
- DB tables affected: khong doi schema; tiep tuc dung cac bang canonical `m_/c_/t_` trong SQLite.
- Decisions: Giu nguon du lieu hien co trong `trangvang.db` va su dung SQLite lam DB chinh cho moi truong noi bo.
- Verification:
  - `pytest -q` pass (3 tests).
  - `npm run build` pass.
- Commit suggestion: `chore(config): switch runtime database to sqlite trangvang.db`

### [2026-05-29 15:24] Implement feasible missing modules on SQLite runtime
- Summary: Hoan thanh cac module co the trien khai ngay: migration legacy->canonical, user management APIs, sqlite maintenance backup va hardening PRAGMA.
- Files touched: `app/backend/app/services/legacy_migration_service.py`, `app/backend/app/services/user_service.py`, `app/backend/app/services/sqlite_maintenance_service.py`, `app/backend/app/api/v1/endpoints/{migrations,users,maintenance}.py`, `app/backend/app/schemas/{migration,user,maintenance}.py`, `app/backend/app/core/database.py`, `app/backend/scripts/backup_sqlite.py`, `app/backend/tests/test_admin_features.py`, `.github/{PRODUCT,TODO,WORKING,CHANGELOG}.md`.
- Modules affected: backend-api, sqlite-ops.
- DB tables affected: m_users, m_companies, m_categories, c_company_categories, c_company_contacts, c_company_branches, c_company_products_services.
- Decisions: Tap trung vao nhom module doc lap khong can worker scrape thuc thi that de day nhanh kha nang van hanh noi bo.
- Verification:
  - `python -m compileall app` pass.
  - `pytest -q` pass (7 tests).
- Commit suggestion: `feat(core): add legacy migration user admin and sqlite maintenance`

### [2026-05-29 15:39] Execute real migration on main sqlite and extend operations modules
- Summary: Da backup va chay migration that tren `trangvang.db`, dong thoi bo sung endpoints data quality chi tiet va sqlite operations (backups list + integrity check).
- Files touched: `app/backend/app/services/legacy_migration_service.py`, `app/backend/app/services/sqlite_maintenance_service.py`, `app/backend/app/api/v1/endpoints/{data_quality,maintenance}.py`, `app/backend/app/schemas/{data_quality,maintenance}.py`, `app/backend/tests/{test_company_flow,test_admin_features}.py`, `.github/{PRODUCT,TODO,WORKING,CHANGELOG}.md`.
- Modules affected: backend-api, sqlite-ops, data-quality.
- DB tables affected: m_categories, m_companies, c_company_categories, c_company_contacts, c_company_branches, c_company_products_services.
- Decisions: Thuc hien migration that ngay tren DB chinh sau khi tao backup de dat baseline canonical cho van hanh.
- Verification:
  - Backup tao thanh cong: `working/backups/trangvang_backup_20260529083218.db`.
  - Canonical table counts sau migrate:
    - `m_categories=3253`
    - `m_companies=155184`
    - `c_company_categories=336575`
    - `c_company_contacts=2934`
    - `c_company_branches=12`
    - `c_company_products_services=2104`
  - SQLite integrity check: `ok`.
  - `pytest -q` pass (8 tests).
- Commit suggestion: `feat(core): run real sqlite migration and add ops endpoints`

### [2026-05-29 18:16] Expand operational modules and complete remaining management UI
- Summary: Hoan thien them cac chuc nang kha thi tren SQLite runtime: company detail/edit + contact management, scrape jobs/logs UI va processing APIs, data review UI, export history API/UI, query param alias compatibility, harden frontend runtime config.
- Files touched: `app/backend/app/{api/v1/endpoints/{companies,data_quality,data_review,exports,scrape}.py,services/{company_service,export_service,scrape_service}.py,workers/runner.py,schemas/{company,export,scrape}.py,core/config.py}`, `app/backend/tests/{test_admin_features,test_company_flow}.py`, `app/frontend/src/{App.jsx,styles.css,pages/{CompaniesPage,ScrapeControlPage,ScrapeJobsPage,DataReviewPage,ExportPage}.jsx}`, `app/frontend/{package.json,package-lock.json,vite.config.js}`, `.github/{PRODUCT,TODO,WORKING,CHANGELOG,ERRORLOG}.md`.
- Modules affected: backend-api, scrape-ops, export-ops, frontend-dashboard.
- DB tables affected: m_companies, c_company_categories, c_company_contacts, c_company_branches, c_company_products_services, t_scrape_jobs, t_scrape_job_items, t_scrape_logs.
- Decisions:
  - Giu SQLite `trangvang.db` la data source chinh, mo rong tinh nang theo huong van hanh duoc ngay.
  - Them endpoint processing scrape jobs theo batch de tao progress that trong app truoc khi noi adapter scrape external.
  - Them Vite React plugin + port frontend 5175 de giam loi runtime `React is not defined` va tranh conflict cong.
- Verification:
  - `pytest -q` pass (10 tests).
  - `python -m compileall app` pass.
  - `npm run build` pass.
- Commit suggestion: `feat(app): add company detail scrape jobs data review export modules`

### [2026-05-29 22:43] Implement remaining non-scrape features: restore + company resources CRUD
- Summary: Theo yeu cau user tam hoan scrape, da trien khai non-scrape features con thieu: sqlite restore flow (API/UI), CRUD branches/products-services, company create/delete UX, va tests tuong ung.
- Files touched: `app/backend/app/{api/router.py,api/v1/endpoints/{maintenance,company_resources}.py,services/{sqlite_maintenance_service,company_resource_service}.py,schemas/{maintenance,company_resource,company}.py}`, `app/backend/tests/{test_admin_features,test_company_flow}.py`, `app/frontend/src/pages/{AdminOpsPage,CompaniesPage}.jsx`, `.github/{PRODUCT,TODO,WORKING,CHANGELOG,ERRORLOG}.md`, `app/{backend,frontend}/{TODO,CHANGELOG}.md`.
- Modules affected: backend-api, sqlite-ops, company-management, frontend-dashboard.
- DB tables affected: m_companies, c_company_branches, c_company_products_services, c_company_contacts.
- Decisions:
  - Uu tien cac nang luc van hanh non-scrape de phu hop huong triage cua user.
  - Restore sqlite se auto tao pre-restore backup de giam rui ro mat du lieu.
  - Tach endpoint/company-resource service rieng de giu module contacts khong bi coupling.
- Verification:
  - `pytest -q` pass (11 tests).
  - `python -m compileall app` pass.
  - `npm run build` pass.
- Commit suggestion: `feat(non-scrape): add sqlite restore and company resources CRUD`

### [2026-05-30 12:00] Add backup prune/download operations and category picker UX
- Summary: Bo sung them non-scrape features co the trien khai ngay: API prune backups + download backup file, UI Admin Ops cho prune/download, va category picker theo ten/slug tren Companies page.
- Files touched: `app/backend/app/{api/v1/endpoints/maintenance.py,services/sqlite_maintenance_service.py,schemas/maintenance.py}`, `app/backend/tests/test_admin_features.py`, `app/frontend/src/{api/client.js,pages/{AdminOpsPage,CompaniesPage}.jsx,styles.css}`, `.github/{PRODUCT,TODO,WORKING,CHANGELOG}.md`.
- Modules affected: backend-api, sqlite-ops, frontend-dashboard.
- DB tables affected: khong thay doi schema; tac dong artifact file trong `working/backups`.
- Decisions:
  - Prune policy uu tien `keep_last` va optional `older_than_days` de giam rui ro xoa nham backup moi.
  - Category selection UX uu tien filter theo ten/slug + checkbox, van giu text IDs de tuong thich payload hien tai.
- Verification:
  - `pytest -q` pass (12 tests).
  - `python -m compileall app` pass.
  - `npm run build` pass.
- Commit suggestion: `feat(non-scrape): add sqlite backup prune download and category picker`

## Lessons Learned
### [YYYY-MM-DD HH:MM] Lesson title
- What was wrong:
- Why it happened:
- New rule:
- Example:
- Preventive action:

### [2026-05-29 14:56] Avoid passlib+bcrypt mismatch in fresh environments
- What was wrong: Boot test fail khi hash mat khau vi incompatibility giua `passlib` va `bcrypt` tren runtime hien tai.
- Why it happened: Chon scheme bcrypt mac dinh, phu thuoc backend bcrypt co bug tuong thich phien ban.
- New rule: Uu tien hash scheme on dinh `pbkdf2_sha256` cho internal MVP neu khong can bcrypt.
- Example: `pwd_context = CryptContext(schemes=['pbkdf2_sha256'], deprecated='auto')`.
- Preventive action: Verify startup/auth flow bang test ngay sau scaffold security.

### [2026-05-29 15:06] Keep DB runtime configurable to respect data-source constraints
- What was wrong: Dinh huong ban dau mac dinh PostgreSQL trong khi user can giu SQLite production file.
- Why it happened: Uu tien theo de xuat architecture ban dau thay vi constraint van hanh hien tai.
- New rule: Neu user xac nhan DB runtime cu the, uu tien cau hinh theo constraint do va cap nhat deployment/docs ngay.
- Example: Dat `DATABASE_URL` mac dinh la `sqlite:///.../trangvang.db`.
- Preventive action: Xac nhan requirement ve DB engine truoc khi khoa env va compose stack.

### [2026-05-29 15:24] Keep state-mutating auth tests reversible
- What was wrong: Test doi mat khau admin co the anh huong test khac neu test db state duoc tai su dung.
- Why it happened: Auth state bi mutate ma khong restore trong cung test case.
- New rule: Moi test mutate credentials phai rollback state truoc khi ket thuc.
- Example: Sau khi doi `admin123 -> admin456` thi doi lai `admin456 -> admin123` trong test.
- Preventive action: Them checklist \"state rollback\" cho integration tests co thao tac mutating account.

### [2026-05-29 22:43] Avoid timestamp collisions for backup IDs
- What was wrong: Restore test khong quay ve dung snapshot backup ban dau trong mot so lan chay nhanh.
- Why it happened: Backup ID chi dung den giay, backup pre-restore co the de ghi backup vua chon neu tao trong cung giay.
- New rule: Backup IDs phai du unique o muc microseconds khi backup thao tac lien tiep.
- Example: Doi format backup id tu `%Y%m%d%H%M%S` sang `%Y%m%d%H%M%S%f`.
- Preventive action: Them test restore flow co tao pre-restore backup va verify state rollback.

### [2026-05-30 12:00] Avoid strict fixture-state assumptions in integration tests
- What was wrong: Test backup prune ky vong so backup bang dung gia tri tuyet doi, de fail khi fixture state duoc tai su dung.
- Why it happened: Backup dir runtime co the co san artifact tu test truoc trong cung env.
- New rule: Voi tests phu thuoc artifact files, uu tien assert theo delta truoc/sau thay vi so tuyet doi.
- Example: Dung `expected_delete_count = count_after_create - keep_last` thay vi hardcode `== 1`.
- Preventive action: Khi viet integration test thao tac file, luon capture baseline count truoc action.
