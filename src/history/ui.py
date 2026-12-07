"""Streamlit page. Call render_history_page(user_id) from app.py (tab or sidebar page)."""
from __future__ import annotations

from datetime import date
from typing import Optional

import streamlit as st

from .eligibility import parse_date
from .questions import questions_for
from .service import HistoryService, RatingError, get_default_service


def _rerun():
    (getattr(st, "rerun", None) or st.experimental_rerun)()


_BADGE = {
    "rated": ":green[✓ Rated]",
    "ready to rate": ":blue[● Rate now]",
    "no_start_date": ":gray[○ Set start date]",
    "not_yet": ":gray[◷ Not yet]",
}


def render_history_page(user_id: str | None, service: HistoryService | None = None) -> None:
    st.header("My trip history")
    if not user_id:
        st.info("Sign in to keep your approved trips and rate the places you visit.")
        return

    svc = service or get_default_service()
    hist = svc.list_history(user_id)
    if not hist:
        st.info("No approved trips yet. Approve a plan and it will show up here.")
        return

    # --- All saved trips overview + picker -----------------------------------
    by_id = {h["history_id"]: h for h in hist}
    st.caption(f"Saved trips: **{len(hist)}**")
    if len(hist) > 1:
        with st.container(border=True):
            for idx, h in enumerate(hist, start=1):
                when = h.get("start_date") or (h.get("approved_at") or "")[:10] or "No start date"
                row = st.columns([4, 1.2, 1])
                row[0].markdown(f"**{idx}. {h.get('title') or 'Trip'}**  \n:gray[{when}]")
                row[1].markdown(f"`{h.get('status', 'approved')}`")
                if row[2].button("Open", key=f"hist_open_{h['history_id']}", use_container_width=True):
                    st.session_state["hist_trip"] = h["history_id"]
                    _rerun()

    def _trip_label(hid_key: str) -> str:
        item = by_id[hid_key]
        when = item.get("start_date") or (item.get("approved_at") or "")[:10] or hid_key[:6]
        return f"{item.get('title') or 'Trip'} · {item.get('status', 'approved')} · {when}"

    top = st.columns([3, 1])
    hid = top[0].selectbox(
        "Trip",
        list(by_id),
        format_func=_trip_label,
        label_visibility="collapsed",
        key="hist_trip",
    )
    status = by_id[hid]["status"]
    top[1].markdown(f"`{status}`")

    entry = svc.get_history(user_id, hid)
    cur = parse_date(entry["start_date"])

    # --- Start-date editor ----------------------------------------------------
    with st.container(border=True):
        c1, c2 = st.columns([3, 1])
        new_d = c1.date_input(
            "Trip start date",
            value=cur or date.today(),
            key=f"hist_sd_{hid}",
        )
        unchanged = new_d.isoformat() == (entry["start_date"] or "")
        if c2.button(
            "Save",
            key=f"hist_sdb_{hid}",
            type="primary",
            disabled=unchanged,
        ):
            svc.set_start_date(user_id, hid, new_d.isoformat())
            st.toast("Start date saved")
            _rerun()
        if not cur:
            st.caption(":gray[Ratings unlock once a start date is set.]")

    # --- Places ---------------------------------------------------------------
    for p in entry["places"]:
        key = f"{hid}_{p['day_number']}_{p['activity_idx']}"
        category = p.get("category") or "activity"
        if p["rated"]:
            badge = _BADGE["rated"]
        elif p["ratable"]:
            badge = _BADGE["ready to rate"]
        elif p["reason"] == "no_start_date":
            badge = _BADGE["no_start_date"]
        else:
            badge = _BADGE["not_yet"]

        with st.expander(f"**Day {p['day_number']}** · {p['name']}  {badge}"):
            st.caption(
                f"Day {p['day_number']} · {p['name']} · "
                f"{str(category).replace('_', ' ').title()}"
            )
            if not p["ratable"]:
                st.caption(
                    "You can rate this place after its scheduled time."
                    if p["reason"] == "not_yet"
                    else "Set the trip start date above."
                )
                continue

            prev = (p["rating"] or {}).get("answers", {})
            with st.form(f"form_{key}"):
                answers = {}
                for q in questions_for(category):
                    ids = [o["id"] for o in q["options"]]
                    lab = {o["id"]: o["label"] for o in q["options"]}
                    prev_val = prev.get(q["id"])
                    answers[q["id"]] = st.radio(
                        q["text"],
                        ids,
                        format_func=lab.get,
                        horizontal=True,
                        index=ids.index(prev_val) if prev_val in ids else None,
                        key=f"q_{key}_{q['id']}",
                    )
                submitted = st.form_submit_button("Save rating", type="primary")

            # Process submit OUTSIDE the form block so toast/errors survive rerun
            if submitted:
                if any(v is None for v in answers.values()):
                    st.error("Please answer every question.")
                else:
                    try:
                        svc.submit_rating(
                            user_id,
                            hid,
                            p["day_number"],
                            p["activity_idx"],
                            answers,
                        )
                        st.toast("Saved. Thank you!")
                        _rerun()
                    except RatingError as e:
                        st.error(str(e))

    # --- Preference suggestions ----------------------------------------------
    pending = svc.list_suggestions(user_id)
    if pending:
        st.divider()
        st.subheader("Update my preferences?")
        for s in pending:
            icon = "👍" if s["polarity"] == "like" else "🚫"
            with st.container(border=True):
                row = st.columns([5, 1, 1])
                row[0].markdown(f"{icon} **{s['value']}**  \n:gray[{s['evidence']}]")
                if row[1].button(
                    "Accept", key=f"acc_{s['id']}", type="primary"
                ):
                    try:
                        svc.accept_suggestion(user_id, s["id"])
                    except RatingError as e:
                        st.error(str(e))
                    _rerun()
                if row[2].button("Dismiss", key=f"dis_{s['id']}"):
                    svc.dismiss_suggestion(user_id, s["id"])
                    _rerun()