"""Ticket routing. The LLM picks category and priority (understanding);
this code picks the team (a company rule must be exact and testable)."""

ROUTES = {  # category -> team
    "account": "IT Admin",
    "network": "Network",
    "hardware": "Hardware",
    "software": "Software",
    "other": "Helpdesk",
}
PRIORITIES = {"low", "medium", "high"}


def route(category: str, priority: str) -> tuple[str, str, str]:
    """Return (category, priority, team). Invalid LLM values fall back to safe defaults."""
    category, priority = category.strip().lower(), priority.strip().lower()
    if category not in ROUTES:
        category = "other"
    if priority not in PRIORITIES:
        priority = "medium"
    return category, priority, ROUTES[category]
