"""
app.py — AdvisorPath, single-file Streamlit app.

Run it with:
    streamlit run app.py

Streamlit reruns this whole file top-to-bottom every time you click
something. `st.session_state` is the only thing that survives between
reruns — it's doing the same job as saved state anywhere else, just with a
different mental model: instead of one part of the page updating in place,
the whole script just runs again, remembers what happened before, and
picks up where it left off.
"""

import streamlit as st
from dotenv import load_dotenv

import agents
import db
import questions
from circuit_breaker import SAFE_FALLBACK_BODY, SAFE_FALLBACK_TITLE, screen_input

load_dotenv()
db.init_db()
db.seed_if_empty()

st.set_page_config(page_title="AdvisorPath", page_icon="🧭")

# One block of custom styling for the timeline look — everything else in
# this file is plain Streamlit calls. `[data-testid="stAppViewContainer"]`
# is Streamlit's own internal name for the page background; if a future
# Streamlit version renames it, the gradient just won't show — nothing
# else breaks, since every widget below is still a normal st.* call.
TIMELINE_CSS = """
<style>
[data-testid="stAppViewContainer"] {
    background: linear-gradient(180deg, #2b2fad 0%, #6a3fb5 45%, #9b3fb0 75%, #c23fa0 100%);
}
.roadmap-eyebrow {
    color: rgba(255,255,255,0.8); letter-spacing: 3px; font-size: 0.75rem;
    text-transform: uppercase; text-align: center; font-weight: 700; margin-bottom: 0;
}
.roadmap-title {
    color: white; text-align: center; font-weight: 800; font-size: 2.2rem;
    margin-top: 0; margin-bottom: 2rem;
}
.timeline-card {
    background: rgba(30, 20, 70, 0.55); border-radius: 14px; padding: 14px 18px;
    color: white; margin-bottom: 6px;
}
.timeline-card .horizon-label {
    font-size: 0.7rem; text-transform: uppercase; letter-spacing: 1px; opacity: 0.75;
    margin-bottom: 4px;
}
.timeline-node { display: flex; flex-direction: column; align-items: center; height: 100%; }
.timeline-dot {
    width: 16px; height: 16px; border-radius: 50%; background: white; flex-shrink: 0;
    box-shadow: 0 0 0 4px rgba(255,255,255,0.25);
}
.timeline-line { width: 3px; flex-grow: 1; min-height: 50px; background: rgba(255,255,255,0.6); }
</style>
"""

# ── session state: the conversation so far, plus which "page" we're on ────
defaults = {
    "answered": {},           # question_id -> raw answer (used for logic)
    "answer_labels": {},      # question_id -> human-readable answer (used for display)
    "phase": "onboarding",    # "onboarding" or "dashboard"
    "background_course_options": [],
    "blocked_reason": None,
    "roadmap_items": [],
    "student_id": None,
}
for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value

st.title("🧭 AdvisorPath")


def commit_answer(step, answer):
    text_to_screen = " ".join(answer) if isinstance(answer, list) else str(answer)
    is_safe, reason = screen_input(text_to_screen)
    if not is_safe:
        st.session_state.blocked_reason = reason
        st.rerun()
        return

    options_map = dict(step["options"]) if step["options"] else {}
    if isinstance(answer, list):
        label = ", ".join(options_map.get(a, a) for a in answer)
    else:
        label = options_map.get(answer, answer)

    st.session_state.answered[step["id"]] = answer
    st.session_state.answer_labels[step["id"]] = label

    # If the NEXT step needs real course codes from this student's school,
    # fetch them now — before the rerun tries to render that question.
    if questions.needs_course_context(st.session_state.answered):
        institution_id = st.session_state.answered["institution"]
        top_interest = questions.get_top_interest(st.session_state.answered["interests"])
        st.session_state.background_course_options = db.get_courses(institution_id, tag=top_interest)

    st.rerun()


def render_onboarding():
    institutions = db.get_institutions()
    answered = st.session_state.answered

    # Recap of everything answered so far, like chat bubbles scrolling up.
    for step_id in answered:
        st.caption(step_id.replace("_", " "))
        st.markdown(f"**{st.session_state.answer_labels.get(step_id, answered[step_id])}**")

    step = questions.get_next_step(answered, institutions, st.session_state.background_course_options)

    if step is None:
        finish_onboarding()
        return

    st.subheader(step["prompt"])

    if step["type"] == "single":
        with st.form(key=f"form_{step['id']}"):
            choice = st.radio(
                "Pick one:",
                options=[value for value, _ in step["options"]],
                format_func=lambda v: dict(step["options"])[v],
                label_visibility="collapsed",
            )
            if st.form_submit_button("Continue"):
                commit_answer(step, choice)

    elif step["type"] == "multi":
        with st.form(key=f"form_{step['id']}"):
            chosen = st.multiselect(
                "Pick all that fit:",
                options=[value for value, _ in step["options"]],
                format_func=lambda v: dict(step["options"])[v],
                label_visibility="collapsed",
            )
            if st.form_submit_button("Continue"):
                if chosen:
                    commit_answer(step, chosen)
                else:
                    st.warning("Pick at least one.")

    elif step["type"] == "free-text":
        with st.form(key=f"form_{step['id']}"):
            text = st.text_area("Your answer:", label_visibility="collapsed")
            if st.form_submit_button("Continue"):
                if text.strip():
                    commit_answer(step, text)
                else:
                    st.warning("Type a sentence or two first.")


def finish_onboarding():
    answered = st.session_state.answered

    bg_answer = next((v for k, v in answered.items() if k.startswith("background_")), None)
    completed_courses = [bg_answer] if bg_answer not in (None, "none", "other", "yes") else []

    profile = {
        "institution_id": answered["institution"],
        "year": answered["year"],
        "interests": answered["interests"],
        "completed_courses": completed_courses,
        "experience_level": answered.get("experience", "none"),
    }

    student_id = db.insert_student_profile(
        profile["institution_id"], profile["year"], profile["interests"],
        profile["completed_courses"], profile["experience_level"],
    )
    st.session_state.student_id = student_id

    with st.spinner("Matching your profile against the course and resource database…"):
        try:
            roadmap_items = agents.generate_roadmap(profile, student_id)
        except Exception as e:
            # Same failure mode you already fixed once in the AI201 project:
            # a missing/bad GROQ_API_KEY throwing a raw error instead of a
            # readable message. Show it in the UI instead of crashing.
            st.error(
                f"Couldn't reach Groq: {e}\n\n"
                "Check that GROQ_API_KEY is set in your .env file (see .env.example)."
            )
            st.stop()

    st.session_state.roadmap_items = roadmap_items
    st.session_state.phase = "dashboard"
    st.rerun()


def render_dashboard():
    st.markdown(TIMELINE_CSS, unsafe_allow_html=True)
    st.markdown('<p class="roadmap-eyebrow">Customizable Timeline</p>', unsafe_allow_html=True)
    st.markdown('<p class="roadmap-title">Your Roadmap</p>', unsafe_allow_html=True)

    render_timeline(st.session_state.roadmap_items)
    render_add_interest_section()


def render_timeline(items):
    horizon_order = {"now-open": 0, "active-contribution": 1, "next-horizon": 2}
    horizon_labels = {
        "now-open": "Now Open", "active-contribution": "Active Contribution", "next-horizon": "Next Horizon",
    }
    lane_badges = {"academic": "🎓 Academic", "professional": "💼 Professional"}

    if not items:
        st.info("Nothing here yet.")
        return

    ordered = sorted(items, key=lambda i: horizon_order.get(i["horizon"], 99))

    for idx, item in enumerate(ordered):
        left, mid, right = st.columns([5, 1, 5])

        with mid:
            st.markdown(
                '<div class="timeline-node"><div class="timeline-dot"></div><div class="timeline-line"></div></div>',
                unsafe_allow_html=True,
            )

        # Alternates sides, same rhythm as the reference layout.
        target = right if idx % 2 == 0 else left
        with target:
            st.markdown(
                f'''<div class="timeline-card">
                    <div class="horizon-label">{horizon_labels.get(item["horizon"], item["horizon"])}
                        · {lane_badges.get(item["lane"], item["lane"])}</div>
                    <b>{item["title"]}</b><br>
                    <span style="font-size:0.85rem;opacity:0.9;">{item["description"]}</span>
                </div>''',
                unsafe_allow_html=True,
            )
            if item["resolved_url"]:
                st.markdown(
                    f'<a href="{item["resolved_url"]}" target="_blank" style="color:#e3d9ff;">Open link ↗</a>',
                    unsafe_allow_html=True,
                )
            if item["claimed"]:
                st.caption("✅ Claimed")
            elif st.button("Claim waypoint", key=f"claim_{item['id']}"):
                db.claim_roadmap_item(item["id"])
                st.session_state.roadmap_items = db.get_roadmap_items(st.session_state.student_id)
                st.rerun()


def render_add_interest_section():
    st.markdown("---")
    st.markdown("#### Want to add something to your roadmap?")
    st.caption(
        "This part doesn't call the AI again — it just looks up matching rows already "
        "in the database, the same way db.get_courses() does."
    )

    current = set(st.session_state.answered.get("interests", []))
    available = [tag for tag in questions.INTEREST_LABELS if tag not in current]

    if available:
        col1, col2 = st.columns([3, 1])
        with col1:
            chosen_tag = st.selectbox(
                "Explore a new area",
                options=available,
                format_func=lambda t: questions.INTEREST_LABELS[t],
                label_visibility="collapsed",
            )
        with col2:
            if st.button("Add to roadmap"):
                institution_id = st.session_state.answered["institution"]
                added = db.add_interest(st.session_state.student_id, institution_id, chosen_tag)
                db.add_interest_to_profile(st.session_state.student_id, chosen_tag)
                st.session_state.answered["interests"] = list(current) + [chosen_tag]
                st.session_state.roadmap_items = db.get_roadmap_items(st.session_state.student_id)
                st.toast(f"Added {len(added)} new items for {questions.INTEREST_LABELS[chosen_tag]}.")
                st.rerun()

    for tag in sorted(current):
        if st.button(f"Show more resources for {questions.INTEREST_LABELS[tag]}", key=f"more_{tag}"):
            added = db.reveal_more_resources(st.session_state.student_id, tag)
            st.session_state.roadmap_items = db.get_roadmap_items(st.session_state.student_id)
            st.toast(f"Added {len(added)} more." if added else "Nothing new — you already have it all.")
            st.rerun()


# ── main render ─────────────────────────────────────────────────────────
if st.session_state.blocked_reason:
    st.warning(f"**{SAFE_FALLBACK_TITLE}**\n\n{st.session_state.blocked_reason}")
    if st.button("Try again"):
        st.session_state.blocked_reason = None
        st.rerun()
elif st.session_state.phase == "onboarding":
    render_onboarding()
else:
    render_dashboard()
