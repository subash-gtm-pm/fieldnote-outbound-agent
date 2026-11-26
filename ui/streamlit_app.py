"""Fieldnote research desk.

Run with: streamlit run ui/streamlit_app.py --server.port 8742
The page always uses the offline fixtures. It will not call GitHub, Apollo, or a model.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import streamlit as st

from fieldnote.catalog import load_manifest
from fieldnote.config import Settings
from fieldnote.present import to_public_dict
from fieldnote.service import research_prospect, run_scorecard


def _settings() -> Settings:
    return Settings(_env_file=None).force_offline()


@st.cache_data(show_spinner=False)
def _manifest() -> list[dict[str, object]]:
    return [prospect.model_dump() for prospect in load_manifest(_settings())]


@st.cache_data(show_spinner=False)
def _research(prospect_id: str) -> dict[str, object]:
    prospect = next(row for row in load_manifest(_settings()) if row.prospect_id == prospect_id)
    return to_public_dict(research_prospect(prospect, _settings()))


@st.cache_data(show_spinner=False)
def _scorecard() -> dict[str, object]:
    card, _results = run_scorecard(_settings())
    return card.model_dump()


def main() -> None:
    st.set_page_config(
        page_title="Fieldnote",
        page_icon="✎",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
          .block-container {padding-top: 1.4rem; max-width: 1080px;}
          .fn-kicker {
            letter-spacing: .16em; text-transform: uppercase;
            font-size: .72rem; color: #5e584c; margin-bottom: .2rem;
          }
          .fn-banner {
            border: 1px solid #1f4d3a; background: #e5f0e8;
            padding: .7rem .9rem; border-radius: 8px; margin: .4rem 0 1rem;
          }
          .fn-warn {
            border: 1px solid #8a5a12; background: #f8efd8;
            padding: .7rem .9rem; border-radius: 8px; margin: .4rem 0 1rem;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="fn-kicker">Fieldnote · outbound research</div>', unsafe_allow_html=True)
    st.title("A brief you can cite")
    st.markdown(
        '<div class="fn-banner"><strong>Offline mock.</strong> '
        "Every person on this page is a fictional fixture. Nothing here was fetched "
        "from the public internet, and none of these emails should be sent.</div>",
        unsafe_allow_html=True,
    )

    rows = _manifest()
    if not rows:
        st.warning("The fixture manifest is empty.")
        return

    labels = {str(row["prospect_id"]): _label(row) for row in rows}
    with st.sidebar:
        st.markdown("**Prospect**")
        prospect_id = st.radio(
            "Fictional prospect",
            options=list(labels),
            format_func=lambda key: labels[key],
            label_visibility="collapsed",
        )
        st.caption("Data mode: mock. Model: grounded template, not a live LLM.")
        st.caption("Apollo and Clay payloads in this demo are recorded fixtures.")

    try:
        with st.spinner("Reading the fixture set"):
            payload = _research(str(prospect_id))
    except Exception as exc:  # noqa: BLE001 - surface the failure in the UI
        st.error(f"The research run failed: {exc}")
        return

    _render(payload)


def _label(row: dict[str, object]) -> str:
    company = row.get("company") or "No company"
    return f"{row['full_name']} · {company}"


def _render(payload: dict[str, object]) -> None:
    fallback = bool(payload.get("fallback_used"))
    evaluation = payload.get("eval") if isinstance(payload.get("eval"), dict) else {}
    overall = float(evaluation.get("overall", 0)) if isinstance(evaluation, dict) else 0.0
    passed = bool(evaluation.get("passed")) if isinstance(evaluation, dict) else False
    citations = payload.get("citations") if isinstance(payload.get("citations"), list) else []
    flags = payload.get("flags") if isinstance(payload.get("flags"), list) else []

    if not payload.get("synthetic"):
        st.error("This record is not marked synthetic. The demo UI only renders fixtures.")
        return

    left, middle, right, far = st.columns(4)
    left.metric("Eval", f"{overall:.2f}", "pass" if passed else "fail")
    middle.metric("Citations in the email", str(len(citations)))
    right.metric("Angle", "General" if fallback else "Cited")
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    far.metric("Measured cost", f"${float(usage.get('measured_cost_usd', 0)):.2f}")

    if fallback:
        st.markdown(
            '<div class="fn-warn">Evidence was too thin. The draft is a general note and does not claim a specific public fact.</div>',
            unsafe_allow_html=True,
        )

    brief_tab, email_tab, evidence_tab, score_tab, method_tab = st.tabs(["Brief", "Email", "Evidence", "Scorecard", "Pipeline"])
    with brief_tab:
        st.markdown(str(payload.get("brief_markdown") or ""))
    with email_tab:
        st.subheader(str(payload.get("email_subject") or ""))
        st.text_area("Draft", str(payload.get("email_body") or ""), height=360)
        st.caption("Fixture notice stays in the body so the text cannot be mistaken for a real send.")
        if citations:
            st.markdown("**Citations**")
            for citation in citations:
                if isinstance(citation, dict):
                    st.markdown(f"{citation.get('marker')} {citation.get('url')}")
                    st.caption(str(citation.get("excerpt") or ""))
    with evidence_tab:
        evidence = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
        if not evidence:
            st.info("No evidence was fetched for this fixture.")
        for item in evidence:
            if not isinstance(item, dict):
                continue
            usable = item.get("usable_for_personalization")
            st.markdown(f"**{item.get('title')}** · `{item.get('source_type')}` · {'can be quoted' if usable else 'enrichment only'}")
            st.caption(str(item.get("url") or ""))
            st.write(item.get("excerpt") or "")
        st.markdown("**Flags**")
        st.write(", ".join(str(flag) for flag in flags) or "none")
    with score_tab:
        _render_scorecard()
    with method_tab:
        _render_method(payload)


def _render_scorecard() -> None:
    card = _scorecard()
    gate = bool(card.get("gate_passed"))
    if gate:
        st.success(
            f"Gate passed. Mean {float(card.get('mean_overall', 0)):.2f} "
            f"is at or above {float(card.get('threshold', 0)):.2f}, and the planted "
            "hallucination was caught."
        )
    else:
        st.error("Gate failed. " + "; ".join(str(item) for item in card.get("failures") or []))
    rows = []
    for prospect in card.get("prospects") or []:
        if not isinstance(prospect, dict):
            continue
        checks = {item["name"]: item["score"] for item in prospect.get("checks") or [] if isinstance(item, dict)}
        rows.append(
            {
                "Prospect": prospect.get("prospect_id"),
                "Fictional": prospect.get("synthetic"),
                "Fallback": prospect.get("fallback_used"),
                "Overall": prospect.get("overall"),
                "Citations": checks.get("citation_coverage"),
                "Hallucination": checks.get("hallucination"),
                "Length": checks.get("length"),
                "Spam": checks.get("spam"),
                "Specificity": checks.get("specificity"),
                "Latency ms": round(float(prospect.get("latency_ms") or 0), 1),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latency p50", f"{float(card.get('latency_p50_ms', 0)):.1f} ms")
    c2.metric("Latency max", f"{float(card.get('latency_max_ms', 0)):.1f} ms")
    c3.metric("Mean input tokens", f"{float(card.get('mean_estimated_input_tokens', 0)):.0f}")
    c4.metric("Mean measured cost", f"${float(card.get('mean_measured_cost_usd', 0)):.2f}")
    st.caption(
        "Tokens are counted from the prompts the pipeline builds (about 4 characters each). "
        "Measured cost is $0 because this run does not call a paid API. "
        "The planted-hallucination control is not a prospect; it checks that a fake quote fails."
    )


def _render_method(payload: dict[str, object]) -> None:
    st.markdown(
        """
        The run is a fixed sequence, not an open tool loop.

        1. **Enrich** merges the operator row with a Clay fixture and an Apollo fixture.
        2. **Gather** reads recorded GitHub, podcast, and caption payloads through the same parsers the live clients use.
        3. **Extract** keeps a claim only when its excerpt is a verbatim substring of a source.
        4. **Draft** quotes those excerpts and adds an unsubscribe line. Thin evidence gets a general note.
        5. **Critique** runs the same checks as CI. A failing live draft is replaced by the grounded template once.
        6. **Output** is the brief, the email, the flags, and the score.
        """
    )
    stages = payload.get("stages") if isinstance(payload.get("stages"), list) else []
    if stages:
        st.dataframe(stages, use_container_width=True, hide_index=True)
    st.caption(str(payload.get("disclaimer") or ""))


if __name__ == "__main__":
    main()
