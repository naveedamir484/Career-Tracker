import sqlite3
db = sqlite3.connect('data/career_tracker.db')
db.execute("UPDATE emails SET status='UNPROCESSED', category=NULL WHERE status = 'APPROVED' AND id NOT IN (SELECT related_email_id FROM approval_queue WHERE related_email_id IS NOT NULL)")
db.commit()
print("Fixed DB state.")
