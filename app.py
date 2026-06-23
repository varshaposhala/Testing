"""
Internal SQL assessment QA runner (Streamlit).

Run from this directory:  streamlit run app.py
"""

from __future__ import annotations

import importlib.util
import inspect
import io
import os
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

from claude_helpers import generate_mcq_choice, generate_solution, review_question_rubric


def _load_selenium_flow():
    """
    Load `selenium_flow.py` from the same directory as this file.

    Avoids picking up a different `selenium_flow` from `sys.path` and avoids stale
    Streamlit `sys.modules` entries when the helper file was updated on disk.
    """
    root = Path(__file__).resolve().parent
    path = root / "selenium_flow.py"
    name = "_assessment_sql_qa_selenium_flow"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load selenium flow module from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    run_fn = getattr(mod, "run_assessment_flow", None)
    if run_fn is None:
        raise ImportError(f"{path} has no run_assessment_flow")
    params = inspect.signature(run_fn).parameters
    if "use_otp_login" not in params:
        raise ImportError(
            f"{path} is outdated: run_assessment_flow() must accept use_otp_login=… "
            f"(and related OTP args). Replace this file with the current project version."
        )
    for name in ("mcq_pick_fn", "section_step_wait_sec"):
        if name not in params:
            raise ImportError(
                f"{path} is outdated: run_assessment_flow() must accept {name}=… "
                f"(multi-section / MCQ support). Replace this file with the current project version."
            )
    return mod


_sf = _load_selenium_flow()
QuestionResult = _sf.QuestionResult
run_assessment_flow = _sf.run_assessment_flow


def _flatten_review(r: dict | None) -> dict[str, str]:
    if not r:
        return {
            "review_question_has_issues": "",
            "review_issue_summary": "",
            "review_follows_syllabus": "",
            "review_syllabus_notes": "",
            "review_difficulty_matches": "",
            "review_difficulty_notes": "",
        }
    return {
        "review_question_has_issues": str(r.get("question_has_issues", "")),
        "review_issue_summary": str(r.get("issue_summary", ""))[:8000],
        "review_follows_syllabus": str(r.get("follows_syllabus", "")),
        "review_syllabus_notes": str(r.get("syllabus_notes", ""))[:4000],
        "review_difficulty_matches": str(r.get("difficulty_matches", "")),
        "review_difficulty_notes": str(r.get("difficulty_notes", ""))[:4000],
    }


def results_to_dataframe(rows: list[QuestionResult]) -> pd.DataFrame:
    out: list[dict] = []
    for r in rows:
        base = {
            "question_id": r.question_id,
            "question_kind": getattr(r, "question_kind", "sql"),
            "question_preview": r.question_preview,
            "attempt1_ok": r.attempt1_ok,
            "attempt1_error": r.attempt1_error,
            "attempt2_ok": r.attempt2_ok,
            "attempt2_error": r.attempt2_error,
            "final_ok": r.attempt1_ok or r.attempt2_ok,
            "sql_used": r.sql_used,
        }
        base.update(_flatten_review(r.review_json))
        out.append(base)
    return pd.DataFrame(out)


st.set_page_config(page_title="SQL & coding assessment QA", page_icon="🧪", layout="wide")
st.title("Internal SQL & coding assessment QA")
st.caption(
    "For **staging / internal** environments only. Uses Selenium + optional Claude for **SQL** and **coding** solutions and rubric notes."
)

with st.sidebar:
    st.subheader("Anthropic")
    api_key = st.text_input(
        "API key",
        value=os.environ.get("ANTHROPIC_API_KEY", ""),
        type="password",
        help="Not stored; use env ANTHROPIC_API_KEY in production.",
    )
    model = st.text_input("Model", value="claude-sonnet-4-20250514")

    st.subheader("Browser")
    headless = st.checkbox("Headless Chrome", value=False)
    post_login_wait = st.slider("Extra wait after opening login (seconds)", 0, 120, 15)

    st.subheader("Rubric inputs (optional)")
    syllabus = st.text_area("Syllabus / topics text", height=120, placeholder="Paste syllabus bullets or topic list…")
    expected_difficulty = st.text_input("Expected difficulty label", value="Medium")
    audience_notes = st.text_input("Audience / persona", value="Early-career data / SQL learners")

    st.subheader("Modes")
    resume_mode = st.checkbox(
        "Resume mode (always Resume → Continue → Resume Section…)",
        value=False,
        help="Force the resume chain even if **Get Access** is visible. Leave off to auto-pick: Get Access when present, otherwise Resume-only pages.",
    )
    run_rubric = st.checkbox("Run rubric review (Claude JSON)", value=True)
    skip_claude = st.checkbox("Skip SQL generation & submit (navigate only)", value=False)

st.subheader("URLs & credentials")
col1, col2 = st.columns(2)
with col1:
    login_url = st.text_input(
        "Login URL",
        value="https://topin-config-beta.earlywave.in/",
        help="Page where users authenticate (can be app root).",
    )
with col2:
    assessment_url = st.text_input(
        "Assessment / edit URL",
        value="https://topin-config-beta.earlywave.in/edit-assessment/5e151f62-1cd8-4102-a73c-e04abb7a2213",
    )

u1, u2 = st.columns(2)
with u1:
    username = st.text_input("Username / email (password login)", value="")
with u2:
    password = st.text_input("Password (password login)", type="password", value="")

st.subheader("Phone + OTP login (optional)")
use_otp_login = st.checkbox(
    "Use phone + OTP instead of username/password",
    value=False,
    help="Same flow as Assessment Architect: mobile field, GET OTP, OTP JS fill, Verify.",
)
oc1, oc2, oc3 = st.columns(3)
with oc1:
    otp_phone = st.text_input(
        "Mobile Number",
        value="",
        placeholder="9876543210",
        disabled=not use_otp_login,
    )
with oc2:
    otp_code = st.text_input(
        "One Time Passcode",
        value="",
        type="password",
        max_chars=6,
        placeholder="6-digit OTP",
        disabled=not use_otp_login,
        help="Optional: leave empty to type OTP in Chrome during the wait, then Verify is clicked.",
    )
with oc3:
    otp_wait_manual = st.number_input(
        "Wait for manual OTP (seconds)",
        min_value=0,
        max_value=300,
        value=90,
        disabled=not use_otp_login,
    )
phone_input_css = st.text_input(
    "Phone field CSS (optional override)",
    value="",
    disabled=not use_otp_login,
    placeholder="e.g. input#mobileNumber",
)

run = st.button("Run automation", type="primary")

log_box = st.empty()

if run:
    if use_otp_login and not (otp_phone or "").strip():
        st.error("Enter a mobile number for OTP login, or turn off “Use phone + OTP”.")
    elif not skip_claude and not api_key.strip():
        st.error("Provide an Anthropic API key, or enable “Skip SQL generation”.")
    else:
        logs: list[str] = []

        def log(msg: str) -> None:
            logs.append(msg)
            log_box.code("\n".join(logs[-40:]), language="text")

        def gen_fn(q: str, err: Optional[str], kind: str) -> str:
            return generate_solution(
                api_key=api_key.strip(),
                model=model.strip(),
                question_markdown=q,
                question_kind=kind,
                previous_error=err,
            )

        def rev_fn(q: str) -> dict:
            return review_question_rubric(
                api_key=api_key.strip(),
                model=model.strip(),
                question_markdown=q,
                syllabus=syllabus,
                expected_difficulty=expected_difficulty,
                audience_notes=audience_notes,
            )

        dummy_gen = lambda q, e, k: "SELECT 1"  # noqa: E731

        def mcq_pick(stem: str, opts: list[tuple[str, str]], err: Optional[str]) -> str:
            return generate_mcq_choice(
                api_key=api_key.strip(),
                model=model.strip(),
                question_stem=stem,
                options=opts,
                previous_error=err,
            )

        with st.spinner("Running browser…"):
            rows, err = run_assessment_flow(
                login_url=login_url,
                assessment_url=assessment_url,
                username=username,
                password=password,
                headless=headless,
                post_login_wait=float(post_login_wait),
                skip_claude=skip_claude,
                generate_sql_fn=dummy_gen if skip_claude else gen_fn,
                review_fn=(rev_fn if (run_rubric and api_key.strip()) else None),
                log=log,
                use_otp_login=use_otp_login,
                otp_phone=otp_phone,
                otp_code=otp_code,
                otp_wait_manual_seconds=float(otp_wait_manual),
                phone_input_css=phone_input_css,
                mcq_pick_fn=(None if skip_claude else mcq_pick),
                section_step_wait_sec=60.0,
                resume_mode=resume_mode,
            )

        if err:
            st.warning(err)
        if rows:
            df = results_to_dataframe(rows)
            st.success(f"Processed {len(rows)} question(s).")
            st.dataframe(df, use_container_width=True)
            buf = io.StringIO()
            df.to_csv(buf, index=False)
            st.download_button(
                "Download results CSV",
                data=buf.getvalue(),
                file_name="sql_assessment_qa_results.csv",
                mime="text/csv",
            )
        elif not err:
            st.info("No rows returned.")

st.markdown("---")
st.markdown(
    """
**Flow:** login → assessment URL → **Get Access** or **Resume** entry → section overview. Sections run in order (**1 → 2 → 3**): after each **End Section** + **Proceed**, wait for the cards page, then on each card try **Resume Section** first; if not available, **Start Section**. Same rule for the inner modal. Global resume path (lens): **Resume Section**, else **Start Section**.

**OTP:** With “Use phone + OTP”, the runner uses `portal_login.py` (Assessment Architect–style mobile + GET OTP + OTP + Verify). Set **Phone field CSS** if auto-detection misses your input.
"""
)
