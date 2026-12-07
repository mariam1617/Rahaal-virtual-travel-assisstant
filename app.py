"""Ra7al - Egypt Travel Concierge (Streamlit front end).

Requires streamlit >= 1.39 (container keys, column vertical alignment).

Demo sign-in: any of the DEMO_USERS usernames with the demo password
(default "ra7al2026", override with the RA7AL_DEMO_PASSWORD environment
variable). Replace `authenticate` with a real auth backend when ready.
"""

#  import hmac
import logging
import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()
import re
import uuid
from datetime import date, timedelta
import streamlit as st

from src.agents.execution.graph import execution_app
from src.agents.feedback.graph import feedback_app
from src.agents.planner.graph import planner_app
from src.agents.supervisor.graph import create_supervisor_graph
from src.agents.tourist_help.graph import tourist_help_app
from src.history.ui import render_history_page
from src.runner import _persist as _runner_persist
from src.runner import owner_key_for, resume_target, resume_turn, run_turn
from src.agents.feedback.profiling import extract_constraints_from_text

from src.services.auth import AuthService
from src.state.schema import TripRequirements

logger = logging.getLogger("ra7al.ui")


# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

ROUTE_LABELS = {
    "planner": "Planner",
    "tourist_help": "Tourist Help",
    "execution": "Booking and Calendar",
    "feedback": "Feedback",
    "profiling": "Travel Interview",
    "out_of_scope": "Out of Scope",
}

ROUTE_DESCRIPTIONS = {
    "planner": "Builds day-by-day itineraries that fit your budget.",
    "tourist_help": "Visas, emergencies, transport and local know-how.",
    "execution": "Bookings and calendar entries, only after you approve.",
    "feedback": "Collects and learns from your trip feedback.",
}

DESTINATIONS = [
    (
        "Cairo & Giza",
        "Pyramids, the Sphinx, museums and Khan el-Khalili.",
        "#C9A227",
        "#A8841A",
    ),
    (
        "Luxor",
        "Karnak, the Valley of the Kings and Nile sunsets.",
        "#B5523B",
        "#8E3B28",
    ),
    ("Aswan", "Felucca rides, Philae and Nubian villages.", "#0E6B66", "#0A4F4B"),
    (
        "Alexandria",
        "Mediterranean corniche, Qaitbay Citadel and the library.",
        "#2B6A9E",
        "#1D4E78",
    ),
    (
        "Red Sea & Sinai",
        "Hurghada, Sharm El Sheikh and Dahab: reefs and desert.",
        "#2BA5A0",
        "#1D7E7A",
    ),
    (
        "Siwa",
        "Palm oasis, salt lakes and dunes in the Western Desert.",
        "#8A6D3B",
        "#6B5329",
    ),
]

SUGGESTIONS = [
    ("Plan a trip", "Plan a 5-day trip to Luxor and Aswan with a budget of $900"),
    ("Visa and entry", "What are the visa requirements for visiting Egypt?"),
    ("Emergency help", "What are the emergency numbers in Egypt?"),
    ("Local tips", "What should I know about taxis and tipping in Cairo?"),
]
EGYPT_DESTINATIONS = [
    "Cairo",
    "Giza",
    "Luxor",
    "Aswan",
    "Alexandria",
    "Hurghada",
    "Sharm El Sheikh",
    "Dahab",
    "El Gouna",
]

_PLANNING_RE = re.compile(
    r"\b(plan|planning|itinerary|trip|vacation|holiday)\b|\b(days?|nights?)\s+in\b",
    re.IGNORECASE,
)
# Messages that mention "plan"/"trip" but are really help, booking or edit requests
_NOT_PLANNING_RE = re.compile(
    r"\b(visa|emergency|taxi|tip|tipping|safe|safety|hospital|police|book|reserve|"
    r"ticket|calendar|change|modify|remove|replace|swap|update|rate|review)\b",
    re.IGNORECASE,
)

# Demo accounts. username == user_id used by the agents.
DEMO_USERS = {
    "test_user": {"name": "Test Traveler"},
    "user_101": {"name": "Traveler 101"},
    "user_202": {"name": "Traveler 202"},
}
DEMO_PASSWORD = os.environ.get("RA7AL_DEMO_PASSWORD", "ra7al2026")


st.set_page_config(
    page_title="Ra7al | Egypt Travel Concierge",
    page_icon="R",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ----------------------------------------------------------------------------
# Styling
# ----------------------------------------------------------------------------

PYRAMID_BG = (
    "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 560 280'>"
    "<circle cx='400' cy='95' r='54' fill='%23C9A227' opacity='.85'/>"
    "<polygon points='30,280 200,70 370,280' fill='%230E6B66' opacity='.75'/>"
    "<polygon points='200,280 350,115 500,280' fill='%231B5A6B' opacity='.8'/>"
    "<polygon points='340,280 450,160 560,280' fill='%23244760' opacity='.9'/>"
    '</svg>") no-repeat right bottom / contain'
)

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Amiri:wght@700&family=Cinzel:wght@500;700&family=Inter:wght@400;500;600&display=swap');
:root { --sand:#F4E6C3; --papyrus:#FBF6E9; --gold:#C9A227; --gold-deep:#A8841A; --teal:#0E6B66; --turq:#2BA5A0; --navy:#12263A; --terra:#B5523B; --ink:#1E2F3D; --muted:#6B7A83; --line:#E6DBB9; }
.stApp, .stMarkdown, .stButton button, input, textarea { font-family:'Inter','Segoe UI',Arial,sans-serif; }
.stApp { background:var(--papyrus); color:var(--ink); }
h1, h2, h3 { font-family:'Cinzel',Georgia,serif; color:var(--navy); letter-spacing:.5px; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] { display:none !important; }
[data-testid="stHeader"] { background:transparent; }
.block-container { padding-top:.9rem; padding-bottom:3rem; max-width:1180px; }

.egypt-band { height:8px; border-radius:4px; background:repeating-linear-gradient(90deg,var(--gold) 0 14px,var(--teal) 14px 28px,var(--terra) 28px 42px,var(--teal) 42px 56px); }

.st-key-navbar { background:white; border:1px solid var(--line); border-bottom:3px solid var(--gold); border-radius:12px; padding:10px 18px; box-shadow:0 4px 18px rgba(18,38,58,.06); margin-bottom:18px; }
.brand { display:flex; align-items:center; gap:12px; }
.brand-mark { width:42px; height:42px; background:linear-gradient(135deg,var(--teal),var(--navy)); color:var(--gold); display:grid; place-items:center; border-radius:9px; font-family:'Cinzel',serif; font-weight:700; font-size:21px; border:2px solid var(--gold); }
.brand-name { font-family:'Cinzel',serif; font-weight:700; font-size:22px; color:var(--navy); letter-spacing:2px; line-height:1; }
.brand-ar { font-family:'Amiri',serif; color:var(--gold-deep); font-size:20px; margin-left:6px; letter-spacing:0; }
.brand-sub { font-size:10.5px; color:var(--muted); letter-spacing:1.6px; text-transform:uppercase; margin-top:4px; }
.nav-links { display:flex; gap:28px; justify-content:center; }
.nav-links a { color:var(--navy); text-decoration:none; font-weight:500; font-size:14px; padding-bottom:3px; border-bottom:2px solid transparent; }
.nav-links a:hover { border-color:var(--gold); }
.user-chip { display:flex; align-items:center; gap:10px; justify-content:flex-end; }
.avatar { width:34px; height:34px; border-radius:50%; background:var(--teal); color:white; display:grid; place-items:center; font-weight:600; font-size:14px; border:2px solid var(--gold); }
.user-chip .who { line-height:1.15; text-align:right; }
.user-chip .who b { font-size:13.5px; color:var(--navy); }
.user-chip .who span { display:block; font-size:11.5px; color:var(--muted); }

[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] { background:var(--gold); color:var(--navy); border:1px solid var(--gold-deep); border-radius:8px; font-weight:600; }
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover { background:#D8B538; color:var(--navy); border-color:var(--gold-deep); }
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] { background:white; color:var(--navy); border:1px solid var(--line); border-radius:8px; font-weight:500; }
[data-testid="stBaseButton-secondary"]:hover { border-color:var(--gold); color:var(--teal); background:#FFFDF6; }

.st-key-hero { position:relative; overflow:hidden; background:linear-gradient(135deg,#0B4650 0%,#12263A 62%); border-radius:16px; border-bottom:6px solid var(--gold); padding:54px 48px 34px; margin-bottom:26px; }
.st-key-hero::after { content:""; position:absolute; right:0; bottom:0; width:58%; height:100%; background:__PYRAMIDS__; pointer-events:none; }
.st-key-hero > div { position:relative; z-index:1; }
.eyebrow { color:var(--gold); font-size:12.5px; font-weight:600; letter-spacing:3px; text-transform:uppercase; }
.hero-title { font-family:'Cinzel',serif; font-weight:700; color:white; font-size:46px; line-height:1.12; margin:10px 0 14px; max-width:620px; }
.hero-sub { color:#E8EEF0; font-size:17px; line-height:1.6; max-width:540px; margin-bottom:22px; }
.ghost-btn { display:inline-block; padding:7px 16px; border:1px solid rgba(255,255,255,.55); border-radius:8px; color:white !important; text-decoration:none; font-weight:500; font-size:14px; }
.ghost-btn:hover { border-color:var(--gold); color:var(--gold) !important; }
.stat-row { display:flex; gap:36px; margin-top:26px; flex-wrap:wrap; }
.stat b { display:block; color:var(--gold); font-family:'Cinzel',serif; font-size:24px; }
.stat span { color:#CFE0E2; font-size:12.5px; letter-spacing:.5px; }

.section-title { text-align:center; margin:34px 0 6px; font-family:'Cinzel',serif; font-size:28px; font-weight:700; color:var(--navy); }
.section-sub { text-align:center; color:var(--muted); margin-bottom:22px; }
.dest-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:16px; }
.dest-card { background:white; border:1px solid var(--line); border-radius:12px; overflow:hidden; box-shadow:0 2px 10px rgba(18,38,58,.05); transition:transform .15s, box-shadow .15s; }
.dest-card:hover { transform:translateY(-3px); box-shadow:0 10px 24px rgba(18,38,58,.12); }
.dest-top { height:78px; }
.dest-body { padding:14px 18px 18px; }
.dest-body h4 { margin:0 0 6px; font-family:'Cinzel',serif; color:var(--navy); font-size:18px; }
.dest-body p { margin:0; color:var(--muted); font-size:14px; line-height:1.5; }
.svc-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; }
.svc-card { background:white; border:1px solid var(--line); border-top:4px solid var(--gold); border-radius:12px; padding:18px; }
.svc-card h4 { margin:0 0 6px; color:var(--teal); font-size:16px; }
.svc-card p { margin:0; font-size:13.5px; color:var(--muted); line-height:1.5; }
.step-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; }
.step { text-align:center; padding:8px 12px; }
.step .num { width:44px; height:44px; margin:0 auto 10px; border-radius:50%; background:var(--navy); color:var(--gold); display:grid; place-items:center; font-family:'Cinzel',serif; font-weight:700; border:2px solid var(--gold); }
.step h4 { margin:0 0 4px; color:var(--navy); font-size:15.5px; }
.step p { margin:0; font-size:13.5px; color:var(--muted); line-height:1.5; }
.site-footer { margin-top:44px; padding:18px 0 4px; text-align:center; color:var(--muted); font-size:12.5px; }

.auth-card-title { font-family:'Cinzel',serif; font-size:26px; font-weight:700; color:var(--navy); margin:0 0 4px; }
.auth-card-sub { color:var(--muted); margin-bottom:12px; font-size:14px; }
.demo-hint { background:var(--sand); border:1px dashed var(--gold-deep); border-radius:8px; padding:9px 12px; font-size:12.5px; color:var(--navy); margin-top:10px; }
.st-key-authcard { background:white; border:1px solid var(--line); border-top:5px solid var(--gold); border-radius:14px; padding:26px 28px; box-shadow:0 10px 30px rgba(18,38,58,.08); }

.welcome h2 { margin:0; font-size:28px; }
.welcome p { color:var(--muted); margin:4px 0 14px; }
[data-testid="stSidebar"] { background:linear-gradient(180deg,#F7ECCE,#F0DFB0); border-right:3px solid var(--gold); }
.side-card { background:white; border:1px solid var(--line); border-radius:12px; padding:14px; display:flex; gap:12px; align-items:center; margin-bottom:6px; }
.side-card b { color:var(--navy); font-size:14px; }
.side-card span { display:block; color:var(--muted); font-size:12px; }
.side-h { font-family:'Cinzel',serif; font-size:13px; letter-spacing:1.5px; text-transform:uppercase; color:var(--gold-deep); margin:16px 0 8px; font-weight:700; }
.route-item { background:rgba(255,255,255,.7); border-left:3px solid var(--teal); border-radius:6px; padding:8px 10px; margin-bottom:6px; }
.route-item b { font-size:13px; color:var(--navy); }
.route-item span { display:block; font-size:12px; color:var(--muted); line-height:1.4; }
/* Hide avatar icons but keep them in DOM so :has() works */
[data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"],
[data-testid="stChatMessageAvatarCustom"] {
    display: none !important;
}

/* Base message card — high-contrast defaults */
[data-testid="stChatMessage"] {
    background: white;
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 14px 16px;
    box-shadow: 0 1px 6px rgba(18,38,58,.04);
    width: fit-content;
    max-width: 78%;
    min-width: 120px;
    color: var(--ink) !important;   /* force readable text */
}

/* Force all markdown text inside messages to be readable */
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li,
[data-testid="stChatMessage"] span,
[data-testid="stChatMessage"] strong,
[data-testid="stChatMessage"] em {
    color: var(--ink) !important;
    opacity: 1 !important;
}

/* User bubble: sand background + gold border (matches chatAvatarIcon-user in Streamlit 1.39+) */
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]),
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    align-self: flex-end;
    margin-left: auto;
    background: var(--sand) !important;
    border-color: var(--gold) !important;
    border-bottom-right-radius: 3px;
}

/* Assistant bubble: subtle left accent */
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-assistant"]),
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
    align-self: flex-start;
    margin-right: auto;
    border-bottom-left-radius: 3px;
}

/* Keep stale messages from fading during reruns */
[data-stale="true"],
.stale-element {
    opacity: 1 !important;
    transition: none !important;
}

[data-testid="stChatInput"] {
    border: 2px solid var(--teal);
    border-radius: 12px;
    background: white;
}
.route-badge { display:inline-block; margin-top:10px; padding:3px 10px; border-radius:999px; background:var(--sand); border:1px solid var(--gold); color:var(--navy); font-size:12px; }
.st-key-suggestions [data-testid="stBaseButton-secondary"] { height:auto; text-align:left; padding:14px 16px; white-space:normal; justify-content:flex-start; border-left:4px solid var(--gold); }
.st-key-approval { border:1px solid var(--gold) !important; border-top:5px solid var(--gold) !important; border-radius:12px !important; background:white; }

@media (max-width: 900px) {
    [data-testid="stChatMessage"] { max-width:92%; }
  .dest-grid, .svc-grid, .step-grid { grid-template-columns:1fr 1fr; }
  .hero-title { font-size:34px; }
  .st-key-hero { padding:36px 24px 26px; }
  .nav-links { display:none; }
}
@media (max-width: 560px) { .dest-grid, .svc-grid, .step-grid { grid-template-columns:1fr; } }
"""

HIDE_SIDEBAR_CSS = """
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] { display:none !important; }
"""


def html(markup):
    """Render HTML safely through markdown (strips indentation and blank lines)."""
    flat = "".join(line.strip() for line in markup.strip().splitlines())
    st.markdown(flat, unsafe_allow_html=True)


def inject_css(signed_in):
    css = BASE_CSS.replace("__PYRAMIDS__", PYRAMID_BG)
    if not signed_in:
        css += HIDE_SIDEBAR_CSS
    st.markdown(
        "<style>" + " ".join(css.split("\n")) + "</style>", unsafe_allow_html=True
    )


# ----------------------------------------------------------------------------
# Cached resources
# ----------------------------------------------------------------------------

from langgraph.checkpoint.memory import MemorySaver


@st.cache_resource
def get_supervisor():
    return create_supervisor_graph(checkpointer=MemorySaver())


@st.cache_resource
def get_auth_service():
    return AuthService()


@st.cache_resource
def setup_logging():
    logger = logging.getLogger()  # Root logger
    logger.setLevel(logging.INFO)
    logger.setLevel(logging.DEBUG)  # Set to DEBUG for detailed logs

    if not any(
        isinstance(h, logging.FileHandler) and h.baseFilename.endswith("app.log")
        for h in logger.handlers
    ):
        file_handler = logging.FileHandler("app.log", encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        logger.addHandler(file_handler)

    return logger


setup_logging()
log = logging.getLogger(__name__)
log.info("Streamlit app started")

# ----------------------------------------------------------------------------
# Helpers (unchanged agent-facing logic)
# ----------------------------------------------------------------------------


def extract_destination(text):
    from src.agents.feedback.profiling import extract_constraints_from_text

    return extract_constraints_from_text(text).get("destination")


def format_itinerary(plan):
    if not isinstance(plan, dict):
        return ""
    lines = [
        f"### {plan.get('title') or 'Your itinerary'}",
        f"Status: **{plan.get('status', 'draft')}**",
    ]
    total_cost = 0.0
    for day in plan.get("days", []):
        day_cost = day.get("estimated_cost", 0.0)
        total_cost += float(day_cost or 0)
        day_date = f" ({day['date']})" if day.get("date") else ""
        lines.append(
            f"\n#### Day {day.get('day_number', '?')}{day_date} - ${float(day_cost or 0):.2f}"
        )
        activities = day.get("activities", [])
        if not activities:
            lines.append("- No activities scheduled.")
            continue
        for activity in activities:
            name = activity.get("name", "Activity")
            time_slot = activity.get("time_slot")
            act_cost = float(activity.get("cost_usd", 0) or 0)
            transit_cost = float(activity.get("transit_cost_usd", 0) or 0)
            prefix = f"[{time_slot.title()}] " if time_slot else ""
            # Show transit cost inline so displayed costs sum to the day total
            if transit_cost > 0:
                lines.append(
                    f"- {prefix}{name} - ${act_cost:.2f} + ${transit_cost:.2f} transport"
                )
            else:
                lines.append(f"- {prefix}{name} - ${act_cost:.2f}")
    lines.append(f"\n**Estimated total: ${total_cost:.2f}**")
    return "\n".join(lines)


def get_interrupt_payload(result):
    interrupts = result.get("__interrupt__", [])
    log.debug(f"Interrupts: {interrupts}")
    if not interrupts:
        return None
    first = interrupts[0]
    return getattr(first, "value", first)


def confidence_label(confidence):
    return (
        f"{confidence:.0%}" if isinstance(confidence, (int, float)) else "Not available"
    )


def route_badge(route, confidence):
    html(
        f'<div class="route-badge">Routed to {ROUTE_LABELS.get(route, route)} '
        f"&middot; Confidence {confidence_label(confidence)}</div>"
    )


def initials(name):
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    return "".join(p[0].upper() for p in parts[:2]) or "R"


def dispatch_specialist(route, text, state):
    log.info(f"Dispatching to route '{route}' with text: {text}")
    session_id = state.get("session_id") or st.session_state.get(
        "session_id", "streamlit-default"
    )
    graph_config = {"configurable": {"thread_id": f"{route}-{session_id}"}}

    if route == "planner":
        parsed = extract_constraints_from_text(text)
        duration = parsed.get("duration_days") or 3
        budget = parsed.get("total_budget") or 500.0
        requirements = state.get("trip_requirements") or TripRequirements(
            destination=parsed.get("destination"),
            duration_days=max(1, min(int(duration), 14)),
            total_budget=float(budget),
        )
        result = run_turn(
            planner_app,
            text,
            owner_key=owner_key_for(state.get("user_id"), session_id),
            config=graph_config,
            extra={
                "trip_requirements": requirements,
                "user_preferences": state.get("user_preferences"),
            },
        )
        interrupt_payload = get_interrupt_payload(result)
        if interrupt_payload:
            plan = (
                interrupt_payload.get("plan")
                if isinstance(interrupt_payload, dict)
                else None
            )
            return {
                "text": format_itinerary(plan),
                "approval_required": True,
                "plan": plan,
                "thread_id": graph_config["configurable"]["thread_id"],
                "interrupt_payload": interrupt_payload,
                "use_supervisor": False,
                "requirements": requirements,
            }
        plan = result.get("current_plan")
        plan_dict = plan.model_dump() if hasattr(plan, "model_dump") else plan
        itinerary_text = format_itinerary(plan_dict) if plan_dict else ""
        response = (
            result.get("response")
            or "The Planner Agent completed the itinerary request."
        )
        return {
            "text": f"{itinerary_text}\n\n{response}".strip(),
            "approval_required": False,
        }

    if route == "tourist_help":
        result = run_turn(
            tourist_help_app,
            text,
            owner_key=owner_key_for(state.get("user_id"), session_id),
            config=graph_config,
            extra={
                "current_intent": "unclassified",
                "raw_coordinates": state.get("raw_coordinates"),
            },
        )
        return (
            result.get("response")
            or "The Tourist Help Agent could not find a verified answer."
        )

    if route == "feedback":
        fb_extra: dict[str, Any] = {"user_id": state.get("user_id")}
        prefs = state.get("user_preferences") or st.session_state.get(
            "guest_preferences"
        )
        if prefs is not None:
            fb_extra["user_preferences"] = prefs
        result = run_turn(
            feedback_app,
            text,
            owner_key=owner_key_for(state.get("user_id"), session_id),
            config=graph_config,
            extra=fb_extra,
        )
        if result.get("user_preferences") is not None:
            st.session_state.guest_preferences = result["user_preferences"]
        return result.get("response") or "The Feedback Agent processed your request."

    if route == "execution":
        result = run_turn(
            execution_app,
            text,
            owner_key=owner_key_for(state.get("user_id"), session_id),
            config=graph_config,
            extra={
                "approval_status": "blocked",
            },
        )
        return (
            result.get("response")
            or "This booking requires an approved itinerary before it can proceed."
        )

    return None


# ----------------------------------------------------------------------------
# Session state and auth
# ----------------------------------------------------------------------------


def init_state():
    defaults = {
        "messages": [],
        "route_history": [],
        "session_id": str(uuid.uuid4()),
        "pending_approval": None,
        "guest_preferences": None,
        "auth_user": None,
        "show_login": False,
        "show_history": False,
        "auth_error": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def open_login():
    st.session_state.show_login = True
    st.session_state.auth_error = None


def close_login():
    st.session_state.show_login = False
    st.session_state.auth_error = None


def sign_out():
    st.session_state.auth_user = None
    st.session_state.show_login = False
    st.session_state.show_history = False
    st.session_state.auth_error = None
    st.session_state.messages = []
    st.session_state.route_history = []
    st.session_state.pending_approval = None
    st.session_state.guest_preferences = None
    st.session_state.session_id = str(uuid.uuid4())
    for k in ("trip_prefill", "trip_form_result", "open_trip_dialog"):
        st.session_state.pop(k, None)


def clear_conversation():
    st.session_state.messages = []
    st.session_state.route_history = []
    st.session_state.show_history = False
    st.session_state.pending_approval = None
    for k in ("trip_prefill", "trip_form_result", "open_trip_dialog"):
        st.session_state.pop(k, None)


def queue_prompt(text):
    st.session_state.queued_prompt = text


def needs_trip_details(text):
    """True when the message is a new-trip planning request."""
    return bool(_PLANNING_RE.search(text)) and not _NOT_PLANNING_RE.search(text)


def open_trip_dialog_for(text):
    """Pre-fill the popup with whatever can be parsed from the message."""
    from src.agents.feedback.profiling import extract_constraints_from_text

    st.session_state.trip_prefill = extract_constraints_from_text(text)
    st.session_state.open_trip_dialog = True


@st.dialog("Plan your Egypt trip", width="large")
def trip_details_dialog():
    seed = st.session_state.get("trip_prefill") or {}
    default_dests = [d for d in seed.get("destinations", []) if d in EGYPT_DESTINATIONS]
    default_days = max(1, min(int(seed.get("duration_days") or 3), 14))
    default_budget = float(seed.get("total_budget") or 500.0)
    start_default = date.today() + timedelta(days=14)

    st.caption(
        "A few details so I can build an itinerary that fits. Nothing is booked yet."
    )
    with st.form("trip_details_form", border=False):
        destinations = st.multiselect(
            "Where in Egypt?",
            EGYPT_DESTINATIONS,
            default=default_dests,
            placeholder="Choose one or more destinations",
        )
        dates = st.date_input(
            "Travel dates (start and end)",
            value=(start_default, start_default + timedelta(days=default_days - 1)),
            min_value=date.today(),
            format="DD/MM/YYYY",
        )
        c1, c2 = st.columns(2)
        with c1:
            budget = st.number_input(
                "Total budget (USD)", min_value=50.0, value=default_budget, step=50.0
            )
        with c2:
            travelers = st.number_input(
                "Travelers", min_value=1, max_value=20, value=1, step=1
            )
        submitted = st.form_submit_button(
            "Create my itinerary", type="primary", use_container_width=True
        )

    if not submitted:
        return

    errors = []
    n_days = 0
    if not destinations:
        errors.append("Please choose at least one destination.")
    if not (isinstance(dates, (tuple, list)) and len(dates) == 2):
        errors.append("Please pick both a start and an end date.")
    else:
        if dates[1] < dates[0]:
            errors.append("The end date must be on or after the start date.")
        else:
            n_days = (dates[1] - dates[0]).days + 1
            if n_days > 14:
                errors.append("Trips are limited to 14 days. Please shorten your dates.")
    if errors:
        for e in errors:
            st.error(e)
        return

    start, end = dates
    dest = " & ".join(destinations)
    traveler_word = "traveler" if travelers == 1 else "travelers"

    from src.state.schema import TripRequirements

    requirements = TripRequirements(
        destination=dest,
        duration_days=n_days,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        total_budget=float(budget),
        companions_count=int(travelers),
    )
    st.session_state.trip_form_result = {
        "requirements": requirements,
        # What the supervisor/LLM sees (routes cleanly to the planner)
        "prompt": (
            f"Plan a {n_days}-day trip to {dest} from {start:%d %b %Y} to {end:%d %b %Y} "
            f"with a budget of ${budget:,.0f} for {int(travelers)} {traveler_word}"
        ),
        # What the user sees in the chat history
        "display": (
            f"**Trip details:** {dest} · {start:%d %b} to {end:%d %b %Y} · "
            f"${budget:,.0f} budget · {int(travelers)} {traveler_word}"
        ),
    }
    st.rerun()  # closes the dialog and re-runs the app with the result


# ----------------------------------------------------------------------------
# Shared layout pieces
# ----------------------------------------------------------------------------


def render_navbar(user):
    with st.container(key="navbar"):
        left, middle, right = st.columns([2.6, 4, 3], vertical_alignment="center")
        with left:
            html(
                """
                <div class="brand">
                  <div class="brand-mark">R</div>
                  <div>
                    <div class="brand-name">RA7AL<span class="brand-ar">رحال</span></div>
                    <div class="brand-sub">Egypt Travel Concierge</div>
                  </div>
                </div>
                """
            )
        with middle:
            if not user:
                html(
                    """
                    <div class="nav-links">
                      <a href="#destinations">Destinations</a>
                      <a href="#services">Services</a>
                      <a href="#how-it-works">How it works</a>
                    </div>
                    """
                )
        with right:
            if user:
                # 3 columns: [user chip] [history button] [sign out]
                info, hist_btn, signout_btn = st.columns(
                    [2.0, 1.0, 1.0], vertical_alignment="center"
                )
                with info:
                    html(
                        f"""
                        <div class="user-chip">
                          <div class="who"><b>{user["name"]}</b><span>{user["user_id"]}</span></div>
                          <div class="avatar">{initials(user["name"])}</div>
                        </div>
                        """
                    )
                with hist_btn:
                    st.button(
                        "History",
                        on_click=lambda: st.session_state.update(
                            show_history=not st.session_state.show_history
                        ),
                        use_container_width=True,
                        key="nav_history",
                    )
                with signout_btn:
                    st.button(
                        "Sign out",
                        on_click=sign_out,
                        use_container_width=True,
                        key="nav_signout",
                    )
            else:
                c_in, c_up = st.columns([1, 1.2], vertical_alignment="center")
                with c_in:
                    st.button(
                        "Sign in",
                        on_click=open_login,
                        use_container_width=True,
                        key="nav_signin",
                    )
                with c_up:
                    st.button(
                        "Sign up",
                        type="primary",
                        on_click=open_login,
                        use_container_width=True,
                        key="nav_signup",
                    )


def render_footer():
    html('<div class="egypt-band"></div>')
    html(
        """
        <div class="site-footer">
          Ra7al &middot; Egypt-exclusive travel concierge &middot; Itineraries are estimates; nothing is booked or charged without your approval.
        </div>
        """
    )


# ----------------------------------------------------------------------------
# Signed-out views
# ----------------------------------------------------------------------------


def render_landing():
    with st.container(key="hero"):
        html('<div class="eyebrow">Egypt, planned for you</div>')
        html(
            '<div class="hero-title">From the pyramids to the Red Sea, in one conversation.</div>'
        )
        html(
            '<div class="hero-sub">Ra7al is an AI travel concierge built only for Egypt. '
            "Tell it where you want to go and it plans, answers your practical questions, "
            "and asks for your approval before anything is booked.</div>"
        )
        c1, c2, _ = st.columns([1.3, 1.3, 4], vertical_alignment="center")
        with c1:
            st.button(
                "Start planning",
                type="primary",
                on_click=open_login,
                use_container_width=True,
                key="hero_cta",
            )
        with c2:
            html('<a class="ghost-btn" href="#how-it-works">How it works</a>')
        html(
            """
            <div class="stat-row">
              <div class="stat"><b>9</b><span>Destinations</span></div>
              <div class="stat"><b>4</b><span>Specialist agents</span></div>
              <div class="stat"><b>100%</b><span>Approval before booking</span></div>
            </div>
            """
        )

    html('<div id="destinations"></div><div class="section-title">Where to?</div>')
    html(
        '<div class="section-sub">Egypt is more than one trip. Start with a region.</div>'
    )
    cards = "".join(
        f'<div class="dest-card"><div class="dest-top" style="background:linear-gradient(135deg,{a},{b})"></div>'
        f'<div class="dest-body"><h4>{name}</h4><p>{blurb}</p></div></div>'
        for name, blurb, a, b in DESTINATIONS
    )
    html(f'<div class="dest-grid">{cards}</div>')

    html(
        '<div id="services"></div><div class="section-title">Your team of specialists</div>'
    )
    html(
        '<div class="section-sub">Every message is routed to the agent best suited to answer it.</div>'
    )
    svc = "".join(
        f'<div class="svc-card"><h4>{ROUTE_LABELS[key]}</h4><p>{desc}</p></div>'
        for key, desc in ROUTE_DESCRIPTIONS.items()
    )
    html(f'<div class="svc-grid">{svc}</div>')

    html('<div id="how-it-works"></div><div class="section-title">How it works</div>')
    html(
        '<div class="section-sub">Four steps, and you stay in control throughout.</div>'
    )
    html(
        """
        <div class="step-grid">
          <div class="step"><div class="num">1</div><h4>Ask</h4><p>Describe your trip or question in plain language.</p></div>
          <div class="step"><div class="num">2</div><h4>Route</h4><p>Ra7al picks the right specialist for the job.</p></div>
          <div class="step"><div class="num">3</div><h4>Review</h4><p>Check the itinerary and costs, then approve or reject.</p></div>
          <div class="step"><div class="num">4</div><h4>Book</h4><p>Bookings and calendar entries happen only after approval.</p></div>
        </div>
        """
    )
    render_footer()


def render_login():
    _, middle, _ = st.columns([1, 1.35, 1])
    with middle:  # noqa: SIM117
        with st.container(key="authcard"):
            tab_signin, tab_signup = st.tabs(["Sign In", "Sign Up (Register)"])

            with tab_signin:
                html('<div class="auth-card-title">Welcome back</div>')
                html(
                    '<div class="auth-card-sub">Sign in to continue planning your Egypt trip.</div>'
                )
                with st.form("signin_form", border=False):
                    username = st.text_input(
                        "Username", placeholder="e.g. user_101", key="login_username"
                    )
                    password = st.text_input(
                        "Password", type="password", key="login_password"
                    )
                    submitted = st.form_submit_button(
                        "Sign in", type="primary", use_container_width=True
                    )
                if submitted:
                    service = get_auth_service()
                    success, message, user, token = service.login(username, password)
                    if success and user:
                        st.session_state.auth_user = {
                            "user_id": user.user_id,
                            "name": user.name,
                            "token": token,
                        }
                        st.session_state.show_login = False
                        st.session_state.auth_error = None
                        st.session_state.session_id = str(uuid.uuid4())
                        st.rerun()
                    else:
                        st.error(message)
                html(
                    f'<div class="demo-hint"><b>Demo accounts:</b> test_user, user_101, user_202. Password: <code>{DEMO_PASSWORD}</code></div>'
                )

            with tab_signup:
                html('<div class="auth-card-title">Create Account</div>')
                html(
                    '<div class="auth-card-sub">Join Ra7al for a personalized Egypt travel journey.</div>'
                )
                with st.form("signup_form", border=False):
                    reg_name = st.text_input(
                        "Full Name", placeholder="e.g. Fatima Noor", key="reg_name"
                    )
                    reg_username = st.text_input(
                        "Username",
                        placeholder="e.g. fatima_travels",
                        key="reg_username",
                    )
                    reg_nationality = st.text_input(
                        "Nationality", value="Egyptian", key="reg_nat"
                    )
                    reg_password = st.text_input(
                        "Password (min 6 characters)", type="password", key="reg_pwd"
                    )
                    reg_confirm = st.text_input(
                        "Confirm Password", type="password", key="reg_confirm"
                    )
                    reg_submit = st.form_submit_button(
                        "Create Account", type="primary", use_container_width=True
                    )
                if reg_submit:
                    if reg_password != reg_confirm:
                        st.error("Passwords do not match.")
                    else:
                        service = get_auth_service()
                        success, message, user = service.register(
                            username=reg_username,
                            password=reg_password,
                            name=reg_name,
                            nationality=reg_nationality,
                        )
                        if success and user:
                            # Automatically log in upon successful sign-up
                            _, _, logged_user, token = service.login(
                                reg_username, reg_password
                            )
                            st.session_state.auth_user = {
                                "user_id": logged_user.user_id,
                                "name": logged_user.name,
                                "token": token,
                            }
                            st.session_state.show_login = False
                            st.session_state.auth_error = None
                            st.session_state.session_id = str(uuid.uuid4())
                            st.rerun()
                        else:
                            st.error(message)

            st.button("Back to home", on_click=close_login, key="login_back")


# ----------------------------------------------------------------------------
# Signed-in views
# ----------------------------------------------------------------------------


def render_sidebar(user):
    with st.sidebar:
        html(
            f"""
            <div class="side-card">
              <div class="avatar">{initials(user["name"])}</div>
              <div><b>{user["name"]}</b><span>Traveler profile: {user["user_id"]}</span></div>
            </div>
            """
        )
        html('<div class="side-h">Quick starts</div>')
        for label, prompt_text in SUGGESTIONS:
            st.button(
                label,
                key=f"side_{label}",
                on_click=queue_prompt,
                args=(prompt_text,),
                use_container_width=True,
            )
        html('<div class="side-h">Specialists</div>')
        for key, desc in ROUTE_DESCRIPTIONS.items():
            html(
                f'<div class="route-item"><b>{ROUTE_LABELS[key]}</b><span>{desc}</span></div>'
            )
        st.divider()
        st.button(
            "Clear conversation",
            on_click=clear_conversation,
            use_container_width=True,
            key="side_clear",
        )


def render_approval_panel():
    pending = st.session_state.pending_approval
    if not pending:
        return
    # TODO (Problem 7): Human-in-the-loop approval workflow disconnects:
    # 1. Resuming planner_app with Command(resume=...) requires a shared checkpointer thread across supervisor and planner.
    # 2. Approval returns next_agent: "execution_pending", which is not automatically forwarded to execution_app.
    # 3. Rejection terminates flow without prompting the user for desired changes or rerouting to feedback subgraph.
    # 4. Ensure approval is pinned to a specific plan_id / version so stale approvals do not apply after plan edits.
    with st.container(border=True, key="approval"):
        html('<div class="eyebrow" style="color:#A8841A">Action required</div>')
        st.markdown("## Review your itinerary")
        eval_info = (pending.get("interrupt_payload") or {}).get("evaluation")
        if isinstance(eval_info, dict):
            grade = eval_info.get("grade", "Good")
            score = eval_info.get("score")
            rationale = eval_info.get("rationale", "")
            score_text = f" ({score}/100)" if score is not None else ""
            st.success(
                f"Plan Evaluation: {grade}{score_text} — {rationale}"
                if rationale
                else f"Plan Evaluation: {grade}{score_text}"
            )
        st.markdown(format_itinerary(pending["plan"]))
        st.caption("Nothing is booked or charged unless you approve.")
        col_approve, col_reject, _ = st.columns([1.2, 1.2, 4])
        with col_approve:
            approve_clicked = st.button(
                "Approve itinerary",
                type="primary",
                use_container_width=True,
                key="approve_btn",
            )
        with col_reject:
            reject_clicked = st.button(
                "Reject itinerary", use_container_width=True, key="reject_btn"
            )

    if approve_clicked or reject_clicked:
        from src.state.schema import GeneratedPlan

        payload = pending.get("interrupt_payload") or {}
        plan_obj = pending.get("plan") or {}
        saved_reqs = pending.get("requirements")
        expected_plan_id = payload.get("plan_id") or (
            plan_obj.get("plan_id") if isinstance(plan_obj, dict) else getattr(plan_obj, "plan_id", None)
        )
        expected_plan_version = payload.get("plan_version") or (
            plan_obj.get("plan_version") if isinstance(plan_obj, dict) else getattr(plan_obj, "plan_version", None)
        )

        try:
            pinned_plan = (
                plan_obj
                if isinstance(plan_obj, GeneratedPlan)
                else GeneratedPlan.model_validate(plan_obj)
            )
        except Exception:
            pinned_plan = None

        resume_value = {
            "approved": bool(approve_clicked),
            "plan_id": expected_plan_id,
            "plan_version": expected_plan_version,
        }
        resume_graph, resume_config = resume_target(
            pending,
            get_supervisor(),
            planner_app,
        )
        auth_user = st.session_state.get("auth_user") or {}
        owner_key = owner_key_for(
            auth_user.get("user_id"),
            st.session_state.get("session_id", "streamlit-default"),
        )

        # Only resume the graph when a paused checkpoint actually exists for this thread;
        # otherwise Command(resume=...) would restart from START and regenerate a default Cairo plan.
        has_paused_checkpoint = False
        try:
            snap = resume_graph.get_state(resume_config)
            has_paused_checkpoint = bool(snap and getattr(snap, "next", None))
        except Exception:
            has_paused_checkpoint = False

        resumed = None
        resumed_interrupt = None
        if has_paused_checkpoint:
            resumed = resume_turn(
                resume_graph,
                resume_value,
                owner_key=owner_key,
                config=resume_config,
            )
            resumed_interrupt = get_interrupt_payload(resumed)

        resumed_plan = resumed.get("current_plan") if isinstance(resumed, dict) else None
        resumed_plan_id = (
            getattr(resumed_plan, "plan_id", None)
            if resumed_plan is not None and not isinstance(resumed_plan, dict)
            else (resumed_plan or {}).get("plan_id")
            if isinstance(resumed_plan, dict)
            else None
        )

        # Never let a mismatched or re-interrupted graph overwrite the exact plan the user reviewed
        mismatch = bool(
            resumed_interrupt
            or (expected_plan_id and resumed_plan_id and resumed_plan_id != expected_plan_id)
        )

        plan_title = (
            pinned_plan.title
            if pinned_plan is not None
            else (plan_obj.get("title") if isinstance(plan_obj, dict) else "your itinerary")
        ) or "your itinerary"

        if approve_clicked:
            if not mismatch and resumed_plan is not None:
                approved_plan = (
                    resumed_plan
                    if isinstance(resumed_plan, GeneratedPlan)
                    else GeneratedPlan.model_validate(resumed_plan)
                )
            elif pinned_plan is not None:
                approved_plan = pinned_plan.model_copy(update={"status": "approved"})
            else:
                approved_plan = None

            if (
                not mismatch
                and isinstance(resumed, dict)
                and resumed.get("booking_status") == "confirmed"
            ):
                _runner_persist(
                    owner_key,
                    {**resumed, "current_plan": approved_plan or resumed_plan, "approval_status": "approved"},
                    fallback_requirements=saved_reqs,
                )
                exec_resp = resumed.get("response") or ""
                if exec_resp.strip() == "Your itinerary was approved and is ready for execution.":
                    exec_resp = f"Approved and booked **{plan_title}**."
                response = f"**{plan_title}** approved & saved to your trip history.\n\n{exec_resp}".strip()
                route_used = "execution"
            elif approved_plan is not None:
                exec_thread_id = f"execution-{st.session_state.get('session_id', 'streamlit-default')}-{expected_plan_id or 'plan'}"
                exec_input: dict[str, Any] = {
                    "approval_status": "approved",
                    "current_plan": approved_plan,
                    "user_id": auth_user.get("user_id"),
                }
                if saved_reqs is not None:
                    exec_input["trip_requirements"] = saved_reqs
                exec_result = execution_app.invoke(
                    exec_input,
                    config={"configurable": {"thread_id": exec_thread_id}},
                )
                _runner_persist(
                    owner_key,
                    {**exec_result, "approval_status": "approved"},
                    fallback_requirements=saved_reqs,
                )
                exec_resp = (
                    exec_result.get("response")
                    or f"Itinerary **{plan_title}** approved and booking/calendar execution completed."
                )
                response = f"**{plan_title}** approved & saved to your trip history.\n\n{exec_resp}".strip()
                route_used = "execution"
            else:
                response = "Could not locate the approved itinerary. Please try generating it again."
                route_used = "planner"
        else:
            if pinned_plan is not None:
                rejected_plan = pinned_plan.model_copy(update={"status": "review"})
                _runner_persist(
                    owner_key,
                    {
                        "current_plan": rejected_plan,
                        "approval_status": "rejected",
                        "trip_requirements": saved_reqs,
                    },
                    fallback_requirements=saved_reqs,
                )
            response = (
                f"Itinerary **{plan_title}** rejected. No bookings or charges were made. "
                "Tell me what you'd like to adjust and I can update or replan it."
            )
            route_used = "feedback"

        st.session_state.pending_approval = None
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": response,
                "route": route_used,
            }
        )
        st.rerun()


def render_history(user):
    for message in st.session_state.messages:
        role = message["role"]
        with st.chat_message(role):
            st.markdown(message["content"])
            if role == "assistant" and message.get("route"):
                route_badge(message["route"], message.get("confidence"))


def render_empty_state(user):
    first_name = user["name"].split()[0]
    html(
        f"""
        <div class="welcome">
          <h2>Marhaba, {first_name}</h2>
          <p>Ask about itineraries, visas, emergencies or bookings, or start with one of these.</p>
        </div>
        """
    )
    with st.container(key="suggestions"):
        cols = st.columns(2)
        for i, (label, prompt_text) in enumerate(SUGGESTIONS):
            with cols[i % 2]:
                st.button(
                    f"**{label}**\n\n{prompt_text}",
                    key=f"empty_{i}",
                    on_click=queue_prompt,
                    args=(prompt_text,),
                    use_container_width=True,
                )


def handle_prompt(prompt, user, trip_requirements=None, display_text=None):
    logger.debug(f"Handling prompt: {prompt}")
    shown = display_text or prompt
    st.session_state.messages.append({"role": "user", "content": shown})
    with st.chat_message("user"):
        st.markdown(shown)

    state = {
        "user_id": user["user_id"],
        "session_id": st.session_state.session_id,
        "current_location": st.session_state.get("current_location"),
        "raw_coordinates": st.session_state.get("raw_coordinates"),
        "current_intent": "unclassified",
    }
    if trip_requirements is not None:
        state["trip_requirements"] = trip_requirements
        st.session_state.pending_approval = None

    if st.session_state.get("guest_preferences") is not None:
        state["user_preferences"] = st.session_state.guest_preferences

    should_rerun_for_approval = False
    with st.chat_message("assistant"):
        route, confidence, final_state = "profiling", None, {}
        try:
            session_id = st.session_state.get("session_id", "default")
            # Generate a unique thread_id per supervisor turn so a new planning request
            # never overwrites a prior pending approval's checkpoint in the same session.
            import uuid as _uuid

            supervisor_thread_id = f"supervisor-{session_id}-{_uuid.uuid4().hex[:8]}"
            supervisor_config = {"configurable": {"thread_id": supervisor_thread_id}}
            with st.spinner("Ra7al is identifying the best specialist..."):
                final_state = run_turn(
                    get_supervisor(),
                    prompt,
                    owner_key=owner_key_for(
                        user["user_id"], st.session_state.session_id
                    ),
                    config=supervisor_config,
                    extra=state,
                )
                missing = (
                    final_state.get("missing_constraints")
                    if final_state.get("needs_profiling")
                    else None
                )
                if missing and trip_requirements is None:
                    open_trip_dialog_for(prompt)
                    st.rerun()
            if (
                final_state.get("is_guest")
                and final_state.get("user_preferences") is not None
            ):
                st.session_state.guest_preferences = final_state["user_preferences"]
            # When the supervisor finishes with FINISH/empty target, infer the actual
            # specialist from the last completed step so the route badge is meaningful.
            raw_route = final_state.get("target_subgraph") or final_state.get(
                "next_agent", "profiling"
            )
            completed = final_state.get("completed_steps") or []
            route = (
                raw_route
                if raw_route not in ("", "FINISH")
                else (completed[-1] if completed else "profiling")
            )
            confidence = final_state.get("confidence")

            # Check if the planner subgraph raised a HITL interrupt inside the supervisor graph
            supervisor_interrupt = get_interrupt_payload(final_state)
            if (
                supervisor_interrupt
                and isinstance(supervisor_interrupt, dict)
                and supervisor_interrupt.get("type") == "plan_approval"
            ):
                plan = supervisor_interrupt.get("plan")
                # plan_id = supervisor_interrupt.get("plan_id")
                # supervisor_thread_id already set above from supervisor_config
                st.session_state.pending_approval = {
                    "plan": plan,
                    "thread_id": supervisor_thread_id,
                    "interrupt_payload": supervisor_interrupt,
                    "use_supervisor": True,  # resume via supervisor graph, not planner directly
                    "requirements": trip_requirements or final_state.get("trip_requirements"),
                }
                plan_dict = (
                    plan
                    if isinstance(plan, dict)
                    else (plan.model_dump() if hasattr(plan, "model_dump") else {})
                )
                specialist_response = {
                    "text": format_itinerary(plan_dict),
                    "approval_required": True,
                    "plan": plan_dict,
                    "thread_id": supervisor_thread_id,
                    "interrupt_payload": supervisor_interrupt,
                    "use_supervisor": True,
                    "requirements": trip_requirements or final_state.get("trip_requirements"),
                }
            else:
                specialist_response = final_state.get("response")
                # Only call dispatch_specialist if supervisor returned nothing (None, not empty string)
                if specialist_response is None:
                    specialist_response = dispatch_specialist(route, prompt, state)
        except Exception as exc:
            logger.exception("Request failed")
            specialist_response = f"{type(exc).__name__}: {exc}Sorry, something went wrong while handling that request. Please try again."

        if isinstance(specialist_response, dict):
            response = specialist_response.get("text", "")
            if specialist_response.get("approval_required"):
                st.session_state.pending_approval = {
                    "plan": specialist_response["plan"],
                    "thread_id": specialist_response["thread_id"],
                    "interrupt_payload": specialist_response.get("interrupt_payload"),
                    "use_supervisor": specialist_response.get("use_supervisor", False),
                    "requirements": specialist_response.get("requirements"),
                }
                should_rerun_for_approval = True
        else:
            response = specialist_response
        response = (
            response
            or final_state.get("response")
            or (f"Your request was routed to {ROUTE_LABELS.get(route, route)}.")
        )

        st.markdown(response)
        route_badge(route, confidence)

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": response,
            "route": route,
            "confidence": confidence,
        }
    )
    st.session_state.route_history.append(route)
    if should_rerun_for_approval:
        st.rerun()


def render_workspace(user):
    typed = st.chat_input(
        "Ask Ra7al about planning, visas, emergencies, or bookings..."
    )
    prompt = typed or st.session_state.pop("queued_prompt", None)
    form_result = st.session_state.pop("trip_form_result", None)
    open_dialog = st.session_state.pop("open_trip_dialog", False)

    # New planning request: show the popup instead of asking in chat
    if prompt and not form_result and needs_trip_details(prompt):
        st.session_state.messages.append({"role": "user", "content": prompt})
        open_trip_dialog_for(prompt)
        st.session_state.pop("open_trip_dialog", None)
        open_dialog = True
        prompt = None

    render_approval_panel()
    if not st.session_state.messages and not prompt and not form_result:
        render_empty_state(user)
    render_history(user)

    if open_dialog:
        trip_details_dialog()
    elif form_result:
        handle_prompt(
            form_result["prompt"],
            user,
            trip_requirements=form_result["requirements"],
            display_text=form_result["display"],
        )
    elif prompt:
        handle_prompt(prompt, user)


# ----------------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------------

init_state()
current_user = st.session_state.auth_user
inject_css(signed_in=bool(current_user))
render_navbar(current_user)

if current_user:
    render_sidebar(current_user)
    if st.session_state.get("show_history"):
        render_history_page(current_user.get("user_id"))
        if st.button("← Back to chat", key="back_from_history"):
            st.session_state.show_history = False
            st.rerun()
    else:
        render_workspace(current_user)
elif st.session_state.show_login:
    render_login()
else:
    render_landing()
