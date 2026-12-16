"""Streamlit web app for the Airflow DAG anti-pattern detector."""

import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, os.path.dirname(__file__))
from airflow_antipattern.checker import SEVERITY_ORDER, check_source, run_ruff_check
from airflow_antipattern.rules import RULES

st.set_page_config(
    page_title="Airflow DAG checker",
    page_icon="🔍",
    layout="wide",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 2.5rem; padding-bottom: 3rem; }
    [data-testid="stExpander"] summary p { font-size: 0.95rem; }
    [data-testid="stTextArea"] textarea { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.85rem; white-space: pre; overflow-x: auto; }
    </style>
    """,
    unsafe_allow_html=True,
)

SEV_BADGE = {"high": ":red-badge[High]", "medium": ":orange-badge[Medium]", "low": ":gray-badge[Low]"}
EXAMPLES_DIR = Path(__file__).parent / "examples"
EXAMPLES = {
    "Bad DAG (many anti-patterns)": "bad_dag.py",
    "Clean DAG": "good_dag.py",
    "Airflow 2 DAG (needs migration)": "airflow2_dag.py",
}

st.session_state.setdefault("dag_code", "")
st.session_state.setdefault("results", None)
st.session_state.setdefault("upload_key", 0)  # bumped to clear the file uploader


# ── Callbacks (run before the widgets they change are drawn) ─────────────────

def _clear_upload():
    st.session_state["upload_key"] += 1


def _load_example():
    name = st.session_state["example"]
    if name:
        st.session_state["dag_code"] = (EXAMPLES_DIR / EXAMPLES[name]).read_text(encoding="utf-8")
        st.session_state["example"] = None
        _clear_upload()


def _load_upload(key: str):
    upload = st.session_state[key]
    if upload is not None:
        text = upload.getvalue().decode("utf-8", errors="replace")
        st.session_state["dag_code"] = text.replace("\r\n", "\n").replace("\r", "\n")


def _reset():
    st.session_state["dag_code"] = ""
    st.session_state["results"] = None
    _clear_upload()


def _run_checks():
    code = st.session_state["dag_code"]
    if not code.strip():
        st.session_state["results"] = {"error": "Paste some DAG code first."}
        return
    try:
        ruff_issues, ruff_error = run_ruff_check(code), None
    except RuntimeError as e:
        ruff_issues, ruff_error = [], str(e)
    st.session_state["results"] = {
        "code": code,
        "findings": check_source(code),  # unfiltered: the sidebar filters apply live
        "ruff": ruff_issues,
        "ruff_error": ruff_error,
    }


# ── Helpers ──────────────────────────────────────────────────────────────────

def _snippet(source_lines: list[str], line_numbers: list[int]) -> str:
    shown = [n for n in line_numbers if 1 <= n <= len(source_lines)]
    width = len(str(max(shown, default=1)))
    return "\n".join(f"{n:>{width}} │ {source_lines[n - 1]}" for n in shown)


def _show_snippet(source_lines: list[str], line_numbers: list[int]) -> None:
    snippet = _snippet(source_lines, line_numbers)
    if snippet:
        st.code(snippet, language="python")


def _lines_label(line_numbers: list[int]) -> str:
    return ("line " if len(line_numbers) == 1 else "lines ") + ", ".join(map(str, line_numbers))


def _report(findings, ruff_issues, ruff_error, filters: str) -> str:
    out = ["# Airflow DAG check report", "", f"Filters: {filters}", "",
           f"## Anti-patterns ({len(findings)})", ""]
    for f in findings:
        out.append(f"- **{f.rule.code}** ({f.severity}) {f.rule.title}, {_lines_label(f.line_numbers)}")
    out += ["", f"## Airflow 3 migration ({len(ruff_issues)})", ""]
    if ruff_error:
        out.append(f"Not run: {ruff_error}")
    for i in ruff_issues:
        out.append(f"- **{i.code}** line {i.line}: {i.message}" + (f" Fix: {i.fix}" if i.fix else ""))
    return "\n".join(out) + "\n"


# ── Sidebar ──────────────────────────────────────────────────────────────────

with st.sidebar:
    st.subheader("Filters")
    min_sev = st.segmented_control(
        "Minimum severity",
        options=["low", "medium", "high"],
        default="low",
        format_func=str.capitalize,
        help="Only show findings at this severity level and above.",
    ) or "low"
    all_cats = sorted({r.category for r in RULES})
    cat_labels = {r.category: r.category_label for r in RULES}
    selected_cats = st.pills(
        "Categories",
        options=all_cats,
        default=all_cats,
        selection_mode="multi",
        format_func=lambda c: cat_labels[c],
    )
    show_why = st.toggle("Show why it matters", value=True)
    show_fix = st.toggle("Show suggested fix", value=True)
    st.caption("Filters apply instantly to the Anti-patterns tab.")

    st.divider()
    st.subheader("Rules")
    for cat in all_cats:
        with st.expander(cat_labels[cat]):
            for r in RULES:
                if r.category == cat:
                    st.markdown(f"{SEV_BADGE[r.severity]} `{r.code}` {r.title}")


# ── Main ─────────────────────────────────────────────────────────────────────

st.title("Airflow DAG checker")
st.caption(
    "Find performance, reliability and maintainability anti-patterns, "
    "and see what needs changing for Airflow 3."
)

col_input, col_results = st.columns([1, 1], gap="large")

with col_input:
    upload_key = f"upload_{st.session_state['upload_key']}"
    src_col1, src_col2 = st.columns(2)
    src_col1.selectbox(
        "Load an example",
        options=list(EXAMPLES),
        index=None,
        placeholder="Choose an example…",
        key="example",
        on_change=_load_example,
    )
    src_col2.file_uploader(
        "Or upload a .py file", type=["py"], key=upload_key,
        on_change=_load_upload, args=(upload_key,),
    )

    st.text_area(
        "DAG code",
        key="dag_code",
        height=460,
        placeholder="# Paste your Airflow DAG here…",
        label_visibility="collapsed",
    )

    btn_col1, btn_col2 = st.columns([3, 1])
    btn_col1.button("Check DAG", type="primary", use_container_width=True, on_click=_run_checks)
    btn_col2.button("Reset", use_container_width=True, on_click=_reset)

with col_results:
    results = st.session_state["results"]

    if results is None:
        with st.container(border=True):
            st.markdown(
                "<div style='padding:5rem 1rem;text-align:center;color:#6B7280'>"
                "Results appear here.<br>"
                "Paste a DAG, load an example or upload a file, then click <b>Check DAG</b>."
                "</div>",
                unsafe_allow_html=True,
            )
    elif "error" in results:
        st.warning(results["error"])
    else:
        source_lines = results["code"].split("\n")
        if results["code"] != st.session_state["dag_code"]:
            st.info("The code has changed since this check. Click **Check DAG** to update.")

        all_findings = results["findings"]
        findings = [
            f for f in all_findings
            if f.rule.category in selected_cats
            and SEVERITY_ORDER[f.severity] <= SEVERITY_ORDER[min_sev]
        ]
        ruff_issues, ruff_error = results["ruff"], results["ruff_error"]

        ruff_label = "Airflow 3 migration (n/a)" if ruff_error else f"Airflow 3 migration ({len(ruff_issues)})"
        tab_ap, tab_ruff = st.tabs([f"Anti-patterns ({len(findings)})", ruff_label])

        with tab_ap:
            hidden = len(all_findings) - len(findings)
            if not selected_cats:
                st.warning("No categories selected. Pick at least one in the sidebar.")
            elif not findings and hidden:
                st.info(f"No findings match the current filters ({hidden} hidden).")
            elif not findings:
                st.success("No anti-patterns found.")
            else:
                counts = {s: sum(f.severity == s for f in findings) for s in SEV_BADGE}
                summary = " ".join(
                    SEV_BADGE[s].replace("[", f"[{n} ", 1) for s, n in counts.items() if n
                )
                st.markdown(f"**{len(findings)} findings** &nbsp; {summary}")
                if hidden:
                    st.caption(f"{hidden} more hidden by the sidebar filters.")

                for f in findings:
                    with st.expander(
                        f"{SEV_BADGE[f.severity]} **{f.rule.code}** {f.rule.title} · {_lines_label(f.line_numbers)}",
                        expanded=f.severity == "high",
                    ):
                        _show_snippet(source_lines, f.line_numbers)
                        if show_why:
                            st.markdown(f"**Why it matters.** {f.rule.why}")
                        if show_fix:
                            st.markdown("**Suggested fix**")
                            st.code(f.rule.fix, language="python")

        with tab_ruff:
            st.caption(
                "Ruff's AIR3 rules. Include your `from airflow ...` imports, because "
                "ruff only flags names it can trace back to Airflow."
            )
            if ruff_error:
                st.error(ruff_error)
            elif not ruff_issues:
                st.success("No Airflow 3 migration issues found.")
            else:
                for n, i in enumerate(ruff_issues):
                    headline = i.message.split(";")[0].rstrip(".")
                    with st.expander(f":blue-badge[{i.code}] {headline} · line {i.line}", expanded=n < 3):
                        if headline != i.message.rstrip("; "):
                            st.markdown(i.message)
                        _show_snippet(source_lines, [i.line])
                        if i.fix:
                            st.markdown(f"**Suggested fix.** {i.fix}")
                        if i.url:
                            st.markdown(f"[Rule documentation ↗]({i.url})")

        filters = f"severity ≥ {min_sev}, categories: {', '.join(selected_cats) or 'none'}"
        st.download_button(
            "Download report",
            data=_report(findings, ruff_issues, ruff_error, filters),
            file_name="dag_check_report.md",
            mime="text/markdown",
            icon=":material/download:",
        )
