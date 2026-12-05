"""The 4 tools the agent can call. Plain Python functions - no LLM here.
Each returns a dict, which we send back to the LLM as the tool result.

SECURITY: the tools never take an email from the LLM. Who the user is comes
from the login layer (CURRENT_USER), so "I am Ben" in chat cannot fool them."""
from app.db import connect, user_exists
from app.rag import search
from app.routing import route

CURRENT_USER = {"email": None}  # set by login code (SSO in real life), never by the LLM


NOT_LOGGED_IN = {"error": "No valid logged-in user. Ask the user to log in again."}


def _me() -> str | None:
    """Return the logged-in email, or None if it is not a real user (check B)."""
    email = CURRENT_USER["email"]
    return email if email and user_exists(email) else None


def check_account_status() -> dict:
    """Look up the logged-in user's account status (active/locked/disabled) and MFA."""
    if _me() is None:
        return NOT_LOGGED_IN
    with connect() as conn:
        # data minimization: only the fields the LLM needs - no email, name, department
        row = conn.execute("SELECT account_status, mfa_enabled FROM users WHERE email = ?",
                           (_me(),)).fetchone()
    return dict(row) if row else {"error": "Logged-in user not found"}


def create_ticket(summary: str, category: str, priority: str) -> dict:
    """Create a helpdesk ticket for the logged-in user.
    category: account|network|hardware|software|other.
    account = login, password, lockout, MFA of the user's own account;
    software = programs and access to shared resources (e.g. shared mailbox access -> software).
    priority: high = ONLY if the user cannot work at all, or a security incident
    (phishing, lost/stolen device, password leaked);
    medium = something is broken or damaged but the user can still work somehow
    (e.g. cracked screen - external monitor or loaner laptop possible);
    low = request or question, nothing broken.
    Examples: cracked screen -> medium; laptop does not turn on -> high;
    lost laptop -> high; VPN keeps disconnecting -> medium; new software wish -> low."""
    if _me() is None:
        return NOT_LOGGED_IN
    category, priority, team = route(category, priority)  # validate + pick team in code
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO tickets (user_email, summary, category, priority, team) VALUES (?,?,?,?,?)",
            (_me(), summary, category, priority, team),
        )
    return {"ticket_id": cur.lastrowid, "status": "open", "team": team}


def get_ticket_status(ticket_id: int) -> dict:
    """Get the status of one of the logged-in user's own tickets by its ID."""
    if _me() is None:
        return NOT_LOGGED_IN
    with connect() as conn:
        row = conn.execute("SELECT id, summary, category, priority, team, status, created_at "
                           "FROM tickets WHERE id = ? AND user_email = ?",
                           (ticket_id, _me())).fetchone()
    return dict(row) if row else {"error": f"No ticket {ticket_id} found for you"}


def reset_password() -> dict:
    """STUB: send a password reset link to the logged-in user. Changes nothing real.
    Not allowed for disabled accounts - those need a ticket."""
    status = check_account_status()
    if "error" in status:
        return status
    if status["account_status"] == "disabled":
        return {"error": "Account is disabled. Password reset not allowed - a ticket is needed."}
    return {"result": "Reset link sent to the user's registered email (simulated)."}


def search_docs(query: str) -> dict:
    """Search the company IT documentation (VPN, passwords, MFA, printers, Wi-Fi,
    email, laptops, software). Use this for any how-to or troubleshooting question."""
    if _me() is None:
        return NOT_LOGGED_IN
    hits = search(query)
    return {"results": [{"source": h["id"], "text": h["text"]} for h in hits]}


def log_knowledge_gap(question: str) -> dict:
    """Record an IT question when search_docs returned nothing relevant, so IT can improve
    the docs. Do NOT use it if the docs give any next step for the problem.
    Write the question generically: no names, emails or passwords."""
    if _me() is None:
        return NOT_LOGGED_IN
    with connect() as conn:  # data minimization: we store the question, not who asked
        conn.execute("INSERT INTO knowledge_gaps (question) VALUES (?)", (question,))
    return {"result": "Logged for the IT team."}


def add_to_ticket(ticket_id: int, summary: str) -> dict:
    """Merge a repeated report into an existing ticket (as a note).
    NOT given to the LLM - only our code calls it, after the user said yes."""
    with connect() as conn:
        conn.execute("UPDATE tickets SET notes = COALESCE(notes, '') || ? "
                     "WHERE id = ? AND user_email = ?",
                     (f"Reported again: {summary}\n", ticket_id, _me()))
    return {"ticket_id": ticket_id, "merged": True}


TOOLS = [log_knowledge_gap, search_docs, check_account_status, create_ticket, get_ticket_status, reset_password]
