"""Smart Ticket Router frontend - Streamlit app for ticket classification.

Provides:
1. User authentication (login/register)
2. Single-ticket classification with live results
3. Batch demo (classify 20 sample tickets)
4. Few-shot toggle to compare zero-shot vs few-shot prompting
"""

import json
import requests
import streamlit as st

#fast api ka base url (backend)
API_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="Smart Ticket Router", layout="wide")


# --- Session state: remembers the login token between button clicks ----------
if "token" not in st.session_state:
    st.session_state.token = None
    st.session_state.username = None


def auth_headers():
    """Return HTTP headers with the stored JWT bearer token for API requests."""
    return {"Authorization": f"Bearer {st.session_state.token}"}


def login_screen():
    """Display login and signup forms for unauthenticated users."""
    st.title("Smart Ticket Router")
    st.caption("Please log in or create an account to continue.")

    login_tab, signup_tab = st.tabs(["Log in", "Sign up"])

    with login_tab:
        username = st.text_input("Username", key="login_user")
        password = st.text_input("Password", type="password", key="login_pw")
        if st.button("Log in", type="primary"):
            _authenticate("/login", username, password)

    with signup_tab:
        username = st.text_input("Choose a username", key="signup_user")
        password = st.text_input("Choose a password", type="password", key="signup_pw")
        if st.button("Create account", type="primary"):
            _authenticate("/register", username, password)


def _authenticate(path: str, username: str, password: str):
    """Call /login or /register and store the returned token on success."""
    if not username.strip() or not password:
        st.warning("Please enter both a username and a password.")
        return
    try:
        resp = requests.post(
            f"{API_BASE}{path}",
            json={"username": username, "password": password},
            timeout=15,
        )
    except requests.exceptions.RequestException as e:
        st.error(f"Could not reach the backend API. Is it running? ({e})")
        return

    if resp.status_code == 200:
        data = resp.json()
        st.session_state.token = data["access_token"]
        st.session_state.username = data["username"]
        st.rerun()
    else:
        detail = resp.json().get("detail", "Something went wrong.")
        st.error(detail)


def router_screen():
    """Main application UI with tabs for single-ticket and batch demo modes.
    Shows a few-shot toggle and two tabs:
    - Single Ticket: Classify one ticket with live results
    - Batch Demo: Load and classify all 20 sample tickets
    """
    col_title, col_logout = st.columns([4, 1])
    with col_title:
        st.title("Smart Ticket Router")
        st.caption(f"Logged in as **{st.session_state.username}**")
    with col_logout:
        if st.button("Log out"):
            st.session_state.token = None
            st.session_state.username = None
            st.rerun()

    # Few-shot toggle
    use_few_shot = st.checkbox("Use few-shot prompting (with examples)", value=False)
    if use_few_shot:
        st.info("ℹ️ Few-shot mode: The model will see 3 example tickets before classifying your ticket. This often improves accuracy.")

    # Main tabs: Single Ticket vs Batch Demo
    tab_single, tab_batch = st.tabs(["Single Ticket", "Batch Demo"])

    with tab_single:
        _single_ticket_tab(use_few_shot)

    with tab_batch:
        _batch_demo_tab(use_few_shot)


def _single_ticket_tab(use_few_shot: bool):
    """Tab UI for classifying a single support ticket.
    User enters ticket text, clicks 'Route Ticket', and sees the classification
    result with category, priority, team assignment, confidence, and reasoning.
    """
    ticket_text = st.text_area(
        "Support ticket message",
        height=150,
        placeholder="e.g. My invoice charged me twice this month, please fix ASAP.",
        key="single_ticket_input",
    )

    if st.button("Route Ticket", type="primary", key="single_route"):
        if not ticket_text.strip():
            st.warning("Please enter a ticket message first.")
            return
        try:
            with st.spinner("Classifying..."):
                response = requests.post(
                    f"{API_BASE}/classify",
                    json={"ticket_text": ticket_text, "use_few_shot": use_few_shot},
                    headers=auth_headers(),
                    timeout=15,
                )
        except requests.exceptions.RequestException as e:
            st.error(f"Could not reach the backend API. Is it running? ({e})")
            return

        if response.status_code == 401:
            st.error("Your session expired. Please log in again.")
            st.session_state.token = None
            st.rerun()
            return
        response.raise_for_status()
        result = response.json()

        st.subheader("Result")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Category", result["category"])
            st.metric("Priority", result["priority"])
        with col2:
            st.metric("Assigned Team", result["assigned_team"])
            st.metric("Confidence", f"{result['confidence']:.2f}")

        st.write("**Reasoning:**", result["reasoning"])

        with st.expander("Raw JSON"):
            st.json(result)


def _batch_demo_tab(use_few_shot: bool):
    """Tab UI for classifying all 20 sample tickets in one batch.

    Loads sample_tickets.json, classifies all with one click, and displays:
    - Summary stats (total tickets, total time, avg time per ticket)
    - Categorization breakdown (categories and priorities assigned)
    - Detailed results table with per-ticket metrics
    - Expandable detail view with full reasoning for each ticket
    """
    st.subheader("Batch Classification Demo")
    st.write("Load and classify 20 sample support tickets to see the router in action.")

    # Try to load sample tickets
    try:
        with open("sample_tickets.json") as f:
            sample_tickets = json.load(f)
    except FileNotFoundError:
        st.error("❌ sample_tickets.json not found. Please ensure it's in the project directory.")
        return
    except json.JSONDecodeError:
        st.error("❌ sample_tickets.json is not valid JSON.")
        return

    st.write(f"**Loaded {len(sample_tickets)} sample tickets.**")

    if st.button("Classify All", type="primary", key="batch_classify"):
        with st.spinner("Classifying all tickets..."):
            try:
                response = requests.post(
                    f"{API_BASE}/classify/batch",
                    json={
                        "tickets": [t["text"] for t in sample_tickets],
                        "use_few_shot": use_few_shot,
                    },
                    headers=auth_headers(),
                    timeout=60,  # Batch can take a bit longer
                )
            except requests.exceptions.RequestException as e:
                st.error(f"Could not reach the backend API. Is it running? ({e})")
                return

            if response.status_code == 401:
                st.error("Your session expired. Please log in again.")
                st.session_state.token = None
                st.rerun()
                return
            response.raise_for_status()
            data = response.json()

        # Summary stats
        st.subheader("Summary")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Total Tickets", len(data["results"]))
        with col2:
            st.metric("Total Time", f"{data['total_ms']/1000:.2f}s")
        with col3:
            avg_ms = data["total_ms"] / len(data["results"])
            st.metric("Avg Time/Ticket", f"{avg_ms:.1f}ms")

        # Category breakdown
        categories = {}
        priorities = {}
        for result in data["results"]:
            cat = result["category"]
            pri = result["priority"]
            categories[cat] = categories.get(cat, 0) + 1
            priorities[pri] = priorities.get(pri, 0) + 1

        col_cat, col_pri = st.columns(2)
        with col_cat:
            st.write("**Categories:**")
            for cat in sorted(categories.keys()):
                st.write(f"  {cat}: {categories[cat]}")
        with col_pri:
            st.write("**Priorities:**")
            for pri in ["High", "Medium", "Low"]:
                count = priorities.get(pri, 0)
                st.write(f"  {pri}: {count}")

        # Detailed results as table
        st.subheader("Results")
        table_data = []
        for i, result in enumerate(data["results"]):
            table_data.append({
                "Ticket #": i + 1,
                "Category": result["category"],
                "Priority": result["priority"],
                "Team": result["assigned_team"],
                "Confidence": f"{result['confidence']:.0%}",
                "Time (ms)": f"{result['processing_ms']:.1f}",
            })

        st.dataframe(table_data, use_container_width=True)

        # Detailed view expander
        with st.expander("Show detailed classifications"):
            for i, result in enumerate(data["results"]):
                with st.container():
                    st.write(f"**Ticket #{i+1}**")
                    ticket = sample_tickets[i]
                    st.caption(ticket["text"][:100] + ("..." if len(ticket["text"]) > 100 else ""))
                    col_left, col_right = st.columns(2)
                    with col_left:
                        st.write(f"Category: **{result['category']}**")
                        st.write(f"Priority: **{result['priority']}**")
                    with col_right:
                        st.write(f"Team: **{result['assigned_team']}**")
                        st.write(f"Confidence: **{result['confidence']:.0%}**")
                    st.caption(f"Reasoning: {result['reasoning']}")
                    st.divider()


# --- Route between the login screen and the app ------------------------------
if st.session_state.token:
    router_screen()
else:
    login_screen()
