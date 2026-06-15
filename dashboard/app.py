"""
SpendTrail — Entry point.
Routes: unauthenticated → home_ui (landing/login/signup)
        authenticated   → home_dashboard (home/panels) or analytics (full dashboard)
"""

import os
import sys
import tempfile
import logging
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st
import streamlit.components.v1 as components
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from core.logging import configure_logging
from core.sentry import init_sentry, identify_user

configure_logging()
init_sentry(component="dashboard")

from pipeline.orchestrator import run_pipeline
from pipeline.budget_manager import (
    load_budgets,
    save_budgets,
    compute_budget_vs_actual,
)
from pipeline.manual_transactions import get_manual_income, load_manual
from pipeline.analytics import classify_503020, detect_recurring_expenses
from pipeline.health_score import compute_health_score
from database.connection import get_conn
from database.repos import transaction_repo
from database.repos import card_repo

logger = logging.getLogger(__name__)

CATEGORY_COLORS = {
    "Food": "#FF6B6B",
    "Travel": "#4ECDC4",
    "Shopping": "#45B7D1",
    "Entertainment": "#96CEB4",
    "Health": "#FFEAA7",
    "Utilities": "#DDA0DD",
    "Finance": "#98D8C8",
    "Refund/Credit": "#90EE90",
    "Misc": "#D3D3D3",
}

# ------------------------------------------------------------------ #
#  PAGE CONFIG                                                         #
# ------------------------------------------------------------------ #
st.set_page_config(
    page_title="SpendTrail",
    page_icon="💸",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------------------------------------------------ #
#  AUTH GATE — restore session from URL token on browser refresh      #
# ------------------------------------------------------------------ #
#  AUTH GATE — restore session from URL token on browser refresh      #
# ------------------------------------------------------------------ #
if not st.session_state.get("logged_in"):
    _token = st.query_params.get("t", "")
    if _token:
        from sessions import validate_session as _validate_session
        _restored_user = _validate_session(_token)
        if _restored_user:
            st.session_state.logged_in = True
            st.session_state.user = _restored_user
            st.session_state._session_token = _token
            identify_user(_restored_user.get("id", ""), email=_restored_user.get("email"))
            st.rerun()
    from home_ui import show_home
    show_home()
    st.stop()

# ------------------------------------------------------------------ #
#  WRITE SESSION TOKEN TO URL (once, after first login rerun)         #
#  Done here — NOT in home_ui.py — to avoid race with st.rerun()     #
# ------------------------------------------------------------------ #
if "_pending_token" in st.session_state:
    st.query_params["t"] = st.session_state.pop("_pending_token")

_logged_in_user = st.session_state.get("user") or {}
if _logged_in_user.get("id"):
    identify_user(_logged_in_user["id"], email=_logged_in_user.get("email"))

# ------------------------------------------------------------------ #
#  REFRESH SESSION ACTIVITY TIMESTAMP (every authenticated load)      #
# ------------------------------------------------------------------ #
from sessions import refresh_session as _refresh_session
_refresh_session(st.session_state.get("_session_token", ""))

# ------------------------------------------------------------------ #
#  IDLE AUTO-LOGOUT — 5 minutes of browser inactivity → reload        #
#  On reload the session's last_active is stale → validate fails      #
#  → auth gate shows login page                                        #
# ------------------------------------------------------------------ #
components.html("""
<script>
(function() {
    const IDLE_MS = 5 * 60 * 1000;
    let timer;
    function resetTimer() {
        clearTimeout(timer);
        timer = setTimeout(function() {
            try { window.parent.location.reload(); } catch(e) { window.location.reload(); }
        }, IDLE_MS);
    }
    const events = ['mousemove','mousedown','click','keypress','scroll','touchstart','wheel'];
    events.forEach(function(evt) {
        try { window.parent.document.addEventListener(evt, resetTimer, true); } catch(e) {}
        document.addEventListener(evt, resetTimer, true);
    });
    resetTimer();
})();
</script>
""", height=0)

# ------------------------------------------------------------------ #
#  APPLY CURRENCY from user profile (once per session)                #
# ------------------------------------------------------------------ #
if "currency_symbol" not in st.session_state:
    from home_ui import _apply_currency
    user_currency = st.session_state.get("user", {}).get("currency", "USD")
    _apply_currency(user_currency)

from home_ui import _tv, _toggle_theme

_sym = st.session_state.get("currency_symbol", "$")


def _fmt(amount: float) -> str:
    return f"{_sym}{amount:,.2f}"


# ------------------------------------------------------------------ #
#  ROUTING — home dashboard vs full analytics                         #
# ------------------------------------------------------------------ #
if st.session_state.get("active_panel") != "analytics":
    from home_dashboard import show_home_dashboard
    show_home_dashboard()
    st.stop()

# ================================================================== #
#  FULL ANALYTICS DASHBOARD                                           #
# ================================================================== #
_t = _tv()

# Make all Plotly charts use transparent backgrounds so they blend with the theme
pio.templates["spendtrail"] = go.layout.Template(
    layout=go.Layout(
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color=_t["t"],
    )
)
pio.templates.default = "plotly+spendtrail"

st.markdown(
    f"""
    <style>
    .stApp {{ background: {_t['bg']}; }}
    #MainMenu, footer, header {{ visibility: hidden; }}
    .stDeployButton {{ display: none !important; }}
    .masked {{ color: #888; font-size: 0.8em; }}
    [data-testid="stMetric"] {{
        background: {_t['t03']} !important;
        border: 1px solid {_t['ac15']} !important;
        border-radius: 14px !important;
        padding: 18px 20px !important;
    }}
    [data-testid="stMetricValue"] {{ color: {_t['t']} !important; }}
    [data-testid="stMetricLabel"] {{ color: {_t['t45']} !important; }}
    .stButton > button[kind="secondary"] {{
        background: {_t['ac07']} !important; color: {_t['lp3']} !important;
        border: 1px solid rgba(124,106,255,0.35) !important;
    }}
    .stButton > button[kind="secondary"]:hover {{
        background: rgba(124,106,255,0.15) !important;
        border-color: rgba(124,106,255,0.65) !important; color: {_t['t']} !important;
    }}
    [data-testid="stSidebar"] {{
        background: {_t['sidebar']} !important;
        border-right: 1px solid {_t['sidebar_brd']} !important;
    }}
    .block-container {{
        padding-left: max(1rem, env(safe-area-inset-left)) !important;
        padding-right: max(1rem, env(safe-area-inset-right)) !important;
    }}
    @media screen and (max-width: 900px) {{
        .stTabs [data-baseweb="tab-list"] {{
            overflow-x: auto !important; flex-wrap: nowrap !important;
            -webkit-overflow-scrolling: touch !important; scrollbar-width: none !important;
        }}
        .stTabs [data-baseweb="tab-list"]::-webkit-scrollbar {{ display: none !important; }}
        .stTabs [data-baseweb="tab"] {{
            padding: 7px 10px !important; font-size: 0.75rem !important; white-space: nowrap !important;
        }}
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(6)) {{
            flex-wrap: wrap !important;
        }}
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(6)) > [data-testid="stColumn"] {{
            flex: 0 0 calc(33.33% - 0.5rem) !important; min-width: calc(33.33% - 0.5rem) !important;
        }}
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4)):not(:has(> [data-testid="stColumn"]:nth-child(5))) {{
            flex-wrap: wrap !important;
        }}
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]:nth-child(4)):not(:has(> [data-testid="stColumn"]:nth-child(5))) > [data-testid="stColumn"] {{
            flex: 0 0 calc(50% - 0.5rem) !important; min-width: calc(50% - 0.5rem) !important;
        }}
    }}
    @media screen and (max-width: 640px) {{
        .block-container {{ padding-left: 0.75rem !important; padding-right: 0.75rem !important; }}
        [data-testid="stHorizontalBlock"] {{ flex-direction: column !important; gap: 0.375rem !important; }}
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
            width: 100% !important; flex: 0 0 100% !important; min-width: 100% !important;
        }}
        [data-testid="stMetric"] {{ padding: 12px 14px !important; }}
    }}
    @media screen and (max-width: 420px) {{
        .block-container {{ padding-left: 0.5rem !important; padding-right: 0.5rem !important; }}
    }}
    /* Input fields */
    .stTextInput > div > div,
    .stTextInput > div > div > div,
    [data-baseweb="base-input"] {{
        background: {_t['input_bg']} !important;
        border-radius: 8px !important;
    }}
    .stTextInput > div > div > input,
    .stNumberInput > div > div > input,
    [data-baseweb="base-input"] input,
    [data-baseweb="base-input"] textarea {{
        background: {_t['input_bg']} !important;
        color: {_t['t']} !important;
        -webkit-text-fill-color: {_t['t']} !important;
    }}
    [data-baseweb="base-input"] input::placeholder {{
        color: {_t['t45']} !important;
        -webkit-text-fill-color: {_t['t45']} !important;
        opacity: 1 !important;
    }}
    .stSelectbox > div > div,
    [data-baseweb="select"] > div {{
        background: {_t['input_bg']} !important;
        color: {_t['t']} !important;
    }}
    /* Alert boxes */
    .stSuccess > div, .stSuccess {{ background: rgba(0,200,100,0.1) !important; border-color: rgba(0,200,100,0.3) !important; color: {_t['success_text']} !important; }}
    .stError   > div, .stError   {{ background: rgba(255,80,80,0.1)  !important; border-color: rgba(255,80,80,0.3)  !important; color: {_t['error_text']}   !important; }}
    .stWarning > div, .stWarning {{ background: rgba(255,180,0,0.1)  !important; border-color: rgba(255,180,0,0.3)  !important; color: {_t['warning_text']} !important; }}
    .stInfo    > div, .stInfo    {{ background: {_t['ac10']} !important; border-color: {_t['ac30']} !important; color: {_t['lp2']} !important; }}
    .stInfo p, .stInfo span, .stInfo strong {{ color: {_t['lp2']} !important; }}
    [data-testid="stNotification"] p, [data-testid="stNotification"] span {{ color: inherit !important; }}
    </style>
    """,
    unsafe_allow_html=True,
)

# ------------------------------------------------------------------ #
#  SIDEBAR — analytics mode                                           #
# ------------------------------------------------------------------ #
with st.sidebar:
    # User greeting + logout
    user  = st.session_state.get("user", {})
    first = user.get("first_name", "")
    last  = user.get("last_name",  "")
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:4px">
          <div style="width:36px;height:36px;border-radius:50%;
                      background:linear-gradient(135deg,#7c6aff,#00d4ff);
                      display:flex;align-items:center;justify-content:center;
                      font-weight:700;font-size:0.9rem;color:#fff;flex-shrink:0">
            {(first[0]+last[0]).upper() if first and last else "ST"}
          </div>
          <div>
            <div style="font-size:0.9rem;font-weight:600;color:{_t['t']}">{first} {last}</div>
            <div style="font-size:0.75rem;color:{_t['t40']}">{user.get("email","")}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    sb1, sb2 = st.columns([3, 1])
    with sb1:
        if st.button("Sign Out", type="secondary", use_container_width=True):
            from sessions import delete_session as _delete_session
            _delete_session(st.session_state.get("_session_token", ""))
            for key in ["logged_in", "user", "auth_page", "active_panel",
                        "currency_symbol", "currency_code", "_session_token"]:
                st.session_state.pop(key, None)
            st.query_params.clear()
            st.rerun()
    with sb2:
        if st.button(_t["toggle_icon"], key="analytics_theme", type="secondary",
                     use_container_width=True, help="Toggle light / dark mode"):
            _toggle_theme()

    st.markdown("---")

    # Logo + Home button
    st.markdown(
        "<div style='display:flex;align-items:center;gap:8px'>"
        "<svg width='20' height='20' viewBox='0 0 38 38' fill='none'>"
        "<path d='M5 32 L14 21 L20 26 L31 12' stroke='url(#gs)' stroke-width='3' stroke-linecap='round'/>"
        "<circle cx='31' cy='12' r='4' fill='#00d4ff'/>"
        "<defs><linearGradient id='gs' x1='5' y1='32' x2='31' y2='12'>"
        "<stop offset='0%' stop-color='#7c6aff'/><stop offset='100%' stop-color='#00d4ff'/>"
        "</linearGradient></defs></svg>"
        "<span style='font-size:1rem;font-weight:800;background:linear-gradient(90deg,#7c6aff,#00d4ff);"
        "-webkit-background-clip:text;-webkit-text-fill-color:transparent'>SpendTrail</span></div>",
        unsafe_allow_html=True,
    )
    if st.button("⌂  Home", type="secondary", use_container_width=True, key="analytics_home"):
        st.session_state.active_panel = None
        st.rerun()

    st.markdown("---")
    st.subheader("📤 Upload Statement")

    uploaded_file = st.file_uploader(
        "Drop your bank statement PDF here",
        type=["pdf"],
        help="Supports: Amex, HDFC, ICICI, Chase, SBI (auto-detected)",
    )

    use_azure = st.checkbox(
        "Sync to Azure Cloud",
        value=True,
        help="Uncheck to run in local-only mode",
    )

    if uploaded_file:
        if st.button("🚀 Process Statement", type="primary", use_container_width=True):
            with st.spinner("Processing… this may take 30–60 seconds"):
                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                    tmp.write(uploaded_file.read())
                    tmp_path = tmp.name
                _uid = st.session_state.get("user", {}).get("id", "default")
                result = run_pipeline(tmp_path, use_azure=use_azure, user_id=_uid)
                os.unlink(tmp_path)

            if result["transactions_count"] > 0:
                st.success(
                    f"✅ Done! Processed **{result['transactions_count']}** transactions "
                    f"from **{result['bank'].upper()}** statement."
                )
                load_gold.clear()
                _cached_manual_income.clear()
                _cached_load_manual.clear()
                st.rerun()
            else:
                st.error(
                    "⚠️ No transactions found. The PDF layout may not be supported yet."
                )

    # ── KNOW MORE — what each analytics tab does (shared helper) ───── #
    st.markdown("---")
    from home_ui import render_know_more_expander as _render_know_more
    _render_know_more(expanded=False, key_suffix="analytics")

    st.markdown("---")
    st.markdown("**🔒 Privacy**")
    st.caption(
        "Account numbers and card details are masked before storage. "
        "Only last 4 digits are retained."
    )


# ------------------------------------------------------------------ #
#  LOAD GOLD DATA                                                      #
# ------------------------------------------------------------------ #
@st.cache_data(ttl=300, show_spinner=False)
def load_gold(uid: str) -> dict:
    if uid == "default":
        return {}
    try:
        with get_conn(uid) as conn:
            return {
                "all_transactions": transaction_repo.get_all_transactions(conn),
                "monthly_summary":  transaction_repo.get_monthly_summary(conn),
                "category_totals":  transaction_repo.get_category_totals(conn),
                "top_merchants":    transaction_repo.get_top_merchants(conn),
                "monthly_totals":   transaction_repo.get_monthly_totals(conn),
                "income_summary":   transaction_repo.get_income_summary(conn),
            }
    except Exception as e:
        logger.warning(f"Could not load Gold data from DB: {e}")
        return {}


@st.cache_data(ttl=300, show_spinner=False)
def _cached_manual_income(uid: str) -> pd.DataFrame:
    return get_manual_income(uid)


@st.cache_data(ttl=300, show_spinner=False)
def _cached_load_manual(uid: str) -> pd.DataFrame:
    return load_manual(uid)


# Load manual income for this user (available everywhere in analytics)
_analytics_uid   = st.session_state.get("user", {}).get("id", "default")
gold             = load_gold(_analytics_uid)
_income_df_all   = _cached_manual_income(_analytics_uid)
_manual_df_all   = _cached_load_manual(_analytics_uid)

# ── Augment income with bank-detected credits ──────────────────────── #
# After section-aware parsing, credits in `all_transactions` represent real
# money that arrived in the account: PAYROLL → Salary, REMITLY →
# Money Transfer, ZELLE FROM → Zelle, business deposits without a keyword
# match → Refund/Credit.
#
# Pull bank-detected income rows from all_transactions using category_type.
# category_type == "income" is set by the categorizer for every keyword that
# maps to the "Income" top-level category (Salary, Freelance, Refund, …).
# This replaces the old _ALWAYS_INCOME / _MAYBE_INCOME_IF_CREDIT sets which
# checked the wrong field (sub_category name vs. top-level category name).
_all_txns_for_income = gold.get("all_transactions", pd.DataFrame())
if (not _all_txns_for_income.empty
        and "category_type" in _all_txns_for_income.columns):
    _bank_income_df = _all_txns_for_income[
        _all_txns_for_income["category_type"] == "income"
    ].copy()
    if not _bank_income_df.empty:
        _bank_income_df["source"] = "bank"   # marker so we can tell them apart
        if _income_df_all.empty:
            _income_df_all = _bank_income_df
        else:
            # Align on the intersection of columns to avoid schema explosions
            _income_df_all = _income_df_all.copy()
            _income_df_all["source"] = _income_df_all.get("source", "manual")
            _common = sorted(
                set(_income_df_all.columns) & set(_bank_income_df.columns)
            )
            _income_df_all = pd.concat(
                [_income_df_all[_common], _bank_income_df[_common]],
                ignore_index=True,
            )

# ------------------------------------------------------------------ #
#  HEADER                                                              #
# ------------------------------------------------------------------ #
st.markdown(
    "<h1 style='font-size:1.9rem;font-weight:900;margin-bottom:2px'>"
    "💸 SpendTrail — Full Analytics</h1>",
    unsafe_allow_html=True,
)
st.caption(
    f"Last updated: {datetime.now().strftime('%d %b %Y, %I:%M %p')} · Data is masked for privacy"
)

_has_any_data = bool(gold) or not _manual_df_all.empty
if not _has_any_data:
    st.info(
        "👈 **Upload a bank statement PDF** from the sidebar to get started, "
        "or use **Manual Entry** on the home screen to log cash transactions.\n\n"
        "Supported bank formats: American Express, HDFC, ICICI, Chase, SBI"
    )
    st.stop()

# ------------------------------------------------------------------ #
#  FILTERS                                                             #
# ------------------------------------------------------------------ #
monthly_summary  = gold.get("monthly_summary", pd.DataFrame())
all_transactions = gold.get("all_transactions", pd.DataFrame())

available_months = (
    sorted(all_transactions["year_month"].unique())
    if not all_transactions.empty and "year_month" in all_transactions.columns
    else sorted(monthly_summary["year_month"].unique()) if not monthly_summary.empty else []
)

# ── Period selector — global default, per-tab override below ───────── #
# Pure logic lives in dashboard/period.py so it can be unit-tested without
# importing this Streamlit module (which runs UI code at import time).
from period import PERIOD_PRESETS as _PERIOD_PRESETS, resolve_period as _resolve_period


def _period_status(months: list[str], all_txns_df: pd.DataFrame) -> str:
    """Tiny status HTML showing which months are active + transaction count.
    Provides visual proof that the filter took effect."""
    if not months:
        return (f"<div style='padding:6px 10px;color:{_t['t40']};font-size:0.78rem'>"
                f"⚠ Nothing in this window.</div>")
    txn_count = 0
    if (all_txns_df is not None and not all_txns_df.empty
            and "year_month" in all_txns_df.columns):
        txn_count = int(all_txns_df["year_month"].isin(months).sum())
    first, last = months[0], months[-1]
    window = first if first == last else f"{first} → {last}"
    return (
        f"<div style='padding:6px 10px;background:{_t['t03']};"
        f"border:1px solid {_t['ac15']};border-radius:8px;"
        f"font-size:0.78rem;color:{_t['lp']};margin:6px 0 14px'>"
        f"📅 <strong>Showing:</strong> {window}"
        f"&nbsp;·&nbsp; <strong>{len(months)}</strong> month(s)"
        f"&nbsp;·&nbsp; <strong>{txn_count}</strong> transactions"
        f"</div>"
    )


# Default the global preset to "Latest month" (per user choice)
_default_preset = st.session_state.get("global_period_preset", "Latest month")

sel_col, custom_col, badge_col = st.columns([1.4, 2.4, 2.2])
with sel_col:
    _global_preset = st.selectbox(
        "Period",
        options=_PERIOD_PRESETS,
        index=_PERIOD_PRESETS.index(_default_preset)
              if _default_preset in _PERIOD_PRESETS else 0,
        key="global_period_preset",
        help="Sets the time window for all analytics tabs. "
             "Each tab can override below. "
             "'Latest month' covers your most recent statement — if it "
             "straddles two calendar months (common for credit cards) "
             "both months are included.",
    )

with custom_col:
    if _global_preset == "Custom range":
        _custom_pick = st.multiselect(
            "Pick months",
            options=available_months,
            default=available_months,
            key="global_period_custom",
        )
    else:
        _custom_pick = None
        # No extra preview here — the "Showing:" status line below the
        # selector already tells the user exactly which months and how
        # many transactions are in scope.

# Pull the month coverage of the most-recent upload so that "Latest month"
# expands to the whole statement when a credit-card cycle straddles two
# calendar months (e.g. Zolve statement closed in early May covers both
# April and May charges). Defaults to [] for users with no uploads.
try:
    from database.repos import upload_repo as _upload_repo
    _uid_for_latest = st.session_state.get("user", {}).get("id", "")
    if _uid_for_latest:
        with get_conn(_uid_for_latest) as _lc:
            _latest_stmt_months = _upload_repo.latest_statement_year_months(_lc, _uid_for_latest)
    else:
        _latest_stmt_months = []
except Exception:
    _latest_stmt_months = []

selected_months = _resolve_period(
    _global_preset, available_months, _custom_pick,
    latest_statement_months=_latest_stmt_months,
)

# Visible status line — proves the filter is applied
_full_at_for_status = gold.get("all_transactions", pd.DataFrame())
_expense_at_for_status = (
    _full_at_for_status[_full_at_for_status["category_type"] == "expense"]
    if not _full_at_for_status.empty and "category_type" in _full_at_for_status.columns
    else _full_at_for_status
)
st.markdown(_period_status(selected_months, _expense_at_for_status), unsafe_allow_html=True)


def _comparison_badge(period_months: list[str], all_months: list[str],
                      monthly_totals_df: pd.DataFrame) -> str:
    """For Latest-month or Last-month views, return an HTML chip comparing
    the period's spend against the average of the prior 3 months. Empty
    string when the comparison isn't meaningful."""
    if not period_months or len(period_months) != 1:
        return ""
    if monthly_totals_df is None or monthly_totals_df.empty:
        return ""
    if "debit" not in monthly_totals_df.columns or "year_month" not in monthly_totals_df.columns:
        return ""
    target = period_months[0]
    target_row = monthly_totals_df[monthly_totals_df["year_month"] == target]
    if target_row.empty:
        return ""
    current = float(target_row["debit"].iloc[0])

    prior_3 = sorted([m for m in all_months if m < target])[-3:]
    if not prior_3:
        return ""
    prior_avg = float(
        monthly_totals_df[monthly_totals_df["year_month"].isin(prior_3)]["debit"].mean()
    )
    if prior_avg <= 0:
        return ""

    delta_pct = (current - prior_avg) / prior_avg * 100
    if   delta_pct >  10: color, arrow, label = "#ff4d6d", "▲", "above"
    elif delta_pct < -10: color, arrow, label = "#00d68f", "▼", "below"
    else:                 color, arrow, label = "#00d68f", "●", "in line with"

    sym = st.session_state.get("currency_symbol", "$")
    return (
        f"<div style='display:flex;flex-direction:column;align-items:flex-end;"
        f"padding-top:24px'>"
        f"<span style='background:{color}22;color:{color};"
        f"border:1px solid {color}66;border-radius:999px;padding:4px 12px;"
        f"font-size:0.74rem;font-weight:700;letter-spacing:0.06em'>"
        f"{arrow} {abs(delta_pct):.1f}% {label.upper()} 3-MO AVG</span>"
        f"<span style='font-size:0.7rem;color:{_t['t40']};margin-top:4px'>"
        f"{sym}{current:,.0f} vs {sym}{prior_avg:,.0f} avg "
        f"({len(prior_3)} prior mo)</span>"
        f"</div>"
    )


# Render the comparison badge for global view if applicable
with badge_col:
    _mt_for_badge = gold.get("monthly_totals", pd.DataFrame())
    _badge_html = _comparison_badge(selected_months, available_months, _mt_for_badge)
    if _badge_html:
        st.markdown(_badge_html, unsafe_allow_html=True)

# Apply the resolved months
if selected_months:
    monthly_summary = monthly_summary[monthly_summary["year_month"].isin(selected_months)]
    if not all_transactions.empty and "year_month" in all_transactions.columns:
        all_transactions = all_transactions[all_transactions["year_month"].isin(selected_months)]

# ------------------------------------------------------------------ #
#  KPI ROW                                                             #
# ------------------------------------------------------------------ #
total_spend     = float(monthly_summary["total_spend"].sum()) if not monthly_summary.empty else 0.0

# Top category: derived from the period-filtered monthly_summary, skipping Misc
_SKIP_TOP_CATS = {"Misc", "Financial Movement"}
if not monthly_summary.empty:
    _top_ms = (
        monthly_summary[~monthly_summary["category"].isin(_SKIP_TOP_CATS)]
        .groupby("category")["total_spend"].sum()
        .sort_values(ascending=False)
    )
    top_category = _top_ms.index[0] if not _top_ms.empty else "No spend data"
else:
    top_category = "No spend data"
_spend_txns     = (
    all_transactions[all_transactions["category_type"] == "expense"]
    if not all_transactions.empty and "category_type" in all_transactions.columns
    else all_transactions
)
txn_count       = len(_spend_txns) if not _spend_txns.empty else 0
avg_txn         = total_spend / txn_count if txn_count > 0 else 0

# Income figures (filtered to selected months when possible)
_inc_filtered = _income_df_all.copy()
if selected_months and not _inc_filtered.empty and "year_month" in _inc_filtered.columns:
    _inc_filtered = _inc_filtered[_inc_filtered["year_month"].isin(selected_months)]
total_income  = float(_inc_filtered["amount"].sum()) if not _inc_filtered.empty else 0.0
net_savings   = total_income - total_spend
savings_rate  = (net_savings / total_income * 100) if total_income > 0 else 0.0

if total_income > 0:
    # 6-column row: Income · Spend · Net · Rate · Txns · Top Cat
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1: st.metric("💰 Total Income",   _fmt(total_income))
    with k2: st.metric("💸 Total Spend",    _fmt(total_spend))
    with k3:
        _nc = "#2ecc71" if net_savings >= 0 else "#e74c3c"
        st.markdown(
            f"<div style='background:{_t['t03']};border:1px solid "
            f"{_t['ac15']};border-radius:14px;padding:18px 20px'>"
            f"<div style='font-size:0.78rem;color:{_t['t45']}'>Net Savings</div>"
            f"<div style='font-size:1.4rem;font-weight:700;color:{_nc}'>"
            f"{_fmt(abs(net_savings))}</div>"
            f"<div style='font-size:0.72rem;color:{_t['t30']}'>"
            f"{'surplus' if net_savings >= 0 else 'deficit'}</div></div>",
            unsafe_allow_html=True,
        )
    with k4:
        _sc = "#2ecc71" if savings_rate >= 20 else "#f39c12" if savings_rate >= 0 else "#e74c3c"
        st.markdown(
            f"<div style='background:{_t['t03']};border:1px solid "
            f"{_t['ac15']};border-radius:14px;padding:18px 20px'>"
            f"<div style='font-size:0.78rem;color:{_t['t45']}'>Savings Rate</div>"
            f"<div style='font-size:1.4rem;font-weight:700;color:{_sc}'>"
            f"{savings_rate:.1f}%</div>"
            f"<div style='font-size:0.72rem;color:{_t['t30']}'>"
            f"{'healthy ✓' if savings_rate >= 20 else 'watch this'}</div></div>",
            unsafe_allow_html=True,
        )
    with k5: st.metric("📊 Transactions", f"{txn_count}")
    with k6: st.metric("🏆 Top Category", top_category)
else:
    col1, col2, col3, col4 = st.columns(4)
    with col1: st.metric("💸 Total Spend",           _fmt(total_spend))
    with col2: st.metric("📊 Transactions",          f"{txn_count}")
    with col3: st.metric("🏆 Top Category",          top_category)
    with col4: st.metric("📈 Avg per Transaction",   _fmt(avg_txn))

st.markdown("---")

# ------------------------------------------------------------------ #
#  DEPRECATION NOTICE — Streamlit UI is frozen (Sprint 7, 2026-06-12) #
#  All new features go into the React app. This UI will be removed    #
#  in Sprint 8. Switch at: https://spendtrail.azurewebsites.net       #
# ------------------------------------------------------------------ #
st.warning(
    "⚠️ **This Streamlit interface is deprecated.** "
    "The full SpendTrail experience — including bank connections, AI analyst, "
    "and all new Sprint 7 features — is available at the "
    "[React app](https://spendtrail.azurewebsites.net). "
    "This page will be removed in Sprint 8.",
    icon="🚧",
)

# ------------------------------------------------------------------ #
#  TABS                                                                #
# ------------------------------------------------------------------ #
tab_overview, tab_income, tab_budget, tab_503020, tab_cashflow, tab_subs, tab_transactions, tab_health, tab_goals, tab_actions = st.tabs([
    "📊 Overview", "💰 Income vs Expenditure", "🎯 Budget vs Actual",
    "📐 50/30/20", "💧 Cash Flow", "🔁 Subscriptions", "🔍 Transactions", "🏥 Health Score", "🎯 Goals", "📋 Action Items",
])

# ================================================================== #
#  TAB 1 — OVERVIEW                                                   #
# ================================================================== #
with tab_overview:
    col_left, col_right = st.columns([1, 1.5])

    with col_left:
        # ── Drill-down state: "" means top-level view; else a category name ── #
        _drill_cat = st.session_state.get("overview_drill_category", "")

        if _drill_cat:
            # Showing sub-categories of a specific top-level category
            _hdr_l, _hdr_r = st.columns([3, 1])
            with _hdr_l:
                st.subheader(f"🏷️ {_drill_cat} — Sub-categories")
            with _hdr_r:
                st.markdown("<div style='height:18px'></div>",
                            unsafe_allow_html=True)
                if st.button("← Back", key="ov_back", use_container_width=True):
                    st.session_state["overview_drill_category"] = ""
                    st.rerun()
        else:
            st.subheader("🏷️ Spend by Category")

        if not monthly_summary.empty:
            if _drill_cat and "sub_category" in monthly_summary.columns:
                # Drill-down: aggregate by sub_category, filtered to the chosen top-level
                _df = monthly_summary[monthly_summary["category"] == _drill_cat]
                if _df.empty:
                    st.info(f"No spend rows in '{_drill_cat}' for this period.")
                else:
                    cat_agg = (
                        _df.groupby("sub_category")["total_spend"]
                        .sum().reset_index()
                        .rename(columns={"sub_category": "label"})
                        .sort_values("total_spend", ascending=False)
                    )
                    fig_donut = px.pie(
                        cat_agg, names="label", values="total_spend",
                        hole=0.45,
                    )
                    fig_donut.update_traces(
                        textposition="inside", textinfo="percent+label",
                        hovertemplate=f"<b>%{{label}}</b><br>"
                                      f"{_sym}%{{value:,.2f}}<extra></extra>",
                    )
                    fig_donut.update_layout(
                        showlegend=True, legend=dict(orientation="v", x=1.0),
                        margin=dict(t=20, b=20, l=0, r=0), height=380,
                    )
                    st.plotly_chart(fig_donut, use_container_width=True)
            else:
                # Top-level view — click a slice to drill in
                from streamlit_plotly_events import plotly_events
                cat_agg = (
                    monthly_summary.groupby("category")["total_spend"]
                    .sum().reset_index().sort_values("total_spend", ascending=False)
                )
                fig_donut = px.pie(
                    cat_agg, names="category", values="total_spend",
                    hole=0.45, color="category", color_discrete_map=CATEGORY_COLORS,
                )
                fig_donut.update_traces(
                    textposition="inside", textinfo="percent+label",
                    hovertemplate=f"<b>%{{label}}</b><br>{_sym}%{{value:,.2f}}<extra></extra>",
                )
                fig_donut.update_layout(
                    showlegend=True, legend=dict(orientation="v", x=1.0),
                    margin=dict(t=20, b=20, l=0, r=0), height=380,
                )

                # plotly_events returns a list of click dicts. Each dict for a
                # pie has the slice index in `pointNumber`; we map it back to
                # the category label via `cat_agg`.
                _events = plotly_events(
                    fig_donut, click_event=True, hover_event=False,
                    select_event=False, key="ov_donut_click",
                    override_height=380,
                )
                if _events:
                    _idx = _events[0].get("pointNumber")
                    if _idx is not None and 0 <= _idx < len(cat_agg):
                        _picked = cat_agg.iloc[_idx]["category"]
                        st.session_state["overview_drill_category"] = _picked
                        st.rerun()

                st.caption("💡 Click any slice to drill into its sub-categories.")
        elif not all_transactions.empty and "category_type" in all_transactions.columns:
            # Checking account: show movement distribution as a donut
            _mv_pie = (
                all_transactions[all_transactions["category_type"] != "expense"]
                .groupby("sub_category")["amount"].sum()
                .reset_index()
                .sort_values("amount", ascending=False)
            )
            if not _mv_pie.empty:
                st.caption("No direct expenses — showing distribution of all money flows.")
                fig_mv_donut = px.pie(
                    _mv_pie, names="sub_category", values="amount", hole=0.45,
                )
                fig_mv_donut.update_traces(
                    textposition="inside", textinfo="percent+label",
                    hovertemplate=f"<b>%{{label}}</b><br>{_sym}%{{value:,.2f}}<extra></extra>",
                )
                fig_mv_donut.update_layout(
                    showlegend=True, legend=dict(orientation="v", x=1.0),
                    margin=dict(t=20, b=20, l=0, r=0), height=380,
                )
                st.plotly_chart(fig_mv_donut, use_container_width=True)
            else:
                st.info("No data available.")
        else:
            st.info("No data available.")

    with col_right:
        st.subheader("📅 Monthly Spend by Category")
        if not monthly_summary.empty:
            fig_bar = px.bar(
                monthly_summary, x="year_month", y="total_spend", color="category",
                color_discrete_map=CATEGORY_COLORS, barmode="stack",
                labels={"year_month": "Month", "total_spend": f"Amount ({_sym})", "category": "Category"},
            )
            # Force categorical x-axis so "2025-12" doesn't get auto-parsed
            # as a datetime and rendered with timestamp tick labels.
            fig_bar.update_xaxes(type="category")
            fig_bar.update_layout(
                legend_title="Category", xaxis_tickangle=-30,
                margin=dict(t=20, b=40), height=380,
            )
            st.plotly_chart(fig_bar, use_container_width=True)
        elif not all_transactions.empty and "year_month" in all_transactions.columns:
            # Checking account fallback: monthly debit total per sub_category
            _mv_monthly = (
                all_transactions[all_transactions["category_type"] != "expense"]
                .groupby(["year_month", "sub_category"])["amount"].sum()
                .reset_index()
                .rename(columns={"sub_category": "category", "amount": "total_spend"})
            )
            if not _mv_monthly.empty:
                st.caption("Showing all money flows by sub-category (no direct purchases detected).")
                fig_mv_bar = px.bar(
                    _mv_monthly, x="year_month", y="total_spend", color="category",
                    barmode="stack",
                    labels={"year_month": "Month", "total_spend": f"Amount ({_sym})", "category": "Sub-category"},
                )
                fig_mv_bar.update_xaxes(type="category")
                fig_mv_bar.update_layout(
                    legend_title="Sub-category", xaxis_tickangle=-30,
                    margin=dict(t=20, b=40), height=380,
                )
                st.plotly_chart(fig_mv_bar, use_container_width=True)
            else:
                st.info("No data available.")
        else:
            st.info("No data available.")

    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("💡 Category Breakdown")
        if not monthly_summary.empty:
            cat_agg2 = (
                monthly_summary.groupby("category")["total_spend"]
                .sum().reset_index().sort_values("total_spend")
            )
            fig_hbar = px.bar(
                cat_agg2, x="total_spend", y="category", orientation="h",
                color="category", color_discrete_map=CATEGORY_COLORS,
                labels={"total_spend": f"Total Spend ({_sym})", "category": ""},
                text_auto=".2f",
            )
            fig_hbar.update_layout(showlegend=False, margin=dict(t=10, b=10), height=350)
            st.plotly_chart(fig_hbar, use_container_width=True)
        elif not all_transactions.empty and "category_type" in all_transactions.columns:
            # Checking-account statements: no expense rows → show movement breakdown
            _mv = (
                all_transactions[all_transactions["category_type"] == "movement"]
                .groupby("sub_category")["amount"].sum()
                .reset_index().sort_values("amount")
                .rename(columns={"sub_category": "category", "amount": "total_spend"})
            )
            if not _mv.empty:
                st.caption("No direct expenses found — showing financial movements by sub-category.")
                fig_mv = px.bar(
                    _mv, x="total_spend", y="category", orientation="h",
                    labels={"total_spend": f"Amount ({_sym})", "category": ""},
                    text_auto=".2f",
                )
                fig_mv.update_layout(showlegend=False, margin=dict(t=10, b=10), height=350)
                st.plotly_chart(fig_mv, use_container_width=True)
            else:
                st.info("No data available.")
        else:
            st.info("No data available.")

    with col_b:
        st.subheader("🏪 Top 10 Merchants")

        # mv_top_merchants is an all-time view — when a month filter is active we
        # must re-aggregate from the already period-filtered all_transactions instead.
        if selected_months and not all_transactions.empty and "category_type" in all_transactions.columns:
            _spend_rows = all_transactions[all_transactions["category_type"] == "expense"]
            top_merchants = (
                _spend_rows.groupby("description")["amount"]
                .agg(total_spend="sum", transaction_count="count")
                .reset_index()
                .sort_values("total_spend", ascending=False)
            ) if not _spend_rows.empty else pd.DataFrame()
        else:
            top_merchants = gold.get("top_merchants", pd.DataFrame())

        if not top_merchants.empty:
            top10 = top_merchants.head(10).copy()
            top10["description"] = top10["description"].str.slice(0, 30)
            fig_merchants = px.bar(
                top10, x="total_spend", y="description", orientation="h",
                color="total_spend", color_continuous_scale="Blues",
                labels={"total_spend": f"Total Spend ({_sym})", "description": "Merchant"},
                text_auto=".2f",
            )
            fig_merchants.update_layout(
                showlegend=False, coloraxis_showscale=False,
                margin=dict(t=10, b=10), height=350,
            )
            st.plotly_chart(fig_merchants, use_container_width=True)
        elif not all_transactions.empty:
            # Fallback: show top payees by total amount for checking accounts
            _top_payees = (
                all_transactions[all_transactions["category_type"] == "movement"]
                .groupby("description")["amount"]
                .sum().reset_index()
                .sort_values("amount", ascending=False).head(10)
            )
            _top_payees["description"] = _top_payees["description"].str.slice(0, 35)
            if not _top_payees.empty:
                st.caption("Top payees / destinations by amount sent")
                fig_payees = px.bar(
                    _top_payees, x="amount", y="description", orientation="h",
                    color="amount", color_continuous_scale="Blues",
                    labels={"amount": f"Amount ({_sym})", "description": "Payee"},
                    text_auto=".2f",
                )
                fig_payees.update_layout(
                    showlegend=False, coloraxis_showscale=False,
                    margin=dict(t=10, b=10), height=350,
                )
                st.plotly_chart(fig_payees, use_container_width=True)

    st.subheader("📈 Monthly Spend Trend")
    monthly_totals = gold.get("monthly_totals", pd.DataFrame())
    if not monthly_totals.empty and "debit" in monthly_totals.columns:
        mt_filtered = monthly_totals[monthly_totals["year_month"].isin(selected_months)] \
            if selected_months else monthly_totals
        fig_line = go.Figure()
        fig_line.add_trace(go.Scatter(
            x=mt_filtered["year_month"], y=mt_filtered["debit"],
            mode="lines+markers+text", name="Expenses",
            line=dict(color="#FF6B6B", width=3), marker=dict(size=8),
            text=[_fmt(v) for v in mt_filtered["debit"]], textposition="top center",
        ))
        # Overlay income line if present in Gold monthly_totals
        if "income" in mt_filtered.columns and mt_filtered["income"].sum() > 0:
            fig_line.add_trace(go.Scatter(
                x=mt_filtered["year_month"], y=mt_filtered["income"],
                mode="lines+markers", name="Income",
                line=dict(color="#2ecc71", width=2), marker=dict(size=7),
            ))
        elif "credit" in mt_filtered.columns:
            fig_line.add_trace(go.Scatter(
                x=mt_filtered["year_month"], y=mt_filtered["credit"],
                mode="lines+markers", name="Credits/Refunds",
                line=dict(color="#90EE90", width=2, dash="dot"), marker=dict(size=6),
            ))
        fig_line.update_layout(
            xaxis_title="Month", yaxis_title=f"Amount ({_sym})",
            legend=dict(orientation="h", y=1.1), margin=dict(t=20, b=20), height=300,
        )
        st.plotly_chart(fig_line, use_container_width=True)


# ================================================================== #
#  TAB 2 — INCOME VS EXPENDITURE                                      #
# ================================================================== #
with tab_income:
    st.subheader("💰 Income vs Expenditure")

    if _income_df_all.empty:
        st.info(
            "No income data yet. Use **✏️ Manual Entry** on the home screen "
            "to log salary, freelance, or any other income."
        )
    else:
        # ── Summary banner — both sides use the period-filtered view ── #
        _inc_total_all = float(_inc_filtered["amount"].sum()) if not _inc_filtered.empty else 0.0
        _exp_total_all = float(
            monthly_summary["total_spend"].sum() if not monthly_summary.empty else 0
        )
        _net_all     = _inc_total_all - _exp_total_all
        _rate_all    = (_net_all / _inc_total_all * 100) if _inc_total_all > 0 else 0
        _nc_all      = "#2ecc71" if _net_all >= 0 else "#e74c3c"
        _rc_all      = "#2ecc71" if _rate_all >= 20 else "#f39c12" if _rate_all >= 0 else "#e74c3c"

        b1, b2, b3, b4 = st.columns(4)
        with b1: st.metric("💰 Total Income",  _fmt(_inc_total_all))
        with b2: st.metric("💸 Total Expenses", _fmt(_exp_total_all))
        with b3:
            st.markdown(
                f"<div style='background:{_t['t03']};border:1px solid "
                f"{_t['ac15']};border-radius:14px;padding:18px 20px'>"
                f"<div style='font-size:0.78rem;color:{_t['t45']}'>Net Savings</div>"
                f"<div style='font-size:1.4rem;font-weight:700;color:{_nc_all}'>"
                f"{_fmt(abs(_net_all))}</div>"
                f"<div style='font-size:0.72rem;color:{_t['t30']}'>"
                f"{'surplus' if _net_all >= 0 else 'deficit'}</div></div>",
                unsafe_allow_html=True,
            )
        with b4:
            st.markdown(
                f"<div style='background:{_t['t03']};border:1px solid "
                f"{_t['ac15']};border-radius:14px;padding:18px 20px'>"
                f"<div style='font-size:0.78rem;color:{_t['t45']}'>Savings Rate</div>"
                f"<div style='font-size:1.4rem;font-weight:700;color:{_rc_all}'>"
                f"{_rate_all:.1f}%</div>"
                f"<div style='font-size:0.72rem;color:{_t['t30']}'>"
                f"{'healthy ✓' if _rate_all >= 20 else 'keep it up'}</div></div>",
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)

        # ── Monthly Income vs Expense bar chart ──────────────────────── #
        st.subheader("Monthly Income vs Expenses")

        # Build a combined monthly table (income side: period-filtered)
        inc_monthly = (
            _inc_filtered.groupby("year_month")["amount"]
            .sum().reset_index().rename(columns={"amount": "income"})
        ) if not _inc_filtered.empty else pd.DataFrame(columns=["year_month", "income"])
        exp_monthly = pd.DataFrame()
        mt_gold = gold.get("monthly_totals", pd.DataFrame())
        if not mt_gold.empty and "debit" in mt_gold.columns:
            exp_monthly = mt_gold[["year_month", "debit"]].rename(columns={"debit": "expenses"})
        elif not monthly_summary.empty:
            exp_monthly = (
                monthly_summary.groupby("year_month")["total_spend"]
                .sum().reset_index().rename(columns={"total_spend": "expenses"})
            )

        if not exp_monthly.empty:
            combined_monthly = pd.merge(inc_monthly, exp_monthly, on="year_month", how="outer").fillna(0)
        else:
            combined_monthly = inc_monthly.copy()
            combined_monthly["expenses"] = 0

        combined_monthly = combined_monthly.sort_values("year_month")
        combined_monthly["net"] = combined_monthly["income"] - combined_monthly["expenses"]

        if selected_months:
            combined_monthly = combined_monthly[combined_monthly["year_month"].isin(selected_months)]

        fig_ive = go.Figure()
        fig_ive.add_trace(go.Bar(
            name="Income", x=combined_monthly["year_month"], y=combined_monthly["income"],
            marker_color="#2ecc71", opacity=0.85,
        ))
        fig_ive.add_trace(go.Bar(
            name="Expenses", x=combined_monthly["year_month"], y=combined_monthly["expenses"],
            marker_color="#7c6aff", opacity=0.85,
        ))
        fig_ive.update_layout(
            barmode="group",
            xaxis_title="Month", yaxis_title=f"Amount ({_sym})",
            legend=dict(orientation="h", y=1.08),
            margin=dict(t=20, b=20), height=360,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_ive, use_container_width=True)

        # ── Net Savings trend ─────────────────────────────────────────── #
        st.subheader("Net Savings Over Time")
        fig_net = go.Figure()
        bar_colors = ["#2ecc71" if v >= 0 else "#e74c3c" for v in combined_monthly["net"]]
        fig_net.add_trace(go.Bar(
            x=combined_monthly["year_month"], y=combined_monthly["net"],
            marker_color=bar_colors, name="Net Savings",
            text=[_fmt(v) for v in combined_monthly["net"]], textposition="outside",
        ))
        fig_net.add_hline(y=0, line_dash="dot", line_color=_t['t30'])
        fig_net.update_layout(
            xaxis_title="Month", yaxis_title=f"Net ({_sym})",
            margin=dict(t=20, b=20), height=280,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_net, use_container_width=True)

        # ── Income source breakdown ────────────────────────────────────── #
        chart_l2, chart_r2 = st.columns(2)
        with chart_l2:
            st.subheader("Income by Source")
            inc_by_cat = (
                _inc_filtered.groupby("category")["amount"]
                .sum().reset_index().sort_values("amount", ascending=False)
            ) if not _inc_filtered.empty else pd.DataFrame(columns=["category", "amount"])
            if not inc_by_cat.empty:
                fig_inc_pie = px.pie(
                    inc_by_cat, names="category", values="amount",
                    hole=0.45,
                    color_discrete_sequence=["#2ecc71","#27ae60","#1abc9c",
                                             "#16a085","#00d4ff","#3498db","#9b59b6"],
                )
                fig_inc_pie.update_traces(
                    textposition="inside", textinfo="percent+label",
                    hovertemplate=f"<b>%{{label}}</b><br>{_sym}%{{value:,.2f}}<extra></extra>",
                )
                fig_inc_pie.update_layout(
                    showlegend=False, margin=dict(t=10, b=10, l=0, r=0), height=300,
                )
                st.plotly_chart(fig_inc_pie, use_container_width=True)
            else:
                st.info("No income recorded in the selected period.")

        with chart_r2:
            st.subheader("Expense Breakdown")
            if not monthly_summary.empty:
                exp_by_cat = (
                    monthly_summary.groupby("category")["total_spend"]
                    .sum().reset_index().sort_values("total_spend", ascending=False)
                )
                fig_exp_bar = px.bar(
                    exp_by_cat, x="total_spend", y="category", orientation="h",
                    color="category", color_discrete_map=CATEGORY_COLORS,
                    labels={"total_spend": f"({_sym})", "category": ""},
                    text_auto=".0f",
                )
                fig_exp_bar.update_layout(
                    showlegend=False, margin=dict(t=10, b=10), height=300,
                )
                st.plotly_chart(fig_exp_bar, use_container_width=True)
            else:
                st.info("No expense data yet.")

        # ── Income history table (period-filtered) ────────────────────── #
        with st.expander("📋 Income Transaction Log", expanded=False):
            _inc_display = _inc_filtered[["date","description","amount","category"]].copy() \
                if not _inc_filtered.empty else pd.DataFrame(columns=["date","description","amount","category"])
            _inc_display["amount"] = _inc_display["amount"].apply(_fmt)
            _inc_display["date"]   = pd.to_datetime(_inc_display["date"]).dt.strftime("%d %b %Y")
            st.dataframe(
                _inc_display.sort_values("date", ascending=False),
                use_container_width=True, hide_index=True,
            )


# ================================================================== #
#  TAB 3 — BUDGET VS ACTUAL                                           #
# ================================================================== #
with tab_budget:
    st.subheader("🎯 Budget vs Actual Spending")

    with st.expander("⚙️ Edit Monthly Budgets", expanded=False):
        st.caption("Set your monthly spending limit per category.")
        current_budgets = load_budgets(_analytics_uid)
        cols = st.columns(4)
        new_budgets = {}
        for i, (cat, default_val) in enumerate(current_budgets.items()):
            with cols[i % 4]:
                new_budgets[cat] = st.number_input(
                    cat, min_value=0.0, value=float(default_val),
                    step=10.0, format="%.2f", key=f"budget_{cat}",
                )
        if st.button("💾 Save Budgets", type="primary"):
            save_budgets(_analytics_uid, new_budgets)
            st.success("Budgets saved!")
            st.rerun()

    bva_df = compute_budget_vs_actual(
        gold.get("monthly_summary", pd.DataFrame()), selected_months,
        user_id=_analytics_uid,
    )

    n_months      = max(len(selected_months), 1)
    total_budget  = bva_df["budget"].sum()
    total_actual  = bva_df["actual"].sum()
    total_variance = total_budget - total_actual
    over_count    = (bva_df["status"] == "Over Budget").sum()

    k1, k2, k3, k4 = st.columns(4)
    with k1: st.metric("Total Budget", _fmt(total_budget))
    with k2: st.metric("Total Actual", _fmt(total_actual))
    with k3:
        delta_label = f"-{_sym}{abs(total_variance):,.2f} over" if total_variance < 0 \
            else f"+{_sym}{total_variance:,.2f} saved"
        st.metric("Variance", delta_label, delta=round(total_variance, 2))
    with k4: st.metric("Over-Budget Categories", str(over_count))

    st.markdown("---")
    st.subheader("Category Progress")
    STATUS_COLOR = {
        "On Track":   "#2ecc71",
        "Near Limit": "#f39c12",
        "Over Budget": "#e74c3c",
        "No Budget":  "#95a5a6",
    }

    bar_cols = st.columns(2)
    for idx, row in bva_df.iterrows():
        col = bar_cols[idx % 2]
        with col:
            pct   = min(row["pct_used"], 100)
            color = STATUS_COLOR[row["status"]]
            variance_str = (
                f"{_sym}{abs(row['variance']):,.2f} over"
                if row["variance"] < 0
                else f"{_sym}{row['variance']:,.2f} left"
            )
            st.markdown(
                f"**{row['category']}** — "
                f"{_sym}{row['actual']:,.2f} / {_sym}{row['budget']:,.2f} "
                f"<span style='color:{color};font-size:0.85em'>({row['status']} · {variance_str})</span>",
                unsafe_allow_html=True,
            )
            st.progress(int(pct))

    st.markdown("---")
    st.subheader("Budget vs Actual by Category")
    active_bva = bva_df[bva_df["budget"] > 0]
    if not active_bva.empty:
        fig_bva = go.Figure()
        fig_bva.add_trace(go.Bar(
            name="Budget", x=active_bva["category"], y=active_bva["budget"],
            marker_color="#4A90D9", opacity=0.6,
        ))
        fig_bva.add_trace(go.Bar(
            name="Actual", x=active_bva["category"], y=active_bva["actual"],
            marker_color=[STATUS_COLOR[s] for s in active_bva["status"]],
        ))
        fig_bva.update_layout(
            barmode="group", xaxis_title="Category", yaxis_title=f"Amount ({_sym})",
            legend=dict(orientation="h", y=1.1), margin=dict(t=20, b=20), height=380,
        )
        st.plotly_chart(fig_bva, use_container_width=True)
    else:
        st.info("Set budgets above to see the comparison chart.")

    with st.expander("📋 Full Budget Table", expanded=False):
        display_bva = bva_df.copy()
        display_bva["budget"]   = bva_df["budget"].map(lambda v: _fmt(v))
        display_bva["actual"]   = bva_df["actual"].map(lambda v: _fmt(v))
        display_bva["variance"] = bva_df["variance"].map(
            lambda v: f"+{_sym}{v:,.2f}" if v >= 0 else f"-{_sym}{abs(v):,.2f}"
        )
        display_bva["pct_used"] = bva_df["pct_used"].map("{:.1f}%".format)
        st.dataframe(display_bva, use_container_width=True, hide_index=True)


# ================================================================== #
#  TAB 4 — 50/30/20 RULE                                             #
# ================================================================== #
with tab_503020:
    st.subheader("📐 50 / 30 / 20 Rule Analysis")
    st.caption("Needs 50% · Wants 30% · Savings 20% — how do you compare?")

    # Use the augmented _income_df_all (manual + bank-detected credits)
    # filtered to the selected period — NOT a fresh get_manual_income(),
    # which would miss salary/transfers detected from bank statements.
    income_df_5020 = _income_df_all.copy()
    if (selected_months and not income_df_5020.empty
            and "year_month" in income_df_5020.columns):
        income_df_5020 = income_df_5020[income_df_5020["year_month"].isin(selected_months)]
    income_total_5020 = float(income_df_5020["amount"].sum()) if not income_df_5020.empty else 0.0

    ms_5020 = gold.get("monthly_summary", pd.DataFrame())
    if not ms_5020.empty and selected_months:
        ms_5020 = ms_5020[ms_5020["year_month"].isin(selected_months)]

    r5020 = classify_503020(ms_5020, income_total=income_total_5020)

    _BUCKET_COLORS = {"Needs": "#f39c12", "Wants": "#00d4ff", "Savings": "#2ecc71"}
    _BUCKET_ICONS  = {"Needs": "🏠", "Wants": "🎉", "Savings": "💰"}

    ch_col, metric_col = st.columns([1, 1.2])

    with ch_col:
        pcts = r5020["pct"]
        labels = [f"{_BUCKET_ICONS[b]} {b}" for b in ["Needs", "Wants", "Savings"]]
        values = [pcts["Needs"], pcts["Wants"], pcts["Savings"]]
        colors_5020 = [_BUCKET_COLORS["Needs"], _BUCKET_COLORS["Wants"], _BUCKET_COLORS["Savings"]]

        fig_5020 = go.Figure(go.Pie(
            labels=labels,
            values=values,
            hole=0.48,
            marker=dict(colors=colors_5020, line=dict(color="rgba(0,0,0,0)", width=0)),
            textinfo="label+percent",
            hovertemplate="<b>%{label}</b><br>%{value:.1f}%<extra></extra>",
        ))
        fig_5020.update_layout(
            showlegend=False,
            margin=dict(t=20, b=20, l=0, r=0),
            height=300,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color=_t["lp"]),
        )
        st.plotly_chart(fig_5020, use_container_width=True)

    with metric_col:
        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        for bucket in ["Needs", "Wants", "Savings"]:
            actual_pct = r5020["pct"][bucket]
            target_pct = r5020["rule_target"][bucket]
            actual_amt = r5020["by_bucket"][bucket]
            color      = _BUCKET_COLORS[bucket]
            icon       = _BUCKET_ICONS[bucket]

            if bucket == "Savings" and not r5020["has_income"]:
                value_str = "N/A"
                delta_str = "Add income via Manual Entry to calculate"
                delta_clr = _t['t35']
            else:
                delta     = actual_pct - target_pct
                delta_str = (f"▲ {abs(delta):.1f}% over target" if delta > 0
                             else f"▼ {abs(delta):.1f}% under target" if delta < 0
                             else "● On target")
                if bucket == "Savings":
                    delta_clr = "#2ecc71" if delta >= 0 else "#e74c3c"
                else:
                    delta_clr = "#e74c3c" if delta > 5 else "#f39c12" if delta > 0 else "#2ecc71"
                value_str = f"{actual_pct:.1f}%  ({_fmt(actual_amt)})"

            st.markdown(
                f"""
                <div style="background:{_t['t03']};border:1px solid {color}33;
                            border-left:3px solid {color};border-radius:12px;
                            padding:14px 18px;margin-bottom:12px">
                    <div style="display:flex;justify-content:space-between;align-items:center">
                        <span style="font-weight:700;color:{_t['t']};font-size:1rem">{icon} {bucket}</span>
                        <span style="font-size:0.82rem;color:{_t['t40']}">
                            Target: {target_pct:.0f}%
                        </span>
                    </div>
                    <div style="font-size:1.3rem;font-weight:800;color:{color};margin:4px 0">{value_str}</div>
                    <div style="font-size:0.78rem;color:{delta_clr}">{delta_str}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with st.expander("📂 Category Assignments", expanded=False):
        from pipeline.analytics import BUCKET_MAP as _BM
        st.caption("How your categories map to the 50/30/20 buckets.")
        buckets_display = {"Needs": [], "Wants": [], "Savings": []}
        for cat, bucket in _BM.items():
            buckets_display[bucket].append(cat)
        b1, b2, b3 = st.columns(3)
        with b1:
            st.markdown("**🏠 Needs**")
            for c in buckets_display["Needs"]: st.caption(f"• {c}")
        with b2:
            st.markdown("**🎉 Wants**")
            for c in buckets_display["Wants"]: st.caption(f"• {c}")
        with b3:
            st.markdown("**💰 Savings**")
            st.caption("Income minus all spending")


# ================================================================== #
#  TAB 5 — CASH FLOW (SANKEY)                                         #
# ================================================================== #
with tab_cashflow:
    st.subheader("💧 Cash Flow")
    st.caption("Where your money comes from and where it goes.")

    # Use the augmented _income_df_all (manual + bank-detected credits like
    # salary, transfers, refunds) filtered to the selected period.
    income_df_cf = _income_df_all.copy()
    if (selected_months and not income_df_cf.empty
            and "year_month" in income_df_cf.columns):
        income_df_cf = income_df_cf[income_df_cf["year_month"].isin(selected_months)]
    income_total_cf = float(income_df_cf["amount"].sum()) if not income_df_cf.empty else 0.0

    if income_total_cf <= 0:
        st.info(
            "No income data in the selected period. Try a wider period "
            "above, or use **Manual Entry → Income** to log additional income."
        )
    else:
        ms_cf = gold.get("monthly_summary", pd.DataFrame())
        if not ms_cf.empty and selected_months:
            ms_cf = ms_cf[ms_cf["year_month"].isin(selected_months)]

        cat_spend = (
            ms_cf[ms_cf["category"] != "Refund/Credit"]
            .groupby("category")["total_spend"].sum()
            .reset_index()
            .rename(columns={"total_spend": "spend"})
        )
        cat_spend = cat_spend[cat_spend["spend"] > 0].sort_values("spend", ascending=False)

        total_spend_cf = float(cat_spend["spend"].sum())
        net_savings_cf = max(0.0, income_total_cf - total_spend_cf)

        # Build Sankey nodes and links
        node_labels = ["Income"] + cat_spend["category"].tolist() + ["Net Savings"]
        node_colors = (
            ["#7c6aff"]
            + [CATEGORY_COLORS.get(c, "#888") for c in cat_spend["category"]]
            + ["#2ecc71"]
        )

        n_income   = 0
        n_savings  = len(node_labels) - 1
        sources, targets, values, link_colors = [], [], [], []

        for i, row in enumerate(cat_spend.itertuples(), start=1):
            sources.append(n_income)
            targets.append(i)
            values.append(round(float(row.spend), 2))
            link_colors.append("rgba(124,106,255,0.20)")

        if net_savings_cf > 0:
            sources.append(n_income)
            targets.append(n_savings)
            values.append(round(net_savings_cf, 2))
            link_colors.append("rgba(46,204,113,0.30)")

        fig_sankey = go.Figure(go.Sankey(
            node=dict(
                pad=18, thickness=22,
                line=dict(color=_t['t07'], width=0.5),
                label=node_labels,
                color=node_colors,
            ),
            link=dict(
                source=sources, target=targets, value=values,
                color=link_colors,
            ),
        ))
        fig_sankey.update_layout(
            font=dict(size=13, color=_t["lp"]),
            height=480,
            margin=dict(t=20, b=20, l=20, r=20),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_sankey, use_container_width=True)

        s1, s2, s3 = st.columns(3)
        with s1: st.metric("Total Income", _fmt(income_total_cf))
        with s2: st.metric("Total Spend",  _fmt(total_spend_cf))
        with s3: st.metric("Net Savings",  _fmt(net_savings_cf))


# ================================================================== #
#  TAB 6 — SUBSCRIPTIONS                                              #
# ================================================================== #
with tab_subs:
    st.subheader("🔁 Subscriptions & Recurring Charges")
    st.caption("Auto-detected from your statement history — a merchant that "
               "appears in N+ months with similar amounts.")

    if all_transactions.empty:
        st.info("Upload a few months of statements to see recurring charges.")
    else:
        ctrl_a, ctrl_b, _ = st.columns([1.2, 1.2, 2.6])
        with ctrl_a:
            _min_months = st.slider(
                "Min. months to qualify", min_value=2, max_value=6, value=3,
                help="A merchant must appear in at least this many distinct months.",
            )
        with ctrl_b:
            _tol = st.slider(
                "Amount tolerance", min_value=0.05, max_value=0.50,
                value=0.25, step=0.05, format="%.2f",
                help="How much the monthly amount can vary (coefficient of variation).",
            )

        _recur = detect_recurring_expenses(
            all_transactions, min_months=_min_months, amount_tolerance=_tol,
        )

        if _recur.empty:
            st.info(
                f"No recurring charges in {_min_months}+ months with ≤{_tol:.0%} "
                f"amount variation. Lower the thresholds to widen the net."
            )
        else:
            # ── Headline metrics ───────────────────────────────────────── #
            _sub_total_monthly = float(_recur["avg_amount"].sum())
            _sub_total_annual  = _sub_total_monthly * 12
            _flagged_subs      = _recur[_recur["category"] == "Subscriptions"]
            _flagged_monthly   = float(_flagged_subs["avg_amount"].sum()) if not _flagged_subs.empty else 0.0

            m1, m2, m3, m4 = st.columns(4)
            with m1: st.metric("Recurring count", str(len(_recur)))
            with m2: st.metric("Monthly cost",    _fmt(_sub_total_monthly))
            with m3: st.metric("Annual cost",     _fmt(_sub_total_annual))
            with m4: st.metric("Tagged as Subscription", _fmt(_flagged_monthly))

            st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

            # ── Chart: avg monthly cost per merchant ───────────────────── #
            _recur_plot = _recur.sort_values("avg_amount", ascending=True)
            _sub_tt = _t["t"]
            fig_recur = go.Figure(go.Bar(
                x=list(_recur_plot["avg_amount"]),
                y=[d[:35] for d in _recur_plot["description"]],
                orientation="h",
                marker_color=[
                    "#7c6aff" if c == "Subscriptions" else "#00d4ff"
                    for c in _recur_plot["category"]
                ],
                text=[f"{_sym}{v:,.2f}" for v in _recur_plot["avg_amount"]],
                textposition="outside",
                hovertemplate="%{y}<br>" + _sym + "%{x:,.2f}/mo<extra></extra>",
            ))
            fig_recur.update_layout(
                xaxis_title=f"Avg monthly charge ({_sym})",
                margin=dict(t=10, b=20, l=10, r=80),
                height=max(200, 44 * len(_recur)),
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(color=_sub_tt, size=12),
                xaxis=dict(showgrid=True, gridcolor=_t["t07"], color=_t["t45"],
                           tickprefix=_sym),
                yaxis=dict(showgrid=False, color=_t["t45"]),
            )
            st.plotly_chart(fig_recur, use_container_width=True, key="fig_recur_bar")

            # ── List of recurring charges ──────────────────────────────── #
            st.markdown(
                f"<div style='font-size:0.7rem;color:{_t['t35']};"
                f"letter-spacing:0.14em;text-transform:uppercase;margin-bottom:10px'>"
                f"Detected recurring charges</div>",
                unsafe_allow_html=True,
            )

            for _, _row in _recur.iterrows():
                _cat = _row["category"]
                _is_sub = (_cat == "Subscriptions")
                _accent = "#7c6aff" if _is_sub else "#00d4ff"
                _annual = _row["avg_amount"] * 12
                _badge  = (
                    f"<span style='background:rgba(124,106,255,0.18);color:#9b8aff;"
                    f"border:1px solid rgba(124,106,255,0.4);border-radius:999px;"
                    f"padding:3px 10px;font-size:0.68rem;font-weight:700;"
                    f"letter-spacing:0.06em'>SUBSCRIPTION</span>"
                    if _is_sub else
                    f"<span style='background:{_t['t05']};color:{_t['t45']};"
                    f"border:1px solid {_t['t07']};border-radius:999px;"
                    f"padding:3px 10px;font-size:0.68rem;font-weight:600'>"
                    f"{_cat}</span>"
                )
                st.markdown(
                    f"<div style='display:flex;align-items:center;gap:14px;"
                    f"padding:14px 18px;background:{_t['t025']};"
                    f"border:1px solid {_t['t05']};border-left:3px solid {_accent};"
                    f"border-radius:12px;margin-bottom:6px'>"
                    f"<div style='flex:1;min-width:0'>"
                    f"<div style='font-weight:600;color:{_t['t']};font-size:0.92rem;"
                    f"white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>"
                    f"{_row['description'][:60]}</div>"
                    f"<div style='font-size:0.74rem;color:{_t['t35']};margin-top:3px'>"
                    f"{_badge} <span style='margin-left:8px'>"
                    f"{_row['months_seen']} months · {_row['month_list']}</span></div>"
                    f"</div>"
                    f"<div style='text-align:right;white-space:nowrap'>"
                    f"<div style='font-weight:800;color:{_t['t']};font-size:1rem;"
                    f"font-feature-settings:tnum'>{_fmt(_row['avg_amount'])}/mo</div>"
                    f"<div style='font-size:0.72rem;color:{_t['t35']}'>"
                    f"{_fmt(_annual)}/yr</div></div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            # ── What-If: cancel one subscription ───────────────────────── #
            st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)
            with st.expander("💡 What if I cancelled one?", expanded=False):
                _cancel_opt = st.selectbox(
                    "Pick a subscription to simulate cancelling",
                    [f"{r['description'][:50]}  ·  {_fmt(r['avg_amount'])}/mo"
                     for _, r in _recur.iterrows()],
                    key="sub_cancel_pick",
                )
                _idx = [f"{r['description'][:50]}  ·  {_fmt(r['avg_amount'])}/mo"
                        for _, r in _recur.iterrows()].index(_cancel_opt)
                _save_mo = float(_recur.iloc[_idx]["avg_amount"])
                _save_yr = _save_mo * 12
                cc1, cc2 = st.columns(2)
                with cc1: st.metric("Monthly savings", _fmt(_save_mo))
                with cc2: st.metric("Annual savings",  _fmt(_save_yr))


# ================================================================== #
#  TAB 7 — TRANSACTIONS                                               #
# ================================================================== #
with tab_transactions:
    st.subheader("🔍 Transaction Search")
    st.caption("🔒 Sensitive details are masked — only last 4 digits shown")

    if not all_transactions.empty:
        # ── Filters ────────────────────────────────────────────────── #
        search_q = st.text_input(
            "Search",
            placeholder="Merchant name, keyword…",
            key="txn_search",
            label_visibility="collapsed",
        )
        fc1, fc2, fc3, fc4 = st.columns([1.2, 1.2, 1.2, 1])
        with fc1:
            min_date = pd.to_datetime(all_transactions["date"]).min().date()
            max_date = pd.to_datetime(all_transactions["date"]).max().date()
            from_date = st.date_input("From", value=min_date, min_value=min_date,
                                      max_value=max_date, key="txn_from")
        with fc2:
            to_date = st.date_input("To", value=max_date, min_value=min_date,
                                    max_value=max_date, key="txn_to")
        with fc3:
            cats_list = ["All"] + sorted(all_transactions["category"].unique().tolist()) \
                if "category" in all_transactions.columns else ["All"]
            sel_cat = st.selectbox("Category", cats_list, key="txn_cat")
        with fc4:
            txn_types = ["All", "debit", "credit"]
            sel_type  = st.selectbox("Type", txn_types, key="txn_type")

        # ── Apply filters ───────────────────────────────────────────── #
        display_cols = ["date", "description", "amount", "category",
                        "sub_category", "transaction_type", "bank"]
        display_cols = [c for c in display_cols if c in all_transactions.columns]
        filtered_df  = all_transactions[display_cols].copy()
        filtered_df["date"] = pd.to_datetime(filtered_df["date"], errors="coerce")

        if search_q.strip():
            mask = filtered_df["description"].str.contains(
                search_q.strip(), case=False, na=False)
            filtered_df = filtered_df[mask]

        filtered_df = filtered_df[
            (filtered_df["date"].dt.date >= from_date) &
            (filtered_df["date"].dt.date <= to_date)
        ]
        if sel_cat != "All" and "category" in filtered_df.columns:
            filtered_df = filtered_df[filtered_df["category"] == sel_cat]
        if sel_type != "All" and "transaction_type" in filtered_df.columns:
            filtered_df = filtered_df[filtered_df["transaction_type"] == sel_type]

        filtered_df = filtered_df.sort_values("date", ascending=False)

        # Raw copy for export — amounts as numbers, ISO dates
        _export_df = filtered_df.copy()
        _export_df["date"] = _export_df["date"].dt.strftime("%Y-%m-%d")

        # Display copy — formatted for readability
        filtered_df["amount"] = filtered_df["amount"].apply(_fmt)
        filtered_df["date"]   = filtered_df["date"].dt.strftime("%d %b %Y")

        _cap_col, _dl_col = st.columns([5, 1])
        with _cap_col:
            st.caption(f"Showing **{len(filtered_df)}** transactions")
        with _dl_col:
            st.download_button(
                "⬇ Export CSV",
                data=_export_df.to_csv(index=False),
                file_name="spendtrail_transactions.csv",
                mime="text/csv",
                use_container_width=True,
            )
        st.dataframe(filtered_df, use_container_width=True, hide_index=True, height=440)
    else:
        st.info("No transactions loaded yet.")

# ================================================================== #
#  TAB 8 — HEALTH SCORE                                               #
# ================================================================== #
with tab_health:
    st.subheader("🏥 Financial Health Score")
    st.caption(
        "Weighted score across savings rate (40%), goal adherence (30%), "
        "and spending trend (30%) — computed from your last 3 months of data."
    )

    _mt = gold.get("monthly_totals", pd.DataFrame())
    try:
        from goals_manager import load_goals as _load_goals
        _hs_goals = _load_goals(_analytics_uid)
    except Exception:
        _hs_goals = []

    _hs = compute_health_score(
        monthly_summary=monthly_summary,
        monthly_totals=_mt,
        goals=_hs_goals,
        all_transactions=all_transactions,
        income_df=_income_df_all,
        n_months=3,
    )

    _hs_score  = _hs["score"]
    _hs_grade  = _hs["grade"]
    _hs_comps  = _hs["components"]
    _hs_ins    = _hs["insights"]

    if   _hs_score >= 75: _hs_clr = "#2ecc71"
    elif _hs_score >= 60: _hs_clr = "#f39c12"
    elif _hs_score >= 45: _hs_clr = "#e67e22"
    else:                 _hs_clr = "#e74c3c"

    # ── Gauge + breakdown side-by-side ──────────────────────────── #
    _col_gauge, _col_breakdown = st.columns([1, 1.5])

    with _col_gauge:
        fig_health = go.Figure(go.Indicator(
            mode="gauge+number",
            value=_hs_score,
            number={"font": {"size": 52, "color": _hs_clr}},
            domain={"x": [0, 1], "y": [0, 1]},
            title={"text": f"Grade <b>{_hs_grade}</b>",
                   "font": {"size": 18, "color": _t["t"]}},
            gauge={
                "axis": {
                    "range": [0, 100],
                    "tickwidth": 1,
                    "tickcolor": _t["t35"],
                    "tickvals": [0, 25, 50, 75, 100],
                },
                "bar": {"color": _hs_clr, "thickness": 0.28},
                "bgcolor": "rgba(0,0,0,0)",
                "borderwidth": 0,
                "steps": [
                    {"range": [0, 45],   "color": "rgba(231,76,60,0.12)"},
                    {"range": [45, 60],  "color": "rgba(230,126,34,0.12)"},
                    {"range": [60, 75],  "color": "rgba(243,156,18,0.12)"},
                    {"range": [75, 100], "color": "rgba(46,204,113,0.12)"},
                ],
            },
        ))
        fig_health.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font={"color": _t["t"], "size": 13},
            margin=dict(t=20, b=10, l=20, r=20),
            height=260,
        )
        st.plotly_chart(fig_health, use_container_width=True, key="fig_health_gauge")

    with _col_breakdown:
        st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
        st.markdown(
            f"<div style='font-size:0.7rem;color:{_t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:16px'>Score breakdown</div>",
            unsafe_allow_html=True,
        )
        _tt = _t["t"]
        for _ck, _cl, _cw in [
            ("savings_rate",   "💰 Savings Rate",   "40%"),
            ("goal_adherence", "🎯 Goal Adherence",  "30%"),
            ("spend_trend",    "📈 Spend Trend",      "30%"),
        ]:
            _c    = _hs_comps.get(_ck, {})
            _raw  = float(_c.get("raw", 0))
            _wpts = float(_c.get("weighted", 0))
            _bc   = "#2ecc71" if _raw >= 75 else "#f39c12" if _raw >= 50 else "#e74c3c"
            st.markdown(
                f"<div style='margin-bottom:18px'>"
                f"<div style='display:flex;justify-content:space-between;"
                f"align-items:baseline;margin-bottom:6px'>"
                f"<span style='font-size:0.88rem;font-weight:600;color:{_tt}'>"
                f"{_cl}</span>"
                f"<span style='font-size:0.74rem;color:{_t['t35']}'>weight {_cw} · "
                f"<b style='color:{_tt}'>{_wpts:.0f} pts</b></span></div>"
                f"<div style='background:{_t['t07']};border-radius:99px;height:10px;"
                f"overflow:hidden'>"
                f"<div style='background:{_bc};width:{_raw:.0f}%;height:100%;"
                f"border-radius:99px'></div></div>"
                f"<div style='font-size:0.72rem;color:{_t['t35']};margin-top:4px'>"
                f"{_raw:.0f} / 100</div></div>",
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
    st.markdown("---")

    # ── Insights ──────────────────────────────────────────────────── #
    if _hs_ins:
        st.markdown(
            f"<div style='font-size:0.7rem;color:{_t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:12px'>Insights</div>",
            unsafe_allow_html=True,
        )
        for _insight in _hs_ins:
            st.markdown(
                f"<div style='display:flex;align-items:flex-start;gap:12px;"
                f"padding:14px 18px;background:{_t['t025']};"
                f"border:1px solid {_t['t05']};border-left:3px solid #7c6aff;"
                f"border-radius:12px;margin-bottom:8px'>"
                f"<span style='font-size:1rem;flex-shrink:0'>💡</span>"
                f"<span style='font-size:0.9rem;color:{_t['t']};line-height:1.5'>"
                f"{_insight}</span></div>",
                unsafe_allow_html=True,
            )


# ================================================================== #
#  TAB 9 — GOALS                                                      #
# ================================================================== #
with tab_goals:
    from goals_manager import (
        load_goals          as _gl_load,
        create_goal         as _gl_create,
        delete_goal         as _gl_delete,
        create_savings_target    as _gl_create_savings,
        compute_goal_progress    as _gl_progress,
        compute_savings_progress as _gl_savings_progress,
        ALL_CATEGORIES      as _GL_CATS,
        TIMEFRAME_OPTIONS        as _GL_TF,
        SAVINGS_TARGET_TIMEFRAMES as _GL_STF,
    )

    st.subheader("🎯 Goals & Savings Targets")
    st.caption(
        "Time-bound spending limits and savings targets. "
        "Progress is computed over each goal's own date range — "
        "independent of the period selector above."
    )

    _gl_all    = _gl_load(_analytics_uid)
    _gl_spend  = [g for g in _gl_all if g.get("goal_type", "spending_limit") == "spending_limit"]
    _gl_save   = [g for g in _gl_all if g.get("goal_type") == "savings_target"]
    _gl_mt     = gold.get("monthly_totals", pd.DataFrame())

    _gl_progs  = [_gl_progress(g, all_transactions) for g in _gl_spend]
    _gl_on_track   = sum(1 for p in _gl_progs if p["status"] == "On Track")
    _gl_near       = sum(1 for p in _gl_progs if p["status"] == "Near Limit")
    _gl_over       = sum(1 for p in _gl_progs if p["status"] == "Over Budget")

    _GL_STATUS_CLR = {
        "On Track":   "#2ecc71",
        "Near Limit": "#f39c12",
        "Over Budget": "#e74c3c",
        "Goal Met":   "#2ecc71",
        "Near Goal":  "#f39c12",
        "In Progress": "#7c6aff",
    }

    gm1, gm2, gm3, gm4 = st.columns(4)
    with gm1: st.metric("Spending Goals",    str(len(_gl_spend)))
    with gm2: st.metric("✅ On Track",        str(_gl_on_track))
    with gm3: st.metric("⚠️ At Risk",         str(_gl_near + _gl_over))
    with gm4: st.metric("💰 Savings Targets", str(len(_gl_save)))

    st.markdown("---")

    _gtab_spend, _gtab_save = st.tabs(["💸 Spending Limits", "💰 Savings Targets"])

    # ── Spending Limits ────────────────────────────────────────────── #
    with _gtab_spend:
        with st.expander("➕ Add a Spending Goal", expanded=not bool(_gl_spend)):
            gf1, gf2, gf3 = st.columns(3)
            with gf1:
                _gf_cat = st.selectbox("Category", _GL_CATS, key="gl_cat")
            with gf2:
                _gf_amt = st.number_input(
                    f"Spending Limit ({_sym})",
                    min_value=1.0, value=500.0, step=50.0, format="%.2f", key="gl_amt",
                )
            with gf3:
                _gf_tf = st.selectbox("Time Frame", list(_GL_TF.keys()), key="gl_tf")
            if st.button("Create Goal →", type="primary", key="gl_create"):
                _gl_create(_analytics_uid, _gf_cat, _gf_amt, _gf_tf)
                st.success(f"Goal created: {_fmt(_gf_amt)} for **{_gf_cat}** over {_gf_tf}")
                st.rerun()

        if not _gl_spend:
            st.info("No spending goals yet — create one above to track a category limit.")
        else:
            # Goal limit vs actual chart (overlay bars, horizontal)
            _gl_tt = _t["t"]
            fig_goals = go.Figure()
            fig_goals.add_trace(go.Bar(
                name="Goal Limit",
                x=[p["amount"] for p in _gl_progs],
                y=[p["category"] for p in _gl_progs],
                orientation="h",
                marker_color="rgba(124,106,255,0.25)",
                marker_line=dict(color="rgba(124,106,255,0.7)", width=1.5),
            ))
            fig_goals.add_trace(go.Bar(
                name="Actual Spend",
                x=[p["actual"] for p in _gl_progs],
                y=[p["category"] for p in _gl_progs],
                orientation="h",
                marker_color=[_GL_STATUS_CLR.get(p["status"], "#888") for p in _gl_progs],
                text=[f"{_sym}{p['actual']:,.0f}" for p in _gl_progs],
                textposition="outside",
            ))
            fig_goals.update_layout(
                barmode="overlay",
                xaxis_title=f"Amount ({_sym})",
                margin=dict(t=10, b=20, l=10, r=80),
                height=max(200, 60 * len(_gl_spend)),
                legend=dict(orientation="h", y=1.12),
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(color=_gl_tt, size=12),
                xaxis=dict(showgrid=True, gridcolor=_t["t07"], color=_t["t45"],
                           tickprefix=_sym),
                yaxis=dict(showgrid=False, color=_t["t45"]),
            )
            st.plotly_chart(fig_goals, use_container_width=True, key="fig_goals_chart")

            # Per-goal progress cards (2 columns)
            st.markdown(
                f"<div style='font-size:0.7rem;color:{_t['t35']};letter-spacing:0.14em;"
                f"text-transform:uppercase;margin:4px 0 14px'>Goal detail</div>",
                unsafe_allow_html=True,
            )
            _gcols = st.columns(2)
            for _gi, _gp in enumerate(_gl_progs):
                with _gcols[_gi % 2]:
                    _gc  = _GL_STATUS_CLR.get(_gp["status"], "#888")
                    _gpct = min(_gp["pct_used"], 100)
                    _grem = (
                        f"{_fmt(abs(_gp['remaining']))} over limit"
                        if _gp["remaining"] < 0
                        else f"{_fmt(_gp['remaining'])} remaining"
                    )
                    st.markdown(
                        f"<div style='padding:14px 16px;background:{_t['t025']};"
                        f"border:1px solid {_t['t05']};border-left:3px solid {_gc};"
                        f"border-radius:12px;margin-bottom:10px'>"
                        f"<div style='display:flex;justify-content:space-between;"
                        f"align-items:center;margin-bottom:8px'>"
                        f"<span style='font-weight:700;font-size:0.92rem;color:{_gl_tt}'>"
                        f"{_gp['category']}</span>"
                        f"<span style='font-size:0.75rem;color:{_gc};font-weight:600'>"
                        f"● {_gp['status']}</span></div>"
                        f"<div style='background:{_t['t07']};border-radius:99px;height:8px;"
                        f"overflow:hidden;margin-bottom:8px'>"
                        f"<div style='background:{_gc};width:{_gpct:.0f}%;height:100%;"
                        f"border-radius:99px'></div></div>"
                        f"<div style='display:flex;justify-content:space-between;"
                        f"font-size:0.76rem;color:{_t['t35']}'>"
                        f"<span>{_fmt(_gp['actual'])} of {_fmt(_gp['amount'])}</span>"
                        f"<span>{_grem}</span></div>"
                        f"<div style='font-size:0.70rem;color:{_t['t35']};margin-top:5px'>"
                        f"{_gp['timeframe_label']} · {_gp['start_date']} → {_gp['end_date']}"
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    if st.button("🗑", key=f"gl_del_{_gp['id']}", help="Delete"):
                        _gl_delete(_analytics_uid, _gp["id"])
                        st.rerun()

    # ── Savings Targets ────────────────────────────────────────────── #
    with _gtab_save:
        with st.expander("➕ Add a Savings Target", expanded=not bool(_gl_save)):
            sf1, sf2, sf3 = st.columns(3)
            with sf1:
                _sf_name = st.text_input("Goal Name", placeholder="e.g. Emergency Fund",
                                         key="gl_sname")
            with sf2:
                _sf_amt = st.number_input(
                    f"Target Amount ({_sym})",
                    min_value=1.0, value=10000.0, step=500.0, format="%.2f", key="gl_samt",
                )
            with sf3:
                _sf_tf = st.selectbox("Time Frame", list(_GL_STF.keys()), key="gl_stf")
            if st.button("Create Savings Target →", type="primary", key="gl_screate"):
                if not _sf_name.strip():
                    st.error("Please enter a goal name.")
                else:
                    _gl_create_savings(_analytics_uid, _sf_name.strip(), _sf_amt, _sf_tf)
                    st.success(f"Savings target created: {_fmt(_sf_amt)} over {_sf_tf}")
                    st.rerun()

        _gl_save_progs = [
            _gl_savings_progress(g, _income_df_all, _gl_mt) for g in _gl_save
        ]

        if not _gl_save:
            if _income_df_all.empty:
                st.info(
                    "Add income via **Manual Entry → Income** on the home screen first, "
                    "then create a savings target here."
                )
            else:
                st.info("No savings targets yet — create one above.")
        else:
            _sv_total_target = sum(p["amount"] for p in _gl_save_progs)
            _sv_total_saved  = sum(p["actual"]  for p in _gl_save_progs)
            _sv_remaining    = max(0.0, _sv_total_target - _sv_total_saved)

            _scol_chart, _scol_list = st.columns([1, 1.5])
            with _scol_chart:
                fig_saves = px.pie(
                    values=[_sv_total_saved, _sv_remaining],
                    names=["Saved", "Remaining"],
                    color_discrete_sequence=["#2ecc71", _t["t07"]],
                    hole=0.55,
                )
                fig_saves.update_traces(
                    textinfo="percent",
                    hovertemplate="%{label}: " + _sym + "%{value:,.2f}<extra></extra>",
                )
                fig_saves.update_layout(
                    showlegend=True,
                    legend=dict(orientation="h", y=-0.12),
                    margin=dict(t=20, b=20, l=0, r=0),
                    height=240,
                    paper_bgcolor="rgba(0,0,0,0)",
                    font=dict(color=_t["t"], size=12),
                )
                st.plotly_chart(fig_saves, use_container_width=True, key="fig_saves_donut")

            with _scol_list:
                _sv_tt = _t["t"]
                for _sp in _gl_save_progs:
                    _sc   = _GL_STATUS_CLR.get(_sp["status"], "#7c6aff")
                    _spct = min(_sp["pct_used"], 100)
                    _srem = (
                        "Target reached! 🎉"
                        if _sp["remaining"] <= 0
                        else f"{_fmt(_sp['remaining'])} to go"
                    )
                    st.markdown(
                        f"<div style='padding:14px 16px;background:{_t['t025']};"
                        f"border:1px solid {_t['t05']};border-left:3px solid {_sc};"
                        f"border-radius:12px;margin-bottom:10px'>"
                        f"<div style='display:flex;justify-content:space-between;"
                        f"align-items:center;margin-bottom:8px'>"
                        f"<span style='font-weight:700;font-size:0.92rem;color:{_sv_tt}'>"
                        f"{_sp['name']}</span>"
                        f"<span style='font-size:0.75rem;color:{_sc};font-weight:600'>"
                        f"● {_sp['status']}</span></div>"
                        f"<div style='background:{_t['t07']};border-radius:99px;height:8px;"
                        f"overflow:hidden;margin-bottom:8px'>"
                        f"<div style='background:{_sc};width:{_spct:.0f}%;height:100%;"
                        f"border-radius:99px'></div></div>"
                        f"<div style='display:flex;justify-content:space-between;"
                        f"font-size:0.76rem;color:{_t['t35']}'>"
                        f"<span>{_fmt(_sp['actual'])} saved of {_fmt(_sp['amount'])}</span>"
                        f"<span>{_srem}</span></div>"
                        f"<div style='font-size:0.70rem;color:{_t['t35']};margin-top:5px'>"
                        f"{_sp['timeframe_label']} · {_sp['start_date']} → {_sp['end_date']}"
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    if st.button("🗑", key=f"gl_del_sv_{_sp['id']}", help="Delete"):
                        _gl_delete(_analytics_uid, _sp["id"])
                        st.rerun()


# ================================================================== #
#  TAB 10 — ACTION ITEMS                                              #
# ================================================================== #
with tab_actions:
    from datetime import date as _ai_date

    _BANK_ICONS = {
        "amex": ("💳", "American Express"),
        "discover": ("💳", "Discover"),
        "capital_one": ("💳", "Capital One"),
        "bofa_cc": ("💳", "Bank of America CC"),
        "chase": ("💳", "Chase"),
        "citi": ("💳", "Citi"),
        "zolve": ("💳", "Zolve"),
        "bofa": ("🏦", "Bank of America"),
        "hdfc": ("🏦", "HDFC Bank"),
        "icici": ("🏦", "ICICI Bank"),
        "sbi": ("💳", "SBI Card"),
    }

    st.subheader("📋 Action Items — Credit Card Payments")
    st.caption("Due dates, minimum payments, and full balances for all your credit cards.")

    with get_conn(_analytics_uid) as _ai_conn:
        _ai_cards = card_repo.get_card_accounts(_ai_conn, _analytics_uid)

    _ai_today = _ai_date.today()

    # Filter to credit cards only (exclude checking/savings which don't have payments)
    _ai_cc = [
        c for c in _ai_cards
        if c["bank"] not in ("bofa", "hdfc", "icici")
        and (c["statement_balance"] is not None or c["payment_due_date"] is not None)
    ]

    if not _ai_cc:
        st.info("No credit card payment data found. Upload a credit card statement (Amex, Chase, Discover, Capital One, etc.) to see your action items here.")
    else:
        _ai_total_min = sum(c["min_payment"] or 0 for c in _ai_cc)
        _ai_total_bal = sum(c["statement_balance"] or 0 for c in _ai_cc)
        _ai_unpaid    = [
            c for c in _ai_cc
            if c["payment_due_date"]
            and ((c["statement_balance"] or 0) > 0 or (c["min_payment"] or 0) > 0)
        ]
        _ai_next_due  = min((c["payment_due_date"] for c in _ai_unpaid), default=None)
        _ai_days_left = (_ai_next_due - _ai_today).days if _ai_next_due else None
        _ai_due_clr   = (
            "#ff4d6d" if _ai_days_left is not None and _ai_days_left <= 5 else
            "#ffb000" if _ai_days_left is not None and _ai_days_left <= 14 else
            "#00d68f"
        )

        # ── Summary metrics ─────────────────────────────────────────── #
        _ai_m1, _ai_m2, _ai_m3, _ai_m4 = st.columns(4)
        with _ai_m1:
            st.metric("💳 Cards", str(len(_ai_cc)))
        with _ai_m2:
            st.metric("📅 Next Due", _ai_next_due.strftime("%b %d") if _ai_next_due else "All paid")
        with _ai_m3:
            st.metric("⚡ Min Total", _fmt(_ai_total_min))
        with _ai_m4:
            st.metric("💰 Full Pay Total", _fmt(_ai_total_bal))

        st.markdown("---")

        # ── Per-card action rows ─────────────────────────────────────── #
        for _ai_c in _ai_cc:
            _ai_bank    = _ai_c["bank"]
            _ai_icon, _ai_name = _BANK_ICONS.get(_ai_bank, ("💳", _ai_bank.replace("_", " ").title()))
            _ai_bal     = _ai_c["statement_balance"]
            _ai_min     = _ai_c["min_payment"]
            _ai_cl      = _ai_c["credit_limit"]
            _ai_due     = _ai_c["payment_due_date"]
            _ai_avail   = _ai_c["available_credit"]
            _ai_stmt_mo = _ai_c["statement_month"] or ""

            # ── Urgency / due date text ────────────────────────────── #
            _nothing_owed = (_ai_bal is None or _ai_bal == 0) and (_ai_min is None or _ai_min == 0)
            if _nothing_owed:
                _ai_due_text = "Paid ✓"
                _ai_due_c    = "#00d68f"
                _ai_days_str = ""
            elif _ai_due:
                _ai_days = (_ai_due - _ai_today).days
                if _ai_days < 0:
                    _ai_due_text = f"Overdue by {abs(_ai_days)}d"
                    _ai_due_c    = "#ff4d6d"
                    _ai_days_str = f"{_ai_due.strftime('%b %d, %Y')}"
                elif _ai_days == 0:
                    _ai_due_text = "Due TODAY"
                    _ai_due_c    = "#ff4d6d"
                    _ai_days_str = "Pay now!"
                elif _ai_days <= 5:
                    _ai_due_text = f"Due in {_ai_days}d"
                    _ai_due_c    = "#ff4d6d"
                    _ai_days_str = _ai_due.strftime("%b %d, %Y")
                elif _ai_days <= 14:
                    _ai_due_text = f"Due in {_ai_days}d"
                    _ai_due_c    = "#ffb000"
                    _ai_days_str = _ai_due.strftime("%b %d, %Y")
                else:
                    _ai_due_text = _ai_due.strftime("%b %d")
                    _ai_due_c    = "#00d68f"
                    _ai_days_str = _ai_due.strftime("%b %d, %Y")
            else:
                _ai_due_text = "Due date unknown"
                _ai_due_c    = _t.get("t35", "#888")
                _ai_days_str = ""

            # ── Utilization bar ────────────────────────────────────── #
            if _ai_cl and _ai_cl > 0 and _ai_bal is not None:
                _ai_util  = min(_ai_bal / _ai_cl * 100, 100)
                _ai_bar_c = "#00d68f" if _ai_util < 30 else "#ffb000" if _ai_util < 70 else "#ff4d6d"
                _ai_util_lbl = f"{_ai_util:.0f}%"
                _ai_bar_html = (
                    f"<div style='background:{_t['t06']};border-radius:6px;height:6px;"
                    f"overflow:hidden;margin:10px 0 2px'>"
                    f"<div style='background:{_ai_bar_c};height:100%;width:{_ai_util:.1f}%;"
                    f"border-radius:6px;transition:width .4s'></div></div>"
                )
            else:
                _ai_util     = None
                _ai_bar_c    = _t.get("ac25", "#7c6aff")
                _ai_util_lbl = "—"
                _ai_bar_html = ""

            _ai_bal_str   = _fmt(_ai_bal)   if _ai_bal  is not None else "—"
            _ai_min_str   = _fmt(_ai_min)   if _ai_min  is not None else "—"
            _ai_cl_str    = f"{_sym}{_ai_cl:,.0f}" if _ai_cl else "—"
            _ai_avail_str = _fmt(_ai_avail) if _ai_avail is not None else "—"

            # savings if paying full balance vs min
            if _ai_bal is not None and _ai_min is not None and _ai_bal > 0 and _ai_min < _ai_bal:
                _ai_save_html = (
                    f"<span style='color:#00d68f;font-size:0.7rem'>"
                    f"Save {_fmt(_ai_bal - _ai_min)} in interest by paying in full</span>"
                )
            else:
                _ai_save_html = ""

            st.markdown(
                f"""
                <div style="background:{_t['t025']};border:1px solid {_ai_due_c}44;
                            border-radius:16px;padding:20px 24px;margin-bottom:12px">
                  <!-- Header row -->
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:4px">
                    <div style="display:flex;align-items:center;gap:10px">
                      <span style="font-size:1.5rem">{_ai_icon}</span>
                      <div>
                        <div style="font-weight:700;color:{_t['t']};font-size:1rem">{_ai_name}</div>
                        <div style="font-size:0.72rem;color:{_t['t35']};margin-top:2px">
                          {_ai_stmt_mo} statement &nbsp;·&nbsp; Limit: {_ai_cl_str}
                        </div>
                      </div>
                    </div>
                    <div style="text-align:right">
                      <div style="background:{_ai_due_c}22;color:{_ai_due_c};border:1px solid {_ai_due_c}55;
                                  border-radius:999px;padding:5px 14px;font-size:0.73rem;
                                  font-weight:700;display:inline-block">
                        {_ai_due_text}
                      </div>
                      {f'<div style="font-size:0.7rem;color:{_t["t35"]};margin-top:4px;text-align:right">{_ai_days_str}</div>' if _ai_days_str else ''}
                    </div>
                  </div>
                  {_ai_bar_html}
                  <!-- Payment amounts row -->
                  <div style="display:flex;gap:0;margin-top:14px;border-top:1px solid {_t['t06']};padding-top:14px">
                    <div style="flex:1;text-align:center;border-right:1px solid {_t['t06']}">
                      <div style="font-size:0.65rem;color:{_t['t35']};letter-spacing:0.12em;
                                   text-transform:uppercase;margin-bottom:5px">Minimum Due</div>
                      <div style="font-size:1.25rem;font-weight:800;color:#ffb000;
                                   font-feature-settings:'tnum'">{_ai_min_str}</div>
                    </div>
                    <div style="flex:1;text-align:center;border-right:1px solid {_t['t06']}">
                      <div style="font-size:0.65rem;color:{_t['t35']};letter-spacing:0.12em;
                                   text-transform:uppercase;margin-bottom:5px">Full Balance</div>
                      <div style="font-size:1.25rem;font-weight:800;color:{_t['t']};
                                   font-feature-settings:'tnum'">{_ai_bal_str}</div>
                    </div>
                    <div style="flex:1;text-align:center">
                      <div style="font-size:0.65rem;color:{_t['t35']};letter-spacing:0.12em;
                                   text-transform:uppercase;margin-bottom:5px">Available Credit</div>
                      <div style="font-size:1.25rem;font-weight:800;color:#00d68f;
                                   font-feature-settings:'tnum'">{_ai_avail_str}</div>
                    </div>
                  </div>
                  {f'<div style="margin-top:10px;padding-top:8px;border-top:1px solid {_t["t06"]};text-align:center">{_ai_save_html}</div>' if _ai_save_html else ''}
                </div>
                """,
                unsafe_allow_html=True,
            )

        # ── Payment calendar summary ─────────────────────────────────── #
        _ai_with_dates = [c for c in _ai_cc if c["payment_due_date"] and not (
            (c["statement_balance"] or 0) == 0 and (c["min_payment"] or 0) == 0
        )]
        if len(_ai_with_dates) > 1:
            st.markdown("#### 📅 Payment Schedule")
            for _ai_c in sorted(_ai_with_dates, key=lambda x: x["payment_due_date"]):
                _ai_icon2, _ai_name2 = _BANK_ICONS.get(_ai_c["bank"], ("💳", _ai_c["bank"].replace("_", " ").title()))
                _ai_d = _ai_c["payment_due_date"]
                _ai_days2 = (_ai_d - _ai_today).days
                _ai_clr2  = "#ff4d6d" if _ai_days2 <= 5 else "#ffb000" if _ai_days2 <= 14 else "#00d68f"
                _ai_bal2  = _fmt(_ai_c["statement_balance"]) if _ai_c["statement_balance"] else "—"
                _ai_min2  = _fmt(_ai_c["min_payment"]) if _ai_c["min_payment"] else "—"
                st.markdown(
                    f"<div style='display:flex;align-items:center;gap:12px;padding:8px 12px;"
                    f"margin-bottom:6px;background:{_t['t025']};border-radius:10px;"
                    f"border-left:3px solid {_ai_clr2}'>"
                    f"<span style='font-size:1.1rem'>{_ai_icon2}</span>"
                    f"<span style='flex:1;font-weight:600;color:{_t['t']}'>{_ai_name2}</span>"
                    f"<span style='color:{_ai_clr2};font-weight:700;min-width:90px'>"
                    f"{_ai_d.strftime('%b %d, %Y')}</span>"
                    f"<span style='color:{_t['t35']};font-size:0.8rem;min-width:60px'>Min: {_ai_min2}</span>"
                    f"<span style='color:{_t['t']};font-weight:700;min-width:80px'>Full: {_ai_bal2}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )


# ------------------------------------------------------------------ #
#  FOOTER                                                              #
# ------------------------------------------------------------------ #
st.markdown("---")
st.caption(
    "SpendTrail · Medallion Architecture (Bronze → Silver → Gold) · "
    "Azure Blob Storage + Streamlit · All sensitive data is masked"
)
