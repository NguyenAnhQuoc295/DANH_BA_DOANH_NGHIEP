import sqlite3

conn = sqlite3.connect("trangvang.db")
conn.row_factory = sqlite3.Row

# 1. All table schemas
print("=" * 60)
print("DATABASE SCHEMA")
print("=" * 60)
for row in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
    if row[1]:
        print(f"\n{row[1]};")

# 2. Sample data from companies
print("\n" + "=" * 60)
print("SAMPLE: companies (5 rows)")
print("=" * 60)
cols = [r[1] for r in conn.execute("PRAGMA table_info(companies)").fetchall()]
print("Columns:", cols)
for row in conn.execute("SELECT * FROM companies LIMIT 5").fetchall():
    print(dict(row))

# 3. Sample data from company_contacts
print("\n" + "=" * 60)
print("SAMPLE: company_contacts (5 rows)")
print("=" * 60)
cols = [r[1] for r in conn.execute("PRAGMA table_info(company_contacts)").fetchall()]
print("Columns:", cols)
for row in conn.execute("SELECT * FROM company_contacts LIMIT 5").fetchall():
    print(dict(row))

# 4. Sample data from categories
print("\n" + "=" * 60)
print("SAMPLE: categories (5 rows)")
print("=" * 60)
for row in conn.execute("SELECT * FROM categories LIMIT 5").fetchall():
    print(dict(row))

# 5. Sample from listings
print("\n" + "=" * 60)
print("SAMPLE: listings (5 rows)")
print("=" * 60)
cols = [r[1] for r in conn.execute("PRAGMA table_info(listings)").fetchall()]
print("Columns:", cols)
for row in conn.execute("SELECT * FROM listings LIMIT 5").fetchall():
    print(dict(row))

# 6. Row counts
print("\n" + "=" * 60)
print("ROW COUNTS")
print("=" * 60)
for table in ["categories", "listings", "companies", "company_contacts", "company_category_mapping", "sources", "source_categories", "company_sources", "crawl_jobs", "crawl_job_logs", "company_change_logs"]:
    try:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {table}: {count:,}")
    except Exception as e:
        print(f"  {table}: ERROR - {e}")

conn.close()
