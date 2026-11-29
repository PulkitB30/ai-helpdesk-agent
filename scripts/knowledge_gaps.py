"""Run: python -m scripts.knowledge_gaps -> questions the docs could not answer."""
from app.db import connect, init_db

init_db()
with connect() as conn:
    rows = conn.execute("SELECT created_at, question FROM knowledge_gaps ORDER BY id").fetchall()
print(f"{len(rows)} unanswered question(s):")
for r in rows:
    print(f"  {r['created_at']}  {r['question']}")
