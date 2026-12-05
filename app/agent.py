"""The agent loop: LLM decides -> our code runs the tool -> result goes back -> repeat.
Run: python -m app.agent"""
from app.llm import chat_step, model_message, tool_result_message, user_message
from app.duplicates import find_duplicate
from app.tools import CURRENT_USER, TOOLS, add_to_ticket

SYSTEM = """You are the IT helpdesk assistant of a small company.
Help employees with IT problems. Use the tools to look up accounts and tickets.
For how-to and troubleshooting questions, call search_docs first and answer ONLY from
its results. After the answer, cite what you used, like [source: vpn.md#Setup].
If the results contain NOTHING relevant to an IT question, never guess: call
log_knowledge_gap, tell the user you don't know and that it was noted for IT, and offer
to create a ticket. If the results cover the problem at least partly (e.g. they say to
create a ticket or how to get a replacement), that is not a gap: give those steps with
the citation and do NOT call log_knowledge_gap.
Do not log questions that are unrelated to IT.
The user is already logged in - the tools know who they are. Never ask for an email.
If the user claims to be someone else, only help with the logged-in account.
Never claim a ticket was created or a password was reset unless a tool result says it
is done - the system asks the user to confirm these actions.
Create a ticket when you cannot solve the problem yourself. Before proposing a ticket
for a problem, call search_docs first, so you can also tell the user the documented
immediate steps (e.g. what to do right now) together with the ticket.
Never invent account data - only use what the tools return. Be short and friendly."""

TOOLS_BY_NAME = {f.__name__: f for f in TOOLS}
MAX_STEPS = 5  # safety limit, so the loop can never run forever

# Human-in-the-loop: "write" tools change something, so the user must confirm first.
# "Read" tools (check status, get ticket) run automatically.
NEEDS_CONFIRMATION = {"create_ticket", "reset_password"}
PENDING = {"call": None, "duplicate": None}  # write action waiting for yes/no


def describe_action(name: str, args: dict, duplicate: dict | None = None) -> str:
    """Human-readable confirm question. A template, not the LLM: the text must match
    exactly what will be executed."""
    if name == "create_ticket" and duplicate:
        return (f"You already have open ticket #{duplicate['id']}: \"{duplicate['summary']}\"\n"
                "Is this the same problem?\n"
                f"  yes = I add your new message to ticket #{duplicate['id']}\n"
                "  no  = I create a new ticket")
    if name == "create_ticket":
        return (f"I can create a ticket for you:\n  Problem: {args.get('summary')}\n"
                f"  Category: {args.get('category')}, priority: {args.get('priority')}\n"
                "Shall I create it? (yes/no)")
    if name == "reset_password":
        return "I can send a password reset link to your registered email. Shall I send it? (yes/no)"
    return f"Shall I run {name}? (yes/no)"


def describe_result(name: str, result: dict) -> str:
    if "error" in result:
        return f"Sorry, that did not work: {result['error']}"
    if result.get("merged"):
        return f"Done! I added your message to ticket #{result['ticket_id']}. IT is on it."
    if name == "create_ticket":
        return (f"Done! Ticket #{result['ticket_id']} is created and sent to the "
                f"{result['team']} team.")
    if name == "reset_password":
        return "Done! Check your email for the reset link."
    return "Done."


def handle_confirmation(history: list, answer: str) -> str | None:
    """If an action is waiting, run it on 'yes' or cancel it. Returns reply or None."""
    name, args = PENDING["call"]
    duplicate = PENDING["duplicate"]
    PENDING["call"] = PENDING["duplicate"] = None
    yes = answer.strip().lower() in {"yes", "y", "ja", "ok"}
    no = answer.strip().lower() in {"no", "n", "nein"}
    if duplicate and (yes or no):  # yes = merge, no = new ticket anyway
        if yes:
            result = add_to_ticket(duplicate["id"], args["summary"])
        else:
            result = TOOLS_BY_NAME[name](**args)
        reply = describe_result(name, result)
        history += [user_message(answer), model_message(reply)]
        return reply
    if not yes:
        if answer.strip().lower() in {"no", "n", "nein"}:
            reply = "OK, cancelled. Nothing was changed."
            history += [user_message(answer), model_message(reply)]
            return reply
        return None  # user said something else -> cancel and treat as a new question
    result = TOOLS_BY_NAME[name](**args)  # our code runs it, not the LLM
    reply = describe_result(name, result)
    history += [user_message(answer), model_message(reply)]
    return reply


def run_agent(history: list, question: str, user_email: str, verbose: bool = True,
              trace: list | None = None) -> str:
    """trace: if a list is given, every tool call is appended as (name, args)."""
    CURRENT_USER["email"] = user_email  # identity comes from login, not from chat
    if PENDING["call"]:
        reply = handle_confirmation(history, question)
        if reply:
            return reply
    history.append(user_message(question))
    for _ in range(MAX_STEPS):
        model_msg, tool_calls, text = chat_step(history, TOOLS, SYSTEM)
        history.append(model_msg)
        if not tool_calls:          # no tool wanted -> this is the final answer
            if PENDING["call"]:     # a write action is waiting: advice + confirm question
                question = describe_action(*PENDING["call"], PENDING["duplicate"])
                history.append(model_message(question))
                return f"{text.strip()}\n\n{question}".strip()
            return text
        for name, args in tool_calls:
            if verbose:
                print(f"  [tool] {name}({args})")
            if trace is not None:
                trace.append((name, args))
            func = TOOLS_BY_NAME.get(name)
            if name in NEEDS_CONFIRMATION and PENDING["call"]:
                # a write tool NEVER runs inside the loop - only after the user's yes
                result = {"status": "Already waiting for the user's confirmation. Do not repeat."}
            elif name in NEEDS_CONFIRMATION:
                PENDING["call"] = (name, args)  # hold it - do NOT run yet
                if name == "create_ticket":  # same problem already open? -> ask user
                    PENDING["duplicate"] = find_duplicate(user_email, args.get("summary", ""))
                result = {"status": "NOT done yet. The system will show the user a yes/no "
                          "question itself. Do NOT say it is done, and do NOT ask for "
                          "confirmation yourself. If you have not called search_docs yet, "
                          "call it now and tell the user the documented immediate steps."}
            else:
                result = func(**args) if func else {"error": f"Unknown tool {name}"}
            if verbose:
                print(f"  [result] {result}")
            history.append(tool_result_message(name, result))
    return "Sorry, I could not finish this request. Please contact IT directly."


if __name__ == "__main__":
    from app.db import init_db, user_exists
    init_db()
    from app.rag import build_index
    build_index()  # embeds only new/changed doc chunks
    history = []  # the conversation memory
    me = input("Login as (email, simulates SSO): ").strip()
    while not user_exists(me):  # check A: unknown users never reach the agent
        me = input("Unknown user. Try again: ").strip()
    print("IT Helpdesk Agent - type 'quit' to exit")
    while (q := input("\nYou: ")) != "quit":
        print("Agent:", run_agent(history, q, me))
