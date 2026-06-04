import sqlite3
db = sqlite3.connect('data/career_tracker.db')
db.row_factory = sqlite3.Row
emails = db.execute("SELECT id, subject, category FROM emails WHERE status = 'APPROVED' AND id NOT IN (SELECT related_email_id FROM approval_queue WHERE related_email_id IS NOT NULL)").fetchall()
print(f'Found {len(emails)} extra APPROVED emails:')
for r in emails:
    print(f"category={r['category']}, id={r['id']}")
