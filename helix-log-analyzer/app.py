import os
import json
import time
from datetime import datetime

import streamlit as st
from analyze import run_analysis


st.set_page_config(
    page_title="Helix Deployment Failure Analyzer",
    page_icon="🔍",
    layout="wide",
)

st.markdown("""
<style>
    .block-container { padding-top: 2rem; }
    .category-deploy {
        background-color: #1a3a2a;
        border-left: 4px solid #22c55e;
        padding: 1rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
    }
    .category-product {
        background-color: #3a1a1a;
        border-left: 4px solid #ef4444;
        padding: 1rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
    }
    .category-ambiguous {
        background-color: #3a3a1a;
        border-left: 4px solid #eab308;
        padding: 1rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
    }
    .history-item {
        padding: 0.5rem;
        border-radius: 0.3rem;
        margin-bottom: 0.5rem;
        cursor: pointer;
    }
</style>
""", unsafe_allow_html=True)

if "history" not in st.session_state:
    st.session_state.history = []

SAMPLE_DIR = os.path.join(os.path.dirname(__file__), "sample_logs")
sample_files = {}
if os.path.isdir(SAMPLE_DIR):
    for f in sorted(os.listdir(SAMPLE_DIR)):
        if f.endswith(".txt"):
            sample_files[f] = os.path.join(SAMPLE_DIR, f)

# --- Sidebar: History ---
with st.sidebar:
    st.markdown("### Analysis History")

    if not st.session_state.history:
        st.caption("No analyses yet. Run one to see it here.")
    else:
        for i, entry in enumerate(reversed(st.session_state.history)):
            idx = len(st.session_state.history) - 1 - i
            cat = entry["category"]
            icon = {"deployment_team": "🟢", "product_side": "🔴", "ambiguous": "🟡"}.get(cat, "⚪")
            label = f"{icon} #{idx+1} — {entry['error_type']} ({entry['confidence']})"

            if st.button(label, key=f"hist_{idx}", use_container_width=True):
                st.session_state.selected_history = idx

        st.markdown("---")
        if st.button("Clear History", use_container_width=True):
            st.session_state.history = []
            if "selected_history" in st.session_state:
                del st.session_state["selected_history"]
            st.rerun()

    st.markdown("---")
    st.markdown("### About")
    st.markdown(
        "**RAG-powered** failure analyzer for BMC Helix deployments. "
        "Searches Ansible playbooks and Jenkins pipelines to identify root cause."
    )
    st.caption(f"Indexed repos: helix-deploy-playbooks, helix-playbook-pipelines")

# --- Main Area ---
st.title("Helix Deployment Failure Analyzer")

col_input, col_config = st.columns([3, 1])

with col_config:
    st.markdown("#### Quick Load")
    selected_sample = st.selectbox(
        "Load a sample log:",
        options=["(paste your own)"] + list(sample_files.keys()),
    )

with col_input:
    default_text = ""
    if selected_sample != "(paste your own)" and selected_sample in sample_files:
        with open(sample_files[selected_sample], "r") as f:
            default_text = f.read()

    log_input = st.text_area(
        "Paste failure log here:",
        value=default_text,
        height=250,
        placeholder="Paste your Jenkins console output or Ansible failure log here...",
    )

analyze_clicked = st.button("Analyze Failure", type="primary", use_container_width=True)


def display_result(result, analysis_time=None):
    """Render analysis result in the UI."""
    category_map = {
        "deployment_team": ("DEPLOYMENT TEAM — Fixable by your team", "deploy", "✅"),
        "product_side": ("PRODUCT SIDE — Escalate to product team", "product", "🚨"),
        "ambiguous": ("AMBIGUOUS — Manual review needed", "ambiguous", "⚠️"),
    }
    label, css_class, icon = category_map.get(
        result.category, ("UNKNOWN", "ambiguous", "❓")
    )

    st.markdown(f"""
    <div class="category-{css_class}">
        <h3>{icon} {label}</h3>
        <p>Confidence: <strong>{result.confidence.upper()}</strong></p>
    </div>
    """, unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric("Classification", result.category.replace("_", " ").title())
    with m2:
        st.metric("Confidence", result.confidence.upper())
    with m3:
        st.metric("Context Chunks", len(result.retrieved_context))
    with m4:
        if analysis_time:
            st.metric("Analysis Time", f"{analysis_time:.1f}s")

    st.markdown("---")
    st.markdown("### Root Cause")
    st.markdown(result.root_cause if result.root_cause else "_No root cause extracted._")

    st.markdown("---")
    if result.category == "product_side":
        st.markdown("### Escalation Guidance")
    else:
        st.markdown("### Suggested Fix")
    st.markdown(result.suggested_fix if result.suggested_fix else "_No fix extracted._")

    if result.affected_files:
        st.markdown("---")
        st.markdown("### Affected Files")
        for fpath in result.affected_files:
            st.markdown(f"- `{fpath}`")

    st.markdown("---")
    st.markdown("### Retrieved Context")
    st.caption(f"{len(result.retrieved_context)} code chunks from your repos were used.")

    for i, ctx in enumerate(result.retrieved_context):
        similarity = ctx.get("similarity", 0)
        source = ctx["metadata"].get("source", "unknown")
        file_type = ctx["metadata"].get("file_type", "unknown")
        component = ctx["metadata"].get("component", "unknown")
        retrieval_pass = ctx.get("retrieval_pass", "N/A")

        with st.expander(
            f"[{similarity:.2f}] {source}  |  {file_type}  |  {component}  |  {retrieval_pass}"
        ):
            st.code(ctx["content"], language="yaml")

    with st.expander("View full LLM response (raw)"):
        st.markdown(result.raw_llm_response)

    # --- Export ---
    st.markdown("---")
    export_data = {
        "timestamp": datetime.now().isoformat(),
        "category": result.category,
        "confidence": result.confidence,
        "root_cause": result.root_cause,
        "suggested_fix": result.suggested_fix,
        "affected_files": result.affected_files,
        "classification_reasoning": result.classification_reasoning,
        "context_sources": [
            ctx["metadata"].get("source", "unknown")
            for ctx in result.retrieved_context
        ],
    }

    col_export, col_fb1, col_fb2, col_space = st.columns([2, 1, 1, 2])
    with col_export:
        st.download_button(
            "Download Report (JSON)",
            data=json.dumps(export_data, indent=2),
            file_name=f"analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json",
            use_container_width=True,
        )
    with col_fb1:
        if st.button("👍 Helpful", use_container_width=True):
            st.success("Thanks!")
    with col_fb2:
        if st.button("👎 Not Helpful", use_container_width=True):
            st.warning("Noted — will improve.")


# --- Handle new analysis ---
if analyze_clicked and log_input.strip():
    start_time = time.time()
    with st.spinner("Analyzing... (parsing → classifying → retrieving context → calling LLM)"):
        result = run_analysis(log_input.strip(), verbose=False)
    elapsed = time.time() - start_time

    st.session_state.history.append({
        "category": result.category,
        "confidence": result.confidence,
        "error_type": result.root_cause[:50] if result.root_cause else "Unknown",
        "result": result,
        "time": elapsed,
        "timestamp": datetime.now().strftime("%H:%M:%S"),
    })

    display_result(result, analysis_time=elapsed)

elif analyze_clicked:
    st.warning("Please paste a failure log before clicking Analyze.")

# --- Handle history selection ---
elif "selected_history" in st.session_state:
    idx = st.session_state.selected_history
    if 0 <= idx < len(st.session_state.history):
        entry = st.session_state.history[idx]
        st.info(f"Viewing history entry #{idx+1} (analyzed at {entry.get('timestamp', 'N/A')})")
        display_result(entry["result"], analysis_time=entry.get("time"))