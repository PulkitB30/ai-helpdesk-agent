"""Run: python -m scripts.tickets -> the IT team's view: most severe first, then oldest first."""
from app.db import connect, init_db

init_db()
with connect() as conn:
    rows = conn.execute("""SELECT id, COALESCE(team, '-') AS team, priority, summary, notes
        FROM tickets WHERE status = 'open'
        ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, created_at""").fetchall()
for r in rows:
    print(f"{r['priority']:7} #{r['id']:<3} {r['team']:10} {r['summary'][:60]}")
    if r["notes"]:
        print(f"{'':12}reported again x{len(r['notes'].strip().splitlines())}")
