"""Find an open ticket of the same user that describes the same problem (by meaning)."""
import math

from app.db import connect
from app.llm import embed

# Measured on sample pairs: same problem 0.88-0.94, different problem 0.75-0.88.
# 0.90 missed a real duplicate (0.893). Because the USER confirms every merge,
# a lower threshold is safe: a false match only costs one "no".
THRESHOLD = 0.85


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def find_duplicate(email: str, summary: str) -> dict | None:
    """Return the most similar open ticket of this user above THRESHOLD, else None."""
    with connect() as conn:  # only this user's tickets - never compare across people
        rows = conn.execute("SELECT id, summary, team FROM tickets "
                            "WHERE user_email = ? AND status = 'open'", (email,)).fetchall()
    if not rows:
        return None
    vectors = embed([summary] + [r["summary"] for r in rows], task="SEMANTIC_SIMILARITY")
    score, row = max(((cosine(vectors[0], v), r) for v, r in zip(vectors[1:], rows)),
                     key=lambda pair: pair[0])
    return {**dict(row), "score": round(score, 3)} if score >= THRESHOLD else None
