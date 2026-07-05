import os

import streamlit as st

try:
    for key in (
        "NEO4J_URI",
        "NEO4J_USER",
        "NEO4J_USERNAME",
        "NEO4J_PASSWORD",
        "NEO4J_DATABASE",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
    ):
        if key in st.secrets and key not in os.environ:
            os.environ["NEO4J_USER" if key == "NEO4J_USERNAME" else key] = str(st.secrets[key])
except Exception:
    pass

from rag import answer_question, cypher_query, get_configured_api_key, get_configured_driver


st.set_page_config(page_title="MOMo Chatbot", layout="wide")
st.title("MOMo Chatbot")
st.caption("Ask a question. Answers are limited to the available MOMo knowledge graph evidence.")

try:
    get_configured_api_key()
except RuntimeError as exc:
    st.error(str(exc))
    st.stop()

try:
    driver = get_configured_driver()
except RuntimeError as exc:
    st.error(str(exc))
    st.stop()

try:
    cypher_query(driver, "RETURN 1 AS ok")
except Exception as exc:
    st.error(f"Neo4j connection failed: {exc}")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

question = st.chat_input("Ask a question...")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching the knowledge graph..."):
            result = answer_question(question)
            answer = result["answer"]

        st.markdown(answer)

    st.session_state.messages.append({"role": "assistant", "content": answer})
