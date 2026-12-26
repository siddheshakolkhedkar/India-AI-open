"""Presentation primitives for the Zippto Night Owl dashboard."""

from decimal import Decimal, ROUND_HALF_EVEN
from html import escape
from math import ceil, floor, log10

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

BG, CARD, EDGE = "#F6F7FB", "#FFFFFF", "#E6E9F2"
VIOLET, CYAN, GREEN, RED = "#4F46E5", "#0EA5E9", "#10B981", "#EF4444"
INK, MUTED = "#0F172A", "#64748B"
BAND_COLORS = {"Night": VIOLET, "Day": CYAN}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

:root {
  --bg: #f6f7fb;
  --ink: #0f172a;
  --muted: #64748b;
  --card: #ffffff;
  --edge: #e6e9f2;
  --indigo: #4f46e5;
  --indigo-soft: #eef2ff;
  --sky: #0ea5e9;
  --pos: #059669;
  --pos-bg: #dcfce7;
  --neg: #dc2626;
  --neg-bg: #fee2e2;
  --ease-enter: cubic-bezier(0.22, 1, 0.36, 1);
}

html, body, [class*="css"] {
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  color: var(--ink);
}

[data-testid="stApp"],
[data-testid="stMain"],
.stMainBlockContainer {
  background: transparent !important;
}

[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(at 8% 12%, rgba(224, 231, 255, 0.85) 0px, transparent 48%),
    radial-gradient(at 92% 10%, rgba(254, 243, 199, 0.75) 0px, transparent 45%),
    radial-gradient(at 85% 88%, rgba(219, 234, 254, 0.8) 0px, transparent 50%),
    radial-gradient(at 15% 85%, rgba(243, 232, 255, 0.75) 0px, transparent 50%),
    #fafbff !important;
}

[data-testid="stHeader"],
#MainMenu, [data-testid="stAppDeployButton"], [data-testid="stMainMenu"], footer {
  display: none !important;
}

.stMainBlockContainer {
  max-width: 1480px;
  padding: 1.35rem clamp(1rem, 3vw, 2.75rem) 3rem;
}

/* Hide left sidebar completely */
[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"],
button[data-testid="stExpandSidebarButton"] {
  display: none !important;
}

.brand {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding-left: 0.35rem;
}
.brand-name {
  color: var(--ink);
  font-family: 'Space Grotesk', sans-serif;
  font-size: 1.1rem;
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.1;
  white-space: nowrap;
}
.brand-sub {
  color: var(--muted);
  font-size: 0.68rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  margin-top: 0.12rem;
  white-space: nowrap;
}

/* Clean Top Horizontal Navigation Bar with Black Pill Buttons */
.st-key-top_nav {
  position: relative;
  z-index: 20;
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(14px);
  border: 1px solid var(--edge);
  border-radius: 9999px;
  padding: 0.62rem 1rem;
  min-height: 3.75rem;
  display: flex;
  align-items: center;
  margin-bottom: 1.5rem;
  box-shadow: 0 4px 20px rgba(15, 23, 42, 0.045);
}
.st-key-top_nav > div {
  width: 100%;
}
.st-key-top_nav [data-testid="stHorizontalBlock"] {
  align-items: center !important;
  gap: 0.4rem;
}
.st-key-top_nav [data-testid="stColumn"] {
  display: flex;
  align-items: center;
}
.st-key-top_nav [data-testid="stElementContainer"],
.st-key-top_nav [data-testid="stMarkdownContainer"] p {
  margin: 0 !important;
}
.st-key-top_nav button {
  border-radius: 9999px !important;
  font-size: 0.81rem !important;
  font-weight: 600 !important;
  padding: 0.48rem 0.9rem !important;
  min-height: 2.35rem !important;
  white-space: nowrap !important;
  background: #111827 !important;
  border: 1px solid #111827 !important;
  color: #ffffff !important;
  transition: transform 150ms var(--ease-enter), background-color 180ms ease, box-shadow 180ms ease, border-color 180ms ease !important;
}
.st-key-top_nav button[kind="primary"] {
  background: #090d16 !important;
  border: 1.5px solid #4f46e5 !important;
  color: #ffffff !important;
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.2), 0 6px 16px rgba(15, 23, 42, 0.2) !important;
}
.st-key-top_nav [data-testid="stPopover"] button {
  background: #ffffff !important;
  border: 1px solid var(--edge) !important;
  color: var(--ink) !important;
}
.st-key-top_nav button:active {
  transform: scale(0.97);
}

/* Compact Horizontal Filter Toolbar */
.st-key-filter_bar {
  background: var(--card);
  border: 1px solid var(--edge);
  border-radius: 1rem;
  padding: 0.85rem 1.15rem 0.65rem;
  margin-bottom: 1.25rem;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
}
.st-key-filter_bar [data-testid="stHorizontalBlock"] {
  align-items: end;
  gap: 0.75rem;
}
.st-key-filter_bar button {
  border-radius: 9999px !important;
  font-size: 0.8rem !important;
  font-weight: 600 !important;
}

/* Analytical Page Hero */
.hero {
  padding: 1.35rem 1.6rem;
  background: var(--card);
  border: 1px solid var(--edge);
  border-left: 4px solid var(--indigo);
  border-radius: 1rem;
  box-shadow: 0 2px 12px rgba(15, 23, 42, 0.035);
  margin-bottom: 1.15rem;
  animation: fadeSlideUp 320ms var(--ease-enter) both;
}
.hero h1 {
  font-family: 'Space Grotesk', sans-serif;
  font-size: clamp(1.6rem, 2.8vw, 2.3rem);
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--ink);
  margin: 0.35rem 0 0.35rem;
  padding: 0;
  line-height: 1.12;
}
.hero p {
  margin: 0;
  color: var(--muted);
  font-size: 0.94rem;
  line-height: 1.5;
}
.scope {
  display: inline-block;
  color: var(--indigo);
  background: var(--indigo-soft);
  padding: 0.2rem 0.65rem;
  border-radius: 9999px;
  font-size: 0.69rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

/* KPI Grid & Cards (Reference 2) */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
  gap: 0.9rem;
  margin: 0.55rem 0 0.95rem;
}
.kpi {
  min-width: 0;
  border: 1px solid var(--edge);
  border-radius: 1rem;
  background: var(--card);
  padding: 1.05rem 1.15rem;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
  transition: transform 180ms var(--ease-enter), box-shadow 180ms ease, border-color 180ms ease;
}
.kpi-label {
  color: var(--muted);
  font-size: 0.78rem;
  font-weight: 600;
}
.kpi-value {
  color: var(--ink);
  font-family: 'Space Grotesk', sans-serif;
  font-size: clamp(1.22rem, 1.75vw, 1.82rem);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.03em;
  overflow-wrap: anywhere;
  margin: 0.32rem 0 0.28rem;
  line-height: 1.18;
}
.kpi-detail {
  color: var(--muted);
  font-size: 0.74rem;
  line-height: 1.38;
}
.kpi-value.pos { color: var(--pos); }
.kpi-value.neg { color: var(--neg); }

/* Featured Indigo KPI Card (Reference 2 Total Sales style) */
.kpi.featured {
  background: linear-gradient(135deg, #4f46e5 0%, #6366f1 100%);
  border-color: #4f46e5;
  box-shadow: 0 10px 24px -6px rgba(79, 70, 229, 0.38);
}
.kpi.featured .kpi-label { color: rgba(255, 255, 255, 0.85); }
.kpi.featured .kpi-value { color: #ffffff; }
.kpi.featured .kpi-value.pos { color: #a7f3d0; }
.kpi.featured .kpi-value.neg { color: #fecaca; }
.kpi.featured .kpi-detail { color: rgba(255, 255, 255, 0.8); }

/* Section & Chart Containers */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--card);
  border-color: var(--edge) !important;
  border-radius: 1rem !important;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
}

h2, h3 {
  font-family: 'Space Grotesk', sans-serif;
  letter-spacing: -0.025em;
  color: var(--ink);
}

.chart-title {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 1.05rem;
  color: var(--ink);
  font-weight: 700;
  margin: 0.05rem 0 0.2rem;
}
.chart-copy {
  color: var(--muted);
  font-size: 0.78rem;
  line-height: 1.42;
  min-height: 1rem;
  margin: 0 0 0.45rem;
}

.takeaway {
  background: #ffffff;
  border-radius: 0.85rem;
  border: 1px solid var(--edge);
  border-left: 4px solid var(--sky);
  padding: 0.8rem 1.05rem;
  font-size: 0.9rem;
  line-height: 1.5;
  color: var(--ink);
  margin: 0.25rem 0 1rem;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.025);
}
.takeaway strong {
  color: #0284c7;
  font-weight: 700;
  margin-right: 0.45rem;
}

.midnight-panel {
  padding: 1.05rem 1.2rem 0.35rem;
  border: 1px solid #c7d2fe;
  border-radius: 1rem;
  background: linear-gradient(180deg, #f5f7ff 0%, #ffffff 100%);
  margin-bottom: 0.85rem;
}

/* Minimal Spacious Landing Page (Reference 1 pastel mesh + Reference 3 editorial) */
.landing-stage {
  position: relative;
  z-index: 2;
  max-width: 880px;
  margin: 3.25rem auto 0;
  text-align: center !important;
  padding: 3.75rem 2.25rem 3rem;
  border-radius: 2rem;
  background: rgba(255, 255, 255, 0.72);
  backdrop-filter: blur(20px);
  border: 1px solid rgba(255, 255, 255, 0.92);
  box-shadow: 0 24px 64px -16px rgba(79, 70, 229, 0.14);
  animation: fadeSlideUp 420ms var(--ease-enter) both;
}
.landing-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
  padding: 0.4rem 1.05rem;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid #e0e7ff;
  color: var(--indigo);
  font-family: 'Manrope', sans-serif;
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  box-shadow: 0 2px 10px rgba(79, 70, 229, 0.08);
  margin: 0 auto 1.45rem;
}
.landing-title {
  font-family: 'Space Grotesk', sans-serif !important;
  font-size: clamp(2.35rem, 4.6vw, 3.65rem) !important;
  font-weight: 700 !important;
  letter-spacing: -0.03em !important;
  line-height: 1.08 !important;
  color: var(--ink);
  text-align: center !important;
  max-width: 760px;
  margin: 0 auto 1.25rem !important;
}
.landing-title span {
  background: linear-gradient(135deg, #4f46e5 0%, #0ea5e9 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}
.landing-sub {
  font-family: 'Manrope', sans-serif !important;
  font-size: clamp(1rem, 1.25vw, 1.12rem) !important;
  font-weight: 500 !important;
  color: #475569;
  text-align: center !important;
  max-width: 600px;
  margin: 0 auto !important;
  line-height: 1.65 !important;
  letter-spacing: -0.005em;
}
.st-key-landing_cta {
  position: relative;
  z-index: 2;
  max-width: 260px;
  margin: 1.85rem auto 2rem !important;
}
.st-key-landing_cta button {
  border-radius: 9999px !important;
  background: #111827 !important;
  border: 1px solid #111827 !important;
  color: #ffffff !important;
  font-family: 'Space Grotesk', sans-serif !important;
  font-size: 0.96rem !important;
  font-weight: 700 !important;
  padding: 0.78rem 2rem !important;
  min-height: 3.15rem !important;
  box-shadow: 0 10px 26px -6px rgba(15, 23, 42, 0.32) !important;
  transition: transform 160ms var(--ease-enter), background-color 180ms ease, box-shadow 180ms ease !important;
}

.section-header {
  margin: 1.65rem 0 0.75rem;
  padding-bottom: 0.45rem;
  border-bottom: 1px solid var(--edge);
}
.section-header h3 {
  margin: 0 0 0.15rem;
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--ink);
}
.section-header p {
  margin: 0;
  font-size: 0.82rem;
  color: var(--muted);
}

/* Hover interactions gated for pointer devices */
@media (hover: hover) and (pointer: fine) {
  .st-key-top_nav button:hover {
    background: #1f2937 !important;
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.18) !important;
  }
  .st-key-top_nav button[kind="primary"]:hover {
    background: #090d16 !important;
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.28), 0 8px 20px rgba(15, 23, 42, 0.24) !important;
  }
  .st-key-top_nav [data-testid="stPopover"] button:hover {
    background: #f8fafc !important;
    border-color: #cbd5e1 !important;
  }
  .st-key-landing_cta button:hover {
    background: #1f2937 !important;
    transform: translateY(-2px);
    box-shadow: 0 14px 32px -6px rgba(79, 70, 229, 0.35) !important;
  }
  .st-key-chat_launcher button:hover {
    background: #1f2937 !important;
    transform: translateY(-2px);
    box-shadow: 0 16px 34px -6px rgba(15, 23, 42, 0.45) !important;
  }
  .kpi:hover {
    transform: translateY(-2px);
    box-shadow: 0 10px 26px -8px rgba(15, 23, 42, 0.1);
    border-color: #c7d2fe;
  }
  .kpi.featured:hover {
    box-shadow: 0 14px 30px -6px rgba(79, 70, 229, 0.45);
    border-color: #4f46e5;
  }
}

@keyframes fadeSlideUp {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .hero, .landing-stage, .st-key-chat_panel {
    animation: none !important;
  }
  .mesh-blob {
    animation-play-state: paused !important;
  }
  .kpi, .st-key-top_nav button, .st-key-landing_cta button {
    transition: background-color 150ms ease, color 150ms ease, border-color 150ms ease !important;
  }
  .kpi:hover, .st-key-top_nav button:hover, .st-key-landing_cta button:hover {
    transform: none !important;
  }
}

@media (max-width: 768px) {
  .st-key-top_nav {
    border-radius: 1rem;
    padding: 0.45rem;
  }
  .landing-stage {
    margin: 1.5rem auto 1rem;
    padding: 2.5rem 1.25rem 2rem;
  }
}

@media (max-width: 650px) {
  .stMainBlockContainer {
    padding: 1.25rem 0.75rem 2rem;
  }
  .hero { padding: 1rem; }
  .landing-stage { margin: 1.5rem auto 1rem; padding: 2.5rem 1.25rem 2rem; }
  .st-key-chat_launcher { right: 0.9rem; bottom: 0.9rem; }
  .st-key-chat_panel {
    right: 0.75rem;
    left: 0.75rem;
    width: auto;
    bottom: 4.85rem;
    max-height: 70vh;
  }
}

/* Floating Ask Zippto Chatbot */
.st-key-chat_launcher {
  position: fixed;
  right: 1.5rem;
  bottom: 1.5rem;
  z-index: 999;
  width: 3.35rem;
  height: 3.35rem;
}
.st-key-chat_launcher button {
  width: 3.35rem !important;
  height: 3.35rem !important;
  min-height: 3.35rem !important;
  padding: 0 !important;
  border-radius: 0.95rem !important;
  background: #111827 !important;
  border: 1px solid #111827 !important;
  color: #ffffff !important;
  font-size: 1.2rem !important;
  box-shadow: 0 12px 28px -6px rgba(15, 23, 42, 0.38) !important;
  transition: transform 160ms var(--ease-enter), background-color 180ms ease, box-shadow 180ms ease !important;
}
.st-key-chat_launcher button:active {
  transform: scale(0.95);
}

.st-key-chat_panel {
  position: fixed;
  right: 1.5rem;
  bottom: 5.35rem;
  z-index: 998;
  width: min(390px, calc(100vw - 2rem));
  max-height: min(560px, calc(100vh - 7rem));
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid var(--edge);
  border-radius: 1.15rem;
  padding: 0.95rem 1rem 0.9rem;
  box-shadow: 0 24px 60px -12px rgba(15, 23, 42, 0.24);
  animation: chatPanelIn 220ms var(--ease-enter) both;
}
@keyframes chatPanelIn {
  from {
    opacity: 0;
    transform: translateY(10px) scale(0.97);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 0.55rem;
  border-bottom: 1px solid var(--edge);
  margin-bottom: 0.65rem;
}
.chat-title {
  font-family: 'Space Grotesk', sans-serif;
  font-size: 1rem;
  font-weight: 700;
  color: var(--ink);
}
.chat-badge {
  font-size: 0.66rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--indigo);
  background: var(--indigo-soft);
  padding: 0.18rem 0.55rem;
  border-radius: 9999px;
}
.chat-msg-user {
  background: #111827;
  color: #ffffff;
  padding: 0.55rem 0.8rem;
  border-radius: 0.85rem 0.85rem 0.2rem 0.85rem;
  font-size: 0.84rem;
  line-height: 1.45;
  margin: 0.35rem 0 0.35rem 1.8rem;
}
.chat-msg-bot {
  background: #f8fafc;
  border: 1px solid var(--edge);
  color: var(--ink);
  padding: 0.6rem 0.8rem;
  border-radius: 0.85rem 0.85rem 0.85rem 0.2rem;
  font-size: 0.84rem;
  line-height: 1.48;
  margin: 0.35rem 0.8rem 0.35rem 0;
}
.chat-msg-meta {
  font-size: 0.68rem;
  color: var(--muted);
  margin-top: 0.28rem;
}
.st-key-chat_panel button {
  border-radius: 9999px !important;
  font-size: 0.76rem !important;
}
</style>
"""

LANDING_BG_CSS = """
<style>
[data-testid="stApp"],
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
.stMainBlockContainer {
  background: transparent !important;
}
.mesh-backdrop {
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  overflow: hidden;
  background: #f8faff;
}
.mesh-blob {
  position: absolute;
  border-radius: 9999px;
  filter: blur(56px);
  opacity: 0.88;
  will-change: transform;
}
.blob-lavender {
  width: 48vw;
  height: 48vw;
  min-width: 380px;
  min-height: 380px;
  top: -14%;
  left: -10%;
  background: radial-gradient(circle, rgba(165, 180, 252, 0.88) 0%, rgba(221, 214, 254, 0.62) 55%, transparent 100%);
  animation: driftLavender 12s ease-in-out infinite alternate;
}
.blob-cream {
  width: 44vw;
  height: 44vw;
  min-width: 360px;
  min-height: 360px;
  top: -10%;
  right: -8%;
  background: radial-gradient(circle, rgba(253, 230, 138, 0.82) 0%, rgba(254, 243, 199, 0.6) 55%, transparent 100%);
  animation: driftCream 14s ease-in-out infinite alternate;
}
.blob-blue {
  width: 50vw;
  height: 50vw;
  min-width: 400px;
  min-height: 400px;
  bottom: -18%;
  right: 8%;
  background: radial-gradient(circle, rgba(125, 211, 252, 0.82) 0%, rgba(191, 219, 254, 0.55) 55%, transparent 100%);
  animation: driftBlue 13s ease-in-out infinite alternate;
}
.blob-lavender-soft {
  width: 42vw;
  height: 42vw;
  min-width: 340px;
  min-height: 340px;
  bottom: -14%;
  left: 4%;
  background: radial-gradient(circle, rgba(196, 181, 253, 0.82) 0%, rgba(224, 231, 255, 0.5) 55%, transparent 100%);
  animation: driftCream 11s ease-in-out infinite alternate-reverse;
}
@keyframes driftLavender {
  0%   { transform: translate3d(0, 0, 0) scale(1); }
  50%  { transform: translate3d(14vw, 10vh, 0) scale(1.08); }
  100% { transform: translate3d(6vw, 18vh, 0) scale(0.95); }
}
@keyframes driftCream {
  0%   { transform: translate3d(0, 0, 0) scale(1); }
  50%  { transform: translate3d(-12vw, 12vh, 0) scale(1.07); }
  100% { transform: translate3d(-18vw, 5vh, 0) scale(0.96); }
}
@keyframes driftBlue {
  0%   { transform: translate3d(0, 0, 0) scale(1); }
  50%  { transform: translate3d(-10vw, -14vh, 0) scale(1.09); }
  100% { transform: translate3d(10vw, -6vh, 0) scale(0.95); }
}
</style>
"""


def display_decimal(value, decimals, multiplier=1):
    if value is None or pd.isna(value):
        return None
    amount = Decimal(str(value)) * multiplier
    return amount.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def indian(value, decimals=0):
    rounded = display_decimal(value, decimals)
    if rounded is None:
        return "—"
    rendered = f"{abs(rounded):.{decimals}f}"
    whole, _, point = rendered.partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return ("−" if rounded < 0 else "") + tail + ("." + point if point else "")


def rupee(value, decimals=0):
    text = indian(value, decimals)
    return text if text == "—" else ("−₹" + text[1:] if text.startswith("−") else "₹" + text)


def percentage(value, decimals=2):
    return percent_value(value, decimals, multiplier=100)


def percent_value(value, decimals=2, *, multiplier=1):
    rounded = display_decimal(value, decimals, multiplier)
    return "—" if rounded is None else f"{rounded:.{decimals}f}%"


def currency_scale(value):
    if abs(value) >= 10_000_000:
        return 10_000_000, "Cr"
    if abs(value) >= 100_000:
        return 100_000, "L"
    return 1, ""


def compact_rupee(value, scale=None):
    if value is None or pd.isna(value):
        return "—"
    if value == 0:
        return "₹0"
    divisor, unit = scale or currency_scale(value)
    if divisor == 1:
        return rupee(value, 2 if abs(value) < 1000 else 0)
    return f"{rupee(Decimal(str(value)) / divisor, 1)} {unit}"


def pvalue(value):
    if pd.isna(value):
        return "—"
    return "<1e-300" if value == 0 else f"{value:.3g}"


def tone(value):
    return "" if value is None or pd.isna(value) or value == 0 else ("pos" if value > 0 else "neg")


def card_markup(items, *, feature_first=False):
    markup = []
    for idx, (label, value, context, color) in enumerate(items):
        featured = " featured" if feature_first and idx == 0 else ""
        markup.append(
            f'<div class="kpi{featured}"><div class="kpi-label">{escape(label)}</div>'
            f'<div class="kpi-value {color}">{escape(value)}</div>'
            f'<div class="kpi-detail">{escape(context)}</div></div>'
        )
    return '<div class="kpi-grid">' + "".join(markup) + "</div>"


def cards(items, *, feature_first=False):
    st.markdown(card_markup(items, feature_first=feature_first), unsafe_allow_html=True)


def midnight_summary(items):
    st.markdown(
        '<section class="midnight-panel"><div class="chart-title">Midnight performance</div>'
        '<div class="chart-copy">Fixed scope · All cities and groups · Post-launch nights (IST)</div>'
        + card_markup(items, feature_first=True) + "</section>",
        unsafe_allow_html=True,
    )


def takeaway(text, *, scope="Selected filters"):
    st.markdown(f'<div class="takeaway"><strong>{escape(scope)}</strong>{escape(text)}</div>',
                unsafe_allow_html=True)


def hero(title, description, scope):
    st.markdown(
        f'<div class="hero"><div class="scope">{escape(scope)}</div>'
        f'<h1>{escape(title)}</h1><p>{escape(description)}</p></div>',
        unsafe_allow_html=True,
    )


def heading(label, caption=""):
    st.markdown(f'<div class="chart-title">{escape(label)}</div>'
                f'<div class="chart-copy">{escape(caption)}</div>', unsafe_allow_html=True)


def section_header(title, subtitle=""):
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f'<div class="section-header"><h3>{escape(title)}</h3>{sub}</div>', unsafe_allow_html=True)


def chart(figure, *, key, height=260, currency_values=(), horizontal=False):
    figure.update_layout(
        template="plotly_white", paper_bgcolor=CARD, plot_bgcolor=CARD, height=height,
        font=dict(family="Inter, Segoe UI, sans-serif", size=13, color=INK),
        margin=dict(l=13, r=16, t=34 if figure.layout.showlegend else 14, b=24),
        legend=dict(orientation="h", x=0, y=1.06, yanchor="bottom", font=dict(size=12, color=INK)),
        hoverlabel=dict(bgcolor="#0F172A", font_color="#FFFFFF", font_size=13),
        bargap=0.28,
    )
    axis_style = dict(
        gridcolor="#E2E8F0", zerolinecolor="#CBD5E1", automargin=True,
        tickfont=dict(size=12, color=MUTED), title_font=dict(size=12, color=INK),
    )
    figure.update_xaxes(**axis_style)
    figure.update_yaxes(**axis_style)
    values = [float(v) for v in currency_values if v is not None and not pd.isna(v)]
    if values:
        lo, hi = min(0, *values), max(0, *values)
        if lo < hi:
            span = hi - lo
            base = 10 ** floor(log10(span / 3))
            step = next(k * base for k in (1, 2, 2.5, 5, 10) if k * base >= span / 3)
            tickvals = [k * step for k in range(ceil(lo / step), floor(hi / step) + 1)]
            scale = currency_scale(max(abs(lo), abs(hi)))
            axis = figure.update_xaxes if horizontal else figure.update_yaxes
            axis(tickvals=tickvals, ticktext=[compact_rupee(v, scale) for v in tickvals])
    st.plotly_chart(figure, key=key, theme=None, width="stretch",
                    config={"displayModeBar": False, "displaylogo": False, "responsive": True})


def bars(labels, values, *, money=False, horizontal=False, colors=None, decimals=0, direct=False):
    floats = [float(v) if v is not None and not pd.isna(v) else None for v in values]
    colors = colors or [GREEN if v is not None and v >= 0 else RED for v in floats]
    text = [(rupee(v, 2) if money else indian(v, decimals)) for v in values]
    if horizontal:
        bar = go.Bar(x=floats, y=list(labels), orientation="h", marker_color=colors, customdata=text)
    else:
        bar = go.Bar(x=list(labels), y=floats, marker_color=colors, customdata=text)
    bar.hovertemplate = ("%{y}" if horizontal else "%{x}") + "<br>%{customdata}<extra></extra>"
    if direct:
        bar.update(text=[compact_rupee(v) if money else indian(v, decimals) for v in values],
                   textposition="outside", textfont=dict(color=INK, size=12), cliponaxis=False)
    fig = go.Figure(bar)
    if direct:
        numeric = [value for value in floats if value is not None]
        if numeric:
            lo, hi = min(0, *numeric), max(0, *numeric)
            span = hi - lo or 1
            axis = fig.update_xaxes if horizontal else fig.update_yaxes
            axis(range=[lo - (span * .24 if lo < 0 else 0), hi + span * (.32 if horizontal else .2)])
    if horizontal:
        fig.update_yaxes(autorange="reversed")
    return fig


def waterfall(labels, changes, total, *, first_absolute=False):
    data = [float(value) for value in changes] + [0]
    measures = ["relative"] * len(changes) + ["total"]
    if first_absolute:
        measures[0] = "absolute"
    return go.Figure(go.Waterfall(
        x=labels, y=data, measure=measures,
        increasing=dict(marker_color=GREEN), decreasing=dict(marker_color=RED),
        totals=dict(marker_color=VIOLET), connector=dict(line=dict(color="#94A3B8", dash="dot")),
        customdata=[rupee(value, 2) for value in (*changes, total)],
        hovertemplate="%{x}<br>%{customdata}<extra></extra>",
    ))
