"""Streamlit web app for the Airflow DAG anti-pattern detector."""

import streamlit as st
from pathlib import Path
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
from airflow_antipattern.checker import check_source, run_ruff_check
from airflow_antipattern.rules import RULES

st.set_page_config(
    page_title="Airflow DAG anti-pattern detector",
    page_icon="🔍",
    layout="wide",
)

SEV_ICON  = {"high": "🔴", "medium": "🟡", "low": "🟢"}

EXAMPLES_DIR = Path(__file__).parent / "examples"

st.title("🔍 Airflow DAG anti-pattern detector")
st.caption(
    "Paste your DAG code below to catch performance, reliability, and "
    "maintainability issues before they reach production."
)

with st.sidebar:
    st.header("Filters")
    min_sev = st.selectbox(
        "Minimum severity",
        options=["low", "medium", "high"],
        index=0,
        help="Only show findings at this severity level and above.",
    )
    all_cats = sorted({r.category for r in RULES})
    selected_cats = st.multiselect(
        "Categories",
        options=all_cats,
        default=all_cats,
        help="Only show findings from these categories.",
    )
    show_fix = st.toggle("Show fix suggestions", value=True)
    show_why = st.toggle("Show explanation", value=True)

    st.divider()
    st.header("Rules reference")
    for cat in all_cats:
        cat_rules = [r for r in RULES if r.category == cat]
        with st.expander(f"{cat} — {cat_rules[0].category_label}"):
            for r in cat_rules:
                st.markdown(
                    f"`{r.code}` {SEV_ICON[r.severity]} **{r.title}**"
                )

col_input, col_results = st.columns([1, 1], gap="medium")

with col_input:
    examples = {
        "Load bad DAG": "bad_dag.py",
        "Load clean DAG": "good_dag.py",
        "Load Airflow 2 DAG": "airflow2_dag.py",
    }
    for col, (label, filename) in zip(st.columns([1, 1, 1, 1]), examples.items()):
        if col.button(label, use_container_width=True):
            st.session_state["dag_code"] = (EXAMPLES_DIR / filename).read_text(encoding="utf-8")

    code = st.text_area(
        "DAG code",
        value=st.session_state.get("dag_code", ""),
        height=480,
        placeholder="# Paste your Airflow DAG here...",
        label_visibility="collapsed",
    )

    btn_col1, btn_col2, btn_col3 = st.columns(3)
    with btn_col1:
        analyze = st.button("Analyze DAG", use_container_width=True)
    with btn_col2:
        run_ruff = st.button("Run RUFF check", use_container_width=True)
        st.caption(
            "Airflow 3 migration checks (AIR3). Include your `from airflow ...` "
            "imports, because ruff only flags names it can trace back to Airflow. "
            "Try it with \"Load Airflow 2 DAG\"."
        )
    with btn_col3:
        clear = st.button("Reset", use_container_width=True)

if "ruff_check" not in st.session_state:
    st.session_state["ruff_check"] = []
if "findings" not in st.session_state:
    st.session_state["findings"] = None

if clear:
    st.session_state["dag_code"] = ""
    st.session_state["ruff_check"] = []
    st.session_state["findings"] = None
    st.rerun()

if analyze and code.strip():
    st.session_state["ruff_check"] = []
    selected_codes = [r.code for r in RULES if r.category in selected_cats]
    st.session_state["findings"] = (
        check_source(code, select=selected_codes, min_severity=min_sev) if selected_codes else []
    )
elif analyze and not code.strip():
    st.warning("Paste some DAG code first.")

if run_ruff and code.strip():
    st.session_state["findings"] = None
    st.session_state["ruff_check"] = run_ruff_check(code)
elif run_ruff and not code.strip():
    st.warning("Paste some DAG code first.")

with col_results:
    findings = st.session_state["findings"]
    ruff_lines = st.session_state["ruff_check"]

    if findings is not None:
        if not findings:
            st.success("No anti-patterns detected — clean DAG!")
        else:
            high   = sum(1 for f in findings if f.severity == "high")
            medium = sum(1 for f in findings if f.severity == "medium")
            low    = sum(1 for f in findings if f.severity == "low")

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total", len(findings))
            m2.metric("🔴 High",   high)
            m3.metric("🟡 Medium", medium)
            m4.metric("🟢 Low",    low)

            st.divider()

            for f in findings:
                icon = SEV_ICON[f.severity]
                lines_str = ""
                if f.line_numbers:
                    lines_str = f" · line {', '.join(str(l) for l in f.line_numbers[:3])}"

                with st.expander(
                    f"{icon} `{f.rule.code}` — {f.rule.title}{lines_str}",
                    expanded=False,
                ):
                    if show_why:
                        st.markdown(f"**Why it matters**")
                        st.info(f.rule.why)

                    if show_fix:
                        st.markdown(f"**Suggested fix**")
                        st.code(f.rule.fix, language="python")

    elif ruff_lines:
        is_clean = ruff_lines == ["No issues found!"]
        with st.container(border=True):
            st.markdown("**🔎 Ruff check results — AIR3**")
            if is_clean:
                st.success("No AIR3 issues found!")
            else:
                st.code("\n".join(ruff_lines), language="text")

    else:
        st.markdown(
            "<div style='padding:4rem 0;text-align:center;color:gray;font-size:14px'>"
            "Results will appear here after you click Analyze DAG or Run RUFF check."
            "</div>",
            unsafe_allow_html=True,
        )