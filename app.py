import streamlit as st
import requests

API_URL = "http://127.0.0.1:8000/classify"

st.set_page_config(page_title="Smart Ticket Router")

st.title("Smart Ticket Router")
st.caption("Paste a support message below to see how it gets classified and routed.")

ticket_text = st.text_area("Support ticket message", height=150, placeholder="e.g. My invoice charged me twice this month, please fix ASAP.")

if st.button("Route Ticket", type="primary"):
    if not ticket_text.strip():
        st.warning("Please enter a ticket message first.")
    else:
        try:
            with st.spinner("Classifying..."):
                response = requests.post(API_URL, json={"ticket_text": ticket_text}, timeout=15)
                response.raise_for_status()
                result = response.json()
        except requests.exceptions.RequestException as e:
            st.error(f"Could not reach the backend API. Is it running? ({e})")
            st.stop()

        
        st.subheader("Result")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Category", result["category"])
            st.metric("Priority", f"{result['priority']}")
        with col2:
            st.metric("Assigned Team", result["assigned_team"])
            st.metric("Confidence", f"{result['confidence']:.2f}")

        st.write("**Reasoning:**", result["reasoning"])

        with st.expander("Raw JSON"):
            st.json(result)