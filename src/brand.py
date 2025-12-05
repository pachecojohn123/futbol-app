# src/brand.py
import streamlit as st
from pathlib import Path

# ======================================================
#  UAlbany Fútbol Branding (Purple + Gold)
#  Includes helper to force white text in date pickers.
# ======================================================

# -----------------------------
# Base theme & component styles
# -----------------------------
BASE_CSS = """
:root {
  --ua-purple: #5A2D82;  /* UAlbany purple */
  --ua-gold:   #FFC72C;  /* UAlbany gold   */
  --dark-bg:   #0f0b17;
}

/* ===== Sidebar canvas ===== */
[data-testid="stSidebar"] > div:first-child {
  background: linear-gradient(180deg, rgba(90,45,130,.95) 0%, rgba(26,12,46,.98) 100%);
  color: #fff !important;
  border-right: 1px solid rgba(255,199,44,.25);
  box-shadow: inset 0 0 40px rgba(255,199,44,.07);
}

/* Sidebar text legibility */
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] h4,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span {
  color: #ffffff !important;
}

/* ===== Nav list (multipage) ===== */
[data-testid="stSidebarNav"] ul { margin-top: .25rem; gap: .25rem; }

/* Base link */
[data-testid="stSidebarNav"] a {
  color: #ffffff !important;
  border-radius: 12px;
  padding: .5rem .75rem;
  transition: all .22s ease;
  position: relative;
  text-decoration: none !important;
  outline: none;
}

/* Make icons follow text color */
[data-testid="stSidebarNav"] a svg { fill: currentColor !important; stroke: currentColor !important; }

/* Hover glow */
[data-testid="stSidebarNav"] a:hover {
  background: rgba(255,199,44,.12) !important;
  color: #ffffff !important;
  box-shadow:
    0 0 8px rgba(90,45,130,.55),
    0 0 16px rgba(255,199,44,.55),
    inset 0 0 10px rgba(255,199,44,.25);
  transform: translateX(2px);
}

/* Focus ring */
[data-testid="stSidebarNav"] a:focus-visible {
  box-shadow:
    0 0 0 2px rgba(255,199,44,.9),
    0 0 14px rgba(90,45,130,.65);
}

/* Active page */
[data-testid="stSidebarNav"] a[aria-current="page"] {
  background: var(--ua-gold) !important;
  color: #1a1330 !important;
  font-weight: 700;
  box-shadow:
    0 0 0 2px rgba(255,199,44,.85),
    0 10px 24px rgba(255,199,44,.28),
    inset 0 0 14px rgba(26,12,46,.25);
}
[data-testid="stSidebarNav"] a[aria-current="page"] svg { fill: #1a1330 !important; stroke: #1a1330 !important; }

/* Optional: highlight section headers above nav */
[data-testid="stSidebar"] [data-testid="stSidebarNav"] ~ * { color: #ffffff !important; }

/* Main page background */
html body {
  background:
    radial-gradient(1200px 600px at 0% 0%, rgba(255,199,44,.05), transparent 50%),
    radial-gradient(1000px 500px at 100% 0%, rgba(90,45,130,.06), transparent 50%);
}

/* ======================================================
   File Uploader (Purple bar, white text, WHITE button)
   ====================================================== */
[data-testid="stFileUploaderDropzone"] {
  background-color: var(--ua-purple) !important;
  border: 1px solid rgba(255,199,44,.35) !important;
  border-radius: 12px !important;
}
[data-testid="stFileUploaderDropzone"] *:not(button) { color: #ffffff !important; }
[data-testid="stFileUploaderDropzone"] button {
  background: #ffffff !important;
  color: var(--ua-purple) !important;
  border: 2px solid #ffffff !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}
[data-testid="stFileUploaderDropzone"] button:hover,
[data-testid="stFileUploaderDropzone"] button:focus-visible {
  filter: brightness(0.95);
}
[data-testid="stFileUploaderDropzone"] [data-testid="stFileUploaderDropzoneInstructions"] {
  padding-top: .4rem !important;
  padding-bottom: .4rem !important;
}

/* ======================================================
   Filters row — white labels & values (main content only)
   ====================================================== */
[data-testid="stAppViewContainer"] label[data-testid="stWidgetLabel"],
[data-testid="stAppViewContainer"] label[data-testid="stDateInputLabel"] {
  color: #ffffff !important;
}

/* Selectbox control (value + caret) */
[data-testid="stAppViewContainer"] [data-baseweb="select"] > div,
[data-testid="stAppViewContainer"] [data-baseweb="select"] input {
  color: #ffffff !important;
}
[data-testid="stAppViewContainer"] [data-baseweb="select"] svg {
  fill: #ffffff !important;
  stroke: #ffffff !important;
}

/* Date input field (value + placeholder) */
[data-testid="stAppViewContainer"] input[data-testid="stDateInputInput"] {
  color: #ffffff !important;
}
[data-testid="stAppViewContainer"] input[data-testid="stDateInputInput"]::placeholder {
  color: #ffffff !important;
  opacity: 1 !important;
}

/* Default BaseWeb menu (when not in popover portal) */
[data-baseweb="menu"] {
  background: #2c1a47 !important;
  color: #ffffff !important;
  border: 1px solid rgba(255,199,44,.35) !important;
}
[data-baseweb="menu"] * { color: #ffffff !important; }
[data-baseweb="menu"] li:hover,
[data-baseweb="menu"] li[aria-selected="true"] {
  background: rgba(255,199,44,.28) !important;
  color: #ffffff !important;
}
"""

# ------------------------------------------------------
# High-specificity CSS for the date-picker popover
# ------------------------------------------------------
POPOVER_WHITE_CSS = r"""
html body [data-baseweb="popover"] div[role="dialog"],
html body div[role="dialog"][aria-label="date picker"],
html body div[role="dialog"] {
  background: linear-gradient(180deg, rgba(90,45,130,.98) 0%, rgba(26,12,46,.98) 100%) !important;
  color: #ffffff !important;
  border-radius: 12px !important;
  border: 1px solid rgba(255,199,44,.35) !important;
  z-index: 1000 !important;
}

html body [data-baseweb="popover"] div[role="dialog"] *,
html body div[role="dialog"][aria-label="date picker"] *,
html body div[role="dialog"] [data-baseweb="calendar"] *,
html body div[role="dialog"] [data-baseweb="datepicker"] *,
html body div[role="dialog"] th,
html body div[role="dialog"] td,
html body div[role="dialog"] button,
html body div[role="dialog"] span,
html body div[role="dialog"] svg,
html body div[role="dialog"] path {
  color: #ffffff !important;
  fill: #ffffff !important;
  stroke: #ffffff !important;
}

/* Month header / live region */
html body div[role="dialog"] [data-baseweb="calendar-header"] *,
html body div[role="dialog"] [aria-live="polite"] {
  color: #ffffff !important;
  fill: #ffffff !important;
  stroke: #ffffff !important;
}

/* Hover/selected day */
html body div[role="dialog"] td button:hover,
html body div[role="dialog"] td button[aria-selected="true"] {
  background-color: rgba(255,199,44,.28) !important;
  color: #ffffff !important;
  border-radius: 50% !important;
}

/* Disabled/outside days */
html body div[role="dialog"] td button[aria-disabled="true"],
html body div[role="dialog"] td button[aria-disabled="true"] * {
  color: rgba(255,255,255,.55) !important;
  fill: rgba(255,255,255,.55) !important;
  stroke: rgba(255,255,255,.55) !important;
}
"""

# ======================================================
#  Public helpers
# ======================================================
def inject_brand(show_logo: bool = True, logo_path: str | None = None):
    """
    Injects the base CSS (theme, sidebar, widgets) on every page and
    optionally shows the logo in the sidebar.
    """
    st.markdown("<style>" + BASE_CSS + "</style>", unsafe_allow_html=True)

    if show_logo:
        # Auto-detect logo if not provided
        if not logo_path:
            for candidate in (
                "great_dane.png",
                "src/great_dane.png",
                "assets/great_dane.png",
                "static/great_dane.png",
            ):
                if Path(candidate).exists():
                    logo_path = candidate
                    break

        if logo_path and Path(logo_path).exists():
            with st.sidebar:
                # NO use_container_width here – Streamlit removed it
                st.image(logo_path)
                st.markdown(
                    "<hr style='border: 0; height: 1px; "
                    "background: linear-gradient(90deg, rgba(255,199,44,.65), rgba(255,199,44,.15));'>",
                    unsafe_allow_html=True,
                )

def enforce_calendar_white_text():
    """
    Append the popover CSS at the END of the page so it wins the cascade.
    Call this as the LAST line in any page that uses st.date_input.
    """
    st.markdown(f"<style>{POPOVER_WHITE_CSS}</style>", unsafe_allow_html=True)

# ======================================================
#  Legacy shims (keep old pages working)
# ======================================================
def inject_css(*args, **kwargs):
    """Legacy alias that injects CSS ONLY (no logo)."""
    st.markdown("<style>" + BASE_CSS + "</style>", unsafe_allow_html=True)

def sidebar_header(title=None, subtitle=None):
    """Legacy helper for sidebar headers. Safe if called with no args."""
    if title is None and subtitle is None:
        return
    with st.sidebar:
        if title:
            st.markdown(
                "<div style='font-weight:700;font-size:0.95rem;letter-spacing:.4px;"
                "text-transform:uppercase;margin:8px 0 2px 0;color:#fff'>"
                + str(title) + "</div>",
                unsafe_allow_html=True,
            )
        if subtitle:
            st.markdown(
                "<div style='opacity:.85;font-size:.85rem;margin-bottom:6px;color:#fff'>"
                + str(subtitle) + "</div>",
                unsafe_allow_html=True,
            )

__all__ = ["inject_brand", "enforce_calendar_white_text", "inject_css", "sidebar_header"]

