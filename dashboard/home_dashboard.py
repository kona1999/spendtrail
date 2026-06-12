"""
SpendTrail — Post-login home dashboard.
Welcome screen + 3 inline panels: Add Bank Statement, Create Goals, Spending Tracker.
"""

import os
import sys
import tempfile
import textwrap
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from pipeline.orchestrator import (
    delete_statement,
    find_duplicate,
    load_manifest,
    rebuild_gold,
    run_pipeline,
    sync_manifest_with_silver,
)
from database.connection import get_conn
from database.repos import transaction_repo, card_repo
from pipeline.manual_transactions import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    PAYMENT_MODES,
    add_transaction,
    delete_transaction,
    get_manual_income,
    load_manual,
)
from pipeline.analytics import (
    detect_recurring_expenses,
    detect_spending_anomalies,
    compute_weekly_digest,
    compute_home_nudges,
    upcoming_recurring_this_month,
)
from pipeline.alerts import get_budget_alerts
from pipeline.health_score import compute_health_score
from home_ui import _tv
from goals_manager import (
    ALL_CATEGORIES,
    TIMEFRAME_OPTIONS,
    SAVINGS_TARGET_TIMEFRAMES,
    compute_goal_progress,
    compute_savings_progress,
    create_goal,
    create_savings_target,
    delete_goal,
    load_goals,
)


CATEGORY_COLORS = {
    "Food":           "#b87c7c",
    "Travel":         "#6fa8a8",
    "Shopping":       "#6b8fb5",
    "Entertainment":  "#8ab594",
    "Health":         "#b5ad6b",
    "Utilities":      "#a08ab5",
    "Finance":        "#6ba89e",
    "Refund/Credit":  "#85b07a",
    "Misc":           "#8a8a8a",
}

STATUS_COLOR = {
    "On Track":    "#2ecc71",
    "Near Limit":  "#f39c12",
    "Over Budget": "#e74c3c",
    "Goal Met":    "#2ecc71",
    "Near Goal":   "#00d4ff",
    "In Progress": "#7c6aff",
}


# (key, title, subtitle)  — single accent colour throughout
_CARD_DEFS = [
    ("upload",  "Add Statement",    "Import any bank PDF"),
    ("manual",  "Manual Entry",     "Log cash transactions"),
    ("goals",   "Create Goals",     "Set spending limits"),
    ("tracker", "Spending Tracker", "Track every rupee"),
]

# ------------------------------------------------------------------ #
#  CSS  (theme-aware, generated at render time)                        #
# ------------------------------------------------------------------ #
def _home_css() -> str:
    t = _tv()
    return f"""
<style>
.stApp {{ background: {t['bg']}; }}
#MainMenu, footer, header {{ visibility: hidden; }}
.stDeployButton {{ display: none !important; }}
.block-container {{ padding-top: 1.4rem !important; padding-bottom: 2rem !important; }}
hr {{ border-color: {t['t07']} !important; }}

.stButton > button {{
    border-radius: 12px !important; font-weight: 600 !important;
    font-size: 0.9rem !important; padding: 10px 18px !important;
    transition: all 0.22s ease !important;
}}
.stButton > button[kind="primary"] {{
    background: linear-gradient(135deg, #7c6aff 0%, #5a4bcc 100%) !important;
    color: #fff !important; border: none !important;
    box-shadow: 0 4px 18px rgba(124,106,255,0.35) !important;
}}
.stButton > button[kind="primary"]:hover {{
    background: linear-gradient(135deg, #8f7dff 0%, #6a5bdc 100%) !important;
    box-shadow: 0 6px 24px rgba(124,106,255,0.5) !important;
    transform: translateY(-1px) !important;
}}
.stButton > button[kind="secondary"] {{
    background: {t['ac07']} !important; color: {t['lp3']} !important;
    border: 1px solid rgba(124,106,255,0.35) !important;
}}
.stButton > button[kind="secondary"]:hover {{
    background: rgba(124,106,255,0.15) !important;
    border-color: rgba(124,106,255,0.65) !important; color: {t['t']} !important;
}}

.stTextInput > div > div,
.stTextInput > div > div > div,
[data-baseweb="base-input"] {{
    background: {t['input_bg']} !important;
    border-radius: 10px !important;
}}
.stTextInput > div > div > input,
.stTextInput > div > div > div > input,
.stNumberInput > div > div > input,
.stNumberInput > div > div > div > input,
[data-baseweb="base-input"] input,
[data-baseweb="base-input"] textarea {{
    background: {t['input_bg']} !important;
    color: {t['t']} !important;
    -webkit-text-fill-color: {t['t']} !important;
    border: 1px solid {t['ac25']} !important;
    border-radius: 10px !important;
}}
[data-baseweb="base-input"] input::placeholder {{
    color: {t['t45']} !important;
    -webkit-text-fill-color: {t['t45']} !important;
    opacity: 1 !important;
}}
.stSelectbox > div > div,
[data-baseweb="select"] > div {{
    background: {t['input_bg']} !important;
    border: 1px solid {t['ac25']} !important;
    border-radius: 10px !important;
    color: {t['t']} !important;
}}
.stTextInput > label, .stSelectbox > label, .stNumberInput > label {{
    color: {t['lbl']} !important; font-size: 0.84rem !important;
}}

[data-testid="stMetric"] {{
    background: {t['t03']} !important; border: 1px solid {t['ac15']} !important;
    border-radius: 14px !important; padding: 18px 20px !important;
}}
[data-testid="stMetricValue"] {{ color: {t['t']} !important; }}
[data-testid="stMetricLabel"] {{ color: {t['t45']} !important; }}

.stSuccess > div, .stSuccess {{ background: rgba(0,200,100,0.1) !important; border-color: rgba(0,200,100,0.3) !important; color: {t['success_text']} !important; }}
.stError   > div, .stError   {{ background: rgba(255,80,80,0.1)  !important; border-color: rgba(255,80,80,0.3)  !important; color: {t['error_text']}   !important; }}
.stWarning > div, .stWarning {{ background: rgba(255,180,0,0.1)  !important; border-color: rgba(255,180,0,0.3)  !important; color: {t['warning_text']} !important; }}
.stInfo    > div, .stInfo    {{ background: {t['ac10']} !important; border-color: {t['ac30']} !important; color: {t['lp2']} !important; }}
.stInfo p, .stInfo span, .stInfo strong {{ color: {t['lp2']} !important; }}
[data-testid="stNotification"] p, [data-testid="stNotification"] span {{ color: inherit !important; }}

.streamlit-expanderHeader {{
    background: {t['t04']} !important; border-radius: 10px !important; color: {t['lp']} !important;
}}

[data-testid="stSidebar"] {{
    background: {t['sidebar']} !important;
    border-right: 1px solid {t['sidebar_brd']} !important;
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
        padding: 7px 12px !important; font-size: 0.8rem !important; white-space: nowrap !important;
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
    .spendtrail-greeting-title {{ font-size: 1.75rem !important; letter-spacing: -0.5px !important; }}
    .spendtrail-greeting-name  {{ font-size: 1.75rem !important; letter-spacing: -1px !important; }}
}}

@media screen and (max-width: 420px) {{
    .block-container {{ padding-left: 0.5rem !important; padding-right: 0.5rem !important; }}
    .spendtrail-greeting-title {{ font-size: 1.5rem !important; }}
    .spendtrail-greeting-name  {{ font-size: 1.5rem !important; }}
}}
</style>
"""


def _card_button_css() -> str:
    t = _tv()
    return f"""
<style>
[data-testid="stHorizontalBlock"]:has(.st-card-body) [data-testid="stColumn"] .element-container {{
    margin-bottom: 0 !important; padding-bottom: 0 !important;
}}
[data-testid="stHorizontalBlock"]:has(.st-card-body) [data-testid="stColumn"] [data-testid="stVerticalBlock"] {{
    gap: 0 !important;
}}
[data-testid="stHorizontalBlock"]:has(.st-card-body) [data-testid="stColumn"] .stButton > button {{
    width: 100% !important;
    border-radius: 0 0 18px 18px !important;
    border: 1px solid {t['t07']} !important;
    border-top: none !important;
    background: {t['t03']} !important;
    color: {t['t40']} !important;
    font-size: 0.72rem !important;
    font-weight: 600 !important;
    padding: 12px 0 !important;
    letter-spacing: 0.12em !important;
    text-transform: uppercase !important;
    transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease !important;
    box-shadow: none !important;
    min-height: unset !important;
}}
[data-testid="stHorizontalBlock"]:has(.st-card-body) [data-testid="stColumn"] .stButton > button:hover {{
    background: {t['ac10']} !important;
    color: {t['lp2']} !important;
    border-color: {t['ac25']} !important;
    transform: none !important;
}}
</style>
"""


# ------------------------------------------------------------------ #
#  HELPERS                                                             #
# ------------------------------------------------------------------ #
def _fmt(amount: float) -> str:
    sym = st.session_state.get("currency_symbol", "$")
    return f"{sym}{amount:,.2f}"


def _greeting() -> str:
    h = datetime.now().hour
    if h < 12:  return "Good morning"
    if h < 17:  return "Good afternoon"
    return "Good evening"


def _load_transactions() -> pd.DataFrame:
    uid = st.session_state.get("user", {}).get("id", "default")
    with get_conn(uid) as conn:
        return transaction_repo.get_all_transactions(conn)


def _load_monthly_summary() -> pd.DataFrame:
    uid = st.session_state.get("user", {}).get("id", "default")
    with get_conn(uid) as conn:
        return transaction_repo.get_monthly_summary(conn)


def _compute_month_status() -> dict | None:
    """
    Hero-card stats. Anchors on the **most recent month with data** so that
    a user whose latest upload is Nov 2025 doesn't see a useless "$0 in May"
    just because the calendar advanced past their latest statement.

    The reference month is:
      - the current calendar month if it has spending data
      - otherwise, the most recent prior month that does

    Compares the reference month's spend to the 3 months that precede it.

    Returns a dict including:
      month_ym     — the YYYY-MM the card is anchored on
      is_latest    — True when reference == current calendar month;
                     False means we fell back to a closed month
      current      — spend for that month
      avg          — 3-month-prior average (None if not enough history)
      delta_pct    — % delta vs avg
      status / color / icon — pill style
    """
    uid = st.session_state.get("user", {}).get("id", "default")
    with get_conn(uid) as conn:
        mt = transaction_repo.get_monthly_totals(conn)
    if mt.empty or "debit" not in mt.columns or "year_month" not in mt.columns:
        return None
    mt = mt.sort_values("year_month")

    today_ym = datetime.now().strftime("%Y-%m")
    today_row = mt[mt["year_month"] == today_ym]

    if not today_row.empty and float(today_row["debit"].iloc[0]) > 0:
        # Real data for the current calendar month — anchor here
        ref_ym    = today_ym
        is_latest = True
        current   = float(today_row["debit"].iloc[0])
    else:
        # Fall back to the latest month that actually has debits
        mt_with_data = mt[mt["debit"] > 0]
        if mt_with_data.empty:
            return None
        latest      = mt_with_data.tail(1)
        ref_ym      = latest["year_month"].iloc[0]
        is_latest   = False
        current     = float(latest["debit"].iloc[0])

    prior = mt[mt["year_month"] < ref_ym].tail(3)
    if prior.empty:
        return {
            "current": current, "avg": None, "delta_abs": 0.0, "delta_pct": 0.0,
            "status": "Building History", "color": "#7c6aff", "icon": "○",
            "month_ym": ref_ym, "is_latest": is_latest,
        }

    avg       = float(prior["debit"].mean())
    delta_abs = current - avg
    delta_pct = (delta_abs / avg * 100) if avg > 0 else 0.0

    if   delta_pct >  25: status, color, icon = "Above Average", "#ff4d6d", "▲"
    elif delta_pct >  10: status, color, icon = "Trending High", "#ffb000", "▲"
    elif delta_pct < -10: status, color, icon = "Below Average", "#00d68f", "▼"
    else:                 status, color, icon = "On Track",      "#00d68f", "●"

    return {
        "current": current, "avg": avg, "delta_abs": delta_abs,
        "delta_pct": delta_pct, "status": status, "color": color, "icon": icon,
        "month_ym": ref_ym, "is_latest": is_latest,
    }


def _back_btn():
    if st.button("← Home", type="secondary", key="btn_back_home"):
        st.session_state.active_panel = None
        st.rerun()


def _panel_header(title: str, subtitle: str = ""):
    t = _tv()
    back_col, title_col = st.columns([1, 7])
    with back_col:
        _back_btn()
    with title_col:
        st.markdown(
            f"<h2 style='margin:0 0 2px;font-size:1.6rem;font-weight:800;color:{t['t']}'>{title}</h2>"
            + (f"<p style='color:{t['t40']};margin:0;font-size:0.9rem'>{subtitle}</p>"
               if subtitle else ""),
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='margin:14px 0 24px'>", unsafe_allow_html=True)


# ------------------------------------------------------------------ #
#  SIDEBAR                                                             #
# ------------------------------------------------------------------ #
def _render_sidebar():
    from home_ui import _toggle_theme
    t = _tv()
    with st.sidebar:
        user  = st.session_state.get("user", {})
        first = user.get("first_name", "")
        last  = user.get("last_name", "")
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
                <div style="font-size:0.9rem;font-weight:600;color:{t['t']}">{first} {last}</div>
                <div style="font-size:0.75rem;color:{t['t40']}">{user.get("email","")}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        sb1, sb2 = st.columns([3, 1])
        with sb1:
            if st.button("Sign Out", type="secondary", use_container_width=True, key="home_signout"):
                from sessions import delete_session as _delete_session
                _delete_session(st.session_state.get("_session_token", ""))
                for k in ["logged_in", "user", "auth_page", "active_panel",
                          "currency_symbol", "currency_code", "_session_token"]:
                    st.session_state.pop(k, None)
                st.query_params.clear()
                st.rerun()
        with sb2:
            if st.button(t["toggle_icon"], key="sidebar_theme", type="secondary",
                         use_container_width=True, help="Toggle light / dark mode"):
                _toggle_theme()

        st.markdown("---")
        st.markdown(
            "<div style='display:flex;align-items:center;gap:8px;margin-bottom:4px'>"
            "<svg width='20' height='20' viewBox='0 0 38 38' fill='none'>"
            "<path d='M5 32 L14 21 L20 26 L31 12' stroke='url(#gs2)' stroke-width='3' stroke-linecap='round'/>"
            "<circle cx='31' cy='12' r='4' fill='#00d4ff'/>"
            "<defs><linearGradient id='gs2' x1='5' y1='32' x2='31' y2='12'>"
            "<stop offset='0%' stop-color='#7c6aff'/><stop offset='100%' stop-color='#00d4ff'/>"
            "</linearGradient></defs></svg>"
            "<span style='font-size:1rem;font-weight:800;background:linear-gradient(90deg,#7c6aff,#00d4ff);"
            "-webkit-background-clip:text;-webkit-text-fill-color:transparent'>SpendTrail</span></div>",
            unsafe_allow_html=True,
        )
        if st.button("⌂  Home", type="secondary", use_container_width=True, key="sidebar_home_btn"):
            st.session_state.active_panel = None
            st.rerun()

        # Know More — same guide as the analytics sidebar, shown here so
        # users learn what each tab does BEFORE entering analytics.
        st.markdown("---")
        from home_ui import render_know_more_expander as _render_know_more
        _render_know_more(expanded=False, key_suffix="home")

        st.markdown("---")
        st.caption("🔒 All data processed locally. Nothing is shared.")


# ------------------------------------------------------------------ #
#  HOME — fintech dashboard (Robinhood / Cash App / AMEX inspired)    #
# ------------------------------------------------------------------ #
_CAT_ICON = {
    "Food":          "🍔", "Travel":        "✈️", "Shopping":     "🛍️",
    "Entertainment": "🎬", "Health":        "💊", "Utilities":    "💡",
    "Finance":       "💰", "Refund/Credit": "↩️", "Misc":         "•",
}


def _toolbar_css() -> str:
    t = _tv()
    return f"""
<style>
.st-toolbar [data-testid="stColumn"] .stButton {{
    margin-top: 18px !important;
}}
.st-toolbar [data-testid="stColumn"] .stButton > button {{
    background: {t['t03']} !important;
    border: 1px solid {t['ac15']} !important;
    color: {t['t']} !important;
    font-size: 1.1rem !important;
    padding: 10px 0 !important;
    border-radius: 12px !important;
    min-height: 46px !important;
    transition: all 0.18s ease !important;
}}
.st-toolbar [data-testid="stColumn"] .stButton > button:hover {{
    background: {t['ac10']} !important;
    border-color: rgba(124,106,255,0.55) !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 4px 16px rgba(124,106,255,0.18) !important;
}}
</style>
"""


def _render_toolbar(t: dict):
    """Date + greeting on left, action icon buttons on right."""
    st.markdown(_toolbar_css(), unsafe_allow_html=True)
    user  = st.session_state.get("user", {})
    first = user.get("first_name", "there")

    st.markdown("<div class='st-toolbar'>", unsafe_allow_html=True)
    L, _, b1, b2, b3, b4, b5, b6, b7 = st.columns([7, 0.4, 1, 1, 1, 1, 1, 1, 1])
    with L:
        st.markdown(
            f"""
            <div style="padding:6px 0 4px">
              <div style="font-size:0.65rem;letter-spacing:0.18em;text-transform:uppercase;
                          color:{t['t24']};margin-bottom:6px">
                {datetime.now().strftime('%A, %d %B %Y')}
              </div>
              <div style="font-size:1.55rem;font-weight:800;color:{t['t']};
                          line-height:1.1;letter-spacing:-0.5px">
                {_greeting()}, {first}.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with b1:
        if st.button("", icon=":material/upload_file:", key="tb_upload",
                     help="Upload bank statement",
                     use_container_width=True):
            st.session_state.active_panel = "upload"; st.rerun()
    with b2:
        if st.button("", icon=":material/edit:", key="tb_manual",
                     help="Add manual transaction",
                     use_container_width=True):
            st.session_state.active_panel = "manual"; st.rerun()
    with b3:
        if st.button("", icon=":material/flag:", key="tb_goals",
                     help="Goals & savings",
                     use_container_width=True):
            st.session_state.active_panel = "goals"; st.rerun()
    with b4:
        if st.button("", icon=":material/account_balance:", key="tb_accounts",
                     help="Accounts & balances",
                     use_container_width=True):
            st.session_state.active_panel = "accounts"; st.rerun()
    with b5:
        if st.button("", icon=":material/credit_card:", key="tb_debts",
                     help="Debts & EMIs",
                     use_container_width=True):
            st.session_state.active_panel = "debts"; st.rerun()
    with b6:
        if st.button("", icon=":material/autorenew:", key="tb_subscriptions",
                     help="Subscriptions & bills",
                     use_container_width=True):
            st.session_state.active_panel = "subscriptions"; st.rerun()
    with b7:
        if st.button("", icon=":material/download:", key="tb_export",
                     help="Export Excel / PDF",
                     use_container_width=True):
            st.session_state.active_panel = "export"; st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


def _decide_hero_cta(uid: str, status: dict, forecast: dict | None,
                     budgets: dict, nudges: list[dict]) -> dict | None:
    """
    Pick the single most useful action for the current state.

    Priority:
      1. Hot nudge (high severity)  → "Review [Category]"  → tracker
      2. No budget set anywhere     → "Set a monthly budget"→ goals
      3. Under-pace this month      → "Create a savings goal" → goals
      4. Default: no CTA
    """
    if nudges:
        top = next((n for n in nudges if n["severity"] == "high"), None)
        if top:
            # Best-effort: pull the category name out of the title
            label_cat = top["title"].split(" ", 1)[0]
            return {
                "label":  f"Review {label_cat}",
                "panel":  "tracker",
                "reason": "high-severity nudge in queue",
            }

    if not budgets:
        return {
            "label":  "Set a monthly budget",
            "panel":  "goals",
            "reason": "no budget anywhere",
        }

    if status and status.get("delta_abs", 0) < 0 and forecast:
        save = max(0.0, (status["avg"] or 0) - forecast["total"]["projected"])
        if save > 25:
            return {
                "label":  "Create a savings goal",
                "panel":  "goals",
                "reason": "under pace with money to spare",
            }

    return None


def _render_hero_status(t: dict, sym: str):
    """
    Hero "command center" card for the home page.

    Combines four pieces into one card:
      - Current month spend (the big number)
      - Dual progress bars: time-through-month vs spend-of-projected
      - Plain-English verdict ("spending 60% slower than your usual pace")
      - Single context-aware CTA button
    """
    status = _compute_month_status()
    if status is None:
        return

    today      = datetime.now()
    ref_ym     = status["month_ym"]
    ref_dt     = datetime.strptime(ref_ym, "%Y-%m")
    is_latest  = status["is_latest"]
    uid        = st.session_state.get("user", {}).get("id", "default")

    last_day = (today.replace(day=1) + pd.offsets.MonthEnd(1)).day
    days_left = max(0, last_day - today.day) if is_latest else 0
    time_pct = (today.day / last_day) * 100 if is_latest else 100

    # ── Fetch the supporting numbers we need for verdict + CTA ─────── #
    forecast = None
    budgets: dict = {}
    if is_latest:
        try:
            from pipeline.forecast import forecast_for_user
            forecast = forecast_for_user(uid)
        except Exception:
            forecast = None
    try:
        with get_conn(uid) as conn:
            from database.repos import budget_repo
            budgets = budget_repo.get_budgets(conn, uid) or {}
    except Exception:
        budgets = {}

    projected = (forecast or {}).get("total", {}).get("projected", 0.0)
    avg       = status.get("avg") or 0.0
    current   = status["current"]

    # Spend bar — % of the EXPECTED total for this month.
    # If we have a historical avg, that's the most honest "expected".
    # Else use the forecast. Else 100% (so the bar still draws).
    expected = avg if avg > 0 else projected if projected > 0 else max(current, 1.0)
    spend_pct = min(current / expected * 100, 100) if expected > 0 else 100

    # ── Verdict — one plain-English sentence ───────────────────────── #
    if not is_latest:
        verdict_text = (
            f"Showing your last closed month. Upload your "
            f"{today.strftime('%B %Y')} statement for live tracking."
        )
    elif avg > 0 and projected > 0:
        save = avg - projected
        if abs(save) < avg * 0.05:
            verdict_text = (
                f"Tracking right around your usual — projected "
                f"<b style='color:{t['t']}'>{sym}{projected:,.0f}</b> by month-end."
            )
        elif save > 0:
            verdict_text = (
                f"On pace to finish around "
                f"<b style='color:{t['t']}'>{sym}{projected:,.0f}</b> — "
                f"<b style='color:#00d68f'>~{sym}{save:,.0f} below</b> "
                f"your usual month."
            )
        else:
            verdict_text = (
                f"On pace to finish around "
                f"<b style='color:{t['t']}'>{sym}{projected:,.0f}</b> — "
                f"<b style='color:#ff4d6d'>~{sym}{abs(save):,.0f} over</b> "
                f"your usual month."
            )
    elif projected > 0:
        verdict_text = (
            f"On pace to finish around "
            f"<b style='color:{t['t']}'>{sym}{projected:,.0f}</b> by month-end."
        )
    else:
        verdict_text = (
            "Add a few statements to see how this month compares to your usual."
        )

    # ── Card chrome ────────────────────────────────────────────────── #
    eyebrow = (f"{ref_dt.strftime('%B %Y')} · {days_left} day"
               f"{'s' if days_left != 1 else ''} left" if is_latest
               else f"Latest closed · {ref_dt.strftime('%B %Y')}")

    # Spend bar colour: green if comfortably under, amber if pace-ish, red if over expected
    if spend_pct < time_pct - 5:
        spend_color = "#00d68f"   # under pace = good
    elif spend_pct > time_pct + 10:
        spend_color = "#ff4d6d"   # over pace = bad
    else:
        spend_color = "#ffb000"   # on-ish pace

    card_html = f"""
<div style="position:relative;overflow:hidden;
                background:linear-gradient(135deg,{t['t03']} 0%,rgba(124,106,255,0.06) 100%);
                border:1px solid {t['ac20']};
                border-radius:22px;padding:26px 30px 24px;margin:18px 0 14px;
                box-shadow:0 10px 40px rgba(0,0,0,0.18)">
      <div style="position:absolute;top:-40px;right:-40px;width:260px;height:260px;
                  background:radial-gradient(circle,{status['color']}22 0%,transparent 70%);
                  pointer-events:none"></div>
      <div style="position:relative;z-index:1;display:grid;
                  grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);
                  gap:28px;align-items:center">
        <div>
          <div style="font-size:0.7rem;color:{t['t35']};letter-spacing:0.16em;
                      text-transform:uppercase;margin-bottom:10px">{eyebrow}</div>
          <div style="font-size:2.9rem;font-weight:900;color:{t['t']};
                      letter-spacing:-1.8px;line-height:1;
                      font-feature-settings:'tnum'">{sym}{current:,.2f}</div>
          <div style="font-size:0.75rem;color:{t['t45']};margin-top:8px">
            spent so far this month
          </div>
          <div style="display:inline-block;margin-top:14px;
                      background:{status['color']}22;color:{status['color']};
                      border:1px solid {status['color']}66;
                      border-radius:999px;padding:5px 12px;font-size:0.7rem;
                      font-weight:700;letter-spacing:0.08em">
            {status['icon']} {status['status'].upper()}
          </div>
        </div>
        <div>
          <div style="display:flex;justify-content:space-between;
                      font-size:0.7rem;color:{t['t35']};margin-bottom:5px">
            <span>Spent</span>
            <span style="font-variant-numeric:tabular-nums">
              {sym}{current:,.0f} of ~{sym}{expected:,.0f}
              &nbsp;·&nbsp; <b style='color:{spend_color}'>{spend_pct:.0f}%</b>
            </span>
          </div>
          <div style="background:{t['t06']};border-radius:8px;height:9px;
                      overflow:hidden;margin-bottom:14px">
            <div style="background:{spend_color};height:100%;
                        width:{spend_pct:.1f}%;border-radius:8px;
                        transition:width .5s"></div>
          </div>
          <div style="display:flex;justify-content:space-between;
                      font-size:0.7rem;color:{t['t35']};margin-bottom:5px">
            <span>Month progress</span>
            <span style="font-variant-numeric:tabular-nums">
              Day {today.day if is_latest else last_day} of {last_day}
              &nbsp;·&nbsp; <b style='color:{t['t']}'>{time_pct:.0f}%</b>
            </span>
          </div>
          <div style="background:{t['t06']};border-radius:8px;height:9px;
                      overflow:hidden;margin-bottom:18px">
            <div style="background:linear-gradient(90deg,#7c6aff,#00d4ff);
                        height:100%;width:{time_pct:.1f}%;border-radius:8px"></div>
          </div>
          <div style="font-size:0.88rem;color:{t['t45']};line-height:1.5">
            {verdict_text}
          </div>
        </div>
      </div>
    </div>
    """
    # Strip leading whitespace from every line so Streamlit's CommonMark
    # parser doesn't interpret 4+ space indents as a code block.
    card_html = "\n".join(line.lstrip() for line in card_html.splitlines())
    st.markdown(card_html, unsafe_allow_html=True)

    # ── Context-aware single CTA below the card ────────────────────── #
    if not is_latest:
        return  # Card already tells them to upload — no CTA needed

    # Get nudges to inform CTA decision — same source as the nudges panel
    try:
        monthly = _load_monthly_summary()
        txns    = _load_transactions()
        alerts  = get_budget_alerts(uid, monthly_summary=monthly)
        nudges  = compute_home_nudges(
            monthly_summary=monthly, all_transactions=txns,
            budget_alerts=alerts, forecast=forecast, currency_symbol=sym,
        )
    except Exception:
        nudges = []

    cta = _decide_hero_cta(uid, status, forecast, budgets, nudges)
    if cta is None:
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        return

    _, btn, _ = st.columns([1, 2, 1])
    with btn:
        if st.button(cta["label"], type="primary",
                     use_container_width=True, key="hero_cta"):
            st.session_state.active_panel = cta["panel"]
            st.rerun()


def _render_kpi_row(t: dict, sym: str, uid: str, monthly: pd.DataFrame, txns: pd.DataFrame):
    """
    KPI tiles — adaptive layout:

      - If the user has tracked income:    Income · Expenses · Net · Savings rate
      - If the user has NOT tracked income: Expenses · A "Track your income" CTA card
                                            (because $0 income + 0% savings rate
                                             is just noise and confusing.)
    """
    total_spend  = float(monthly["total_spend"].sum())
    income_df    = get_manual_income(uid)
    total_income = float(income_df["amount"].sum()) if not income_df.empty else 0.0

    def _tile(label: str, value: str, color: str, sub: str) -> str:
        return (
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-radius:16px;padding:18px 20px;height:100%'>"
            f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:10px'>{label}</div>"
            f"<div style='font-size:1.45rem;font-weight:900;color:{color};"
            f"font-feature-settings:tnum;letter-spacing:-0.5px;line-height:1.05'>{value}</div>"
            f"<div style='font-size:0.72rem;color:{t['t35']};margin-top:4px'>{sub}</div>"
            f"</div>"
        )

    if total_income > 0:
        # ── Full 4-tile layout (income tracked) ──────────────────────── #
        net = total_income - total_spend
        sr  = (net / total_income * 100) if total_income > 0 else 0.0

        c1, c2, c3, c4 = st.columns(4, gap="small")
        with c1:
            st.markdown(_tile("Income (all)",  _fmt(total_income), "#00d68f",
                              "tracked manually"), unsafe_allow_html=True)
        with c2:
            st.markdown(_tile("Expenses (all)", _fmt(total_spend), t['t'],
                              f"{len(txns)} transactions"), unsafe_allow_html=True)
        with c3:
            net_clr  = "#00d68f" if net >= 0 else "#ff4d6d"
            net_sign = "+" if net >= 0 else "−"
            st.markdown(_tile("Net", f"{net_sign}{_fmt(abs(net))}", net_clr,
                              "surplus" if net >= 0 else "deficit"),
                        unsafe_allow_html=True)
        with c4:
            sr_clr = "#00d68f" if sr >= 20 else "#ffb000" if sr >= 0 else "#ff4d6d"
            sr_lbl = "healthy" if sr >= 20 else "watch this" if sr >= 0 else "negative"
            st.markdown(_tile("Savings rate", f"{sr:.1f}%", sr_clr, sr_lbl),
                        unsafe_allow_html=True)
        return

    # ── No income tracked: 2-tile layout + CTA ───────────────────────── #
    # Expenses tile + a friendlier "track your income" prompt instead of
    # the meaningless "$0 / 0% / negative" trio.
    c1, c2 = st.columns([1, 2], gap="small")
    with c1:
        st.markdown(_tile("Expenses (all)", _fmt(total_spend), t['t'],
                          f"{len(txns)} transactions"), unsafe_allow_html=True)
    with c2:
        st.markdown(
            f"<div style='background:linear-gradient(135deg,"
            f"rgba(124,106,255,0.10) 0%, rgba(0,212,255,0.05) 100%);"
            f"border:1px solid {t['ac20']};border-radius:16px;padding:18px 22px;"
            f"height:100%;display:flex;align-items:center;justify-content:space-between;"
            f"gap:14px'>"
            f"<div>"
            f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:6px'>Unlock more insight</div>"
            f"<div style='font-size:0.95rem;font-weight:700;color:{t['t']};"
            f"line-height:1.3;margin-bottom:4px'>Track your income</div>"
            f"<div style='font-size:0.78rem;color:{t['t45']};line-height:1.4'>"
            f"Add your paychecks to see <b>net cash flow</b>, "
            f"<b>savings rate</b> and <b>50/30/20 health</b>."
            f"</div></div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        # Real Streamlit button below the card — clicking jumps to the
        # manual entry panel where income can be added.
        if st.button("➕  Add Income Entry", key="kpi_track_income",
                     type="primary", use_container_width=True):
            st.session_state.active_panel = "manual"
            st.rerun()


def _render_hero_charts(t: dict, sym: str, monthly: pd.DataFrame, txns: pd.DataFrame | None = None):
    """Two-up: spend trend (last 6 mo) + top categories donut."""
    st.markdown("<div style='height:22px'></div>", unsafe_allow_html=True)
    ch_l, ch_r = st.columns([1.45, 1], gap="medium")

    with ch_l:
        st.markdown(
            f"<div style='font-size:0.7rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin:0 0 10px 4px'>Spend trend · last 6 months</div>",
            unsafe_allow_html=True,
        )
        uid = st.session_state.get("user", {}).get("id", "default")
        with get_conn(uid) as conn:
            mt = transaction_repo.get_monthly_totals(conn)
        if not mt.empty and "debit" in mt.columns:
                mt = mt.sort_values("year_month").tail(6)
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=mt["year_month"], y=mt["debit"],
                    mode="lines+markers",
                    line=dict(color="#7c6aff", width=3, shape="spline"),
                    marker=dict(size=9, color="#7c6aff",
                                line=dict(width=2, color=t['bg'])),
                    fill="tozeroy", fillcolor="rgba(124,106,255,0.14)",
                    hovertemplate=f"<b>%{{x}}</b><br>{sym}%{{y:,.2f}}<extra></extra>",
                ))
                fig.update_layout(
                    margin=dict(t=10, b=10, l=0, r=10), height=240,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    font=dict(color=t['t45'], size=11),
                    xaxis=dict(showgrid=False, color=t['t45']),
                    yaxis=dict(showgrid=True, gridcolor=t['t07'],
                               color=t['t45'], tickprefix=sym),
                    showlegend=False,
                )
                st.plotly_chart(fig, use_container_width=True, key="home_trend")

    with ch_r:
        st.markdown(
            f"<div style='font-size:0.7rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin:0 0 10px 4px'>Top categories</div>",
            unsafe_allow_html=True,
        )
        cat_agg = (
            monthly.groupby("category")["total_spend"]
            .sum().reset_index()
            .sort_values("total_spend", ascending=False).head(6)
        ) if not monthly.empty else pd.DataFrame()
        if not cat_agg.empty:
            fig = go.Figure(data=[go.Pie(
                labels=cat_agg["category"], values=cat_agg["total_spend"],
                hole=0.66,
                marker=dict(
                    colors=[CATEGORY_COLORS.get(c, "#7c6aff") for c in cat_agg["category"]],
                    line=dict(color=t['bg'], width=2),
                ),
                textinfo="none", sort=False,
                hovertemplate=f"<b>%{{label}}</b><br>{sym}%{{value:,.0f}} (%{{percent}})<extra></extra>",
            )])
            top_cat = cat_agg.iloc[0]["category"]
            top_amt = float(cat_agg.iloc[0]["total_spend"])
            fig.add_annotation(
                text=(f"<span style='font-size:0.7rem;color:{t['t35']};"
                      f"letter-spacing:0.1em'>TOP</span><br>"
                      f"<b style='color:{t['t']};font-size:0.95rem'>{top_cat}</b><br>"
                      f"<span style='color:{t['t45']};font-size:0.78rem'>"
                      f"{sym}{top_amt:,.0f}</span>"),
                x=0.5, y=0.5, showarrow=False, font=dict(size=13),
            )
            fig.update_layout(
                margin=dict(t=10, b=10, l=10, r=10), height=240,
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                showlegend=True,
                legend=dict(orientation="v", x=1.0, y=0.5,
                            font=dict(color=t['t45'], size=10)),
            )
            st.plotly_chart(fig, use_container_width=True, key="home_donut")
        elif txns is not None and not txns.empty and "sub_category" in txns.columns:
            # Checking account: show movement breakdown instead
            _mv_agg = (
                txns.groupby("sub_category")["amount"]
                .sum().reset_index()
                .sort_values("amount", ascending=False).head(6)
                .rename(columns={"sub_category": "category", "amount": "total_spend"})
            )
            if not _mv_agg.empty:
                fig2 = go.Figure(data=[go.Pie(
                    labels=_mv_agg["category"], values=_mv_agg["total_spend"],
                    hole=0.66, textinfo="none", sort=False,
                    hovertemplate=f"<b>%{{label}}</b><br>{sym}%{{value:,.0f}} (%{{percent}})<extra></extra>",
                )])
                top_cat2 = _mv_agg.iloc[0]["category"]
                top_amt2 = float(_mv_agg.iloc[0]["total_spend"])
                fig2.add_annotation(
                    text=(f"<span style='font-size:0.65rem;color:{t['t35']}'>TOP FLOW</span><br>"
                          f"<b style='color:{t['t']};font-size:0.9rem'>{top_cat2}</b><br>"
                          f"<span style='color:{t['t45']};font-size:0.78rem'>{sym}{top_amt2:,.0f}</span>"),
                    x=0.5, y=0.5, showarrow=False, font=dict(size=12),
                )
                fig2.update_layout(
                    margin=dict(t=10, b=10, l=10, r=10), height=240,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    showlegend=True,
                    legend=dict(orientation="v", x=1.0, y=0.5,
                                font=dict(color=t['t45'], size=10)),
                )
                st.plotly_chart(fig2, use_container_width=True, key="home_donut_mv")


_BANK_DISPLAY = {
    # ── US Credit Cards ────────────────────────── #
    "amex":        ("💳", "American Express"),
    "discover":    ("💳", "Discover"),
    "capital_one": ("💳", "Capital One"),
    "bofa_cc":     ("💳", "Bank of America CC"),
    "chase":       ("💳", "Chase"),
    "citi":        ("💳", "Citi"),
    "zolve":       ("💳", "Zolve"),
    # ── US Checking / Savings ──────────────────── #
    "bofa":        ("🏦", "Bank of America"),
    # ── Indian Banks ───────────────────────────── #
    "hdfc":        ("🏦", "HDFC Bank"),
    "icici":       ("🏦", "ICICI Bank"),
    "sbi":         ("💳", "SBI Card"),
}


def _render_credit_card_hub(t: dict, sym: str, uid: str):
    """
    Credit Card Hub — replaces Recent Activity.
    Shows per-card utilization, balance, min payment, due date and available credit.
    User can set the credit limit inline when it wasn't parsed from the PDF.
    """
    from datetime import date as _date

    with get_conn(uid) as conn:
        cards = card_repo.get_card_accounts(conn, uid)

    if not cards:
        return   # No credit card data yet — don't render anything

    today = _date.today()

    # ── Summary header ──────────────────────────────────────────────── #
    total_balance  = sum(
        max(0.0, (c["statement_balance"] or 0) - (c.get("amount_paid") or 0))
        for c in cards
    )
    total_min      = sum(c["min_payment"]       or 0 for c in cards)
    # "Next due" only considers cards that actually have an outstanding balance —
    # a paid-off card's old due date should not dominate the header.
    unpaid_cards   = [
        c for c in cards
        if c["payment_due_date"] and
           ((c["statement_balance"] or 0) > 0 or (c["min_payment"] or 0) > 0)
    ]
    next_due       = min(
        (c["payment_due_date"] for c in unpaid_cards),
        default=None,
    )
    next_due_str   = next_due.strftime("%b %d") if next_due else "All paid ✓"
    days_left      = (next_due - today).days if next_due else None
    due_color      = "#ff4d6d" if days_left is not None and days_left <= 5 else \
                     "#ffb000" if days_left is not None and days_left <= 14 else "#00d68f"

    st.markdown(
        f"<div style='display:flex;justify-content:space-between;align-items:center;"
        f"margin:8px 4px 10px'>"
        f"<div style='font-size:0.7rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase'>💳 Credit Cards</div>"
        f"<div style='font-size:0.78rem;color:{t['t45']}'>"
        f"Total owed: <b style='color:{t['t']}'>{sym}{total_balance:,.2f}</b>"
        f"&nbsp;·&nbsp;"
        f"Min payments: <b style='color:{t['t']}'>{sym}{total_min:,.2f}</b>"
        f"&nbsp;·&nbsp;"
        f"Next due: <b style='color:{due_color}'>{next_due_str}</b>"
        f"</div></div>",
        unsafe_allow_html=True,
    )

    # ── Per-card cards ──────────────────────────────────────────────── #
    for card in cards:
        bank        = card["bank"]
        nick        = card["nickname"]
        icon, name  = _BANK_DISPLAY.get(bank, ("💳", bank.replace("_", " ").title()))
        display_name = nick if nick else name   # use nickname when set
        balance     = card["statement_balance"]
        cl          = card["credit_limit"]
        min_pmt     = card["min_payment"]
        due_dt      = card["payment_due_date"]
        avail       = card["available_credit"]
        stmt_mo     = card["statement_month"] or ""
        amount_paid = card.get("amount_paid", 0.0) or 0.0

        # Remaining balance after any recorded payments this cycle
        remaining   = max(0.0, (balance or 0.0) - amount_paid)

        # ── Utilization uses remaining balance ───────────────────────── #
        if cl and cl > 0 and balance is not None:
            util_pct  = min(remaining / cl * 100, 100)
            bar_color = "#00d68f" if util_pct < 30 else "#ffb000" if util_pct < 70 else "#ff4d6d"
            util_label = f"{util_pct:.0f}%"
        else:
            util_pct   = None
            bar_color  = t.get("ac25", "#7c6aff")
            util_label = "—"

        # ── Is there anything actually owed? ────────────────────────── #
        # Paid when remaining balance is zero — handles both "no balance" and
        # "balance fully covered by recorded payments".
        nothing_owed = remaining <= 0 and (min_pmt is None or min_pmt == 0 or amount_paid >= (min_pmt or 0))

        # ── Due-date pill ────────────────────────────────────────────── #
        if nothing_owed:
            due_text = "Paid ✓"
            due_c    = "#00d68f"
        elif due_dt:
            days = (due_dt - today).days
            if days < 0:
                due_text  = f"Overdue by {abs(days)}d"
                due_c     = "#ff4d6d"
            elif days == 0:
                due_text  = "Due TODAY"
                due_c     = "#ff4d6d"
            elif days <= 5:
                due_text  = f"Due in {days}d"
                due_c     = "#ff4d6d"
            elif days <= 14:
                due_text  = f"Due in {days}d"
                due_c     = "#ffb000"
            else:
                due_text  = due_dt.strftime("%b %d")
                due_c     = "#00d68f"
        else:
            due_text = "Due date unknown"
            due_c    = t.get("t35", "#888")

        # ── Render card shell ────────────────────────────────────────── #
        bar_html = ""
        if util_pct is not None:
            bar_html = (
                f"<div style='background:{t['t06']};border-radius:6px;height:8px;"
                f"overflow:hidden;margin:12px 0 4px'>"
                f"<div style='background:{bar_color};height:100%;"
                f"width:{util_pct:.1f}%;border-radius:6px;transition:width .4s'></div>"
                f"</div>"
            )

        limit_str = f"{sym}{cl:,.0f}" if cl else "—"
        rem_str   = f"{sym}{remaining:,.2f}"
        bal_str   = f"{sym}{balance:,.2f}" if balance is not None else "—"
        min_str   = f"{sym}{min_pmt:,.2f}" if min_pmt is not None else "—"
        avail_str = f"{sym}{avail:,.2f}"   if avail  is not None else "—"
        paid_str  = f"{sym}{amount_paid:,.2f}" if amount_paid > 0 else None

        # Show "Remaining" in the balance cell when a partial payment was recorded
        bal_label    = "Remaining" if amount_paid > 0 and balance is not None else "Statement Bal"
        bal_display  = rem_str if (amount_paid > 0 and balance is not None) else bal_str
        paid_hint_html = (
            f"<div style='font-size:0.65rem;color:#00d68f;margin-top:3px'>"
            f"paid {paid_str} ✓</div>"
        ) if paid_str else ""

        st.markdown(
            f"""
            <div style="background:{t['t025']};border:1px solid {t['ac15']};
                        border-radius:16px;padding:18px 22px;margin-bottom:4px">
              <div style="display:flex;justify-content:space-between;align-items:flex-start">
                <div style="display:flex;align-items:center;gap:10px">
                  <span style="font-size:1.4rem">{icon}</span>
                  <div>
                    <div style="font-weight:700;color:{t['t']};font-size:0.97rem">{display_name}</div>
                    <div style="font-size:0.73rem;color:{t['t35']};margin-top:2px">
                      {stmt_mo} statement &nbsp;·&nbsp; Limit: {limit_str}
                    </div>
                  </div>
                </div>
                <div style="background:{due_c}22;color:{due_c};border:1px solid {due_c}55;
                            border-radius:999px;padding:5px 12px;font-size:0.73rem;
                            font-weight:700;white-space:nowrap">
                  {due_text}
                </div>
              </div>
              {bar_html}
              <div style="display:flex;justify-content:space-between;
                          font-size:0.72rem;color:{t['t35']};margin-top:6px">
                <span>Utilization: <b style="color:{bar_color if util_pct is not None else t['t45']}">{util_label}</b></span>
                <span>Available: <b style="color:{t['t']}">{avail_str}</b></span>
              </div>
              <div style="display:flex;gap:0;margin-top:14px;
                          border-top:1px solid {t['t06']};padding-top:12px">
                <div style="flex:1;text-align:center">
                  <div style="font-size:0.67rem;color:{t['t35']};letter-spacing:0.1em;
                               text-transform:uppercase;margin-bottom:4px">{bal_label}</div>
                  <div style="font-size:1.05rem;font-weight:800;color:{t['t']};
                               font-feature-settings:tnum">{bal_display}</div>
                  {paid_hint_html}
                </div>
                <div style="width:1px;background:{t['t06']}"></div>
                <div style="flex:1;text-align:center">
                  <div style="font-size:0.67rem;color:{t['t35']};letter-spacing:0.1em;
                               text-transform:uppercase;margin-bottom:4px">Min Payment</div>
                  <div style="font-size:1.05rem;font-weight:800;color:#ffb000;
                               font-feature-settings:tnum">{min_str}</div>
                </div>
                <div style="width:1px;background:{t['t06']}"></div>
                <div style="flex:1;text-align:center">
                  <div style="font-size:0.67rem;color:{t['t35']};letter-spacing:0.1em;
                               text-transform:uppercase;margin-bottom:4px">Due Date</div>
                  <div style="font-size:1.05rem;font-weight:800;color:{due_c};
                               font-feature-settings:tnum">
                    {due_dt.strftime('%b %d, %Y') if due_dt else '—'}
                  </div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ── "Record Payment" expander ─────────────────────────────────── #
        if balance is not None and balance > 0:
            safe_key = f"{bank}_{(nick or '').replace(' ', '_')}"
            with st.expander(
                f"{'✅ Payment recorded' if amount_paid > 0 else '💸 Record a payment'} — {display_name}",
                expanded=False,
            ):
                if amount_paid > 0:
                    st.caption(
                        f"You've recorded **{sym}{amount_paid:,.2f}** paid toward this statement. "
                        f"Remaining: **{sym}{remaining:,.2f}**. Add another payment below."
                    )
                pmt_col1, pmt_col2, pmt_col3 = st.columns([2, 1, 1])
                with pmt_col1:
                    pay_amount = st.number_input(
                        "Amount paid",
                        min_value=0.01,
                        max_value=float(balance),
                        value=float(min(min_pmt or balance, balance)),
                        step=1.0,
                        format="%.2f",
                        key=f"pay_amt_{safe_key}",
                        label_visibility="collapsed",
                    )
                with pmt_col2:
                    if min_pmt and st.button(
                        f"Min {sym}{min_pmt:,.0f}",
                        key=f"pay_min_{safe_key}",
                        use_container_width=True,
                    ):
                        st.session_state[f"pay_amt_{safe_key}"] = float(min_pmt)
                        st.rerun()
                with pmt_col3:
                    if st.button(
                        f"Full {sym}{balance:,.0f}",
                        key=f"pay_full_{safe_key}",
                        use_container_width=True,
                    ):
                        st.session_state[f"pay_amt_{safe_key}"] = float(balance)
                        st.rerun()

                if st.button(
                    "Save Payment →", type="primary",
                    key=f"pay_save_{safe_key}",
                    use_container_width=True,
                ):
                    from database.connection import get_conn as _gc
                    with _gc(uid) as _conn:
                        card_repo.record_payment(_conn, uid, bank, pay_amount, nickname=nick)
                    from pipeline.manual_transactions import add_transaction as _add_txn
                    from datetime import datetime as _dt
                    _add_txn(
                        user_id=uid,
                        date=_dt.now(),
                        description=f"{display_name} credit card payment",
                        amount=pay_amount,
                        category="Transfer / Payment",
                        transaction_type="expense",
                        payment_mode="Bank Transfer",
                    )
                    st.success(f"Payment of {sym}{pay_amount:,.2f} recorded.")
                    st.rerun()

        # ── "Set credit limit" inline prompt when not yet known ──────── #
        if cl is None:
            with st.expander(f"⚙️ Set credit limit for {display_name}", expanded=False):
                st.caption(
                    "The credit limit wasn't found in the PDF. "
                    "Enter it once and SpendTrail will remember it."
                )
                lim_col, btn_col = st.columns([3, 1])
                with lim_col:
                    new_limit = st.number_input(
                        "Credit limit",
                        min_value=100.0, step=500.0, format="%.2f",
                        key=f"cl_input_{bank}",
                        label_visibility="collapsed",
                    )
                with btn_col:
                    if st.button("Save", key=f"cl_save_{bank}", type="primary",
                                 use_container_width=True):
                        with get_conn(uid) as conn:
                            card_repo.set_credit_limit(conn, uid, bank, new_limit, nickname=nick)
                        st.success(f"Credit limit saved: {sym}{new_limit:,.0f}")
                        st.rerun()


def _render_forecast_kpi(t: dict, sym: str, uid: str):
    """
    Month-end forecast strip (T018).

    Shows the blended pace+baseline projection for the current month
    alongside MTD and budget. Hidden on day 1 (no signal yet) and when
    the forecast lib raises (e.g. cold-start with no data).
    """
    if datetime.now().day < 2:
        return
    try:
        from pipeline.forecast import forecast_for_user
        fc = forecast_for_user(uid)
    except Exception:
        return

    total = fc["total"]
    if total["mtd"] <= 0 and total["projected"] <= 0:
        return

    _STATUS_COLOR = {
        "under":      "#00d68f",
        "pace":       "#ffb000",
        "over":       "#ff4d6d",
        "no_budget":  t["t"],
    }
    _CONFIDENCE_LABEL = {
        "low":    "Low confidence · early in the month",
        "medium": "Medium confidence",
        "high":   "High confidence · most of the month is in",
    }
    color = _STATUS_COLOR.get(total["status"], t["t"])
    confidence_text = _CONFIDENCE_LABEL.get(fc["confidence"], "")
    pct_of_budget = (total["projected"] / total["budget"] * 100) if total["budget"] > 0 else None

    # Status text
    if total["status"] == "no_budget":
        budget_text = "no budget set"
    elif total["status"] == "under":
        budget_text = f"on track · {pct_of_budget:.0f}% of {sym}{total['budget']:,.0f} budget"
    elif total["status"] == "pace":
        budget_text = (f"on pace · {pct_of_budget:.0f}% of {sym}{total['budget']:,.0f} budget "
                       f"({sym}{total['projected'] - total['budget']:,.0f} over)")
    else:  # over
        budget_text = (f"projected over · {pct_of_budget:.0f}% of {sym}{total['budget']:,.0f} budget "
                       f"({sym}{total['projected'] - total['budget']:,.0f} over)")

    st.markdown(
        f"<div style='background:{t['t025']};border:1px solid {color}55;"
        f"border-radius:14px;padding:14px 20px;margin:14px 0;"
        f"display:flex;align-items:center;justify-content:space-between;gap:16px'>"
        f"<div>"
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin-bottom:4px'>"
        f"Forecast · Day {fc['day_of_month']} of {fc['days_in_month']}</div>"
        f"<div style='font-size:1.1rem;color:{t['t']}'>"
        f"<span style='color:{t['t45']}'>{sym}{total['mtd']:,.0f} so far</span>"
        f" → <b style='color:{color};font-size:1.35rem'>"
        f"{sym}{total['projected']:,.0f}</b>"
        f" <span style='color:{t['t40']};font-size:0.85rem'>by month-end</span>"
        f"</div>"
        f"<div style='color:{t['t40']};font-size:0.78rem;margin-top:4px'>{budget_text}</div>"
        f"</div>"
        f"<div style='text-align:right'>"
        f"<span style='background:{color}22;color:{color};font-weight:600;"
        f"font-size:0.7rem;padding:5px 12px;border-radius:999px;"
        f"letter-spacing:0.08em;text-transform:uppercase'>"
        f"{fc['confidence']}</span>"
        f"<div style='color:{t['t35']};font-size:0.7rem;margin-top:6px;max-width:200px'>"
        f"{confidence_text}</div>"
        f"</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_budget_alerts(t: dict, uid: str):
    """
    Budget overspend alerts strip (T016) — categories at 80%+ or over budget.

    Live-computed from compute_budget_vs_actual. Dismissable per-session
    (no persistence: dismissals clear on next login or page reload from
    cold). The strip is hidden entirely when no alerts are active.
    """
    from pipeline.alerts import get_budget_alerts

    sym = st.session_state.get("currency_symbol", "$")
    try:
        alerts = get_budget_alerts(uid, monthly_summary=_load_monthly_summary())
    except Exception:
        return  # Never let the dashboard fail because of an alert lookup

    dismissed = set(st.session_state.get("_dismissed_budget_alerts", set()))
    visible = [a for a in alerts if a["category"] not in dismissed]
    if not visible:
        return

    _SEV_COLOR = {"over": "#ff4d6d", "near": "#ffb000"}
    _SEV_LABEL = {"over": "OVER", "near": "NEAR"}

    header = (
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin-bottom:8px;display:flex;"
        f"justify-content:space-between;align-items:center'>"
        f"<span>Budget alerts · this month</span>"
        f"<span style='color:{t['t40']};font-size:0.66rem;text-transform:none;"
        f"letter-spacing:0'>{len(visible)} active</span>"
        f"</div>"
    )
    st.markdown(f"<div style='margin:0 0 6px'>{header}</div>", unsafe_allow_html=True)

    # One row per alert: chip + dismiss button
    for a in visible:
        color = _SEV_COLOR[a["severity"]]
        chip_col, dismiss_col = st.columns([14, 1])
        with chip_col:
            st.markdown(
                f"<div style='background:{color}18;border:1px solid {color}55;"
                f"border-radius:10px;padding:8px 14px;font-size:0.84rem;"
                f"color:{t['t']};margin-bottom:6px;display:flex;"
                f"align-items:center;gap:10px'>"
                f"<span style='background:{color};color:#fff;font-weight:700;"
                f"font-size:0.62rem;letter-spacing:0.1em;padding:3px 8px;"
                f"border-radius:6px'>{_SEV_LABEL[a['severity']]}</span>"
                f"<b style='color:{color}'>{a['category']}</b>"
                f"<span style='color:{t['t45']}'>"
                f"{sym}{a['actual']:,.2f} of {sym}{a['budget']:,.2f} "
                f"({a['pct_used']:.0f}%)</span>"
                f"</div>",
                unsafe_allow_html=True,
            )
        with dismiss_col:
            if st.button("✕", key=f"dismiss_alert_{a['category']}",
                         help="Dismiss for this session", use_container_width=True):
                dismissed.add(a["category"])
                st.session_state["_dismissed_budget_alerts"] = dismissed
                st.rerun()

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)


def _render_alerts_strip(t: dict):
    """
    Slim row of anomaly chips (only if any).

    GATE: anomaly detection needs at least **3 months** of history to be
    trustworthy. With 1–2 months, every category looks like a huge outlier
    just because there's nothing to compare against — surfacing those chips
    would be noise dressed up as signal, so we suppress the whole strip.
    """
    monthly = _load_monthly_summary()
    n_months = (
        monthly["year_month"].nunique()
        if not monthly.empty and "year_month" in monthly.columns
        else 0
    )
    if n_months < 3:
        return  # Not enough history for reliable anomaly detection

    anomalies = detect_spending_anomalies(monthly)
    if not anomalies:
        return
    _SEV = {"high": "#ff4d6d", "medium": "#ffb000", "low": "#ffd166"}
    chips = "".join(
        f"<span style='background:{_SEV[a['severity']]}22;color:{_SEV[a['severity']]};"
        f"border:1px solid {_SEV[a['severity']]}55;border-radius:999px;"
        f"padding:5px 12px;font-size:0.76rem;font-weight:600;white-space:nowrap'>"
        f"⚠ {a['category']} +{a['pct_over']:.0f}%</span>"
        for a in anomalies[:5]
    )
    st.markdown(
        f"<div style='margin:0 0 18px'>"
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin-bottom:8px'>Category alerts this month</div>"
        f"<div style='display:flex;flex-wrap:wrap;gap:6px'>{chips}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_net_worth_snapshot(t: dict, sym: str, snapshot: dict):
    """
    T022 — Net worth snapshot.

    Renders as the top of the Accounts panel: big net-worth number, a
    horizontal proportion bar (assets vs liabilities), and side-by-side
    breakdown lists.
    """
    nw    = snapshot["net_worth"]
    a_tot = snapshot["assets_total"]
    l_tot = snapshot["liabilities_total"]
    assets = snapshot["assets"]
    liabs  = snapshot["liabilities"]

    if not snapshot["has_data"]:
        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-radius:18px;padding:30px 32px;margin-bottom:18px'>"
            f"<div style='font-size:0.7rem;letter-spacing:0.18em;text-transform:uppercase;"
            f"color:{t['t40']};margin-bottom:8px'>Net Worth</div>"
            f"<div style='font-size:2.2rem;font-weight:800;color:{t['t']};line-height:1'>"
            f"{sym}0.00</div>"
            f"<div style='color:{t['t40']};font-size:0.82rem;margin-top:10px;"
            f"line-height:1.5'>Add an account, upload a statement, or log a debt "
            f"to start tracking your net worth.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        return

    nw_color = "#00d68f" if nw >= 0 else "#ff4d6d"
    nw_sign  = "" if nw >= 0 else "−"

    # Proportion bar: split between assets (green) and liabilities (red).
    base = a_tot + l_tot
    a_pct = (a_tot / base * 100) if base > 0 else 0
    l_pct = 100 - a_pct if base > 0 else 0

    def _row(item: dict, color: str) -> str:
        pct = (item["amount"] / (a_tot if color == "#00d68f" else l_tot) * 100
               if (a_tot if color == "#00d68f" else l_tot) > 0 else 0)
        return (
            f"<div style='padding:8px 0;border-top:1px solid {t['t06']}'>"
            f"<div style='display:flex;justify-content:space-between;"
            f"align-items:baseline;font-size:0.83rem'>"
            f"<span style='color:{t['t']};font-weight:600'>{item['name']}</span>"
            f"<span style='color:{t['t']};font-variant-numeric:tabular-nums'>"
            f"{sym}{item['amount']:,.2f}</span></div>"
            f"<div style='display:flex;justify-content:space-between;"
            f"font-size:0.7rem;color:{t['t45']};margin-top:2px'>"
            f"<span>{item['type']}</span><span>{pct:.0f}%</span></div>"
            f"</div>"
        )

    asset_rows = "".join(_row(a, "#00d68f") for a in assets[:8]) or (
        f"<div style='color:{t['t45']};font-size:0.83rem;padding:10px 0'>"
        f"No assets recorded yet.</div>"
    )
    liab_rows = "".join(_row(l, "#ff4d6d") for l in liabs[:8]) or (
        f"<div style='color:{t['t45']};font-size:0.83rem;padding:10px 0'>"
        f"No liabilities recorded yet.</div>"
    )

    # ── Big card: hero + bar ────────────────────────────────────────── #
    st.markdown(
        f"<div style='background:linear-gradient(135deg,{t['t03']} 0%,"
        f"rgba(124,106,255,0.06) 100%);border:1px solid {t['ac20']};"
        f"border-radius:18px;padding:24px 28px;margin-bottom:14px'>"
        f"<div style='display:flex;justify-content:space-between;"
        f"align-items:flex-start;gap:18px;margin-bottom:18px'>"
        f"<div>"
        f"<div style='font-size:0.7rem;letter-spacing:0.18em;"
        f"text-transform:uppercase;color:{t['t40']};margin-bottom:6px'>"
        f"Net Worth</div>"
        f"<div style='font-size:2.4rem;font-weight:900;color:{nw_color};"
        f"line-height:1;letter-spacing:-1px;font-feature-settings:tnum'>"
        f"{nw_sign}{sym}{abs(nw):,.2f}</div>"
        f"<div style='color:{t['t40']};font-size:0.78rem;margin-top:6px'>"
        f"Assets minus liabilities across all accounts, cards and debts</div>"
        f"</div>"
        f"<div style='text-align:right;min-width:160px'>"
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin-bottom:2px'>Assets</div>"
        f"<div style='font-size:1.1rem;font-weight:700;color:#00d68f;"
        f"font-variant-numeric:tabular-nums'>{sym}{a_tot:,.2f}</div>"
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin:8px 0 2px'>Liabilities</div>"
        f"<div style='font-size:1.1rem;font-weight:700;color:#ff4d6d;"
        f"font-variant-numeric:tabular-nums'>{sym}{l_tot:,.2f}</div>"
        f"</div></div>"
        # Proportion bar
        f"<div style='display:flex;height:10px;border-radius:6px;overflow:hidden;"
        f"background:{t['t06']}'>"
        f"<div style='background:#00d68f;width:{a_pct:.1f}%;height:100%'></div>"
        f"<div style='background:#ff4d6d;width:{l_pct:.1f}%;height:100%'></div>"
        f"</div>"
        f"<div style='display:flex;justify-content:space-between;font-size:0.7rem;"
        f"color:{t['t45']};margin-top:6px'>"
        f"<span>Assets {a_pct:.0f}%</span>"
        f"<span>Liabilities {l_pct:.0f}%</span></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    # ── Side-by-side breakdown lists ────────────────────────────────── #
    L, R = st.columns(2, gap="medium")
    with L:
        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-left:3px solid #00d68f;border-radius:14px;padding:14px 18px;"
            f"margin-bottom:18px'>"
            f"<div style='display:flex;justify-content:space-between;"
            f"font-size:0.7rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:8px'>"
            f"<span>Assets · {len(assets)}</span>"
            f"<span style='letter-spacing:0;text-transform:none;color:#00d68f'>"
            f"{sym}{a_tot:,.2f}</span></div>"
            f"{asset_rows}</div>",
            unsafe_allow_html=True,
        )
    with R:
        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-left:3px solid #ff4d6d;border-radius:14px;padding:14px 18px;"
            f"margin-bottom:18px'>"
            f"<div style='display:flex;justify-content:space-between;"
            f"font-size:0.7rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin-bottom:8px'>"
            f"<span>Liabilities · {len(liabs)}</span>"
            f"<span style='letter-spacing:0;text-transform:none;color:#ff4d6d'>"
            f"{sym}{l_tot:,.2f}</span></div>"
            f"{liab_rows}</div>",
            unsafe_allow_html=True,
        )


_NUDGE_SEV_COLOR = {
    "high":   "#ff4d6d",
    "medium": "#ffb000",
    "low":    "#ffd166",
    "info":   "#7c6aff",
}


def _render_smart_nudges(t: dict, sym: str, uid: str,
                         monthly: pd.DataFrame, txns: pd.DataFrame):
    """
    Top 3 ranked, actionable insights for this month.
    Replaces the separate budget-alerts and anomaly-chip strips.
    """
    try:
        alerts = get_budget_alerts(uid, monthly_summary=monthly)
    except Exception:
        alerts = []

    forecast = None
    try:
        from pipeline.forecast import forecast_for_user
        forecast = forecast_for_user(uid)
    except Exception:
        forecast = None

    nudges = compute_home_nudges(
        monthly_summary=monthly,
        all_transactions=txns,
        budget_alerts=alerts,
        forecast=forecast,
        currency_symbol=sym,
    )
    if not nudges:
        return

    st.markdown(
        f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
        f"text-transform:uppercase;margin:18px 4px 10px'>"
        f"💡 Smart nudges &nbsp;·&nbsp; <span style='color:{t['t45']};"
        f"text-transform:none;letter-spacing:0'>{len(nudges)} for this month</span>"
        f"</div>",
        unsafe_allow_html=True,
    )

    for n in nudges:
        c = _NUDGE_SEV_COLOR.get(n["severity"], "#7c6aff")
        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {c}55;"
            f"border-left:3px solid {c};border-radius:12px;"
            f"padding:14px 18px;margin-bottom:8px;display:flex;"
            f"align-items:center;gap:14px'>"
            f"<div style='font-size:1.3rem;line-height:1'>{n['icon']}</div>"
            f"<div style='flex:1;min-width:0'>"
            f"<div style='color:{t['t']};font-weight:700;font-size:0.93rem;"
            f"line-height:1.25'>{n['title']}</div>"
            f"<div style='color:{t['t45']};font-size:0.8rem;margin-top:3px;"
            f"line-height:1.35'>{n['detail']}</div>"
            f"</div>"
            f"</div>",
            unsafe_allow_html=True,
        )


def _render_whats_left(t: dict, sym: str, uid: str,
                       txns: pd.DataFrame, monthly: pd.DataFrame):
    """
    Two-up panel:
      - LEFT: days remaining + upcoming recurring charges this month
      - RIGHT: top 3 spending categories so far this month
    """
    from datetime import date as _date
    today = _date.today()
    last_dom = (pd.Timestamp(today.year, today.month, 1) + pd.offsets.MonthEnd(1)).day
    days_left = last_dom - today.day
    cur_ym = today.strftime("%Y-%m")

    upcoming = upcoming_recurring_this_month(txns, today=today)
    upcoming = [u for u in upcoming if u["days_until"] <= days_left]

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    L, R = st.columns(2, gap="medium")

    # ── LEFT: what's left ──────────────────────────────────────────── #
    with L:
        st.markdown(
            f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin:0 0 10px 4px'>What's left this month</div>",
            unsafe_allow_html=True,
        )

        days_lbl = "Last day" if days_left == 0 else f"{days_left} day{'s' if days_left != 1 else ''} remaining"
        upcoming_sum = sum(u["amount"] for u in upcoming)

        if upcoming:
            rows_html = "".join(
                f"<div style='display:flex;justify-content:space-between;"
                f"padding:7px 0;border-top:1px solid {t['t06']};"
                f"font-size:0.83rem'>"
                f"<span style='color:{t['t']}'>{u['description'][:34]}</span>"
                f"<span style='color:{t['t45']};font-variant-numeric:tabular-nums'>"
                f"{u['expected_date'].strftime('%b %d')} &nbsp; "
                f"<b style='color:{t['t']}'>{sym}{u['amount']:,.0f}</b></span>"
                f"</div>"
                for u in upcoming[:5]
            )
            body = (
                f"<div style='display:flex;justify-content:space-between;"
                f"font-size:0.78rem;color:{t['t45']};margin-bottom:6px'>"
                f"<span>Upcoming recurring</span>"
                f"<span>~<b style='color:{t['t']}'>{sym}{upcoming_sum:,.0f}</b> "
                f"in {len(upcoming)}</span>"
                f"</div>"
                + rows_html
            )
        else:
            body = (
                f"<div style='color:{t['t45']};font-size:0.83rem;"
                f"padding:6px 0;line-height:1.5'>"
                f"No recurring charges predicted before month-end.</div>"
            )

        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-radius:16px;padding:18px 20px;height:100%'>"
            f"<div style='font-size:1.45rem;font-weight:900;color:{t['t']};"
            f"letter-spacing:-0.5px;line-height:1;margin-bottom:4px'>{days_lbl}</div>"
            f"<div style='font-size:0.78rem;color:{t['t35']};margin-bottom:14px'>"
            f"Through {pd.Timestamp(today.year, today.month, last_dom).strftime('%b %d')}</div>"
            f"{body}"
            f"</div>",
            unsafe_allow_html=True,
        )

    # ── RIGHT: top 3 categories this month ─────────────────────────── #
    with R:
        st.markdown(
            f"<div style='font-size:0.66rem;color:{t['t35']};letter-spacing:0.14em;"
            f"text-transform:uppercase;margin:0 0 10px 4px'>Top categories this month</div>",
            unsafe_allow_html=True,
        )
        cur_ms = monthly[monthly["year_month"] == cur_ym] if not monthly.empty else pd.DataFrame()
        if cur_ms.empty:
            top3 = pd.DataFrame()
        else:
            top3 = (
                cur_ms[cur_ms["category"] != "Refund/Credit"]
                .groupby("category")["total_spend"]
                .sum().reset_index()
                .sort_values("total_spend", ascending=False)
                .head(3)
            )

        if top3.empty:
            body = (
                f"<div style='color:{t['t45']};font-size:0.83rem;"
                f"padding:6px 0;line-height:1.5'>"
                f"No spending categorized yet this month.</div>"
            )
        else:
            month_total = float(cur_ms["total_spend"].sum())
            rows = []
            for _, r in top3.iterrows():
                cat = r["category"]
                amt = float(r["total_spend"])
                pct = (amt / month_total * 100) if month_total > 0 else 0
                icon = _CAT_ICON.get(cat, "•")
                bar_color = CATEGORY_COLORS.get(cat, "#7c6aff")
                rows.append(
                    f"<div style='padding:10px 0;border-top:1px solid {t['t06']}'>"
                    f"<div style='display:flex;justify-content:space-between;"
                    f"align-items:center;margin-bottom:6px'>"
                    f"<span style='color:{t['t']};font-size:0.88rem;font-weight:600'>"
                    f"{icon} &nbsp;{cat}</span>"
                    f"<span style='color:{t['t']};font-size:0.88rem;"
                    f"font-variant-numeric:tabular-nums'>{sym}{amt:,.0f} "
                    f"<span style='color:{t['t45']};font-size:0.75rem'>"
                    f"({pct:.0f}%)</span></span>"
                    f"</div>"
                    f"<div style='background:{t['t06']};border-radius:4px;height:5px;"
                    f"overflow:hidden'>"
                    f"<div style='background:{bar_color};height:100%;width:{pct:.1f}%'></div>"
                    f"</div>"
                    f"</div>"
                )
            body = (
                f"<div style='font-size:0.78rem;color:{t['t45']};margin-bottom:6px'>"
                f"Out of <b style='color:{t['t']}'>{sym}{month_total:,.0f}</b> "
                f"spent so far</div>"
                + "".join(rows)
            )

        st.markdown(
            f"<div style='background:{t['t025']};border:1px solid {t['ac15']};"
            f"border-radius:16px;padding:18px 20px;height:100%'>"
            f"{body}"
            f"</div>",
            unsafe_allow_html=True,
        )


def _render_income_banner(t: dict, uid: str):
    """Slim dismissible banner shown only when no income has been tracked."""
    income_df = get_manual_income(uid)
    if not income_df.empty:
        return
    if st.session_state.get("_income_banner_dismissed"):
        return

    bnr_col, btn_col, x_col = st.columns([7, 2, 0.7])
    with bnr_col:
        st.markdown(
            f"<div style='background:linear-gradient(135deg,rgba(124,106,255,0.10) 0%,"
            f"rgba(0,212,255,0.05) 100%);border:1px solid {t['ac20']};"
            f"border-radius:12px;padding:10px 16px;"
            f"font-size:0.82rem;color:{t['t']};line-height:1.4;height:100%;"
            f"display:flex;align-items:center'>"
            f"💡 &nbsp;<b>Track your income</b>"
            f"<span style='color:{t['t45']};margin-left:8px'>"
            f"to unlock net cash flow, savings rate, and 50/30/20 health.</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with btn_col:
        if st.button("Add income", key="home_add_income_banner",
                     type="primary", use_container_width=True):
            st.session_state.active_panel = "manual"
            st.rerun()
    with x_col:
        if st.button("✕", key="home_dismiss_income_banner",
                     help="Hide for this session", use_container_width=True):
            st.session_state["_income_banner_dismissed"] = True
            st.rerun()


def _render_empty_state(t: dict):
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,rgba(124,106,255,0.08) 0%,
                    rgba(0,212,255,0.04) 100%);
                    border:1px solid {t['ac20']};border-radius:22px;
                    padding:60px 32px;margin:32px 0 24px;text-align:center">
          <div style="font-size:3.4rem;margin-bottom:18px">💳</div>
          <div style="font-size:1.55rem;font-weight:800;color:{t['t']};
                      letter-spacing:-0.5px;margin-bottom:10px">
            Your money dashboard is ready
          </div>
          <div style="font-size:0.95rem;color:{t['t45']};max-width:480px;
                      margin:0 auto 28px;line-height:1.55">
            Upload your first bank statement to see real-time spend status,
            category breakdowns and over-spend alerts.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        if st.button("📤  Upload Your First Statement", type="primary",
                     use_container_width=True, key="empty_upload"):
            st.session_state.active_panel = "upload"; st.rerun()


def _render_home():
    t   = _tv()
    sym = st.session_state.get("currency_symbol", "$")
    uid = st.session_state.get("user", {}).get("id", "default")

    manifest  = sync_manifest_with_silver(uid)
    manual_df = load_manual(uid)

    _render_toolbar(t)

    txns    = _load_transactions()
    monthly = _load_monthly_summary()
    has_data = (not txns.empty and (len(manifest) > 0 or not manual_df.empty))

    if not has_data:
        _render_empty_state(t)
        return

    # Current-month command center: hero status, forecast, ranked nudges,
    # what's left + top categories, credit card hub.
    # All-time totals, the 6-month trend, and the donut have moved to the
    # Overview analytics tab — the home page is now strictly current-month.
    _render_income_banner(t, uid)
    _render_hero_status(t, sym)
    _render_smart_nudges(t, sym, uid, monthly, txns)
    _render_whats_left(t, sym, uid, txns, monthly)
    _render_credit_card_hub(t, sym, uid)

    st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    _, mid, _ = st.columns([1.5, 2, 1.5])
    with mid:
        if st.button("📈  Open Full Analytics Dashboard", type="primary",
                     use_container_width=True, key="goto_analytics"):
            st.session_state.active_panel = "analytics"
            st.rerun()


# ------------------------------------------------------------------ #
#  PANEL — Add Bank Statement                                          #
# ------------------------------------------------------------------ #
def _panel_upload():
    _panel_header("📥 Add Bank Statement",
                  "Upload a PDF — bank format is auto-detected")

    col, _ = st.columns([2, 1])
    with col:
        uploaded_file = st.file_uploader(
            "Drop your bank statement PDF here",
            type=["pdf"],
            help="Supports: Amex, HDFC, ICICI, Chase, SBI",
        )
        # ── Account-type override (auto-detected when a PDF is staged) ── #
        _ACCT_LABELS = {
            "auto":        "🔍 Auto-detect from PDF",
            "checking":    "🏦 Checking",
            "savings":     "💰 Savings",
            "credit_card": "💳 Credit Card",
        }
        _detected_type = "auto"
        if uploaded_file is not None:
            # Stash a tiny temp file so the detector can sniff it
            import tempfile as _tf
            from pipeline.detector import detect_account_type
            with _tf.NamedTemporaryFile(delete=False, suffix=".pdf") as _tmp:
                _tmp.write(uploaded_file.getvalue())
                _tmp_path = _tmp.name
            try:
                _detected_type = detect_account_type(_tmp_path)
                if _detected_type == "unknown":
                    _detected_type = "auto"
            finally:
                try: os.unlink(_tmp_path)
                except OSError: pass

        acct_col, az_col = st.columns([1.4, 1])
        with acct_col:
            _acct_choice_key = st.selectbox(
                "Account type",
                options=list(_ACCT_LABELS.keys()),
                format_func=lambda k: _ACCT_LABELS[k],
                index=list(_ACCT_LABELS.keys()).index(_detected_type),
                help=("Auto-detection scans for phrases like 'Adv Plus Banking' "
                      "(checking) or 'Customized Cash Rewards' (credit card). "
                      "Override here if the detection is wrong."),
            )
        with az_col:
            _azure_ready = bool(os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
                                and os.environ.get("AZURE_CONTAINER_NAME"))
            use_azure = st.checkbox(
                "Sync to Azure Cloud", value=_azure_ready,
                help=("Backs up the PDF + parsed CSV to your Azure container."
                      if _azure_ready else
                      "Add AZURE_STORAGE_CONNECTION_STRING + AZURE_CONTAINER_NAME "
                      "to .env to enable cloud backup."),
                disabled=not _azure_ready,
            )

        # Persist chosen type for the upload run
        st.session_state["upload_account_type"] = _acct_choice_key

        # ── Card nickname — only needed when user has multiple cards from the same bank ── #
        _is_cc_type = _acct_choice_key in ("credit_card", "auto")
        if uploaded_file is not None and _is_cc_type:
            _card_nick = st.text_input(
                "Card nickname (optional)",
                placeholder="e.g. Amex Gold, Amex Platinum, Chase Sapphire…",
                help=(
                    "Leave blank for a single card per bank. "
                    "Enter a label only when you have two or more cards from the same bank — "
                    "each unique nickname creates a separate Action Items entry."
                ),
                key="upload_card_nickname_input",
            )
            st.session_state["upload_card_nickname"] = _card_nick.strip() or None
        else:
            st.session_state["upload_card_nickname"] = None

        # ── Duplicate warning (persists across reruns via session state) ── #
        dup_info = st.session_state.get("dup_info")
        if dup_info:
            st.warning(
                f"⚠️ A **{dup_info['bank'].upper()}** statement for "
                f"**{dup_info['statement_month']}** already exists "
                f"({dup_info['transaction_count']} transactions uploaded on "
                f"{dup_info['uploaded_at'][:10]}).\n\n"
                f"Do you want to replace it with the new file?"
            )
            ow_col, cancel_col = st.columns(2)
            with ow_col:
                if st.button("✅ Yes, Overwrite", type="primary",
                             use_container_width=True, key="btn_overwrite"):
                    user_id = st.session_state.get("user", {}).get("id", "default")
                    _run_upload(
                        st.session_state.get("pending_bytes", b""),
                        use_azure,
                        overwrite=True,
                        user_id=user_id,
                        card_nickname=st.session_state.get("upload_card_nickname"),
                    )
            with cancel_col:
                if st.button("❌ Cancel", type="secondary",
                             use_container_width=True, key="btn_cancel_ow"):
                    st.session_state.pop("dup_info", None)
                    st.session_state.pop("pending_bytes", None)
                    st.rerun()

        elif uploaded_file:
            if st.button("🚀 Process Statement", type="primary",
                         use_container_width=True, key="btn_process"):
                user_id = st.session_state.get("user", {}).get("id", "default")
                _run_upload(
                    uploaded_file.getvalue(), use_azure, overwrite=False, user_id=user_id,
                    card_nickname=st.session_state.get("upload_card_nickname"),
                )

    # ── Statement History ────────────────────────────────────────────── #
    _render_statement_history()

    # ── Coverage Calendar ────────────────────────────────────────────── #
    _render_coverage_calendar()


def _render_coverage_calendar():
    """
    Per-card × month coverage matrix — rolling last 12 months.

    Each row is a card the user has uploaded at least once.
    Each column is a month from (today - 11) to today.
    Green cell = statement on file. Dashed cell = gap to fill.

    Only cards present in the manifest are shown — we don't speculate about
    cards the user hasn't told us they own.
    """
    t   = _tv()
    uid = st.session_state.get("user", {}).get("id", "default")
    manifest = sync_manifest_with_silver(uid)

    st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    st.markdown(
        f"<div style='font-size:1.1rem;font-weight:700;color:{t['lp']};margin-bottom:4px'>"
        f"📅 Statement Coverage</div>"
        f"<div style='font-size:0.82rem;color:{t['t35']};margin-bottom:16px'>"
        f"Per-card, month-by-month. A dashed cell is a statement you haven't uploaded yet.</div>",
        unsafe_allow_html=True,
    )

    if not manifest:
        st.markdown(
            f"<div style='background:{t['t03']};border:1px solid {t['ac15']};"
            f"border-radius:14px;padding:24px;text-align:center;color:{t['t35']};"
            f"font-size:0.9rem'>"
            f"Upload your first statement to see coverage tracking by card.</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Build coverage set: {(bank, "YYYY-MM")} ─────────────────────── #
    coverage = {(e["bank"], e["statement_month"]) for e in manifest}

    # ── Cards in use (sorted by display name) ───────────────────────── #
    cards = sorted(
        {e["bank"] for e in manifest},
        key=lambda b: _BANK_DISPLAY.get(b, ("", b.replace("_", " ").title()))[1],
    )

    # ── Rolling 12-month window: oldest → newest, left to right ─────── #
    today = datetime.now()
    months: list[tuple[int, int]] = []
    y, m = today.year, today.month
    for _ in range(12):
        months.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()  # left = oldest, right = current

    # ── Build matrix HTML ────────────────────────────────────────────── #
    grid_cols = "180px repeat(12, minmax(48px, 1fr))"

    # Header row
    header_cells = ["<div></div>"]
    for yr, mo in months:
        is_current = (yr == today.year and mo == today.month)
        weight = "700" if is_current else "600"
        color  = t["lp"] if is_current else t["t45"]
        header_cells.append(
            f"<div style='text-align:center;font-size:0.7rem;font-weight:{weight};"
            f"color:{color};padding:0 2px 6px;letter-spacing:0.04em'>"
            f"{datetime(yr, mo, 1).strftime('%b')}"
            f"<br><span style='font-size:0.6rem;color:{t['t30']};font-weight:500'>"
            f"'{str(yr)[2:]}</span></div>"
        )
    header_html = (
        f"<div style='display:grid;grid-template-columns:{grid_cols};"
        f"gap:6px;margin-bottom:6px;border-bottom:1px solid {t['t06']};"
        f"padding-bottom:4px'>{''.join(header_cells)}</div>"
    )

    # Per-card rows
    card_rows_html = []
    gap_count = 0
    for bank in cards:
        icon, name = _BANK_DISPLAY.get(bank, ("💳", bank.replace("_", " ").title()))
        row_cells = [
            f"<div style='display:flex;align-items:center;gap:8px;"
            f"font-size:0.86rem;font-weight:600;color:{t['t']};padding:4px 6px 4px 0'>"
            f"<span style='font-size:1.05rem'>{icon}</span>"
            f"<span style='white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{name}</span>"
            f"</div>"
        ]
        for yr, mo in months:
            ym         = f"{yr}-{mo:02d}"
            month_label = datetime(yr, mo, 1).strftime("%b %Y")
            if (bank, ym) in coverage:
                # Uploaded — solid green with check
                cell = (
                    f"<div title='{name} · {month_label} · Uploaded' "
                    f"style='background:rgba(46,204,113,0.18);"
                    f"border:1px solid rgba(46,204,113,0.45);border-radius:7px;"
                    f"height:34px;display:flex;align-items:center;justify-content:center;"
                    f"font-size:0.85rem;color:#2ecc71;font-weight:800'>✓</div>"
                )
            else:
                # Missing — dashed border, subtle "—"
                gap_count += 1
                cell = (
                    f"<div title='{name} · {month_label} · Missing — upload this' "
                    f"style='background:{t['t02']};"
                    f"border:1px dashed {t['t12']};border-radius:7px;"
                    f"height:34px;display:flex;align-items:center;justify-content:center;"
                    f"font-size:0.82rem;color:{t['t25']};font-weight:500'>—</div>"
                )
            row_cells.append(cell)

        card_rows_html.append(
            f"<div style='display:grid;grid-template-columns:{grid_cols};"
            f"gap:6px;align-items:center;margin-bottom:6px'>{''.join(row_cells)}</div>"
        )

    # Legend + gap counter
    total_cells = len(cards) * 12
    filled      = total_cells - gap_count
    if gap_count:
        gap_word    = "gap" if gap_count == 1 else "gaps"
        status_html = (
            f"· <b style='color:#ffb000'>{gap_count} {gap_word}</b>"
        )
    else:
        status_html = "· <b style='color:#2ecc71'>all caught up</b>"

    legend = (
        f"<div style='display:flex;justify-content:space-between;align-items:center;"
        f"gap:16px;margin-top:14px;padding-top:12px;border-top:1px solid {t['t06']};"
        f"font-size:0.75rem;color:{t['t40']}'>"
        f"<div style='display:flex;gap:16px'>"
        f"<span><span style='color:#2ecc71'>■</span> Uploaded</span>"
        f"<span><span style='color:{t['t25']}'>■</span> Missing</span>"
        f"</div>"
        f"<div style='font-size:0.78rem;color:{t['t45']}'>"
        f"<b style='color:{t['t']}'>{filled}</b> of <b>{total_cells}</b> months covered "
        f"{status_html}"
        f"</div>"
        f"</div>"
    )

    st.markdown(
        f"<div style='background:{t['t02']};border:1px solid {t['ac12']};"
        f"border-radius:14px;padding:20px 24px;overflow-x:auto'>"
        f"{header_html}{''.join(card_rows_html)}{legend}</div>",
        unsafe_allow_html=True,
    )

    # ── Click-to-upload CTA: only shown when there are gaps ────────── #
    if gap_count > 0:
        st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
        _, mid, _ = st.columns([1, 2, 1])
        with mid:
            if st.button(
                f"📤  Upload a Missing Statement  ({gap_count} gap{'s' if gap_count != 1 else ''})",
                type="primary", use_container_width=True, key="cov_upload_cta",
            ):
                st.session_state.active_panel = "upload"
                st.rerun()


def _run_upload(
    file_bytes: bytes,
    use_azure: bool,
    overwrite: bool,
    user_id: str = "default",
    card_nickname: str | None = None,
):
    """Write bytes to temp file, run pipeline, handle result."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    with st.spinner("Processing… this may take 30–60 seconds"):
        result = run_pipeline(
            tmp_path, use_azure=use_azure, overwrite=overwrite,
            user_id=user_id, card_nickname=card_nickname,
        )
    os.unlink(tmp_path)

    if result.get("duplicate"):
        # Store for the overwrite flow
        st.session_state["dup_info"]      = result["duplicate"]
        st.session_state["pending_bytes"] = file_bytes
        st.rerun()
    elif result["transactions_count"] > 0:
        st.session_state.pop("dup_info", None)
        st.session_state.pop("pending_bytes", None)
        st.success(
            f"✅ Processed **{result['transactions_count']}** transactions "
            f"from **{result['bank'].upper()}** ({result['statement_month']})."
        )
        st.rerun()
    else:
        detected = (result.get("bank") or "unknown").lower()
        if detected == "unknown":
            st.error(
                "⚠️ Couldn't recognize this bank. We scan the first 2 pages "
                "for keywords like 'Chase', 'Bank of America', 'ICICI', etc. — "
                "if your statement doesn't contain one of those, the parser "
                "can't be selected. Add a keyword in `config/bank_formats.yaml` "
                "or share the PDF so we can tune the detector."
            )
        else:
            st.error(
                f"⚠️ Detected **{detected.upper()}**, but no transactions were "
                f"extracted. The parser wrote the raw PDF text it was reading "
                f"to `data/debug/{detected}_*.txt` — open the latest file there "
                f"to see exactly what came out of the PDF. Send that file "
                f"(redact any account numbers) and we'll tune the `{detected}` "
                f"block in `config/bank_formats.yaml`."
            )


def _fmt_month(ym: str) -> str:
    """'2025-11'  →  'Nov 2025'"""
    try:
        return datetime.strptime(ym, "%Y-%m").strftime("%b %Y")
    except Exception:
        return ym


def _render_statement_history():
    """
    Grouped folder view — one collapsible folder per card / bank.
    Inside each folder: one row per uploaded statement month,
    styled like a file-browser list.
    """
    from collections import defaultdict

    t   = _tv()
    uid = st.session_state.get("user", {}).get("id", "default")
    manifest = sync_manifest_with_silver(uid)

    st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    st.markdown(
        f"<div style='font-size:1.1rem;font-weight:700;color:{t['lp']};margin-bottom:4px'>"
        f"📁 Uploaded Statements</div>"
        f"<div style='font-size:0.82rem;color:{t['t35']};margin-bottom:16px'>"
        f"Statements are grouped by card / bank. Open a folder to manage individual months.</div>",
        unsafe_allow_html=True,
    )

    if not manifest:
        st.markdown(
            f"""<div style="background:{t['t03']};border:1px solid {t['ac15']};
                border-radius:14px;padding:24px;text-align:center;color:{t['t35']};
                font-size:0.9rem">
              No statements uploaded yet.<br>
              <span style="font-size:0.8rem">Upload a PDF above to get started.</span>
            </div>""",
            unsafe_allow_html=True,
        )
        return

    # ── Group by bank ──────────────────────────────────────────────── #
    bank_groups: dict[str, list] = defaultdict(list)
    for entry in manifest:
        bank_groups[entry["bank"]].append(entry)

    # Sort folders by bank display name
    sorted_banks = sorted(
        bank_groups.keys(),
        key=lambda b: _BANK_DISPLAY.get(b, ("", b.replace("_", " ").title()))[1],
    )

    for bank in sorted_banks:
        statements   = sorted(bank_groups[bank],
                              key=lambda x: x["statement_month"], reverse=True)
        icon, name   = _BANK_DISPLAY.get(bank, ("🏦", bank.replace("_", " ").title()))
        n_stmts      = len(statements)
        stmt_word    = "statement" if n_stmts == 1 else "statements"

        # Date range: "Nov 2025" or "Sep 2025 – Nov 2025"
        months_sorted = sorted(s["statement_month"] for s in statements)
        if len(months_sorted) == 1:
            date_range = _fmt_month(months_sorted[0])
        else:
            date_range = f"{_fmt_month(months_sorted[0])} – {_fmt_month(months_sorted[-1])}"

        # Freshness: when was the last upload?
        last_up = max(s["uploaded_at"] for s in statements)
        try:
            last_up_fmt = datetime.strptime(last_up[:10], "%Y-%m-%d").strftime("%b %d, %Y")
        except Exception:
            last_up_fmt = last_up[:10]

        # ── Folder header (expander) ───────────────────────────────── #
        header_label = (
            f"{icon}  **{name}**"
            f"  ·  {n_stmts} {stmt_word}"
            f"  ·  {date_range}"
            f"  ·  last upload {last_up_fmt}"
        )
        with st.expander(header_label, expanded=True):
            # Column header row
            st.markdown(
                f"<div style='display:grid;"
                f"grid-template-columns:1.5rem 1fr 6rem 7rem 4.5rem 2.5rem;"
                f"gap:0 8px;padding:4px 6px 6px;"
                f"border-bottom:1px solid {t['t06']};"
                f"font-size:0.7rem;letter-spacing:0.09em;text-transform:uppercase;"
                f"color:{t['t35']}'>"
                f"<div></div>"
                f"<div>Period</div>"
                f"<div style='text-align:right'>Transactions</div>"
                f"<div style='text-align:center'>Uploaded</div>"
                f"<div style='text-align:center'>Sync</div>"
                f"<div></div>"
                f"</div>",
                unsafe_allow_html=True,
            )

            for entry in statements:
                stmt_id  = entry["id"]

                # ── Confirmation state ───────────────────────────────── #
                if st.session_state.get(f"confirm_del_{stmt_id}"):
                    st.warning(
                        f"Delete **{name} — {_fmt_month(entry['statement_month'])}**? "
                        f"This permanently removes **{entry['transaction_count']} transaction(s)** "
                        f"and updates all charts."
                    )
                    c_yes, c_no = st.columns(2)
                    with c_yes:
                        if st.button("✅ Yes, Delete", key=f"yes_{stmt_id}",
                                     type="primary", use_container_width=True):
                            with st.spinner("Deleting…"):
                                res = delete_statement(stmt_id, user_id=uid)
                            st.session_state.pop(f"confirm_del_{stmt_id}", None)
                            if res["success"]:
                                msg = (
                                    f"Deleted. {res['remaining']} statement(s) remaining."
                                    if res["remaining"]
                                    else "All statements removed. Dashboard cleared."
                                )
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(res["message"])
                    with c_no:
                        if st.button("❌ Cancel", key=f"no_{stmt_id}",
                                     type="secondary", use_container_width=True):
                            st.session_state.pop(f"confirm_del_{stmt_id}", None)
                            st.rerun()
                    continue

                # ── Normal file row ─────────────────────────────────── #
                period   = _fmt_month(entry["statement_month"])
                txn_cnt  = entry["transaction_count"]
                txn_lbl  = f"{txn_cnt} txn{'s' if txn_cnt != 1 else ''}"
                try:
                    up_date = datetime.strptime(
                        entry["uploaded_at"][:10], "%Y-%m-%d"
                    ).strftime("%b %d, %Y")
                except Exception:
                    up_date = entry["uploaded_at"][:10]

                az_html = (
                    "<span style='background:rgba(0,212,255,.12);color:#00d4ff;"
                    "border:1px solid rgba(0,212,255,.3);border-radius:999px;"
                    "padding:2px 8px;font-size:0.68rem;font-weight:600'>"
                    "☁ Azure</span>"
                    if entry.get("use_azure") else
                    "<span style='color:{t35};font-size:0.72rem'>Local</span>"
                ).format(t35=t["t35"])

                row_col, del_col = st.columns([12, 1])
                with row_col:
                    st.markdown(
                        f"<div style='display:grid;"
                        f"grid-template-columns:1.5rem 1fr 6rem 7rem 4.5rem 2.5rem;"
                        f"gap:0 8px;align-items:center;"
                        f"padding:9px 6px;"
                        f"border-bottom:1px solid {t['t04']};'>"
                        f"<div style='font-size:1.05rem'>📄</div>"
                        f"<div style='font-weight:600;color:{t['t']};font-size:0.9rem'>{period}</div>"
                        f"<div style='text-align:right;color:{t['t45']};font-size:0.82rem'>{txn_lbl}</div>"
                        f"<div style='text-align:center;color:{t['t35']};font-size:0.78rem'>{up_date}</div>"
                        f"<div style='text-align:center'>{az_html}</div>"
                        f"<div></div>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with del_col:
                    st.button(
                        "🗑", key=f"del_stmt_{stmt_id}",
                        help=f"Delete {name} {period}",
                        on_click=lambda sid=stmt_id: st.session_state.update(
                            {f"confirm_del_{sid}": True}
                        ),
                    )


# ------------------------------------------------------------------ #
#  PANEL — Create Goals                                                #
# ------------------------------------------------------------------ #
def _panel_goals():
    _panel_header("🎯 Goals", "Set spending limits or savings targets")
    t = _tv()

    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    txns    = _load_transactions()
    sym     = st.session_state.get("currency_symbol", "$")

    tab_spend, tab_save = st.tabs(["💸 Spending Limits", "💰 Savings Targets"])

    # ── TAB 1: Spending Limits (unchanged logic) ────────────────────── #
    with tab_spend:
        with st.expander("➕ Add a New Spending Goal", expanded=True):
            fg1, fg2, fg3 = st.columns(3)
            with fg1:
                g_cat = st.selectbox("Category", ALL_CATEGORIES, key="g_cat")
            with fg2:
                g_amt = st.number_input(
                    f"Spending Limit ({sym})",
                    min_value=1.0, value=500.0, step=50.0, format="%.2f", key="g_amt",
                )
            with fg3:
                g_tf = st.selectbox("Time Frame", list(TIMEFRAME_OPTIONS.keys()), key="g_tf")

            if st.button("Create Goal →", type="primary", key="btn_create_goal"):
                create_goal(user_id, g_cat, g_amt, g_tf)
                st.success(f"Goal created: {_fmt(g_amt)} for **{g_cat}** over {g_tf}")
                st.rerun()

        spending_goals = [g for g in load_goals(user_id)
                         if g.get("goal_type", "spending_limit") == "spending_limit"]
        if not spending_goals:
            st.info("No spending goals yet — create one above to get started.")
        else:
            st.markdown(
                f"<div style='font-size:1.1rem;font-weight:700;color:{t['lp']};"
                "margin:24px 0 14px'>Your Spending Goals</div>",
                unsafe_allow_html=True,
            )
            for goal in spending_goals:
                prog  = compute_goal_progress(goal, txns)
                color = STATUS_COLOR.get(prog["status"], "#888")
                pct   = min(prog["pct_used"], 100)

                label_col, del_col = st.columns([6, 1])
                with label_col:
                    remaining_str = (
                        f"{_fmt(abs(prog['remaining']))} over limit"
                        if prog["remaining"] < 0
                        else f"{_fmt(prog['remaining'])} remaining"
                    )
                    st.markdown(
                        f"**{goal['category']}** &nbsp;·&nbsp; "
                        f"{_fmt(prog['actual'])} of {_fmt(goal['amount'])} "
                        f"&nbsp;<span style='color:{color};font-size:0.85em'>"
                        f"● {prog['status']}</span>",
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"{goal['timeframe_label']} &nbsp;·&nbsp; "
                        f"{goal['start_date']} → {prog['end_date']} &nbsp;·&nbsp; {remaining_str}"
                    )
                    st.progress(int(pct))
                with del_col:
                    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
                    if st.button("🗑", key=f"del_{goal['id']}", help="Delete this goal"):
                        delete_goal(user_id, goal["id"])
                        st.rerun()
                st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    # ── TAB 2: Savings Targets ──────────────────────────────────────── #
    with tab_save:
        income_df_g = get_manual_income(user_id)
        with get_conn(user_id) as conn:
            mt_df_g = transaction_repo.get_monthly_totals(conn)

        with st.expander("➕ Add a Savings Target", expanded=True):
            sf1, sf2, sf3 = st.columns(3)
            with sf1:
                s_name = st.text_input("Goal Name", placeholder="e.g. Emergency Fund",
                                       key="s_name")
            with sf2:
                s_amt = st.number_input(
                    f"Target Amount ({sym})",
                    min_value=1.0, value=10000.0, step=500.0, format="%.2f", key="s_amt",
                )
            with sf3:
                s_tf = st.selectbox("Time Frame",
                                    list(SAVINGS_TARGET_TIMEFRAMES.keys()), key="s_tf")

            if st.button("Create Savings Target →", type="primary", key="btn_create_savings"):
                if not s_name.strip():
                    st.error("Please enter a goal name.")
                else:
                    create_savings_target(user_id, s_name.strip(), s_amt, s_tf)
                    st.success(f"Savings target created: {_fmt(s_amt)} over {s_tf}")
                    st.rerun()

        savings_goals = [g for g in load_goals(user_id)
                         if g.get("goal_type") == "savings_target"]
        if not savings_goals:
            if income_df_g.empty:
                st.info("Add income via **Manual Entry** first, then create a savings target here.")
            else:
                st.info("No savings targets yet — create one above.")
        else:
            st.markdown(
                f"<div style='font-size:1.1rem;font-weight:700;color:{t['lp']};"
                "margin:24px 0 14px'>Your Savings Targets</div>",
                unsafe_allow_html=True,
            )
            for goal in savings_goals:
                prog  = compute_savings_progress(goal, income_df_g, mt_df_g)
                color = STATUS_COLOR.get(prog["status"], "#7c6aff")
                pct   = min(prog["pct_used"], 100)

                label_col, del_col = st.columns([6, 1])
                with label_col:
                    remaining_str = (
                        f"{_fmt(prog['remaining'])} to go"
                        if prog["remaining"] > 0
                        else "Target reached!"
                    )
                    st.markdown(
                        f"**{goal['name']}** &nbsp;·&nbsp; "
                        f"{_fmt(prog['actual'])} saved of {_fmt(goal['amount'])} "
                        f"&nbsp;<span style='color:{color};font-size:0.85em'>"
                        f"● {prog['status']}</span>",
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"{goal['timeframe_label']} &nbsp;·&nbsp; "
                        f"{goal['start_date']} → {prog['end_date']} &nbsp;·&nbsp; {remaining_str}"
                    )
                    st.progress(int(pct))
                with del_col:
                    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
                    if st.button("🗑", key=f"del_sv_{goal['id']}", help="Delete this target"):
                        delete_goal(user_id, goal["id"])
                        st.rerun()
                st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)


# ------------------------------------------------------------------ #
#  PANEL — Spending Tracker                                            #
# ------------------------------------------------------------------ #
def _panel_tracker():
    _panel_header("📊 Spending Tracker", "Overall spend across all categories")
    t = _tv()

    txns    = _load_transactions()
    monthly = _load_monthly_summary()
    sym     = st.session_state.get("currency_symbol", "$")

    if txns.empty:
        st.info("No transaction data yet. Upload a bank statement to get started.")
        return

    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    goals   = load_goals(user_id)
    goals_by_cat = {g["category"]: g for g in goals}

    # Month filter
    if not monthly.empty and "year_month" in monthly.columns:
        available_months = sorted(monthly["year_month"].unique())
        selected = st.multiselect(
            "Filter by Month", available_months, default=available_months,
        )
        monthly_f = monthly[monthly["year_month"].isin(selected)] if selected else monthly
    else:
        monthly_f = monthly
        selected  = []

    # KPI row
    total     = float(monthly_f["total_spend"].sum()) if not monthly_f.empty else 0.0
    over_count = sum(
        1 for g in goals
        if compute_goal_progress(g, txns)["status"] == "Over Budget"
    )
    k1, k2, k3 = st.columns(3)
    with k1: st.metric("Total Spend", _fmt(total))
    with k2: st.metric("Transactions", str(len(txns)))
    with k3: st.metric("Goals Over Limit", str(over_count))

    # ── Income vs Expenditure summary ───────────────────────────────── #
    income_df = get_manual_income(user_id)
    if not income_df.empty:
        total_income = float(income_df["amount"].sum())
        net_savings  = total_income - total
        savings_rate = (net_savings / total_income * 100) if total_income > 0 else 0.0
        net_color    = "#2ecc71" if net_savings >= 0 else "#e74c3c"

        st.markdown(
            f"<div style='font-size:1.05rem;font-weight:700;color:{t['lp']};"
            "margin:20px 0 12px'>Income vs Expenditure</div>",
            unsafe_allow_html=True,
        )
        i1, i2, i3, i4 = st.columns(4)
        with i1: st.metric("Total Income", _fmt(total_income))
        with i2: st.metric("Total Expenses", _fmt(total))
        with i3:
            st.markdown(
                f"<div style='background:{t['t03']};border:1px solid "
                f"{t['ac15']};border-radius:14px;padding:18px 20px'>"
                f"<div style='font-size:0.78rem;color:{t['t45']}'>Net Savings</div>"
                f"<div style='font-size:1.5rem;font-weight:700;color:{net_color}'>"
                f"{_fmt(abs(net_savings))}</div>"
                f"<div style='font-size:0.75rem;color:{t['t35']}'>"
                f"{'surplus' if net_savings >= 0 else 'deficit'}</div></div>",
                unsafe_allow_html=True,
            )
        with i4:
            sr_color = "#2ecc71" if savings_rate >= 20 else "#f39c12" if savings_rate >= 0 else "#e74c3c"
            st.markdown(
                f"<div style='background:{t['t03']};border:1px solid "
                f"{t['ac15']};border-radius:14px;padding:18px 20px'>"
                f"<div style='font-size:0.78rem;color:{t['t45']}'>Savings Rate</div>"
                f"<div style='font-size:1.5rem;font-weight:700;color:{sr_color}'>"
                f"{savings_rate:.1f}%</div>"
                f"<div style='font-size:0.75rem;color:{t['t35']}'>"
                f"{'healthy' if savings_rate >= 20 else 'watch this'}</div></div>",
                unsafe_allow_html=True,
            )

    st.markdown("---")

    if monthly_f.empty:
        st.info("No data for selected months.")
        return

    cat_agg = (
        monthly_f.groupby("category")["total_spend"]
        .sum().reset_index().sort_values("total_spend", ascending=False)
    )

    # Per-category breakdown with goal overlays
    st.subheader("Category Breakdown")
    max_spend = float(cat_agg["total_spend"].max()) if not cat_agg.empty else 1.0

    for _, row in cat_agg.iterrows():
        cat    = row["category"]
        actual = row["total_spend"]
        goal   = goals_by_cat.get(cat)

        if goal:
            prog  = compute_goal_progress(goal, txns)
            color = STATUS_COLOR.get(prog["status"], "#888")
            pct   = min(prog["pct_used"], 100)
            st.markdown(
                f"**{cat}** — {_fmt(actual)} / Goal: {_fmt(goal['amount'])} &nbsp;"
                f"<span style='color:{color};font-size:0.85em'>● {prog['status']}</span>",
                unsafe_allow_html=True,
            )
            st.progress(int(pct))
        else:
            st.markdown(
                f"**{cat}** — {_fmt(actual)} "
                f"<span style='color:{t['t30']};font-size:0.82em'>(no goal)</span>",
                unsafe_allow_html=True,
            )
            st.progress(int(actual / max_spend * 100) if max_spend else 0)

        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)

    st.markdown("---")

    # Charts
    chart_l, chart_r = st.columns([1, 1.4])

    with chart_l:
        st.subheader("Spend Distribution")
        fig_donut = px.pie(
            cat_agg, names="category", values="total_spend",
            hole=0.45, color="category", color_discrete_map=CATEGORY_COLORS,
        )
        fig_donut.update_traces(
            textposition="inside", textinfo="percent+label",
            hovertemplate=f"<b>%{{label}}</b><br>{sym}%{{value:,.2f}}<extra></extra>",
        )
        fig_donut.update_layout(
            showlegend=False, margin=dict(t=10, b=10, l=0, r=0), height=320,
        )
        st.plotly_chart(fig_donut, use_container_width=True)

    with chart_r:
        st.subheader("Monthly Trend")
        uid = st.session_state.get("user", {}).get("id", "default")
        with get_conn(uid) as conn:
            mt = transaction_repo.get_monthly_totals(conn)
        if not mt.empty and "debit" in mt.columns:
                if selected:
                    mt = mt[mt["year_month"].isin(selected)]
                fig_line = go.Figure()
                fig_line.add_trace(go.Scatter(
                    x=mt["year_month"], y=mt["debit"],
                    mode="lines+markers+text",
                    line=dict(color="#7c6aff", width=3), marker=dict(size=8),
                    text=[_fmt(v) for v in mt["debit"]], textposition="top center",
                    name="Expenses",
                ))
                if "income" in mt.columns and mt["income"].sum() > 0:
                    fig_line.add_trace(go.Scatter(
                        x=mt["year_month"], y=mt["income"],
                        mode="lines+markers",
                        line=dict(color="#2ecc71", width=2),
                        marker=dict(size=7), name="Income",
                    ))
                elif "credit" in mt.columns:
                    fig_line.add_trace(go.Scatter(
                        x=mt["year_month"], y=mt["credit"],
                        mode="lines+markers",
                        line=dict(color="#2ecc71", width=2, dash="dot"),
                        marker=dict(size=6), name="Credits/Refunds",
                    ))
                fig_line.update_layout(
                    xaxis_title="Month", yaxis_title=f"Amount ({sym})",
                    legend=dict(orientation="h", y=1.1),
                    margin=dict(t=20, b=20), height=320,
                )
                st.plotly_chart(fig_line, use_container_width=True)
        else:
            st.info("Upload statements to see trend data.")

    # ── Recurring / Fixed Costs ──────────────────────────────────────── #
    with st.expander("🔄 Recurring & Fixed Costs", expanded=False):
        rec_df = detect_recurring_expenses(txns)
        if rec_df.empty:
            st.caption("No recurring charges detected yet. Upload 2+ months of statements.")
        else:
            total_fixed = float(rec_df["avg_amount"].sum())
            st.markdown(
                f"<div style='background:rgba(124,106,255,0.08);border:1px solid "
                f"rgba(124,106,255,0.25);border-left:3px solid #7c6aff;"
                f"border-radius:12px;padding:14px 18px;margin-bottom:14px'>"
                f"<span style='font-weight:700;color:{t['t']}'>Fixed Costs: {_fmt(total_fixed)}/month</span>"
                f"<span style='color:{t['t40']};font-size:0.82rem;margin-left:10px'>"
                f"across {len(rec_df)} recurring items</span></div>",
                unsafe_allow_html=True,
            )
            for _, row in rec_df.iterrows():
                cat_clr = CATEGORY_COLORS.get(row["category"], "#888")
                st.markdown(
                    f"""
                    <div style="background:{t['t03']};
                                border:1px solid {t['ac10']};
                                border-radius:10px;padding:11px 16px;margin-bottom:6px;
                                display:flex;align-items:center;justify-content:space-between">
                        <div>
                            <span style="font-weight:600;color:{t['t']};font-size:0.92rem">
                                {row['description'][:42]}
                            </span>
                            <span style="font-size:0.75rem;color:{t['t35']};
                                         margin-left:10px">{row['month_list']}</span>
                        </div>
                        <div style="display:flex;align-items:center;gap:10px">
                            <span style="font-size:0.72rem;background:{cat_clr}22;
                                         color:{cat_clr};border-radius:6px;padding:2px 8px">
                                {row['category']}
                            </span>
                            <span style="font-weight:700;color:{t['lp2']}">
                                {_fmt(row['avg_amount'])}/mo
                            </span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # ── What-If Simulator ────────────────────────────────────────────── #
    with st.expander("🔮 What-If Simulator", expanded=False):
        st.caption("Drag a slider to see how much you'd save by cutting a category.")

        if monthly_f.empty:
            st.info("No data available for the selected months.")
        else:
            # Baseline = average monthly spend per category
            n_sel_months = max(monthly_f["year_month"].nunique(), 1)
            cat_baseline = (
                monthly_f[monthly_f["category"] != "Refund/Credit"]
                .groupby("category")["total_spend"]
                .sum()
                / n_sel_months
            ).to_dict()

            orig_total = sum(cat_baseline.values())
            if orig_total == 0:
                st.info("No spend data to simulate.")
            else:
                sim_cols = st.columns(2)
                reductions: dict[str, float] = {}
                for i, (cat, avg) in enumerate(sorted(cat_baseline.items(),
                                                       key=lambda x: x[1], reverse=True)):
                    with sim_cols[i % 2]:
                        pct = st.slider(
                            f"{cat}  ({_fmt(avg)}/mo)",
                            min_value=0, max_value=100, value=0, step=5,
                            format="%d%%", key=f"sim_{cat}",
                        )
                        reductions[cat] = pct / 100.0

                new_total    = sum(avg * (1 - reductions.get(cat, 0))
                                   for cat, avg in cat_baseline.items())
                saved_monthly = orig_total - new_total
                saved_annual  = saved_monthly * 12

                st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
                r1, r2, r3 = st.columns(3)
                with r1: st.metric("Current Monthly", _fmt(orig_total))
                with r2: st.metric("New Monthly",     _fmt(new_total))
                with r3:
                    clr = "#2ecc71" if saved_monthly > 0 else t["t40"]
                    st.markdown(
                        f"<div style='background:{t['t03']};border:1px solid "
                        f"{t['ac15']};border-radius:14px;padding:18px 20px'>"
                        f"<div style='font-size:0.78rem;color:{t['t45']}'>Annual Savings</div>"
                        f"<div style='font-size:1.4rem;font-weight:700;color:{clr}'>"
                        f"{_fmt(saved_annual)}</div>"
                        f"<div style='font-size:0.75rem;color:{t['t35']}'>"
                        f"{'vs current pace' if saved_annual > 0 else 'adjust sliders'}</div></div>",
                        unsafe_allow_html=True,
                    )

                if any(v > 0 for v in reductions.values()):
                    # Before/after bar chart for adjusted categories only
                    adj_cats = [c for c, r in reductions.items() if r > 0]
                    fig_sim = go.Figure()
                    fig_sim.add_trace(go.Bar(
                        name="Current", x=adj_cats,
                        y=[cat_baseline[c] for c in adj_cats],
                        marker_color="#7c6aff", opacity=0.7,
                    ))
                    fig_sim.add_trace(go.Bar(
                        name="New", x=adj_cats,
                        y=[cat_baseline[c] * (1 - reductions[c]) for c in adj_cats],
                        marker_color="#2ecc71", opacity=0.85,
                    ))
                    fig_sim.update_layout(
                        barmode="group", height=240,
                        margin=dict(t=10, b=10, l=0, r=0),
                        legend=dict(orientation="h", y=1.1),
                        plot_bgcolor="rgba(0,0,0,0)",
                        paper_bgcolor="rgba(0,0,0,0)",
                        font=dict(color=t['lp']),
                        yaxis_title=f"Avg {sym}/month",
                    )
                    st.plotly_chart(fig_sim, use_container_width=True)

                if st.button("Reset Sliders", key="sim_reset", type="secondary"):
                    for cat in cat_baseline:
                        st.session_state[f"sim_{cat}"] = 0
                    st.rerun()


# ------------------------------------------------------------------ #
#  PANEL — Manual Entry                                                #
# ------------------------------------------------------------------ #
# ------------------------------------------------------------------ #
#  ACCOUNTS PANEL (T015 — manual balance tracking)                     #
# ------------------------------------------------------------------ #
def _panel_accounts():
    from database.repos import account_repo
    from pipeline.net_worth import compute_net_worth

    _panel_header(
        "🏦 Accounts",
        "Track current balances across your bank, credit, and investment accounts",
    )
    t = _tv()
    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    sym     = st.session_state.get("currency_symbol", "$")

    # ── Load ──
    with get_conn(user_id) as conn:
        accts = account_repo.list_accounts(conn, user_id)
    snapshot = compute_net_worth(user_id)

    # ── Net Worth Snapshot (T022) + Add button ──────────────────────── #
    _render_net_worth_snapshot(t, sym, snapshot)
    btn_col, _ = st.columns([1.6, 6])
    with btn_col:
        if st.button("➕ Add Account", key="acct_add_btn",
                     use_container_width=True, type="primary"):
            st.session_state._show_acct_form = True

    st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

    # ── Add form (toggled) ──
    if st.session_state.get("_show_acct_form"):
        with st.form("acct_create_form", clear_on_submit=True):
            st.markdown(f"<div style='font-weight:700;color:{t['t']};margin-bottom:10px'>"
                        "New account</div>", unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            with c1:
                nick = st.text_input("Nickname", placeholder="My Checking")
                bank = st.text_input("Bank", placeholder="bofa, amex, chase…")
            with c2:
                acct_type = st.selectbox(
                    "Type",
                    ["checking", "savings", "credit_card", "investment", "other"],
                )
                last4 = st.text_input("Last 4 digits (optional)", max_chars=4)
            with c3:
                opening_balance = st.number_input(
                    "Current balance", value=0.0, step=100.0, format="%.2f",
                )
            sa, sc = st.columns([1, 1])
            with sa:
                submitted = st.form_submit_button("Create", type="primary", use_container_width=True)
            with sc:
                cancel = st.form_submit_button("Cancel", use_container_width=True)
            if submitted:
                try:
                    with get_conn(user_id) as conn:
                        account_repo.create_account(
                            conn,
                            user_id=user_id,
                            bank=(bank or "").strip().lower() or "unknown",
                            account_type=acct_type,
                            last4=last4.strip() or None,
                            nickname=(nick or "").strip() or None,
                            current_balance=float(opening_balance),
                        )
                    st.session_state._show_acct_form = False
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Could not create account: {exc}")
            elif cancel:
                st.session_state._show_acct_form = False
                st.rerun()

    # ── Account cards ──
    if not accts:
        st.markdown(
            f"<div style='padding:32px;border:1px dashed {t['ac15']};border-radius:14px;"
            f"text-align:center;color:{t['t40']}'>"
            f"No accounts yet. Click <b>Add Account</b> to create your first one.</div>",
            unsafe_allow_html=True,
        )
        return

    _ACCT_LABELS = {
        "checking":    "Checking",
        "savings":     "Savings",
        "credit_card": "Credit Card",
        "investment":  "Investment",
        "other":       "Other",
    }

    for a in accts:
        with st.container():
            cols = st.columns([3, 2, 2, 1.2, 1.2])
            label   = a.get("nickname") or f"{a['bank'].upper()} {_ACCT_LABELS.get(a['account_type'], '')}"
            type_t  = _ACCT_LABELS.get(a["account_type"], a["account_type"])
            last4_t = f"•••• {a['last4']}" if a.get("last4") else ""
            bal     = a["current_balance"]
            bal_color = t["t"] if a["account_type"] != "credit_card" else "#ff6b6b"

            with cols[0]:
                st.markdown(
                    f"<div style='font-weight:700;color:{t['t']};font-size:1.05rem'>{label}</div>"
                    f"<div style='color:{t['t40']};font-size:0.8rem;margin-top:4px'>"
                    f"{a['bank'].upper()} · {type_t} {last4_t}</div>",
                    unsafe_allow_html=True,
                )
            with cols[1]:
                st.markdown(
                    f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                    f"letter-spacing:0.1em;margin-bottom:4px'>Balance</div>"
                    f"<div style='font-size:1.4rem;font-weight:700;color:{bal_color}'>"
                    f"{sym}{bal:,.2f}</div>",
                    unsafe_allow_html=True,
                )
            with cols[2]:
                st.markdown(
                    f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                    f"letter-spacing:0.1em;margin-bottom:4px'>Updated</div>"
                    f"<div style='color:{t['t']};font-size:0.9rem'>"
                    f"{a['balance_updated_at'][:10]}</div>",
                    unsafe_allow_html=True,
                )
            with cols[3]:
                if st.button("Edit", key=f"acct_edit_{a['id']}", use_container_width=True):
                    st.session_state[f"_edit_acct_{a['id']}"] = True
            with cols[4]:
                if st.button("Delete", key=f"acct_del_{a['id']}", use_container_width=True):
                    with get_conn(user_id) as conn:
                        account_repo.delete_account(conn, user_id, a["id"])
                    st.rerun()

            # Edit panel
            if st.session_state.get(f"_edit_acct_{a['id']}"):
                with st.form(f"acct_edit_form_{a['id']}", clear_on_submit=False):
                    e1, e2, e3 = st.columns([2, 2, 1])
                    with e1:
                        new_balance = st.number_input(
                            "New balance", value=float(bal), step=100.0, format="%.2f",
                            key=f"acct_bal_{a['id']}",
                        )
                    with e2:
                        new_nick = st.text_input(
                            "Nickname", value=a.get("nickname", ""),
                            key=f"acct_nick_{a['id']}",
                        )
                    with e3:
                        save = st.form_submit_button("Save", type="primary", use_container_width=True)
                    if save:
                        with get_conn(user_id) as conn:
                            if new_nick != a.get("nickname", ""):
                                account_repo.update_account(
                                    conn, user_id, a["id"], nickname=new_nick or None,
                                )
                            if abs(new_balance - float(bal)) > 0.001:
                                account_repo.update_balance(
                                    conn, user_id, a["id"], float(new_balance),
                                )
                        st.session_state[f"_edit_acct_{a['id']}"] = False
                        st.rerun()
            st.markdown(
                f"<hr style='border:none;border-top:1px solid {t['ac15']};margin:14px 0' />",
                unsafe_allow_html=True,
            )


# ------------------------------------------------------------------ #
#  DEBTS PANEL (T017 — loans, EMIs, credit-card debts)                 #
# ------------------------------------------------------------------ #
def _panel_debts():
    from database.repos import debt_repo

    _panel_header(
        "💳 Debts & EMIs",
        "Track loan balances, interest rates, and monthly payment obligations",
    )
    t = _tv()
    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    sym     = st.session_state.get("currency_symbol", "$")

    # ── Load ──
    with get_conn(user_id) as conn:
        debts = debt_repo.list_debts(conn, user_id)
        total_out = debt_repo.total_outstanding(conn, user_id)
        total_emi = debt_repo.total_monthly_emi(conn, user_id)

    # ── Header: aggregates + add button ──
    h1, h2, _, b_col = st.columns([3, 3, 2, 1.6])
    with h1:
        st.markdown(
            f"<div style='font-size:0.7rem;letter-spacing:0.18em;text-transform:uppercase;"
            f"color:{t['t40']};margin-bottom:6px'>Total Outstanding</div>"
            f"<div style='font-size:1.9rem;font-weight:800;color:#ff6b6b;line-height:1'>"
            f"{sym}{total_out:,.2f}</div>",
            unsafe_allow_html=True,
        )
    with h2:
        st.markdown(
            f"<div style='font-size:0.7rem;letter-spacing:0.18em;text-transform:uppercase;"
            f"color:{t['t40']};margin-bottom:6px'>Monthly EMI Burden</div>"
            f"<div style='font-size:1.9rem;font-weight:800;color:{t['t']};line-height:1'>"
            f"{sym}{total_emi:,.2f}</div>",
            unsafe_allow_html=True,
        )
    with b_col:
        if st.button("➕ Add Debt", key="debt_add_btn",
                     use_container_width=True, type="primary"):
            st.session_state._show_debt_form = True

    st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

    _TYPE_LABELS = {
        "home":        "Home Loan",
        "car":         "Car Loan",
        "personal":    "Personal Loan",
        "credit_card": "Credit Card Debt",
        "student":     "Student Loan",
        "other":       "Other",
    }

    # ── Add form ──
    if st.session_state.get("_show_debt_form"):
        with st.form("debt_create_form", clear_on_submit=True):
            st.markdown(
                f"<div style='font-weight:700;color:{t['t']};margin-bottom:10px'>"
                "New debt</div>",
                unsafe_allow_html=True,
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                d_name   = st.text_input("Name", placeholder="HDFC Home Loan")
                d_lender = st.text_input("Lender", placeholder="HDFC Bank")
            with c2:
                d_type   = st.selectbox("Type", list(_TYPE_LABELS.keys()),
                                        format_func=lambda x: _TYPE_LABELS[x])
                d_princ  = st.number_input("Principal", value=0.0,
                                           step=10000.0, format="%.2f")
            with c3:
                d_bal    = st.number_input("Current balance", value=0.0,
                                           step=10000.0, format="%.2f")
                d_rate   = st.number_input("Interest rate (%)", value=0.0,
                                           step=0.25, format="%.3f")
            c4, c5, c6 = st.columns(3)
            with c4:
                d_emi      = st.number_input("EMI / month", value=0.0,
                                             step=500.0, format="%.2f")
            with c5:
                d_due_day  = st.number_input("EMI due day (1-28)",
                                             min_value=1, max_value=28, value=5)
            with c6:
                d_tenure   = st.number_input("Tenure (months)",
                                             min_value=0, value=0, step=12)
            d_notes = st.text_area("Notes", placeholder="Anything to remember…",
                                   height=68)
            sa, sc = st.columns([1, 1])
            with sa:
                submitted = st.form_submit_button(
                    "Create", type="primary", use_container_width=True,
                )
            with sc:
                cancel = st.form_submit_button("Cancel", use_container_width=True)
            if submitted:
                if not d_name.strip():
                    st.error("Name is required.")
                else:
                    try:
                        with get_conn(user_id) as conn:
                            debt_repo.create_debt(
                                conn,
                                user_id=user_id,
                                name=d_name.strip(),
                                debt_type=d_type,
                                lender=d_lender.strip() or None,
                                principal_amount=float(d_princ),
                                current_balance=float(d_bal),
                                interest_rate_pct=float(d_rate),
                                emi_amount=float(d_emi),
                                emi_due_day=int(d_due_day),
                                tenure_months=int(d_tenure) or None,
                                notes=d_notes.strip() or None,
                            )
                        st.session_state._show_debt_form = False
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
                    except Exception as exc:
                        st.error(f"Could not create debt: {exc}")
            elif cancel:
                st.session_state._show_debt_form = False
                st.rerun()

    # ── Empty state ──
    if not debts:
        st.markdown(
            f"<div style='padding:32px;border:1px dashed {t['ac15']};border-radius:14px;"
            f"text-align:center;color:{t['t40']}'>"
            f"No debts tracked yet. Click <b>Add Debt</b> to start.</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Debt cards ──
    for d in debts:
        label   = d["name"]
        type_t  = _TYPE_LABELS.get(d["debt_type"], d["debt_type"])
        lender  = d.get("lender") or "—"
        bal     = d["current_balance"]
        emi     = d["emi_amount"]
        rate    = d["interest_rate_pct"]
        due_day = d.get("emi_due_day")

        cols = st.columns([3, 2, 2, 1.5, 1.2, 1.2])
        with cols[0]:
            st.markdown(
                f"<div style='font-weight:700;color:{t['t']};font-size:1.05rem'>{label}</div>"
                f"<div style='color:{t['t40']};font-size:0.8rem;margin-top:4px'>"
                f"{type_t} · {lender}</div>",
                unsafe_allow_html=True,
            )
        with cols[1]:
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>Outstanding</div>"
                f"<div style='font-size:1.3rem;font-weight:700;color:#ff6b6b'>"
                f"{sym}{bal:,.2f}</div>",
                unsafe_allow_html=True,
            )
        with cols[2]:
            due_txt = f" · due {due_day}" if due_day else ""
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>EMI / month{due_txt}</div>"
                f"<div style='font-size:1.3rem;font-weight:700;color:{t['t']}'>"
                f"{sym}{emi:,.2f}</div>",
                unsafe_allow_html=True,
            )
        with cols[3]:
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>Rate</div>"
                f"<div style='color:{t['t']};font-size:0.95rem;font-weight:600'>"
                f"{rate:.3f}%</div>",
                unsafe_allow_html=True,
            )
        with cols[4]:
            if st.button("Edit", key=f"debt_edit_{d['id']}", use_container_width=True):
                st.session_state[f"_edit_debt_{d['id']}"] = True
        with cols[5]:
            if st.button("Delete", key=f"debt_del_{d['id']}", use_container_width=True):
                with get_conn(user_id) as conn:
                    debt_repo.delete_debt(conn, user_id, d["id"])
                st.rerun()

        # Inline edit form
        if st.session_state.get(f"_edit_debt_{d['id']}"):
            with st.form(f"debt_edit_form_{d['id']}", clear_on_submit=False):
                e1, e2, e3, e4 = st.columns([2, 2, 2, 1])
                with e1:
                    new_balance = st.number_input(
                        "Current balance", value=float(bal), step=1000.0,
                        format="%.2f", key=f"debt_bal_{d['id']}",
                    )
                with e2:
                    new_emi = st.number_input(
                        "EMI", value=float(emi), step=500.0, format="%.2f",
                        key=f"debt_emi_{d['id']}",
                    )
                with e3:
                    new_rate = st.number_input(
                        "Rate (%)", value=float(rate), step=0.25,
                        format="%.3f", key=f"debt_rate_{d['id']}",
                    )
                with e4:
                    save = st.form_submit_button(
                        "Save", type="primary", use_container_width=True,
                    )
                if save:
                    try:
                        with get_conn(user_id) as conn:
                            patch_kwargs = {}
                            if abs(new_emi - float(emi)) > 0.001:
                                patch_kwargs["emi_amount"] = float(new_emi)
                            if abs(new_rate - float(rate)) > 0.001:
                                patch_kwargs["interest_rate_pct"] = float(new_rate)
                            if patch_kwargs:
                                debt_repo.update_debt(conn, user_id, d["id"], **patch_kwargs)
                            if abs(new_balance - float(bal)) > 0.001:
                                debt_repo.update_balance(
                                    conn, user_id, d["id"], float(new_balance),
                                )
                        st.session_state[f"_edit_debt_{d['id']}"] = False
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        st.markdown(
            f"<hr style='border:none;border-top:1px solid {t['ac15']};margin:14px 0' />",
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------ #
#  SUBSCRIPTIONS PANEL (T019 — user-managed recurring bills)           #
# ------------------------------------------------------------------ #
def _panel_subscriptions():
    from datetime import date as _date
    from database.repos import subscription_repo

    _panel_header(
        "🔁 Subscriptions",
        "Track recurring bills and monthly subscription burden",
    )
    t = _tv()
    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    sym     = st.session_state.get("currency_symbol", "$")

    # ── Load ──
    with get_conn(user_id) as conn:
        subs = subscription_repo.list_subscriptions(conn, user_id)
        total_monthly = subscription_repo.total_monthly_cost(conn, user_id)
        n_active = subscription_repo.active_count(conn, user_id)

    # ── Header ──
    h1, h2, _, b_col = st.columns([3, 3, 2, 1.6])
    with h1:
        st.markdown(
            f"<div style='font-size:0.7rem;letter-spacing:0.18em;text-transform:uppercase;"
            f"color:{t['t40']};margin-bottom:6px'>Monthly Burden (active)</div>"
            f"<div style='font-size:1.9rem;font-weight:800;color:{t['t']};line-height:1'>"
            f"{sym}{total_monthly:,.2f}</div>",
            unsafe_allow_html=True,
        )
    with h2:
        st.markdown(
            f"<div style='font-size:0.7rem;letter-spacing:0.18em;text-transform:uppercase;"
            f"color:{t['t40']};margin-bottom:6px'>Active Subscriptions</div>"
            f"<div style='font-size:1.9rem;font-weight:800;color:{t['t']};line-height:1'>"
            f"{n_active}</div>",
            unsafe_allow_html=True,
        )
    with b_col:
        if st.button("➕ Add Subscription", key="sub_add_btn",
                     use_container_width=True, type="primary"):
            st.session_state._show_sub_form = True

    st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

    _CYCLE_LABELS = {
        "weekly":    "Weekly",
        "monthly":   "Monthly",
        "quarterly": "Quarterly",
        "yearly":    "Yearly",
    }
    _STATUS_COLOR = {
        "active":    "#00d68f",
        "paused":    "#ffb000",
        "cancelled": t['t40'],
    }

    # ── Add form ──
    if st.session_state.get("_show_sub_form"):
        with st.form("sub_create_form", clear_on_submit=True):
            st.markdown(
                f"<div style='font-weight:700;color:{t['t']};margin-bottom:10px'>"
                "New subscription</div>",
                unsafe_allow_html=True,
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                s_name     = st.text_input("Name", placeholder="Netflix Premium")
                s_merchant = st.text_input("Merchant (on statement)",
                                           placeholder="NETFLIX.COM")
            with c2:
                s_amount   = st.number_input("Amount per billing", value=0.0,
                                             step=1.0, format="%.2f")
                s_cycle    = st.selectbox("Billing cycle",
                                          list(_CYCLE_LABELS.keys()),
                                          format_func=lambda x: _CYCLE_LABELS[x],
                                          index=1)  # monthly default
            with c3:
                s_next_due = st.date_input("Next due date", value=None,
                                           key="sub_next_due_create")
                s_category = st.text_input("Category", placeholder="Entertainment")
            s_notes = st.text_area("Notes", placeholder="Anything to remember…",
                                   height=68)
            sa, sc = st.columns([1, 1])
            with sa:
                submitted = st.form_submit_button(
                    "Create", type="primary", use_container_width=True,
                )
            with sc:
                cancel = st.form_submit_button("Cancel", use_container_width=True)
            if submitted:
                if not s_name.strip():
                    st.error("Name is required.")
                else:
                    try:
                        with get_conn(user_id) as conn:
                            subscription_repo.create_subscription(
                                conn,
                                user_id=user_id,
                                name=s_name.strip(),
                                merchant=s_merchant.strip() or None,
                                amount=float(s_amount),
                                billing_cycle=s_cycle,
                                next_due_date=s_next_due if s_next_due else None,
                                category=s_category.strip() or None,
                                notes=s_notes.strip() or None,
                            )
                        st.session_state._show_sub_form = False
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
                    except Exception as exc:
                        st.error(f"Could not create subscription: {exc}")
            elif cancel:
                st.session_state._show_sub_form = False
                st.rerun()

    # ── Empty state ──
    if not subs:
        st.markdown(
            f"<div style='padding:32px;border:1px dashed {t['ac15']};border-radius:14px;"
            f"text-align:center;color:{t['t40']}'>"
            f"No subscriptions tracked yet. Click <b>Add Subscription</b> to start."
            f"<br/><span style='font-size:0.85rem'>Tip: open the analytics dashboard's "
            f"🔁 Subscriptions tab to see auto-detected recurring charges.</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Subscription cards ──
    today = _date.today()
    for s in subs:
        label    = s["name"]
        merchant = s.get("merchant") or "—"
        amt      = s["amount"]
        cycle_t  = _CYCLE_LABELS.get(s["billing_cycle"], s["billing_cycle"])
        monthly  = s["monthly_cost"]
        st_color = _STATUS_COLOR.get(s["status"], t["t"])
        next_due = s.get("next_due_date")

        # Days remaining text
        if next_due:
            try:
                dd = _date.fromisoformat(next_due)
                delta_days = (dd - today).days
                if delta_days < 0:
                    due_text = f"overdue by {abs(delta_days)}d"
                    due_color = "#ff4d6d"
                elif delta_days == 0:
                    due_text = "due today"
                    due_color = "#ff4d6d"
                elif delta_days <= 7:
                    due_text = f"in {delta_days}d"
                    due_color = "#ffb000"
                else:
                    due_text = f"in {delta_days}d"
                    due_color = t["t"]
                due_display = f"{next_due} · <b style='color:{due_color}'>{due_text}</b>"
            except ValueError:
                due_display = next_due
        else:
            due_display = "<span style='color:#888'>—</span>"

        cols = st.columns([3, 2, 2, 1.5, 1.2, 1.2])
        with cols[0]:
            cat_chip = (
                f"<span style='background:{t['ac20']};color:{t['t']};"
                f"padding:2px 8px;border-radius:6px;font-size:0.72rem;"
                f"margin-left:6px'>{s['category']}</span>"
                if s.get("category") else ""
            )
            st.markdown(
                f"<div style='font-weight:700;color:{t['t']};font-size:1.05rem'>"
                f"{label}{cat_chip}</div>"
                f"<div style='color:{t['t40']};font-size:0.8rem;margin-top:4px'>"
                f"{merchant}</div>",
                unsafe_allow_html=True,
            )
        with cols[1]:
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>Amount · {cycle_t}</div>"
                f"<div style='font-size:1.2rem;font-weight:700;color:{t['t']}'>"
                f"{sym}{amt:,.2f}</div>"
                f"<div style='color:{t['t40']};font-size:0.72rem;margin-top:2px'>"
                f"({sym}{monthly:,.2f}/mo)</div>",
                unsafe_allow_html=True,
            )
        with cols[2]:
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>Next Due</div>"
                f"<div style='color:{t['t']};font-size:0.9rem'>{due_display}</div>",
                unsafe_allow_html=True,
            )
        with cols[3]:
            st.markdown(
                f"<div style='font-size:0.7rem;color:{t['t40']};text-transform:uppercase;"
                f"letter-spacing:0.1em;margin-bottom:4px'>Status</div>"
                f"<span style='background:{st_color}22;color:{st_color};"
                f"font-weight:600;font-size:0.72rem;padding:3px 10px;"
                f"border-radius:999px;letter-spacing:0.06em;text-transform:uppercase'>"
                f"{s['status']}</span>",
                unsafe_allow_html=True,
            )
        with cols[4]:
            if st.button("Edit", key=f"sub_edit_{s['id']}", use_container_width=True):
                st.session_state[f"_edit_sub_{s['id']}"] = True
        with cols[5]:
            if st.button("Delete", key=f"sub_del_{s['id']}", use_container_width=True):
                with get_conn(user_id) as conn:
                    subscription_repo.delete_subscription(conn, user_id, s["id"])
                st.rerun()

        # Inline edit
        if st.session_state.get(f"_edit_sub_{s['id']}"):
            with st.form(f"sub_edit_form_{s['id']}", clear_on_submit=False):
                e1, e2, e3, e4 = st.columns([2, 2, 2, 1])
                with e1:
                    new_amt = st.number_input(
                        "Amount", value=float(amt), step=1.0, format="%.2f",
                        key=f"sub_amt_{s['id']}",
                    )
                with e2:
                    new_status = st.selectbox(
                        "Status", ["active", "paused", "cancelled"],
                        index=["active", "paused", "cancelled"].index(s["status"]),
                        key=f"sub_st_{s['id']}",
                    )
                with e3:
                    new_due = st.date_input(
                        "Next due",
                        value=_date.fromisoformat(next_due) if next_due else None,
                        key=f"sub_due_{s['id']}",
                    )
                with e4:
                    save = st.form_submit_button(
                        "Save", type="primary", use_container_width=True,
                    )
                if save:
                    try:
                        with get_conn(user_id) as conn:
                            patch_kwargs: dict = {}
                            if abs(new_amt - float(amt)) > 0.001:
                                patch_kwargs["amount"] = float(new_amt)
                            if new_status != s["status"]:
                                patch_kwargs["status"] = new_status
                            if new_due and (not next_due or new_due.isoformat() != next_due):
                                patch_kwargs["next_due_date"] = new_due
                            if patch_kwargs:
                                subscription_repo.update_subscription(
                                    conn, user_id, s["id"], **patch_kwargs,
                                )
                        st.session_state[f"_edit_sub_{s['id']}"] = False
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        st.markdown(
            f"<hr style='border:none;border-top:1px solid {t['ac15']};margin:14px 0' />",
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------ #
#  EXPORT PANEL (T020 — Excel + PDF downloads)                         #
# ------------------------------------------------------------------ #
def _panel_export():
    from pipeline import exporter

    _panel_header(
        "📥 Export",
        "Download your transactions and summaries as Excel or PDF",
    )
    t = _tv()
    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    sym     = st.session_state.get("currency_symbol", "$")

    # Figure out which months are available so the user can scope the export
    txns = _load_transactions()
    available_months = (
        sorted(txns["year_month"].unique())
        if not txns.empty and "year_month" in txns.columns
        else []
    )

    if not available_months:
        st.markdown(
            f"<div style='padding:32px;border:1px dashed {t['ac15']};border-radius:14px;"
            f"text-align:center;color:{t['t40']}'>"
            f"No transactions yet — upload a bank statement first.</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Period scope ──
    scope_options = ["Latest month", "Last 3 months", "Last 6 months", "All time", "Custom"]
    c1, c2 = st.columns([1, 2])
    with c1:
        scope = st.selectbox("Period", options=scope_options, index=0, key="export_scope")

    custom_pick: list[str] = []
    with c2:
        if scope == "Custom":
            custom_pick = st.multiselect(
                "Pick months",
                options=available_months,
                default=[available_months[-1]],
                key="export_custom_months",
            )

    if scope == "Latest month":
        months = [available_months[-1]]
    elif scope == "Last 3 months":
        months = available_months[-3:]
    elif scope == "Last 6 months":
        months = available_months[-6:]
    elif scope == "All time":
        months = None  # exporter treats None as all-time
    else:
        months = sorted(custom_pick) if custom_pick else [available_months[-1]]

    # ── Preview block ──
    preview_label = "All time" if months is None else (
        months[0] if len(months) == 1 else f"{months[0]} → {months[-1]}"
    )
    preview_txn_count = (
        int(txns["year_month"].isin(months).sum())
        if months is not None and "year_month" in txns.columns
        else int(len(txns))
    )
    st.markdown(
        f"<div style='padding:14px 18px;background:{t['t025']};border:1px solid {t['ac15']};"
        f"border-radius:12px;margin:14px 0 22px;color:{t['t']};font-size:0.92rem'>"
        f"📅 <b>{preview_label}</b> · {preview_txn_count} transactions will be included"
        f"</div>",
        unsafe_allow_html=True,
    )

    # ── Build + download buttons ──
    bc1, bc2, _ = st.columns([1, 1, 2])

    with bc1:
        if st.button("📊 Build Excel", key="export_build_xlsx",
                     use_container_width=True, type="primary"):
            with st.spinner("Building workbook…"):
                try:
                    payload = exporter.build_excel_workbook(user_id, months=months)
                    st.session_state._export_xlsx_bytes = payload
                    st.session_state._export_xlsx_name = exporter.excel_filename(user_id, months)
                except Exception as exc:
                    st.error(f"Excel build failed: {exc}")
                    st.session_state.pop("_export_xlsx_bytes", None)

    with bc2:
        if st.button("📄 Build PDF Report", key="export_build_pdf",
                     use_container_width=True, type="primary"):
            with st.spinner("Rendering PDF…"):
                try:
                    payload = exporter.build_pdf_report(
                        user_id, months=months, currency_symbol=sym,
                    )
                    st.session_state._export_pdf_bytes = payload
                    st.session_state._export_pdf_name = exporter.pdf_filename(user_id, months)
                except Exception as exc:
                    st.error(f"PDF build failed: {exc}")
                    st.session_state.pop("_export_pdf_bytes", None)

    # Render the download buttons separately so they persist across reruns
    if st.session_state.get("_export_xlsx_bytes"):
        st.download_button(
            "⬇️ Download Excel",
            data=st.session_state["_export_xlsx_bytes"],
            file_name=st.session_state["_export_xlsx_name"],
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="export_dl_xlsx",
            use_container_width=True,
        )
    if st.session_state.get("_export_pdf_bytes"):
        st.download_button(
            "⬇️ Download PDF",
            data=st.session_state["_export_pdf_bytes"],
            file_name=st.session_state["_export_pdf_name"],
            mime="application/pdf",
            key="export_dl_pdf",
            use_container_width=True,
        )


def _panel_manual():
    _panel_header(
        "✏️ Manual Entry",
        "Log cash income or expenses not captured in card statements",
    )
    t = _tv()

    user    = st.session_state.get("user", {})
    user_id = user.get("id", "default")
    sym     = st.session_state.get("currency_symbol", "$")

    tab_add, tab_history = st.tabs(["➕ Add Transaction", "📋 History"])

    # ── ADD TRANSACTION ─────────────────────────────────────────────── #
    with tab_add:
        txn_type = st.radio(
            "Type",
            ["Expense", "Income"],
            horizontal=True,
            key="manual_type",
        )
        is_income = (txn_type == "Income")

        col_a, col_b = st.columns(2)
        with col_a:
            m_date = st.date_input("Date", value=datetime.today(), key="manual_date")
            m_desc = st.text_input(
                "Description",
                placeholder="e.g. Grocery run, Monthly salary…",
                key="manual_desc",
            )
        with col_b:
            m_amount = st.number_input(
                f"Amount ({sym})",
                min_value=0.01, value=100.0, step=10.0, format="%.2f",
                key="manual_amount",
            )
            cats = INCOME_CATEGORIES if is_income else EXPENSE_CATEGORIES
            m_cat = st.selectbox("Category", cats, key="manual_cat")

        m_mode = "N/A"
        if not is_income:
            m_mode = st.selectbox(
                "Payment Mode", PAYMENT_MODES, key="manual_mode",
            )

        if st.button("Save Transaction →", type="primary", key="btn_manual_save"):
            if not m_desc.strip():
                st.error("Please enter a description.")
            else:
                add_transaction(
                    user_id=user_id,
                    date=datetime.combine(m_date, datetime.min.time()),
                    description=m_desc,
                    amount=m_amount,
                    category=m_cat,
                    transaction_type="income" if is_income else "expense",
                    payment_mode=m_mode,
                )
                # Rebuild Gold so analytics reflects the new entry immediately
                with st.spinner("Updating dashboard…"):
                    rebuild_gold(user_id=user_id, use_azure=False)
                st.success(
                    f"{'Income' if is_income else 'Expense'} of {_fmt(m_amount)} "
                    f"saved under **{m_cat}**."
                )
                st.rerun()

    # ── HISTORY ─────────────────────────────────────────────────────── #
    with tab_history:
        df = load_manual(user_id)

        if df.empty:
            st.info("No manual transactions yet — add one in the tab above.")
            return

        # Filter controls
        flt_col, _ = st.columns([1, 3])
        with flt_col:
            flt = st.selectbox(
                "Show", ["All", "Income only", "Expenses only"], key="manual_flt"
            )

        if flt == "Income only":
            df = df[df["transaction_type"] == "income"]
        elif flt == "Expenses only":
            df = df[df["transaction_type"] == "expense"]

        if df.empty:
            st.info("No transactions match the selected filter.")
            return

        # Summary chips
        inc_total = float(df[df["transaction_type"] == "income"]["amount"].sum())
        exp_total = float(df[df["transaction_type"] == "expense"]["amount"].sum())
        net       = inc_total - exp_total
        net_color = "#2ecc71" if net >= 0 else "#e74c3c"

        m1, m2, m3 = st.columns(3)
        with m1: st.metric("Total Income", _fmt(inc_total))
        with m2: st.metric("Total Expenses", _fmt(exp_total))
        with m3:
            st.markdown(
                f"<div style='background:{t['t03']};border:1px solid "
                f"{t['ac15']};border-radius:14px;padding:18px 20px'>"
                f"<div style='font-size:0.78rem;color:{t['t45']}'>Net</div>"
                f"<div style='font-size:1.5rem;font-weight:700;color:{net_color}'>"
                f"{_fmt(abs(net))}</div>"
                f"<div style='font-size:0.75rem;color:{t['t35']}'>"
                f"{'surplus' if net >= 0 else 'deficit'}</div></div>",
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

        # Transaction rows
        for _, row in df.sort_values("date", ascending=False).iterrows():
            txn_id  = row["id"]
            is_inc  = row["transaction_type"] == "income"
            amt_clr = "#2ecc71" if is_inc else t['lp']
            sign    = "+" if is_inc else "−"
            badge   = (
                "<span style='background:rgba(46,204,113,0.15);color:#2ecc71;"
                "border-radius:6px;padding:2px 8px;font-size:0.75rem'>Income</span>"
                if is_inc else
                f"<span style='background:{t['ac15']};color:{t['lp']};"
                "border-radius:6px;padding:2px 8px;font-size:0.75rem'>Expense</span>"
            )
            mode_str = (
                f"<span style='color:{t['t35']};font-size:0.78rem'>"
                f"· {row.get('payment_mode','')}</span>"
                if not is_inc and row.get("payment_mode", "") not in ("", "N/A")
                else ""
            )

            st.markdown(
                f"""
                <div style="background:{t['t03']};
                            border:1px solid {t['ac13']};
                            border-radius:12px;padding:13px 16px;margin-bottom:6px;
                            display:flex;align-items:center;justify-content:space-between">
                  <div style="flex:1">
                    <div style="display:flex;align-items:center;gap:10px;margin-bottom:3px">
                      {badge}
                      <span style="font-weight:600;color:{t['t']}">{row['description']}</span>
                    </div>
                    <div style="font-size:0.8rem;color:{t['t40']}">
                      {str(row['date'])[:10]} &nbsp;·&nbsp; {row['category']} {mode_str}
                    </div>
                  </div>
                  <div style="font-size:1.1rem;font-weight:700;color:{amt_clr};
                              margin-right:16px;white-space:nowrap">
                    {sign} {_fmt(row['amount'])}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if st.session_state.get(f"confirm_del_manual_{txn_id}"):
                c_yes, c_no, _ = st.columns([1, 1, 4])
                with c_yes:
                    if st.button("✅ Delete", key=f"yes_m_{txn_id}",
                                 type="primary", use_container_width=True):
                        delete_transaction(user_id, txn_id)
                        rebuild_gold(user_id=user_id, use_azure=False)
                        st.session_state.pop(f"confirm_del_manual_{txn_id}", None)
                        st.rerun()
                with c_no:
                    if st.button("❌ Cancel", key=f"no_m_{txn_id}",
                                 type="secondary", use_container_width=True):
                        st.session_state.pop(f"confirm_del_manual_{txn_id}", None)
                        st.rerun()
            else:
                _, del_col = st.columns([12, 1])
                with del_col:
                    if st.button("🗑", key=f"del_m_{txn_id}", help="Delete"):
                        st.session_state[f"confirm_del_manual_{txn_id}"] = True
                        st.rerun()


# ------------------------------------------------------------------ #
#  ENTRY POINT                                                         #
# ------------------------------------------------------------------ #
def show_home_dashboard():
    """Route to the correct panel based on session state."""
    st.markdown(_home_css(), unsafe_allow_html=True)
    _render_sidebar()

    panel = st.session_state.get("active_panel")
    if   panel == "upload":    _panel_upload()
    elif panel == "manual":    _panel_manual()
    elif panel == "goals":     _panel_goals()
    elif panel == "tracker":   _panel_tracker()
    elif panel == "accounts":  _panel_accounts()
    elif panel == "debts":     _panel_debts()
    elif panel == "subscriptions": _panel_subscriptions()
    elif panel == "export":    _panel_export()
    else:                      _render_home()
