"""Minimal, spacious landing page for Zippto Night Owl."""

import streamlit as st


def landing_page(on_explore) -> None:
    """Render an ultra-minimal landing page with central headline, description, and CTA."""
    st.markdown(
        """
        <div class="mesh-backdrop" aria-hidden="true">
          <span class="mesh-blob blob-lavender"></span>
          <span class="mesh-blob blob-cream"></span>
          <span class="mesh-blob blob-blue"></span>
          <span class="mesh-blob blob-lavender-soft"></span>
        </div>
        <div class="landing-stage">
          <div class="landing-pill">Zippto Night Owl · Midnight Delivery Evaluation</div>
          <h1 class="landing-title">
            Should Zippto keep <span>midnight delivery</span> and waive its ₹25 fee?
          </h1>
          <p class="landing-sub">
            An interactive decision platform analyzing 316,981 cleaned deliveries, unit economics,
            and a 42,000-customer randomized fee experiment across four Indian cities.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(key="landing_cta"):
        if st.button("Explore Dashboard →", key="landing_explore_btn", width="stretch"):
            on_explore("Executive Overview")
            st.rerun()
