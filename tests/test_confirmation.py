"""Regression test: a write tool must never run without the user's yes - even if the
LLM asks for it twice. Uses a FAKE LLM: no API calls, same result every time.
Run: python -m tests.test_confirmation"""
import os
import tempfile

os.environ["HELPDESK_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")  # before app imports

import app.agent as agent  # noqa: E402
from app.db import connect, init_db  # noqa: E402

TICKET = ("create_ticket", {"summary": "VPN down", "category": "network", "priority": "medium"})


def count_tickets() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]


def test_double_write_call_needs_confirmation():
    init_db()
    fake_steps = iter([("m", [TICKET], ""), ("m", [TICKET], ""), ("m", [], "Some advice.")])
    agent.chat_step = lambda history, tools, system: next(fake_steps)  # fake Gemini
    agent.find_duplicate = lambda email, summary: None                 # no embeddings
    agent.model_message = agent.tool_result_message = lambda *a: "msg"
    agent.PENDING.update(call=None, duplicate=None)

    agent.run_agent([], "VPN down, open a ticket", "anna.schmidt@example.com", verbose=False)
    assert count_tickets() == 0, "ticket created without confirmation!"

    agent.run_agent([], "yes", "anna.schmidt@example.com", verbose=False)
    assert count_tickets() == 1, "exactly one ticket after yes"


if __name__ == "__main__":
    test_double_write_call_needs_confirmation()
    print("PASS: write tools always wait for the user's yes")
