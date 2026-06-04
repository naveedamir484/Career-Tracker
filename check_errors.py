import sqlite3
db = sqlite3.connect('data/career_tracker.db')
db.row_factory = sqlite3.Row
errors = db.execute("SELECT event_type, data FROM events WHERE event_type LIKE '%error%'").fetchall()
print(f'Found {len(errors)} errors:')
for r in errors[-10:]:
    print(dict(r))
