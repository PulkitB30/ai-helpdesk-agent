"""Web UI for the helpdesk agent. Run: streamlit run streamlit_app.py
Streamlit reruns this whole script on every click, so state lives in st.session_state."""
import streamlit as st

from app.agent import PENDING, run_agent
from app.db import connect, init_db
from app.rag import build_index

st.set_page_config(page_title="IT Helpdesk Agent", page_icon="🛠️")


@st.cache_resource  # runs once per server start, not on every rerun
def setup() -> list[str]:
    init_db()
    build_index()
    with connect() as conn:
        return [r["email"] for r in conn.execute("SELECT email FROM users")]


users = setup()
state = st.session_state
state.setdefault("user", users[0])
state.setdefault("history", [])     # what the LLM sees
state.setdefault("messages", [])    # what the UI shows: (role, text, tool_calls)
state.setdefault("pending", {"call": None, "duplicate": None})  # per browser session

# --- sidebar: simulated SSO login ---
with st.sidebar:
    st.header("Login (simulated SSO)")
    user = st.selectbox("Logged in as", users, index=users.index(state.user))
    if user != state.user:  # new user -> new, empty conversation
        state.user, state.history, state.messages = user, [], []
        state.pending = {"call": None, "duplicate": None}
        st.rerun()
    st.caption("Fake demo users. Ben's account is locked, David's is disabled.")


def ask(text: str) -> None:
    """Send one message to the agent, using THIS session's pending action."""
    state.messages.append(("user", text, []))
    PENDING.update(state.pending)        # load this user's pending action
    calls = []
    with st.spinner("Thinking..."):
        answer = run_agent(state.history, text, state.user, verbose=False, trace=calls)
    state.pending = dict(PENDING)        # save it back for this session only
    state.messages.append(("assistant", answer, calls))


# --- chat ---
st.title("🛠️ IT Helpdesk Agent")
for role, text, calls in state.messages:
    with st.chat_message(role):
        # Markdown joins single line breaks into one line; "two spaces + \n" keeps them
        # (needed for the confirm question: Problem / Category / Shall I create it?)
        st.markdown(text.replace("\n", "  \n"))
        if calls:
            with st.expander(f"🔧 {len(calls)} tool call(s)"):
                for name, args in calls:
                    st.code(f"{name}({args})", language="python")

# yes/no buttons when a write action waits for confirmation (human-in-the-loop)
if state.pending["call"]:
    yes, no = st.columns(2)
    if yes.button("✅ Yes", use_container_width=True):
        ask("yes")
        st.rerun()
    if no.button("❌ No", use_container_width=True):
        ask("no")
        st.rerun()

if prompt := st.chat_input("Describe your IT problem..."):
    ask(prompt)
    st.rerun()
