
"""Presentation primitives for the Zippto dashboard."""

from decimal import Decimal, ROUND_HALF_EVEN
from html import escape
from math import ceil, floor, log10

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

BG, CARD, EDGE = "#0B1020", "#151D30", "#29344B"
VIOLET, CYAN, GREEN, RED = "#8B5CF6", "#22D3EE", "#34D399", "#F87171"
INK, MUTED = "#EDF2FB", "#AAB7CE"
BAND_COLORS = {"Night": VIOLET, "Day": CYAN}

CSS = """
<style>
:root { --ink:#edf2fb; --muted:#aab7ce; --card:#151d30; --edge:#29344b; }
[data-testid="stHeader"] { background:#0b1020; }
#MainMenu,[data-testid="stAppDeployButton"],[data-testid="stMainMenu"],footer { display:none; }
.stMainBlockContainer { max-width:1510px; padding:2.25rem clamp(1rem,3vw,3rem) 3rem; }
[data-testid="stSidebar"] { border-right:1px solid #26324b; background:#101729; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap:.7rem; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding:.46rem .62rem; border:1px solid transparent; border-radius:.55rem; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) { background:#251b44; border-color:#4b3678; }
.brand { display:flex; align-items:center; gap:.75rem; margin:.15rem 0 .55rem; }
.brand-mark { display:grid; place-items:center; width:2.35rem; height:2.35rem; border-radius:.65rem; background:#8b5cf6; color:white; font-size:1rem; font-weight:850; }
.brand-name { color:var(--ink); font-size:1.08rem; font-weight:750; line-height:1.15; }
.brand-sub { color:var(--muted); font-size:.76rem; margin-top:.18rem; }
.hero { padding:1.15rem 1.45rem; background:#121a2d; border:1px solid var(--edge); border-left:3px solid #8b5cf6; border-radius:.9rem; }
.hero h1 { font-size:clamp(1.65rem,3.3vw,2.7rem); letter-spacing:-.045em; margin:.4rem 0 .45rem; padding:0; line-height:1.1; }
.hero p { margin:0; color:var(--muted); font-size:.94rem; line-height:1.45; }
.scope { color:#c9b8ff; font-size:.7rem; font-weight:750; letter-spacing:.095em; text-transform:uppercase; }
.kpi-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(145px,1fr)); gap:.75rem; margin:.45rem 0 .6rem; }
.kpi { min-width:0; border:1px solid var(--edge); border-radius:.8rem; background:var(--card); padding:.9rem 1rem; }
.kpi-label { color:var(--muted); font-size:.76rem; font-weight:650; }
.kpi-value { color:var(--ink); font-size:clamp(1.17rem,1.65vw,1.8rem); font-weight:760; letter-spacing:-.04em; overflow-wrap:anywhere; margin:.25rem 0; line-height:1.2; }
.kpi-detail { color:var(--muted); font-size:.72rem; line-height:1.35; }
.kpi-value.pos { color:#34d399; } .kpi-value.neg { color:#f87171; }
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stVerticalBlock"][class*="st-key-panel"] { border-color:var(--edge); }
h2,h3 { letter-spacing:-.025em; }
.chart-title { font-size:1.05rem; color:var(--ink); font-weight:720; margin:.05rem 0 .25rem; }
.chart-copy { color:var(--muted); font-size:.77rem; line-height:1.4; min-height:1rem; margin:0 0 .3rem; }
.takeaway { background:#151d30; border-radius:.6rem; border:1px solid var(--edge); border-left:3px solid #22d3ee;
            padding:.66rem .86rem; font-size:.88rem; line-height:1.45; }
.takeaway strong { color:#9eeefa; margin-right:.45rem; }
.midnight-panel { padding:.8rem 1rem .2rem; border:1px solid #503c79; border-radius:.8rem; background:#171e33; }
@media(max-width:650px) {
 .stMainBlockContainer { padding:4.25rem .75rem 2rem; }
 [data-testid="stToolbar"]:has(button[data-testid="stExpandSidebarButton"]) { display:flex !important; }
 [data-testid="stSidebarCollapsedControl"] { visibility:visible; opacity:1; }
 button[data-testid="stExpandSidebarButton"] {
   display:inline-flex !important; visibility:visible !important; opacity:1 !important;
   width:2.4rem; height:2.4rem; color:#edf2fb; background:#151d30; border:1px solid #29344b;
 }
 .hero { padding:1rem; }
 .kpi-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:.5rem; }
 .kpi { padding:.7rem; }
 [data-testid="stHorizontalBlock"] { flex-wrap:wrap; }
 [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex:1 1 100%; min-width:0; }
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


def card_markup(items):
    markup = []
    for label, value, context, color in items:
        markup.append(
            f'<div class="kpi"><div class="kpi-label">{escape(label)}</div>'
            f'<div class="kpi-value {color}">{escape(value)}</div>'
            f'<div class="kpi-detail">{escape(context)}</div></div>'
        )
    return '<div class="kpi-grid">' + "".join(markup) + "</div>"


def cards(items):
    st.markdown(card_markup(items), unsafe_allow_html=True)


def midnight_summary(items):
    st.markdown(
        '<section class="midnight-panel"><div class="chart-title">Midnight performance</div>'
        '<div class="chart-copy">Fixed scope · All cities and groups · Post-launch nights (IST)</div>'
        + card_markup(items) + "</section>",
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


def chart(figure, *, key, height=260, currency_values=(), horizontal=False):
    figure.update_layout(
        template="plotly_dark", paper_bgcolor=CARD, plot_bgcolor=CARD, height=height,
        font=dict(family="Inter, Segoe UI, sans-serif", size=13, color=INK),
        margin=dict(l=13, r=16, t=34 if figure.layout.showlegend else 14, b=24),
        legend=dict(orientation="h", x=0, y=1.06, yanchor="bottom", font=dict(size=13)),
        hoverlabel=dict(bgcolor="#202b42", font_color=INK, font_size=13),
        bargap=.28,
    )
    axis_style = dict(gridcolor=EDGE, zerolinecolor="#51617E", automargin=True, tickfont=dict(size=12, color=INK),
                      title_font=dict(size=13, color=INK))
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
        totals=dict(marker_color=VIOLET), connector=dict(line=dict(color="#56627a", dash="dot")),
        customdata=[rupee(value, 2) for value in (*changes, total)],
        hovertemplate="%{x}<br>%{customdata}<extra></extra>",
    ))
