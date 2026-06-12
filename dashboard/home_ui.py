"""
SpendTrail — Home page, login, signup, and OTP verification UI.
"""

import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))
from dashboard.auth import (
    check_lockout,
    clear_failed_attempts,
    find_user,
    generate_otp,
    get_google_oauth_url,
    handle_oauth_callback,
    record_failed_attempt,
    register_user,
    send_otp_email,
    send_password_reset_email,
    update_password,
    verify_otp_code,
    verify_password_login,
)

# ------------------------------------------------------------------ #
#  CONSTANTS                                                           #
# ------------------------------------------------------------------ #
# ------------------------------------------------------------------ #
#  CURRENCY OPTIONS                                                    #
# ------------------------------------------------------------------ #
CURRENCIES = {
    "$ USD":   ("USD", "$"),
    "₹ INR":   ("INR", "₹"),
    "€ EUR":   ("EUR", "€"),
    "£ GBP":   ("GBP", "£"),
    "A$ AUD":  ("AUD", "A$"),
    "C$ CAD":  ("CAD", "C$"),
    "S$ SGD":  ("SGD", "S$"),
    "د.إ AED": ("AED", "د.إ"),
}
CURRENCY_LABELS = list(CURRENCIES.keys())


def _apply_currency(currency_code: str) -> None:
    """Set currency_symbol in session state from a stored currency code."""
    for label, (code, sym) in CURRENCIES.items():
        if code == currency_code:
            st.session_state["currency_symbol"] = sym
            st.session_state["currency_code"]   = code
            return
    st.session_state["currency_symbol"] = "$"
    st.session_state["currency_code"]   = "USD"


# US/Canada first, then alphabetical by region
COUNTRY_CODES = [
    ("+1",   "US / Canada"),
    ("+44",  "UK"),
    ("+61",  "Australia"),
    ("+64",  "New Zealand"),
    ("+91",  "India"),
    ("+92",  "Pakistan"),
    ("+94",  "Sri Lanka"),
    ("+880", "Bangladesh"),
    ("+65",  "Singapore"),
    ("+60",  "Malaysia"),
    ("+66",  "Thailand"),
    ("+62",  "Indonesia"),
    ("+63",  "Philippines"),
    ("+81",  "Japan"),
    ("+82",  "South Korea"),
    ("+86",  "China"),
    ("+852", "Hong Kong"),
    ("+971", "UAE"),
    ("+966", "Saudi Arabia"),
    ("+974", "Qatar"),
    ("+973", "Bahrain"),
    ("+49",  "Germany"),
    ("+33",  "France"),
    ("+39",  "Italy"),
    ("+34",  "Spain"),
    ("+31",  "Netherlands"),
    ("+46",  "Sweden"),
    ("+47",  "Norway"),
    ("+41",  "Switzerland"),
    ("+55",  "Brazil"),
    ("+52",  "Mexico"),
    ("+54",  "Argentina"),
    ("+27",  "South Africa"),
    ("+234", "Nigeria"),
    ("+254", "Kenya"),
]

CC_OPTIONS = [f"{code}  {name}" for code, name in COUNTRY_CODES]

# ------------------------------------------------------------------ #
#  THEME SYSTEM                                                        #
# ------------------------------------------------------------------ #
_DARK_TV = dict(
    bg="#0e0d0b", t="#eeede8",
    t55="rgba(255,255,255,.55)", t45="rgba(255,255,255,.45)",
    t40="rgba(255,255,255,.40)", t38="rgba(255,255,255,.38)",
    t35="rgba(255,255,255,.35)", t30="rgba(255,255,255,.30)",
    t28="rgba(255,255,255,.28)", t25="rgba(255,255,255,.25)",
    t24="rgba(255,255,255,.24)", t22="rgba(255,255,255,.22)",
    t20="rgba(255,255,255,.20)", t18="rgba(255,255,255,.18)",
    t12="rgba(255,255,255,.12)", t07="rgba(255,255,255,.07)",
    t06="rgba(255,255,255,.06)", t055="rgba(255,255,255,.055)",
    t05="rgba(255,255,255,.05)", t04="rgba(255,255,255,.04)",
    t03="rgba(255,255,255,.03)", t025="rgba(255,255,255,.025)",
    t02="rgba(255,255,255,.02)",
    ac35="rgba(124,106,255,.35)", ac30="rgba(124,106,255,.30)",
    ac25="rgba(124,106,255,.25)", ac22="rgba(124,106,255,.22)",
    ac20="rgba(124,106,255,.20)", ac15="rgba(124,106,255,.15)",
    ac13="rgba(124,106,255,.13)", ac12="rgba(124,106,255,.12)",
    ac10="rgba(124,106,255,.10)", ac08="rgba(124,106,255,.08)",
    ac07="rgba(124,106,255,.07)",
    lp="#c8c2f4", lp2="#b0aaec", lp3="#9a94da", lbl="#8888a4",
    sidebar="rgba(12,8,28,0.97)", sidebar_brd="rgba(110,92,220,.18)",
    toggle_icon="☀",
    input_bg="rgba(255,255,255,0.07)",
    success_text="#6effa8", error_text="#ff8080", warning_text="#ffb800",
)
_LIGHT_TV = dict(
    bg="#e4dfd1", t="#1a1916",
    t55="rgba(12,11,9,.68)", t45="rgba(12,11,9,.58)",
    t40="rgba(12,11,9,.52)", t38="rgba(12,11,9,.50)",
    t35="rgba(12,11,9,.46)", t30="rgba(12,11,9,.42)",
    t28="rgba(12,11,9,.38)", t25="rgba(12,11,9,.35)",
    t24="rgba(12,11,9,.32)", t22="rgba(12,11,9,.30)",
    t20="rgba(12,11,9,.27)", t18="rgba(12,11,9,.23)",
    t12="rgba(12,11,9,.18)", t07="rgba(12,11,9,.13)",
    t06="rgba(12,11,9,.10)", t055="rgba(12,11,9,.09)",
    t05="rgba(12,11,9,.08)", t04="rgba(12,11,9,.06)",
    # t03 is used for card/panel backgrounds — warm cream lift above the sand bg
    t03="rgba(255,252,243,0.82)", t025="rgba(255,252,243,0.60)",
    t02="rgba(255,252,243,0.40)",
    ac35="rgba(100,82,220,.45)", ac30="rgba(100,82,220,.40)",
    ac25="rgba(100,82,220,.36)", ac22="rgba(100,82,220,.32)",
    ac20="rgba(100,82,220,.28)", ac15="rgba(100,82,220,.30)",
    ac13="rgba(100,82,220,.22)", ac12="rgba(100,82,220,.20)",
    ac10="rgba(100,82,220,.16)", ac08="rgba(100,82,220,.13)",
    ac07="rgba(100,82,220,.10)",
    lp="#3d2db0", lp2="#5040c0", lp3="#6252cc", lbl="#5a5870",
    sidebar="rgba(205,200,186,0.99)", sidebar_brd="rgba(100,82,220,.25)",
    toggle_icon="🌙",
    input_bg="#f5f0e3",
    success_text="#156b3a", error_text="#b52b2b", warning_text="#7a4400",
)


def _tv() -> dict:
    """Return current theme values dict."""
    return _LIGHT_TV if st.session_state.get("theme") == "light" else _DARK_TV


def _toggle_theme():
    st.session_state.theme = "light" if st.session_state.get("theme") != "light" else "dark"
    st.rerun()


LOGO_SVG = """
<svg width="38" height="38" viewBox="0 0 38 38" fill="none" xmlns="http://www.w3.org/2000/svg">
  <circle cx="5"  cy="32" r="2.4" fill="#7c6aff" opacity="0.35"/>
  <circle cx="12" cy="26" r="2.4" fill="#7c6aff" opacity="0.50"/>
  <circle cx="19" cy="22" r="2.4" fill="#7c6aff" opacity="0.65"/>
  <path d="M5 32 L14 21 L20 26 L31 12" stroke="url(#gr)" stroke-width="3.2"
        stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="31" cy="12" r="4.5" fill="#00d4ff" opacity="0.95"/>
  <circle cx="31" cy="12" r="8"   fill="#00d4ff" opacity="0.14"/>
  <defs>
    <linearGradient id="gr" x1="5" y1="32" x2="31" y2="12" gradientUnits="userSpaceOnUse">
      <stop offset="0%"   stop-color="#7c6aff"/>
      <stop offset="100%" stop-color="#00d4ff"/>
    </linearGradient>
  </defs>
</svg>
"""

LOGO_HTML = f"""
<div style="display:flex;align-items:center;gap:10px">
  {LOGO_SVG}
  <span style="font-size:1.55rem;font-weight:900;letter-spacing:-0.5px;
               background:linear-gradient(90deg,#7c6aff,#00d4ff);
               -webkit-background-clip:text;-webkit-text-fill-color:transparent;
               background-clip:text">SpendTrail</span>
</div>
"""

# Google multicolor "G" logo — inline SVG used in the OAuth button
_GOOGLE_G_SVG = """
<svg width="18" height="18" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"
     style="flex-shrink:0;display:block">
  <path fill="#4285F4"
    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57
       c2.08-1.92 3.28-4.74 3.28-8.09z"/>
  <path fill="#34A853"
    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06
       -2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
  <path fill="#FBBC05"
    d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18
       C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
  <path fill="#EA4335"
    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1
       7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
</svg>
"""

# ------------------------------------------------------------------ #
#  CSS  (theme-aware, generated at render time)                        #
# ------------------------------------------------------------------ #
def _home_css() -> str:
    t = _tv()
    return f"""
<style>
.stApp {{ background: {t['bg']}; min-height: 100vh; }}
#MainMenu, footer, header {{ visibility: hidden; }}
.stDeployButton {{ display: none !important; }}
.block-container {{ padding-top: 1.4rem !important; padding-bottom: 2rem !important; }}
hr {{ border-color: {t['t07']} !important; }}

.stTabs [data-baseweb="tab-list"] {{
    background: {t['t03']} !important; border-radius: 12px !important;
    padding: 4px !important; gap: 4px !important;
    border: 1px solid {t['ac15']} !important; margin-bottom: 24px !important;
}}
.stTabs [data-baseweb="tab"] {{
    border-radius: 8px !important; color: {t['t45']} !important;
    font-weight: 500 !important; padding: 8px 20px !important;
}}
.stTabs [aria-selected="true"] {{
    background: rgba(124,106,255,0.25) !important; color: {t['lp2']} !important;
}}
.stTabs [data-baseweb="tab-border"] {{ display: none !important; }}

.stButton > button {{
    border-radius: 10px !important; font-weight: 600 !important;
    font-size: 0.9rem !important; padding: 10px 20px !important;
    transition: all 0.22s ease !important; white-space: nowrap !important;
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
    background: {t['ac08']} !important; color: {t['lp3']} !important;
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
    padding: 11px 14px !important;
    font-size: 0.95rem !important;
}}
.stTextInput > div > div > input:focus,
[data-baseweb="base-input"] input:focus {{
    border-color: #7c6aff !important;
    box-shadow: 0 0 0 3px rgba(124,106,255,0.18) !important;
    outline: none !important;
}}
.stTextInput input::placeholder,
[data-baseweb="base-input"] input::placeholder {{
    color: {t['t45']} !important;
    -webkit-text-fill-color: {t['t45']} !important;
    opacity: 1 !important;
}}
.stTextInput > label, .stSelectbox > label, .stNumberInput > label {{
    color: {t['lbl']} !important; font-size: 0.84rem !important; font-weight: 500 !important;
}}
.stSelectbox > div > div,
[data-baseweb="select"] > div {{
    background: {t['input_bg']} !important;
    border: 1px solid {t['ac25']} !important;
    border-radius: 10px !important;
    color: {t['t']} !important;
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

/* ── Safe-area insets ── */
.block-container {{
    padding-left: max(1rem, env(safe-area-inset-left)) !important;
    padding-right: max(1rem, env(safe-area-inset-right)) !important;
}}

/* ── Tablet ≤ 900px ── */
@media screen and (max-width: 900px) {{
    .stTabs [data-baseweb="tab-list"] {{
        overflow-x: auto !important; flex-wrap: nowrap !important;
        -webkit-overflow-scrolling: touch !important; scrollbar-width: none !important;
    }}
    .stTabs [data-baseweb="tab-list"]::-webkit-scrollbar {{ display: none !important; }}
    .stTabs [data-baseweb="tab"] {{
        padding: 7px 12px !important; font-size: 0.8rem !important; white-space: nowrap !important;
    }}
}}

/* ── Mobile ≤ 640px ── */
@media screen and (max-width: 640px) {{
    .block-container {{ padding-left: 0.75rem !important; padding-right: 0.75rem !important; }}
    [data-testid="stHorizontalBlock"] {{ flex-direction: column !important; gap: 0.375rem !important; }}
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        width: 100% !important; flex: 0 0 100% !important; min-width: 100% !important;
    }}
    [data-testid="stMetric"] {{ padding: 12px 14px !important; }}
    .spendtrail-auth-editorial, .spendtrail-hero-preview {{ display: none !important; }}
    .spendtrail-hero-section {{ padding: 24px 0 16px !important; }}
    .spendtrail-hero-headline {{ font-size: 2.2rem !important; letter-spacing: -1px !important; }}
    .spendtrail-feature-name {{ min-width: 0 !important; }}
    .spendtrail-feature-desc {{ flex: 1 0 100% !important; padding-left: 42px !important; }}
}}

/* ── Small phones ≤ 420px ── */
@media screen and (max-width: 420px) {{
    .block-container {{ padding-left: 0.5rem !important; padding-right: 0.5rem !important; }}
    .spendtrail-hero-headline {{ font-size: 1.85rem !important; }}
    .stButton > button {{ font-size: 0.82rem !important; }}
}}
</style>
"""

# ------------------------------------------------------------------ #
#  SESSION STATE                                                       #
# ------------------------------------------------------------------ #
def _init_state():
    defaults = {
        "auth_page":          "landing",
        "otp_identifier":     "",
        "otp_user":           None,   # user dict set when OTP is dispatched
        "signup_success":     False,
        "_google_oauth_url":  None,   # cached OAuth URL (stable per session for PKCE)
        "reset_email":          "",    # email shown on _render_reset()
        "_reset_error":         "",    # error deferred into _render_forgot()
        "_password_reset_mode": False, # True when OTP is for password reset, not login
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _goto(page: str):
    st.session_state.auth_page = page
    st.rerun()


# ------------------------------------------------------------------ #
#  HELPERS                                                             #
# ------------------------------------------------------------------ #
def _phone_input(field_label: str, key_prefix: str) -> str:
    """Country code dropdown + number field. Returns '+1 4085551234' style string."""
    t = _tv()
    st.markdown(
        f"<p style='font-size:0.84rem;font-weight:500;color:{t['lbl']};margin:0 0 4px'>"
        f"{field_label}</p>",
        unsafe_allow_html=True,
    )
    cc_col, num_col = st.columns([1.1, 2.4])
    with cc_col:
        selected = st.selectbox(
            "CC",
            options=CC_OPTIONS,
            index=0,
            key=f"{key_prefix}_cc",
            label_visibility="collapsed",
        )
        code = selected.split()[0]   # "+1"
    with num_col:
        number = st.text_input(
            "Number",
            placeholder="4085551234",
            key=f"{key_prefix}_num",
            label_visibility="collapsed",
        )
    return f"{code}{number.strip()}" if number.strip() else ""


def _card_header(title: str, subtitle: str = ""):
    t = _tv()
    st.markdown(
        f"""
        <div style="margin-bottom:24px">
          <div style="font-size:1.5rem;font-weight:800;color:{t['t']};margin-bottom:6px;
                      letter-spacing:-0.5px">{title}</div>
          {"<div style='font-size:0.87rem;color:" + t['t38'] + "'>" + subtitle + "</div>"
           if subtitle else ""}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _divider_text(text: str):
    t = _tv()
    st.markdown(
        f"<p style='text-align:center;color:{t['t35']};font-size:0.84rem;"
        f"margin:18px 0'>{text}</p>",
        unsafe_allow_html=True,
    )


def _card_open():
    t = _tv()
    st.markdown(
        f"<div style='background:{t['t04']};border:1px solid {t['ac22']};"
        "border-radius:22px;padding:36px 32px 28px;backdrop-filter:blur(20px)'>",
        unsafe_allow_html=True,
    )


def _card_close():
    st.markdown("</div>", unsafe_allow_html=True)


def _center_columns():
    _, center, _ = st.columns([1.6, 3.2, 1.6])
    return center


# ------------------------------------------------------------------ #
#  GOOGLE OAUTH HELPERS                                                #
# ------------------------------------------------------------------ #

def _ensure_google_oauth_url() -> str | None:
    """
    Return the cached Google OAuth URL, generating it once per Streamlit session.

    Caches in st.session_state["_google_oauth_url"] so the PKCE code_verifier
    stored in the Supabase singleton stays in sync with the URL the user sees.
    Returns None if Supabase is not configured for Google OAuth.
    """
    if st.session_state.get("_google_oauth_url"):
        return st.session_state["_google_oauth_url"]
    try:
        redirect_to = os.getenv("APP_URL", "http://localhost:8501")
        result      = get_google_oauth_url(redirect_to)
        if result["success"]:
            st.session_state["_google_oauth_url"] = result["url"]
            return result["url"]
    except Exception:
        pass
    return None


def _render_google_btn():
    """
    Render the 'Continue with Google' button if Google OAuth is configured.
    The button is a plain <a href> styled to match the SpendTrail design.
    """
    url = _ensure_google_oauth_url()
    if not url:
        return   # Google OAuth not configured — button is simply hidden

    t = _tv()
    style = (
        "display:flex;align-items:center;justify-content:center;gap:10px;width:100%;"
        f"padding:11px 20px;background:{t['t04']};border:1px solid {t['ac22']};"
        "border-radius:10px;text-decoration:none;"
        f"color:{t['t']};font-size:0.9rem;font-weight:600;"
        "font-family:inherit;cursor:pointer;box-sizing:border-box;"
    )
    # Keep opening tag, content, and closing tag on one line so Streamlit's
    # markdown renderer doesn't treat </a> as literal text.
    btn_html = f'<a href="{url}" target="_self" style="{style}">{_GOOGLE_G_SVG} Continue with Google</a>'
    st.markdown(btn_html, unsafe_allow_html=True)
    st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)


def _check_oauth_callback() -> bool:
    """
    Detect and process a Supabase OAuth callback (?code= or ?error= in URL params).

    Must be called at the top of show_home() before any page rendering.
    Returns True if the callback was handled (caller should st.stop() or return).
    """
    params = st.query_params

    # OAuth provider error (e.g. user cancelled Google sign-in)
    if "error" in params:
        err_desc = params.get("error_description", "Sign-in was cancelled or failed.")
        st.error(f"Sign-in failed: {err_desc.replace('+', ' ')}")
        st.query_params.clear()
        return False

    # PKCE success — Google OAuth redirects back with ?code=
    code = params.get("code")
    if not code:
        return False

    with st.spinner("Completing Google sign-in…"):
        result = handle_oauth_callback(code)

    st.query_params.clear()

    if not result["success"]:
        st.error(f"Google sign-in failed: {result['message']}")
        return False

    from dashboard.sessions import create_session as _create_session
    _tok = _create_session(result["user"], result["token"])
    st.session_state.logged_in         = True
    st.session_state.user              = result["user"]
    st.session_state._session_token    = _tok
    st.session_state._pending_token    = _tok
    st.session_state.auth_page         = "landing"
    st.session_state.pop("_google_oauth_url", None)
    st.rerun()
    return True


# ------------------------------------------------------------------ #
#  NAV BAR  (logo left · currency centre · buttons right)             #
# ------------------------------------------------------------------ #
def _render_nav(show_auth_buttons: bool = True, show_currency: bool = False):
    # 5-column layout: logo | currency | Log In | Sign Up | theme-toggle
    logo_col, curr_col, b_login_col, b_signup_col, b_theme_col = st.columns(
        [4.5, 1.1, 1.1, 1.1, 0.65]
    )

    with logo_col:
        st.markdown(LOGO_HTML, unsafe_allow_html=True)

    if show_currency:
        with curr_col:
            default_label = next(
                (lbl for lbl, (code, _) in CURRENCIES.items()
                 if code == st.session_state.get("currency_code", "USD")),
                CURRENCY_LABELS[0],
            )
            selected_label = st.selectbox(
                "Currency",
                CURRENCY_LABELS,
                index=CURRENCY_LABELS.index(default_label),
                key="nav_currency",
                label_visibility="collapsed",
            )
            code, sym = CURRENCIES[selected_label]
            st.session_state["currency_symbol"] = sym
            st.session_state["currency_code"]   = code

    if show_auth_buttons:
        with b_login_col:
            if st.button("Log In", key="nav_login", type="secondary",
                         use_container_width=True):
                st.session_state.auth_page = "login"
                st.rerun()
        with b_signup_col:
            if st.button("Sign Up", key="nav_signup", type="primary",
                         use_container_width=True):
                st.session_state.auth_page = "signup"
                st.rerun()

    with b_theme_col:
        icon = _tv()["toggle_icon"]
        if st.button(icon, key="nav_theme", type="secondary",
                     use_container_width=True, help="Toggle light / dark mode"):
            _toggle_theme()

    st.markdown("<hr style='margin:12px 0 24px'>", unsafe_allow_html=True)


# ------------------------------------------------------------------ #
#  LANDING PAGE                                                        #
# ------------------------------------------------------------------ #

def _demo_sankey_fig(height: int = 360):
    """Plotly Sankey with demo income→expense data for the landing hero."""
    try:
        import plotly.graph_objects as go
    except ImportError:
        return None

    labels = [
        "Salary", "Freelance", "Other",
        "Income",
        "Housing", "Food", "Transport", "Shopping", "Entertainment", "Savings",
    ]
    source = [0, 1, 2,  3, 3, 3, 3, 3, 3]
    target = [3, 3, 3,  4, 5, 6, 7, 8, 9]
    value  = [5200, 1800, 600,  1850, 820, 490, 600, 310, 1200]

    nc = [
        "#d4a853", "#c49843", "#b48833", "#d4a853",
        "#5d9fe8", "#e85d5d", "#e8c05d", "#c45de8", "#5dd8e8", "#5de896",
    ]
    lc = [
        "rgba(212,168,83,0.22)", "rgba(212,168,83,0.16)", "rgba(212,168,83,0.10)",
        "rgba(93,159,232,0.28)", "rgba(232,93,93,0.28)",  "rgba(232,192,93,0.28)",
        "rgba(196,93,232,0.25)", "rgba(93,216,232,0.25)", "rgba(93,232,150,0.32)",
    ]
    cd = ["$5,200","$1,800","$600","$7,600","$1,850","$820","$490","$600","$310","$1,200"]

    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(
            pad=16, thickness=13,
            line=dict(color="rgba(0,0,0,0)", width=0),
            label=labels, color=nc,
            customdata=cd,
            hovertemplate="%{label}: %{customdata}<extra></extra>",
        ),
        link=dict(source=source, target=target, value=value, color=lc),
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=2, r=2, t=6, b=6),
        height=height,
        font=dict(
            family="-apple-system,BlinkMacSystemFont,'Inter',sans-serif",
            size=11, color="#c8b890",
        ),
    )
    return fig


def _demo_monthly_bar_fig():
    """6-month stacked bar chart for the landing analytics preview panel."""
    try:
        import plotly.graph_objects as go
    except ImportError:
        return None

    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    traces = [
        ("Housing",       [1850, 1850, 1850, 1850, 1850, 1850], "#5d9fe8"),
        ("Food",          [680,  720,  810,  760,  820,  850],  "#e85d5d"),
        ("Transport",     [320,  410,  380,  490,  420,  460],  "#e8c05d"),
        ("Entertainment", [180,  260,  310,  290,  350,  310],  "#c45de8"),
        ("Savings",       [900,  800, 1200, 1100, 1000, 1200],  "#5de896"),
    ]
    fig = go.Figure()
    for name, vals, color in traces:
        fig.add_trace(go.Bar(
            name=name, x=months, y=vals,
            marker_color=color, marker_opacity=0.85,
            hovertemplate=f"<b>{name}</b>: $%{{y:,}}<extra></extra>",
        ))
    fig.update_layout(
        barmode="stack",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=0, r=0, t=4, b=0), height=155,
        showlegend=False,
        xaxis=dict(
            showgrid=False,
            tickfont=dict(size=8.5, color="rgba(212,168,83,0.5)"),
            ticklen=0,
        ),
        yaxis=dict(
            showgrid=True, gridcolor="rgba(255,255,255,0.05)",
            tickfont=dict(size=8, color="rgba(212,168,83,0.4)"),
            tickprefix="$", tickformat=",.0f", ticklen=0,
        ),
        font=dict(family="-apple-system,'Inter',sans-serif"),
    )
    return fig


def _landing_b_css() -> str:
    """CSS for landing page: dot-grid background, gold palette, AI glow animations."""
    is_dark = st.session_state.get("theme") != "light"
    dot_col = "rgba(124,106,255,0.065)" if is_dark else "rgba(100,82,220,0.04)"
    return f"""
<style>
/* ── Dot-grid tech background ── */
.stApp {{
    background-image: radial-gradient({dot_col} 1px, transparent 1px) !important;
    background-size: 28px 28px !important;
}}
/* ── Gold primary button ── */
.stApp .stButton > button[kind="primary"] {{
    background: linear-gradient(135deg, #d4a853 0%, #a07830 100%) !important;
    color: #0a0a0a !important;
    box-shadow: 0 4px 18px rgba(212,168,83,0.32) !important;
    font-weight: 700 !important; border: none !important;
}}
.stApp .stButton > button[kind="primary"]:hover {{
    background: linear-gradient(135deg, #e0b860 0%, #b08840 100%) !important;
    box-shadow: 0 6px 26px rgba(212,168,83,0.48) !important;
    transform: translateY(-1px) !important;
}}
/* ── Gold secondary button ── */
.stApp .stButton > button[kind="secondary"] {{
    background: rgba(212,168,83,0.07) !important;
    color: #d4a853 !important;
    border: 1px solid rgba(212,168,83,0.26) !important;
}}
.stApp .stButton > button[kind="secondary"]:hover {{
    background: rgba(212,168,83,0.14) !important;
    border-color: rgba(212,168,83,0.52) !important;
    color: #f0e0b0 !important;
}}
/* ── Gold input borders ── */
.stApp .stTextInput > div > div > input,
.stApp [data-baseweb="base-input"] input {{
    border: 1px solid rgba(212,168,83,0.2) !important;
}}
.stApp .stTextInput > div > div > input:focus,
.stApp [data-baseweb="base-input"] input:focus {{
    border-color: #d4a853 !important;
    box-shadow: 0 0 0 3px rgba(212,168,83,0.14) !important;
}}
/* ── Transparent Plotly backgrounds ── */
.stPlotlyChart > div,
.js-plotly-plot .plotly .main-svg {{ background: transparent !important; }}
/* ── Animations ── */
@keyframes st-ticker  {{ from{{transform:translateX(0)}} to{{transform:translateX(-50%)}} }}
@keyframes st-pulse   {{ 0%,100%{{opacity:1}} 50%{{opacity:0.3}} }}
@keyframes st-ai-glow {{
    0%,100% {{ box-shadow: 0 0 10px rgba(124,106,255,0.12), 0 0 20px rgba(124,106,255,0.06); }}
    50%     {{ box-shadow: 0 0 18px rgba(124,106,255,0.28), 0 0 36px rgba(124,106,255,0.10); }}
}}
</style>
"""


def _render_landing():
    t = _tv()
    st.markdown(_landing_b_css(), unsafe_allow_html=True)

    # ── Minimal nav: logo + currency + theme toggle ────────────────────── #
    nav_l, nav_c, _, nav_r = st.columns([4, 1.1, 2.5, 0.7])
    with nav_l:
        st.markdown(LOGO_HTML, unsafe_allow_html=True)
    with nav_c:
        default_label = next(
            (lbl for lbl, (code, _) in CURRENCIES.items()
             if code == st.session_state.get("currency_code", "USD")),
            CURRENCY_LABELS[0],
        )
        sel = st.selectbox(
            "Currency", CURRENCY_LABELS,
            index=CURRENCY_LABELS.index(default_label),
            key="nav_currency_landing", label_visibility="collapsed",
        )
        code, sym = CURRENCIES[sel]
        st.session_state["currency_symbol"] = sym
        st.session_state["currency_code"]   = code
    with nav_r:
        if st.button(_tv()["toggle_icon"], key="nav_theme_landing",
                     type="secondary", use_container_width=True):
            _toggle_theme()

    st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)

    # ── Hero: left (AI copy + login) | right (analytics preview) ─────── #
    hero_l, hero_r = st.columns([1.0, 1.1], gap="large")

    # ─────────── LEFT: AI copy + embedded login form ─────────────────── #
    with hero_l:

        # AI eyebrow badge — purple (distinguishes AI from gold data layer)
        st.markdown(
            """
            <div style="display:inline-flex;align-items:center;gap:8px;
                        background:rgba(124,106,255,0.08);
                        border:1px solid rgba(124,106,255,0.22);
                        border-radius:20px;padding:5px 14px;
                        margin-bottom:22px;margin-top:8px;
                        animation:st-ai-glow 3s infinite">
              <span style="display:inline-block;width:6px;height:6px;border-radius:50%;
                           background:#7c6aff;box-shadow:0 0 8px #7c6aff;flex-shrink:0;
                           animation:st-pulse 2.2s infinite"></span>
              <span style="font-size:0.63rem;letter-spacing:0.18em;text-transform:uppercase;
                           color:#9a8fff;font-weight:700">AI-Powered Financial Analytics</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Headline — gradient gold → teal
        st.markdown(
            f"""
            <div style="margin-bottom:16px">
              <div style="font-size:2.65rem;font-weight:300;color:{t['t40']};
                          line-height:1.08;letter-spacing:-1.5px">Your finances,</div>
              <div style="font-size:2.65rem;font-weight:900;
                          background:linear-gradient(110deg,#d4a853 0%,#f0c870 40%,#00d4ff 100%);
                          -webkit-background-clip:text;-webkit-text-fill-color:transparent;
                          background-clip:text;line-height:1.08;letter-spacing:-2px">
                analyzed by AI.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Subtitle
        st.markdown(
            f"""
            <div style="font-size:0.87rem;color:{t['t35']};line-height:1.78;
                        max-width:365px;margin-bottom:20px">
              Connect your banks live via Plaid, link crypto wallets and exchanges,
              sync Splitwise balances, or upload PDF statements — SpendTrail unifies
              every source into 16 AI-powered charts and a complete net-worth picture.
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Feature checkmarks
        for feat in [
            "Plaid live sync · 12,000+ institutions · auto-updating transactions",
            "Crypto wallets (EVM) + 100+ exchanges · Splitwise balance tracking",
            "16 AI charts · PDF upload · budgets · health score · net worth",
        ]:
            st.markdown(
                f"""
                <div style="display:flex;align-items:flex-start;gap:9px;margin-bottom:8px">
                  <span style="color:#d4a853;font-size:0.75rem;margin-top:1px;flex-shrink:0">✦</span>
                  <span style="font-size:0.82rem;color:{t['t45']};line-height:1.4">{feat}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:20px'></div>", unsafe_allow_html=True)

        # Login card
        st.markdown(
            f"""
            <div style="background:rgba(212,168,83,0.04);
                        border:1px solid rgba(212,168,83,0.13);
                        border-radius:16px;padding:18px 18px 4px">
              <div style="display:flex;align-items:center;gap:8px;margin-bottom:14px">
                <div style="width:6px;height:6px;border-radius:50%;background:#d4a853;
                            box-shadow:0 0 8px rgba(212,168,83,0.55)"></div>
                <div style="font-size:0.82rem;font-weight:600;color:{t['t45']};
                            letter-spacing:0.01em">Sign in to your dashboard</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        _render_google_btn()
        st.markdown(
            f"<p style='text-align:center;color:{t['t28']};font-size:0.78rem;"
            f"margin:10px 0'>— or continue with email —</p>",
            unsafe_allow_html=True,
        )

        email_val = st.text_input(
            "Email", placeholder="you@example.com",
            key="landing_email", label_visibility="collapsed",
        )
        pw_val = st.text_input(
            "Password", type="password", placeholder="••••••••",
            key="landing_pw", label_visibility="collapsed",
        )

        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        if st.button("Sign In →", type="primary",
                     use_container_width=True, key="landing_signin"):
            if not email_val.strip() or not pw_val.strip():
                st.error("Please fill in both fields.")
            else:
                res = verify_password_login(email_val, pw_val)
                if res["success"]:
                    from dashboard.sessions import create_session as _cs
                    _tok = _cs(res["user"], res["token"])
                    st.session_state.logged_in       = True
                    st.session_state.user            = res["user"]
                    st.session_state._session_token  = _tok
                    st.session_state._pending_token  = _tok
                    st.rerun()
                else:
                    st.error(res["message"])

        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        lnk_l, lnk_r = st.columns(2)
        with lnk_l:
            if st.button("New here? Sign up →", key="landing_goto_signup",
                         type="secondary", use_container_width=True):
                _goto("signup")
        with lnk_r:
            if st.button("Forgot password?", key="landing_forgot",
                         type="secondary", use_container_width=True):
                _goto("forgot")

        st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)

        # Ticker tape
        ticker_items = [
            "Plaid Live Bank Sync", "12,000+ Institutions",
            "Crypto Wallets (EVM)", "100+ Exchanges via ccxt",
            "Splitwise Balances", "PDF Statement Upload",
            "16 AI-Powered Charts", "Net Worth Tracking",
            "50/30/20 Budgeting", "Financial Health Score",
            "Subscription Detection", "GDPR Data Export",
        ]
        items_html = "".join(
            f"<span style='color:rgba(212,168,83,0.35);font-size:0.67rem;"
            f"letter-spacing:0.08em;white-space:nowrap'>"
            f"<span style='color:rgba(212,168,83,0.18)'>✦</span>&nbsp;{item}</span>"
            for item in ticker_items * 2
        )
        st.markdown(
            f"""
            <div style="overflow:hidden;margin-top:18px;padding-top:14px;
                        border-top:1px solid rgba(212,168,83,0.08)">
              <div style="display:flex;gap:26px;white-space:nowrap;
                          animation:st-ticker 28s linear infinite">{items_html}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ─────────── RIGHT: Live analytics preview panel ──────────────────── #
    with hero_r:
        from datetime import datetime
        month_label = datetime.now().strftime("%b %Y")

        # Preview header
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;justify-content:space-between;
                        margin-top:10px;margin-bottom:6px">
              <div style="display:flex;align-items:center;gap:7px">
                <span style="display:inline-block;width:7px;height:7px;border-radius:50%;
                             background:#5de896;box-shadow:0 0 10px rgba(93,232,150,0.65);
                             animation:st-pulse 2s infinite"></span>
                <span style="font-size:0.6rem;letter-spacing:0.2em;text-transform:uppercase;
                             color:rgba(212,168,83,0.6);font-weight:700">Live Analytics Preview</span>
              </div>
              <span style="font-size:0.58rem;color:rgba(212,168,83,0.35);
                           font-family:'SF Mono','Fira Code',monospace">{month_label}</span>
            </div>
            <div style="height:1px;background:linear-gradient(90deg,
                        rgba(124,106,255,0.35),rgba(0,212,255,0.2),rgba(212,168,83,0.1),transparent);
                        margin-bottom:12px"></div>
            """,
            unsafe_allow_html=True,
        )

        # KPI cards — 4 metrics with deltas
        kpi_data = [
            ("$7,600", "Income",  "#d4a853", "▲ 12%",   "#5de896"),
            ("$6,070", "Spent",   t["t55"],  "▼ 4%",    "#5de896"),
            ("$1,200", "Saved",   "#5de896", "▲ 8%",    "#5de896"),
            ("15.8%",  "Rate",    "#00d4ff", "▲ 2.1pp", "#5de896"),
        ]
        kpi_html = "".join(
            f"""<div style="flex:1;min-width:0;padding:9px 8px 7px;
                        background:rgba(255,255,255,0.025);
                        border:1px solid rgba(255,255,255,0.07);
                        border-radius:10px;text-align:center">
              <div style="font-size:0.95rem;font-weight:800;color:{col};
                          font-variant-numeric:tabular-nums;letter-spacing:-0.5px;
                          font-family:'SF Mono','Fira Code',monospace">{val}</div>
              <div style="font-size:0.52rem;color:rgba(212,168,83,0.42);
                          letter-spacing:0.12em;text-transform:uppercase;margin:2px 0">{lbl}</div>
              <div style="font-size:0.58rem;color:{dcol};font-weight:600">{delta}</div>
            </div>"""
            for val, lbl, col, delta, dcol in kpi_data
        )
        st.markdown(
            f'<div style="display:flex;gap:7px;margin-bottom:14px">{kpi_html}</div>',
            unsafe_allow_html=True,
        )

        # Monthly Spend section
        st.markdown(
            """
            <div style="display:flex;align-items:center;justify-content:space-between;
                        margin-bottom:4px">
              <span style="font-size:0.55rem;letter-spacing:0.18em;text-transform:uppercase;
                           color:rgba(212,168,83,0.45);font-weight:700">Monthly Spend</span>
              <div style="display:flex;gap:8px;align-items:center">
                <span style="display:inline-block;width:7px;height:7px;border-radius:1px;background:#5d9fe8;opacity:0.75"></span>
                <span style="font-size:0.5rem;color:rgba(212,168,83,0.38)">Housing</span>
                <span style="display:inline-block;width:7px;height:7px;border-radius:1px;background:#e85d5d;opacity:0.75"></span>
                <span style="font-size:0.5rem;color:rgba(212,168,83,0.38)">Food</span>
                <span style="display:inline-block;width:7px;height:7px;border-radius:1px;background:#5de896;opacity:0.75"></span>
                <span style="font-size:0.5rem;color:rgba(212,168,83,0.38)">Savings</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        fig_bar = _demo_monthly_bar_fig()
        if fig_bar:
            st.plotly_chart(fig_bar, use_container_width=True,
                            config={"displayModeBar": False})

        # Cash Flow section divider
        st.markdown(
            """
            <div style="display:flex;align-items:center;gap:8px;margin:6px 0 4px">
              <div style="flex:1;height:1px;background:rgba(212,168,83,0.08)"></div>
              <span style="font-size:0.55rem;letter-spacing:0.18em;text-transform:uppercase;
                           color:rgba(212,168,83,0.45);font-weight:700;white-space:nowrap">
                Cash Flow
              </span>
              <div style="flex:1;height:1px;background:rgba(212,168,83,0.08)"></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        fig_sankey = _demo_sankey_fig(height=230)
        if fig_sankey:
            st.plotly_chart(fig_sankey, use_container_width=True,
                            config={"displayModeBar": False})

    # ── Section divider ───────────────────────────────────────────────── #
    st.markdown(
        "<div style='height:1px;background:linear-gradient(90deg,"
        "transparent,rgba(124,106,255,0.15),rgba(0,212,255,0.1),transparent);"
        "margin:28px 0 36px'></div>",
        unsafe_allow_html=True,
    )

    # ── Features section header ───────────────────────────────────────── #
    st.markdown(
        f"""
        <div style="text-align:center;margin-bottom:28px">
          <div style="font-size:0.6rem;letter-spacing:0.2em;text-transform:uppercase;
                      color:rgba(124,106,255,0.75);font-weight:700;margin-bottom:8px">
            Connect everything · Understand everything
          </div>
          <div style="font-size:1.42rem;font-weight:800;color:{t['t']};letter-spacing:-0.5px">
            Every account, asset, and transaction — unified
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Feature grid: Row 1 = data sources, Row 2 = analytics ────────── #
    feat_rows = [
        [
            ("◈", "#7c6aff", "Plaid · 12,000+ Banks",
             "Connect Chase, BofA, Amex, Wells Fargo and 12,000+ more live. "
             "Transactions sync automatically via OAuth — read-only, encrypted at rest."),
            ("◉", "#00d4ff", "Crypto Wallets & Exchanges",
             "Link any EVM address (Ethereum, Polygon, Base) via Zerion, or connect "
             "100+ exchanges — Coinbase, Binance, Kraken — with a read-only API key."),
            ("◎", "#5de896", "Splitwise · PDF Upload",
             "Splitwise net balances sync as net-worth offsets. Or upload PDF statements "
             "from 10+ banks (Amex, Chase, BofA, HDFC, ICICI, SBI, Citi, Discover…)."),
        ],
        [
            ("◇", "#d4a853", "16 AI-Powered Charts",
             "Sankey, donut, stacked bar, budget vs actual — every angle of your spending "
             "and cash flow, built automatically from all connected sources."),
            ("▣", "#c45de8", "Budget & 50/30/20 Tracking",
             "Set per-category targets and see real vs budgeted. Auto-classifies every "
             "transaction into Needs / Wants / Savings for the 50/30/20 rule."),
            ("△", "#e85d5d", "Net Worth & Health Score",
             "Bank balances + crypto assets + Splitwise offsets = live net worth. "
             "Composite health score from savings rate, budget discipline, and trends."),
        ],
    ]

    for row in feat_rows:
        fcols = st.columns(3)
        for col, (icon, color, title, desc) in zip(fcols, row):
            with col:
                st.markdown(
                    f"""
                    <div style="background:rgba(255,255,255,0.02);
                                border:1px solid rgba(255,255,255,0.06);
                                border-radius:14px;padding:20px 18px;margin-bottom:12px">
                      <div style="font-size:1.15rem;color:{color};
                                  margin-bottom:10px;opacity:0.9">{icon}</div>
                      <div style="font-size:0.83rem;font-weight:700;
                                  color:{t['t']};margin-bottom:6px">{title}</div>
                      <div style="font-size:0.72rem;color:{t['t30']};
                                  line-height:1.62">{desc}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # ── How it works ─────────────────────────────────────────────────── #
    st.markdown(
        "<div style='height:1px;background:linear-gradient(90deg,"
        "transparent,rgba(212,168,83,0.1),transparent);"
        "margin:8px 0 36px'></div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div style="text-align:center;margin-bottom:28px">
          <div style="font-size:0.6rem;letter-spacing:0.2em;text-transform:uppercase;
                      color:rgba(212,168,83,0.65);font-weight:700;margin-bottom:8px">
            How it works
          </div>
          <div style="font-size:1.42rem;font-weight:800;color:{t['t']};letter-spacing:-0.5px">
            Connect your accounts. See the full picture.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    step_cols = st.columns(3)
    steps = [
        ("01", "#7c6aff", "Connect your sources",
         "Link banks via Plaid, paste your crypto wallet address, connect an exchange, "
         "or upload a PDF statement — any combination works."),
        ("02", "#d4a853", "AI processes everything",
         "Transactions are categorized, balances aggregated, crypto valued in USD, "
         "and net worth calculated across every source — automatically."),
        ("03", "#00d4ff", "Explore the full picture",
         "16 charts, live net worth, budget tracking, health score, and savings goals — "
         "all updated with every sync."),
    ]
    for col, (num, color, title, desc) in zip(step_cols, steps):
        with col:
            st.markdown(
                f"""
                <div style="text-align:center;padding:22px 16px">
                  <div style="font-size:2.4rem;font-weight:900;
                              background:linear-gradient(135deg,{color},transparent);
                              -webkit-background-clip:text;-webkit-text-fill-color:transparent;
                              background-clip:text;
                              letter-spacing:-2px;margin-bottom:12px;
                              font-variant-numeric:tabular-nums">{num}</div>
                  <div style="font-size:0.85rem;font-weight:700;
                              color:{t['t']};margin-bottom:8px">{title}</div>
                  <div style="font-size:0.74rem;color:{t['t30']};line-height:1.65">{desc}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # ── Privacy footer ────────────────────────────────────────────────── #
    st.markdown(
        f"""
        <div style="text-align:center;margin-top:32px;padding-top:20px;
                    border-top:1px solid rgba(212,168,83,0.06)">
          <span style="font-size:0.68rem;color:{t['t12']};letter-spacing:0.04em">
            Plaid tokens encrypted at rest (AES-256) · Read-only bank access · No payment permissions ·
            Crypto keys never leave your device · GDPR data export available
          </span>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------------ #
#  LOGIN PAGE  (tabs: OTP | Password)                                 #
# ------------------------------------------------------------------ #
def _auth_left_html() -> str:
    t = _tv()
    return f"""
<div class="spendtrail-auth-editorial" style="padding:72px 32px 40px 0">

  <!-- Brand -->
  <div style="font-size:0.65rem;letter-spacing:0.22em;text-transform:uppercase;
              background:linear-gradient(90deg,#7c6aff,#00d4ff);
              -webkit-background-clip:text;-webkit-text-fill-color:transparent;
              background-clip:text;font-weight:800;margin-bottom:24px">SpendTrail</div>

  <!-- Connected sources strip -->
  <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:22px">
    <div style="display:flex;align-items:center;justify-content:space-between;
                padding:8px 12px;background:rgba(124,106,255,0.04);
                border:1px solid rgba(124,106,255,0.1);border-radius:10px">
      <span style="display:flex;align-items:center;gap:6px">
        <span style="width:5px;height:5px;border-radius:50%;background:#7c6aff;flex-shrink:0;display:inline-block"></span>
        <span style="font-size:0.6rem;color:rgba(124,106,255,0.6);
                     text-transform:uppercase;letter-spacing:0.1em">Plaid · Banks</span>
      </span>
      <span style="font-size:0.88rem;font-weight:800;color:#7c6aff;
                   font-family:'SF Mono','Fira Code',monospace">12,000+</span>
    </div>
    <div style="display:flex;align-items:center;justify-content:space-between;
                padding:8px 12px;background:rgba(0,212,255,0.04);
                border:1px solid rgba(0,212,255,0.1);border-radius:10px">
      <span style="display:flex;align-items:center;gap:6px">
        <span style="width:5px;height:5px;border-radius:50%;background:#00d4ff;flex-shrink:0;display:inline-block"></span>
        <span style="font-size:0.6rem;color:rgba(0,212,255,0.6);
                     text-transform:uppercase;letter-spacing:0.1em">Crypto · Exchanges</span>
      </span>
      <span style="font-size:0.88rem;font-weight:800;color:#00d4ff;
                   font-family:'SF Mono','Fira Code',monospace">100+</span>
    </div>
    <div style="display:flex;align-items:center;justify-content:space-between;
                padding:8px 12px;background:rgba(93,232,150,0.04);
                border:1px solid rgba(93,232,150,0.1);border-radius:10px">
      <span style="display:flex;align-items:center;gap:6px">
        <span style="width:5px;height:5px;border-radius:50%;background:#5de896;flex-shrink:0;display:inline-block"></span>
        <span style="font-size:0.6rem;color:rgba(93,232,150,0.5);
                     text-transform:uppercase;letter-spacing:0.1em">Splitwise · PDF</span>
      </span>
      <span style="font-size:0.88rem;font-weight:800;color:#5de896;
                   font-family:'SF Mono','Fira Code',monospace">10+ banks</span>
    </div>
  </div>

  <!-- Micro trend chart (SVG) -->
  <div style="margin-bottom:26px;padding:10px 12px;
              background:rgba(124,106,255,0.04);
              border:1px solid rgba(124,106,255,0.1);border-radius:10px">
    <div style="font-size:0.52rem;letter-spacing:0.15em;text-transform:uppercase;
                color:rgba(124,106,255,0.55);margin-bottom:8px">Net Worth Trend</div>
    <svg viewBox="0 0 200 52" xmlns="http://www.w3.org/2000/svg" width="100%">
      <defs>
        <linearGradient id="auth-line-g" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="#7c6aff" stop-opacity="0.9"/>
          <stop offset="100%" stop-color="#00d4ff" stop-opacity="0.9"/>
        </linearGradient>
        <linearGradient id="auth-fill-g" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#7c6aff" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#7c6aff" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <path d="M0 46 C22 40,38 36,55 30 C72 24,82 34,100 24 C118 14,132 20,152 12 C168 6,184 10,200 4 L200 52 L0 52Z"
            fill="url(#auth-fill-g)"/>
      <path d="M0 46 C22 40,38 36,55 30 C72 24,82 34,100 24 C118 14,132 20,152 12 C168 6,184 10,200 4"
            stroke="url(#auth-line-g)" stroke-width="2" fill="none"
            stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="200" cy="4" r="3.2" fill="#00d4ff"/>
      <circle cx="200" cy="4" r="7" fill="#00d4ff" opacity="0.15"/>
    </svg>
  </div>

  <!-- Headline -->
  <div style="font-size:2.4rem;font-weight:300;color:{t['t40']};
              line-height:1.15;letter-spacing:-0.5px">Your money,</div>
  <div style="font-size:2.4rem;font-weight:900;color:{t['t']};
              line-height:1.15;letter-spacing:-1.5px;margin-bottom:24px">finally clear.</div>

  <!-- Privacy note -->
  <div style="font-size:0.73rem;color:{t['t18']};line-height:1.85;max-width:240px">
    All data stays on your machine.<br>Zero bank connection required.
  </div>
</div>
"""


def _render_login():
    _render_nav(show_auth_buttons=False)

    left_col, _, right_col = st.columns([1.4, 0.3, 2.3])

    with left_col:
        st.markdown(_auth_left_html(), unsafe_allow_html=True)

    with right_col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        _card_header("Welcome back 👋")

        # ── Google OAuth ─────────────────────────────────────────── #
        _render_google_btn()
        _divider_text("— or sign in with email —")

        tab_otp, tab_pw = st.tabs(["  🔑  OTP Login  ", "  🔒  Password Login  "])

        # ── Tab 1: OTP ───────────────────────────────────────────── #
        with tab_otp:
            identifier = st.text_input(
                "Email or Mobile Number",
                placeholder="Email or mobile number",
                key="login_otp_id",
            )
            st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
            if st.button("Send OTP →", type="primary", use_container_width=True,
                         key="btn_send_otp"):
                if not identifier.strip():
                    st.error("Please enter your email address.")
                elif "@" not in identifier:
                    st.error("Please enter a valid email address (OTP login requires email).")
                else:
                    user = find_user(identifier)
                    if not user:
                        st.error("No account found with that email. Please sign up first.")
                    else:
                        result = send_otp_email(user["email"])
                        if result["success"]:
                            st.session_state.otp_user = user
                            _goto("otp")
                        else:
                            st.error(f"Could not send OTP: {result['message']}")

        # ── Tab 2: Password ──────────────────────────────────────── #
        with tab_pw:
            pw_id   = st.text_input("Email or Mobile", placeholder="Email or mobile number",
                                    key="login_pw_id")
            pw_pass = st.text_input("Password", type="password",
                                    placeholder="••••••••", key="login_pw_pass")
            st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
            if st.button("Sign In →", type="primary", use_container_width=True,
                         key="btn_pw_login"):
                if not pw_id.strip() or not pw_pass.strip():
                    st.error("Please fill in all fields.")
                else:
                    res = verify_password_login(pw_id, pw_pass)
                    if res["success"]:
                        from dashboard.sessions import create_session as _create_session
                        _tok = _create_session(res["user"], res["token"])
                        st.session_state.logged_in = True
                        st.session_state.user = res["user"]
                        st.session_state._session_token = _tok
                        st.session_state._pending_token = _tok
                        st.rerun()
                    else:
                        st.error(res["message"])

            st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
            if st.button("Forgot password?", type="secondary",
                         use_container_width=True, key="btn_forgot_pw"):
                _goto("forgot")

        _divider_text("New to SpendTrail?")
        if st.button("Create an account →", type="secondary", use_container_width=True,
                     key="login_goto_signup"):
            _goto("signup")

        st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
        if st.button("← Back to home", type="secondary", key="login_back",
                     use_container_width=True):
            _goto("landing")


# ------------------------------------------------------------------ #
#  OTP VERIFICATION PAGE                                               #
# ------------------------------------------------------------------ #
def _render_otp():
    _render_nav(show_auth_buttons=False)
    t = _tv()

    user      = st.session_state.otp_user or {}
    email_raw = user.get("email", "your email")
    parts     = email_raw.split("@")
    masked    = (parts[0][:2] + "***@" + parts[1]) if len(parts) == 2 else "***"

    left_col, _, right_col = st.columns([1.4, 0.3, 2.3])

    with left_col:
        st.markdown(_auth_left_html(), unsafe_allow_html=True)

    with right_col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        _card_header("Check your inbox 📬", f"A 6-digit code was sent to {masked}")

        st.markdown(
            f"<p style='font-size:0.78rem;color:{t['t35']};margin:0 0 14px'>"
            "Code delivered by Supabase — expires in 1 hour.</p>",
            unsafe_allow_html=True,
        )

        otp_input = st.text_input(
            "Enter 6-digit OTP",
            placeholder="· · · · · ·",
            max_chars=6,
            key="otp_field",
        )

        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        is_reset = st.session_state.get("_password_reset_mode", False)
        btn_label = "Verify & Continue" if is_reset else "Verify & Sign In"
        if st.button(btn_label, type="primary", use_container_width=True,
                     key="btn_verify"):
            if not otp_input.strip():
                st.error("Please enter the OTP.")
            elif len(otp_input.strip()) != 6 or not otp_input.strip().isdigit():
                st.error("OTP must be 6 digits.")
            else:
                result = verify_otp_code(email_raw, otp_input.strip())
                if result["success"]:
                    if is_reset:
                        # OTP was for password reset — route to set-new-password
                        # screen. Do NOT create a SpendTrail session; the Supabase
                        # session is already active inside supabase-py for update_password().
                        st.session_state.reset_email           = result["user"]["email"]
                        st.session_state._password_reset_mode  = False
                        st.session_state.otp_user              = None
                        _goto("reset")
                    else:
                        from dashboard.sessions import create_session as _create_session
                        _tok = _create_session(result["user"], result["token"])
                        st.session_state.logged_in          = True
                        st.session_state.user               = result["user"]
                        st.session_state._session_token     = _tok
                        st.session_state._pending_token     = _tok
                        st.session_state.auth_page          = "landing"
                        st.session_state.otp_user           = None
                        st.rerun()
                else:
                    st.error(result["message"])

        _divider_text("Didn't receive it?")
        r_col, b_col = st.columns(2)
        with r_col:
            if st.button("Resend code", type="secondary", use_container_width=True,
                         key="btn_resend"):
                resend_fn = send_password_reset_email if is_reset else send_otp_email
                result = resend_fn(email_raw)
                if result["success"]:
                    st.success("New code sent — check your inbox.")
                else:
                    st.error(f"Could not resend: {result['message']}")
        with b_col:
            if st.button("← Back to login", type="secondary", use_container_width=True,
                         key="btn_chg"):
                st.session_state._password_reset_mode = False
                _goto("login")


# ------------------------------------------------------------------ #
#  SIGNUP PAGE  (tabs: OTP | Classic password)                        #
# ------------------------------------------------------------------ #
def _render_signup():
    _render_nav(show_auth_buttons=False)
    t = _tv()

    left_col, _, right_col = st.columns([1.4, 0.3, 2.3])

    with left_col:
        st.markdown(_auth_left_html(), unsafe_allow_html=True)

    with right_col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        if st.session_state.signup_success:
            st.markdown(
                f"""
                <div style="text-align:center;padding:16px 0">
                  <div style="font-size:2.8rem;margin-bottom:14px">🎉</div>
                  <div style="font-size:1.45rem;font-weight:800;color:{t['t']};margin-bottom:8px">
                    Account created!
                  </div>
                  <div style="color:{t['t45']};font-size:0.93rem">
                    Head to login to get your OTP or sign in with your password.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
            if st.button("Go to Login →", type="primary", use_container_width=True,
                         key="su_goto_login"):
                st.session_state.signup_success = False
                _goto("login")
        else:
            _card_header("Create your account", "Takes under a minute")

            # ── Google OAuth ─────────────────────────────────────── #
            _render_google_btn()
            _divider_text("— or create account with email —")

            tab_otp, tab_classic = st.tabs(
                ["  📱  OTP Signup  ", "  🔒  Classic Signup  "]
            )

            # ── Tab 1: OTP Signup ─────────────────────────────────── #
            with tab_otp:
                fn_c, ln_c = st.columns(2)
                with fn_c:
                    su_fn  = st.text_input("First Name", placeholder="First name",  key="otp_fn")
                with ln_c:
                    su_ln  = st.text_input("Last Name",  placeholder="Last name", key="otp_ln")

                su_mobile = _phone_input("Mobile Number", "otp_su")
                su_email  = st.text_input("Email Address", placeholder="Email address",
                                          key="otp_email")
                su_curr   = st.selectbox("Currency", CURRENCY_LABELS,
                                         index=0, key="otp_curr")

                st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
                if st.button("Create Account →", type="primary", use_container_width=True,
                             key="btn_otp_su"):
                    errs = []
                    if not su_fn.strip():    errs.append("First name is required.")
                    if not su_ln.strip():    errs.append("Last name is required.")
                    if not su_mobile:        errs.append("Mobile number is required.")
                    if not su_email.strip(): errs.append("Email address is required.")
                    if "@" not in su_email:  errs.append("Please enter a valid email address.")
                    for e in errs:
                        st.error(e)
                    if not errs:
                        currency_code = CURRENCIES[su_curr][0]
                        res = register_user(su_fn, su_ln, su_email, su_mobile,
                                            currency=currency_code)
                        if res["success"]:
                            st.session_state.signup_success = True
                            st.rerun()
                        else:
                            st.error(res["message"])

            # ── Tab 2: Classic / Password Signup ─────────────────── #
            with tab_classic:
                fn_c2, ln_c2 = st.columns(2)
                with fn_c2:
                    cl_fn  = st.text_input("First Name", placeholder="First name", key="cl_fn")
                with ln_c2:
                    cl_ln  = st.text_input("Last Name",  placeholder="Last name",  key="cl_ln")

                cl_email  = st.text_input("Email Address", placeholder="Email address",
                                          key="cl_email")
                cl_mobile = _phone_input("Mobile (optional — enables OTP login later)",
                                         "cl_su")
                cl_curr   = st.selectbox("Currency", CURRENCY_LABELS,
                                         index=0, key="cl_curr")
                cl_pass   = st.text_input("Password", type="password",
                                          placeholder="Min. 8 characters", key="cl_pass")
                cl_conf   = st.text_input("Confirm Password", type="password",
                                          placeholder="Repeat password", key="cl_conf")

                st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
                if st.button("Create Account →", type="primary", use_container_width=True,
                             key="btn_cl_su"):
                    errs = []
                    if not cl_fn.strip():    errs.append("First name is required.")
                    if not cl_ln.strip():    errs.append("Last name is required.")
                    if not cl_email.strip(): errs.append("Email address is required.")
                    if "@" not in cl_email:  errs.append("Please enter a valid email address.")
                    if not cl_pass:          errs.append("Password is required.")
                    elif len(cl_pass) < 8:   errs.append("Password must be at least 8 characters.")
                    if cl_pass != cl_conf:   errs.append("Passwords do not match.")
                    for e in errs:
                        st.error(e)
                    if not errs:
                        currency_code = CURRENCIES[cl_curr][0]
                        res = register_user(cl_fn, cl_ln, cl_email,
                                            mobile=cl_mobile, password=cl_pass,
                                            currency=currency_code)
                        if res["success"]:
                            st.session_state.signup_success = True
                            st.rerun()
                        else:
                            st.error(res["message"])

            _divider_text("Already have an account?")
            if st.button("Log in instead →", type="secondary", use_container_width=True,
                         key="su_goto_login2"):
                _goto("login")

        st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
        if st.button("← Back to home", type="secondary", key="su_back",
                     use_container_width=True):
            st.session_state.signup_success = False
            _goto("landing")


# ------------------------------------------------------------------ #
#  FORGOT PASSWORD — request reset link                                #
# ------------------------------------------------------------------ #
def _render_forgot():
    _render_nav(show_auth_buttons=False)
    left_col, _, right_col = st.columns([1.4, 0.3, 2.3])

    with left_col:
        st.markdown(_auth_left_html(), unsafe_allow_html=True)

    with right_col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        _card_header("Reset your password",
                     "We'll email you a 6-digit code to verify it's you.")

        email = st.text_input("Email", placeholder="you@example.com",
                              key="forgot_email")
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

        if st.button("Send code →", type="primary",
                     use_container_width=True, key="btn_send_reset"):
            if not email.strip() or "@" not in email:
                st.error("Please enter a valid email address.")
            else:
                user = find_user(email)
                if not user:
                    st.error("No account found with that email.")
                else:
                    res = send_password_reset_email(email)
                    if res["success"]:
                        st.session_state.otp_user            = user
                        st.session_state._password_reset_mode = True
                        _goto("otp")
                    else:
                        st.error(res["message"])

        st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
        if st.button("← Back to login", type="secondary",
                     use_container_width=True, key="forgot_back"):
            _goto("login")


# ------------------------------------------------------------------ #
#  SET NEW PASSWORD — landed via ?reset=1&code=... recovery link      #
# ------------------------------------------------------------------ #
def _render_reset():
    _render_nav(show_auth_buttons=False)
    left_col, _, right_col = st.columns([1.4, 0.3, 2.3])

    with left_col:
        st.markdown(_auth_left_html(), unsafe_allow_html=True)

    with right_col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        email = st.session_state.get("reset_email", "")
        subtitle = f"Updating password for {email}" if email else \
                   "Choose a new password for your account."
        _card_header("Set a new password", subtitle)

        new_pw     = st.text_input("New password", type="password",
                                   placeholder="At least 8 characters",
                                   key="reset_pw_new")
        confirm_pw = st.text_input("Confirm new password", type="password",
                                   placeholder="Repeat password",
                                   key="reset_pw_confirm")
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

        if st.button("Update password →", type="primary",
                     use_container_width=True, key="btn_update_pw"):
            if len(new_pw) < 8:
                st.error("Password must be at least 8 characters.")
            elif new_pw != confirm_pw:
                st.error("Passwords do not match.")
            else:
                res = update_password(new_pw)
                if res["success"]:
                    st.success(res["message"])
                    st.session_state.reset_email = ""
                    st.session_state.auth_page   = "login"
                    st.rerun()
                else:
                    st.error(res["message"])

        st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
        if st.button("← Back to login", type="secondary",
                     use_container_width=True, key="reset_back"):
            st.session_state.reset_email = ""
            _goto("login")


# ------------------------------------------------------------------ #
#  ENTRY POINT                                                         #
# ------------------------------------------------------------------ #
def show_home():
    """Render the appropriate auth screen based on session state."""
    _init_state()
    st.markdown(_home_css(), unsafe_allow_html=True)

    # ── OAuth / recovery callback: Supabase redirects here with ?code=
    # (Google sign-in) or ?reset=1&code= (password recovery). Must run
    # before page routing — reruns on success.
    if _check_oauth_callback():
        return

    page = st.session_state.auth_page
    if   page == "login":   _render_login()
    elif page == "signup":  _render_signup()
    elif page == "otp":     _render_otp()
    elif page == "forgot":  _render_forgot()
    elif page == "reset":   _render_reset()
    else:                   _render_landing()


# ────────────────────────────────────────────────────────────────────── #
#  KNOW MORE — user-facing tab guide, shared by home + analytics       #
# ────────────────────────────────────────────────────────────────────── #
KNOW_MORE_TABS = [
    {
        "icon":   "📊",
        "name":   "Overview",
        "accent": "#7c6aff",
        "what":   "Headline numbers, spend breakdown by category, monthly "
                  "trend, and your top merchants. The fastest at-a-glance read.",
        "when":   "You want a 10-second snapshot of where the money went.",
    },
    {
        "icon":   "💰",
        "name":   "Income vs Expenditure",
        "accent": "#00d68f",
        "what":   "Side-by-side view of money coming in (salary, transfers, "
                  "Zelle in, refunds) and money going out. Shows your net "
                  "savings and savings rate.",
        "when":   "You want to answer: \"Am I saving or losing each month?\"",
    },
    {
        "icon":   "🎯",
        "name":   "Budget vs Actual",
        "accent": "#ff4d6d",
        "what":   "Per-category target vs what you actually spent. Red bars "
                  "highlight categories where you went over budget.",
        "when":   "You've set monthly budgets and want to see how you're "
                  "tracking against them.",
    },
    {
        "icon":   "📐",
        "name":   "50/30/20",
        "accent": "#ffb000",
        "what":   "Classic budgeting rule: 50% Needs, 30% Wants, 20% Savings. "
                  "Maps each category into one of the three buckets so you "
                  "can see if your split is healthy.",
        "when":   "You want a quick gut-check on overall financial discipline.",
    },
    {
        "icon":   "💧",
        "name":   "Cash Flow",
        "accent": "#00d4ff",
        "what":   "A flow diagram tracing money from each income source "
                  "to each spending category. Visualises the entire path "
                  "your money takes in a month.",
        "when":   "You want to see the journey of your money, not just totals.",
    },
    {
        "icon":   "🔁",
        "name":   "Subscriptions",
        "accent": "#9b8aff",
        "what":   "Automatically detects merchants who charge you every "
                  "month with similar amounts (Netflix, Spotify, gym, "
                  "rent, etc.). Shows monthly and annual cost.",
        "when":   "You want to spot recurring charges you forgot about "
                  "or find cancellation candidates to save money.",
    },
    {
        "icon":   "🔍",
        "name":   "Transactions",
        "accent": "#a0a0a0",
        "what":   "Full searchable list of every individual transaction "
                  "from every uploaded statement. Filter by merchant, "
                  "date, amount, or category.",
        "when":   "You're hunting for a specific charge or auditing your "
                  "spending history.",
    },
]


def render_know_more_expander(expanded: bool = False, key_suffix: str = "") -> None:
    """Render the \"Know More\" expander explaining each analytics tab.

    User-facing only — describes what each tab shows and when to use it.
    No file paths, no implementation details. Safe to render in any
    Streamlit sidebar (home or analytics).
    """
    t = _tv()
    with st.expander("❓ Know More — what each tab does", expanded=expanded):
        for tab in KNOW_MORE_TABS:
            st.markdown(
                f"""
                <div style="border-left:3px solid {tab['accent']};
                            background:{t['t03']};border-radius:0 8px 8px 0;
                            padding:10px 12px;margin-bottom:8px">
                  <div style="font-size:0.84rem;font-weight:700;color:{t['t']};
                              margin-bottom:6px">
                    {tab['icon']} {tab['name']}
                  </div>
                  <div style="font-size:0.74rem;color:{t['lp2']};
                              line-height:1.45;margin-bottom:4px">
                    <strong style="color:{tab['accent']}">What:</strong> {tab['what']}
                  </div>
                  <div style="font-size:0.74rem;color:{t['lp2']};
                              line-height:1.45">
                    <strong style="color:{tab['accent']}">When:</strong> {tab['when']}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.caption(
            "💡 The Period selector at the top of the analytics page filters "
            "every tab. Each tab also has its own \"Override period\" picker."
        )
