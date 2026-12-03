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

    labels = {h["history_id"]: f"{h['title']} - {h['start_date'] or 'no start date'} ({h['status']})" for h in hist}
    hid = st.selectbox("Trip", list(labels), format_func=labels.get, key="hist_trip")

    entry = svc.get_history(user_id, hid)
    cur = parse_date(entry["start_date"])
    c1, c2 = st.columns([3, 1])
    new_d = c1.date_input("Trip start date", value=cur or date.today(), key=f"hist_sd_{hid}")
    if c2.button("Save date", key=f"hist_sdb_{hid}"):
        svc.set_start_date(user_id, hid, new_d.isoformat())
        _rerun()
    if not cur:
        st.warning("Set the trip start date to unlock ratings.")

    for p in entry["places"]:
        key = f"{hid}_{p['day_number']}_{p['activity_idx']}"
        status = "rated" if p["rated"] else ("ready to rate" if p["ratable"] else
                                              "set start date" if p["reason"] == "no_start_date" else "not yet")
        with st.expander(f"Day {p['day_number']} - {p['name']} [{status}]"):
            if not p["ratable"]:
                st.caption("You can rate this place after its scheduled time." if p["reason"] == "not_yet"
                           else "Set the trip start date above.")
                continue
            prev = (p["rating"] or {}).get("answers", {})
            with st.form(f"form_{key}"):
                answers, missing = {}, False
                for q in questions_for(p["category"]):
                    ids = [o["id"] for o in q["options"]]
                    lab = {o["id"]: o["label"] for o in q["options"]}
                    answers[q["id"]] = st.radio(q["text"], ids, format_func=lab.get, horizontal=True,
                                                index=ids.index(prev[q["id"]]) if prev.get(q["id"]) in ids else None,
                                                key=f"q_{key}_{q['id']}")
                if st.form_submit_button("Save rating"):
                    if any(v is None for v in answers.values()):
                        st.error("Please answer every question.")
                    else:
                        try:
                            svc.submit_rating(user_id, hid, p["day_number"], p["activity_idx"], answers)
                            st.success("Saved. Thank you!")
                            _rerun()
                        except RatingError as e:
                            st.error(str(e))

    pending = svc.list_suggestions(user_id)
    if pending:
        st.subheader("Update my preferences?")
        for s in pending:
            a, b, c = st.columns([4, 1, 1])
            a.write(f"{'Like' if s['polarity'] == 'like' else 'Avoid'}: **{s['value']}** - {s['evidence']}")
            if b.button("Accept", key=f"acc_{s['id']}"):
                try:
                    svc.accept_suggestion(user_id, s["id"])
                except RatingError as e:
                    st.error(str(e))
                _rerun()
            if c.button("Dismiss", key=f"dis_{s['id']}"):
                svc.dismiss_suggestion(user_id, s["id"])
                _rerun()
