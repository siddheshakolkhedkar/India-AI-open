"""Floating 'Ask Zippto' chat widget rendered across all pages."""

from html import escape
import re
from typing import Callable

import pandas as pd
import streamlit as st

from dashboard.chatbot import SUGGESTED_QUESTIONS, ask_zippto
from dashboard.metrics import Filters


def _toggle_chat() -> None:
    st.session_state["chat_open"] = not st.session_state.get("chat_open", False)


def _close_chat() -> None:
    st.session_state["chat_open"] = False


def _format_inline_bold(text: str) -> str:
    escaped = escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped).replace("\n", "<br>")


def _submit_question(question: str, data: Callable[[str], pd.DataFrame], summarize: Callable[[Filters, bool], dict]) -> None:
    q = question.strip()
    if not q:
        return
    history = st.session_state.setdefault("chat_history", [])
    reply, mode = ask_zippto(q, data, summarize)
    history.append({"role": "user", "text": q, "mode": ""})
    history.append({"role": "bot", "text": reply, "mode": mode})


def render_chat_widget(
    data: Callable[[str], pd.DataFrame],
    summarize: Callable[[Filters, bool], dict],
) -> None:
    """Render the fixed bottom-right launcher button and compact floating chat panel."""
    st.session_state.setdefault("chat_open", False)
    st.session_state.setdefault("chat_history", [])

    if st.session_state["chat_open"]:
        with st.container(key="chat_panel"):
            h_left, h_right = st.columns([4, 1], gap="small")
            with h_left:
                st.markdown(
                    '<div class="chat-header"><div><span class="chat-title">Ask Zippto</span> '
                    '<span class="chat-badge">Validated Data</span></div></div>',
                    unsafe_allow_html=True,
                )
            with h_right:
                st.button("✕", key="chat_close_btn", on_click=_close_chat, width="stretch")

            history = st.session_state["chat_history"]
            if not history:
                st.caption("Ask about orders, GMV, unit economics, cities, the free-delivery experiment, retention, or forecasting.")
                for idx, suggestion in enumerate(SUGGESTED_QUESTIONS):
                    if st.button(suggestion, key=f"chat_suggest_{idx}", width="stretch"):
                        _submit_question(suggestion, data, summarize)
                        st.rerun()
            else:
                for msg in history[-8:]:
                    if msg["role"] == "user":
                        st.markdown(
                            f'<div class="chat-msg-user">{escape(msg["text"])}</div>',
                            unsafe_allow_html=True,
                        )
                    else:
                        body = _format_inline_bold(msg["text"])
                        meta = f'<div class="chat-msg-meta">{escape(msg["mode"])}</div>' if msg.get("mode") else ""
                        st.markdown(
                            f'<div class="chat-msg-bot">{body}{meta}</div>',
                            unsafe_allow_html=True,
                        )

            with st.form("chat_input_form", clear_on_submit=True):
                in_col, btn_col = st.columns([3.2, 1], gap="small")
                with in_col:
                    user_text = st.text_input(
                        "Ask a question",
                        placeholder="Ask about orders, cities, margins…",
                        label_visibility="collapsed",
                        key="chat_text_input",
                    )
                with btn_col:
                    submitted = st.form_submit_button("Ask", width="stretch")
                if submitted and user_text.strip():
                    _submit_question(user_text, data, summarize)
                    st.rerun()

    with st.container(key="chat_launcher"):
        icon = "✕" if st.session_state["chat_open"] else "💬"
        st.button(icon, key="chat_launcher_btn", on_click=_toggle_chat, help="Ask Zippto")
