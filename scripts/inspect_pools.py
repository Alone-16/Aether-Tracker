import sys
sys.path.insert(0, ".")
import sqlite3
from backend.config import DB_PATH

conn = sqlite3.connect(str(DB_PATH))
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT * FROM pulls WHERE game='wuwa' AND pool_type='12'").fetchall()
print(f"Pool 12 count: {len(rows)}")
for r in rows:
    print(dict(r))

print("\n--- Summary of all pool types in DB ---")
p_rows = conn.execute("SELECT pool_type, count(*) as c, count(distinct item_name) as items, min(ts_ms) as min_ts, max(ts_ms) as max_ts FROM pulls WHERE game='wuwa' GROUP BY pool_type ORDER BY CAST(pool_type AS INTEGER)").fetchall()
for p in p_rows:
    print(f"Pool {p['pool_type']}: {p['c']} pulls (from {p['min_ts']} to {p['max_ts']})")
