# WORKING.md

## Current Task
- Da trien khai tiep nhom non-scrape: backup prune/download, category picker theo ten, company resources CRUD, company create/delete UX, sqlite restore flow.

## Current Focus
- Hoan thien nhung nang luc van hanh non-scrape con lai (backup scheduler/retention tu dong), scrape de phase sau.

## Affected Modules
- app/backend
- app/backend/scripts
- .github/*.md memory files

## Affected Tables
- m_users
- m_companies
- m_categories
- c_company_categories
- c_company_contacts
- c_company_branches
- c_company_products_services
- cfg_scrape_settings
- t_scrape_jobs
- t_scrape_job_items
- t_scrape_logs
- t_data_update_suggestions

## Last Decision
- Theo yeu cau user, tam hoan scrape-related features va uu tien trien khai toi da nhom non-scrape.

## Open Risks / Questions
- Scrape processing hien tai moi xu ly status/items, chua ket noi parser scrape that.
- Chua co backup scheduler/retention policy cho SQLite.
- Migration can bo sung them dedupe policy nang cao cho case du lieu trung mo ho.

## Next Immediate Step
- Bo sung backup scheduler + retention policy tu dong (khong lien quan scrape).
