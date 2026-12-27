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


def _format_reply(text: str) -> str:
    # The existing HTML bubbles need inline formatting rendered before being displayed.
    text = re.sub(r"\\+r?\\+n|\\+n", "\n", text)
    text = re.sub(r"\\+([*_\x60#.!()+>\[\]-])|\\+(?=\r?$)", r"\1", text, flags=re.MULTILINE)
    text = re.sub(r"(?m)^\s*#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^ *[*-] +", "• ", text)
    text = escape(text)
    text = re.sub(r"\*\*([^*\n]+)\*\*|(?<!\w)__([^_\n]+)__(?!\w)",
                  lambda match: f"<strong>{match[1] or match[2]}</strong>", text)
    text = re.sub(r"\*(?=\S)([^*\n]+?)\*|(?<!\w)_(?=\S)([^_\n]+?)_(?!\w)",
                  lambda match: f"<em>{match[1] or match[2]}</em>", text)
    text = re.sub(r"[*`]", "", text)
    return text.replace("\r\n", "\n").replace("\n", "<br>")


def _queue_question(question: str | None = None) -> None:
    st.session_state["chat_pending"] = (
        question if question is not None else st.session_state.get("chat_text_input", "")
    ).strip()


def _render_message(msg: dict) -> None:
    if msg["role"] == "user":
        html = f'<div class="chat-msg-user">{escape(msg["text"])}</div>'
    else:
        body = _format_reply(msg["text"])
        mode = msg.get("mode", "")
        if mode.startswith("Gemini"):
            mode = "Gemini + Validated Data"
        elif mode in {"Validated Data (Fallback)", "Quota fallback", "Rate limit"}:
            mode = "Validated Data"
        meta = f'<div class="chat-msg-meta">{escape(mode)}</div>' if mode else ""
        html = f'<div class="chat-msg-bot">{body}{meta}</div>'
    st.markdown(html, unsafe_allow_html=True)


@st.fragment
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
            question = st.session_state.pop("chat_pending", "")
            if question:
                history.append({"role": "user", "text": question, "mode": ""})
            if not history:
                st.caption("Ask about orders, GMV, unit economics, cities, the free-delivery experiment, retention, or forecasting.")
                for idx, suggestion in enumerate(SUGGESTED_QUESTIONS):
                    st.button(suggestion, key=f"chat_suggest_{idx}", width="stretch",
                              on_click=_queue_question, args=(suggestion,))
            else:
                visible_before_reply = 7 if question else 8
                for msg in history[-visible_before_reply:]:
                    _render_message(msg)
                if question:
                    reply, mode = ask_zippto(question, data, summarize)
                    response = {"role": "bot", "text": reply, "mode": mode}
                    history.append(response)
                    _render_message(response)

            with st.form("chat_input_form", clear_on_submit=True):
                in_col, btn_col = st.columns([3.2, 1], gap="small")
                with in_col:
                    st.text_input(
                        "Ask a question",
                        placeholder="Ask about orders, cities, margins…",
                        label_visibility="collapsed",
                        key="chat_text_input",
                    )
                with btn_col:
                    st.form_submit_button("Ask", width="stretch", on_click=_queue_question)

    with st.container(key="chat_launcher"):
        icon = "✕" if st.session_state["chat_open"] else "💬"
        st.button(icon, key="chat_launcher_btn", on_click=_toggle_chat, help="Ask Zippto")
