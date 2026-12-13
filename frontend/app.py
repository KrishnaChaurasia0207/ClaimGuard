"""
ClaimGuard — Streamlit Frontend
Single-page app: upload bill + policy → show audit results.
"""
from __future__ import annotations

import os
import uuid

import httpx
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.set_page_config(
    page_title="ClaimGuard — AI Bill Auditor",
    page_icon="🏥",
    layout="wide",
)

# ── Session state ─────────────────────────────────────────────────────────────
if "session_id" not in st.session_state:
    st.session_state["session_id"] = str(uuid.uuid4())
if "result" not in st.session_state:
    st.session_state["result"] = None

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/health-checkup.png", width=64)
    st.title("ClaimGuard")
    st.caption("AI Medical Bill Auditor & Policy Verifier")
    st.divider()
    st.markdown(f"**Session ID**  \n`{st.session_state['session_id'][:16]}…`")
    confidence_threshold = st.slider(
        "Confidence threshold for human review",
        min_value=0.5, max_value=1.0, value=0.75, step=0.05,
        help="Items below this confidence score are flagged for human review."
    )
    st.divider()
    st.caption("Built with Gemini Flash · FastAPI · Streamlit")

# ── Main layout ───────────────────────────────────────────────────────────────
st.title("🏥 ClaimGuard — AI Medical Bill Auditor")
st.markdown(
    "Upload a **hospital bill** and your **insurance policy PDF**. "
    "ClaimGuard will extract every line item, check it against your policy, "
    "and flag excluded charges or sub-limit breaches — in seconds."
)

col_upload, col_results = st.columns([1, 2], gap="large")

# ── Upload panel ──────────────────────────────────────────────────────────────
with col_upload:
    st.subheader("📄 Upload Files")
    bill_file = st.file_uploader(
        "Hospital Bill (PDF, JPG, PNG)",
        type=["pdf", "jpg", "jpeg", "png"],
        help="Scanned or digital hospital bill.",
    )
    policy_file = st.file_uploader(
        "Insurance Policy (PDF)",
        type=["pdf"],
        help="Your health insurance policy document.",
    )

    submit = st.button("🔍 Audit Bill", type="primary", disabled=not (bill_file and policy_file))

    if submit and bill_file and policy_file:
        with st.spinner("Redacting PII · Extracting line items · Checking policy…"):
            try:
                resp = httpx.post(
                    f"{BACKEND_URL}/audit",
                    files={
                        "bill_file": (bill_file.name, bill_file.getvalue(), bill_file.type or "application/octet-stream"),
                        "policy_file": (policy_file.name, policy_file.getvalue(), "application/pdf"),
                    },
                    data={
                        "session_id": st.session_state["session_id"],
                        "confidence_threshold": str(confidence_threshold),
                    },
                    timeout=120.0,
                )
                resp.raise_for_status()
                st.session_state["result"] = resp.json()
            except httpx.HTTPStatusError as e:
                st.error(f"Backend error {e.response.status_code}: {e.response.text}")
            except Exception as e:
                st.error(f"Request failed: {e}")

# ── Results panel ─────────────────────────────────────────────────────────────
with col_results:
    result = st.session_state.get("result")
    if result is None:
        st.info("Upload a bill and policy, then click **Audit Bill** to see results.")
    else:
        # ── Human review banner ───────────────────────────────────────────────
        if result["human_review_flag"]:
            st.error(
                "⚠️ **HUMAN REVIEW REQUIRED** — One or more items could not be "
                "determined automatically. Please refer to your insurer.",
                icon="🚨",
            )

        # ── Summary cards ─────────────────────────────────────────────────────
        st.subheader("💰 Summary")
        m1, m2, m3 = st.columns(3)
        m1.metric("Total Billed", f"₹{result['total_billed']:,.2f}")
        m2.metric("Covered", f"₹{result['total_covered']:,.2f}", delta_color="normal")
        m3.metric("Excluded", f"₹{result['total_excluded']:,.2f}", delta_color="inverse")

        st.divider()

        # ── Coverage table ────────────────────────────────────────────────────
        st.subheader("📋 Line Item Breakdown")

        VERDICT_EMOJI = {
            "covered":      "✅ Covered",
            "excluded":     "❌ Excluded",
            "sub_limit":    "⚠️ Sub-Limit",
            "human_review": "🔍 Human Review",
        }

        for entry in result["coverage"]:
            item = entry["item"]
            verdict = entry["verdict"]
            emoji_label = VERDICT_EMOJI.get(verdict, verdict)
            confidence_pct = f"{entry['confidence'] * 100:.0f}%"

            with st.expander(
                f"{emoji_label} &nbsp; **{item['description']}** &nbsp; — ₹{item['amount']:,.2f}",
                expanded=(verdict in ("excluded", "sub_limit", "human_review")),
            ):
                c1, c2 = st.columns(2)
                c1.markdown(f"**Category:** {item.get('category') or '—'}")
                c1.markdown(f"**Quantity:** {item.get('quantity', 1)}")
                c1.markdown(f"**CPT Code:** `{item.get('cpt_code') or 'N/A'}`")
                c2.markdown(f"**Confidence:** {confidence_pct}")
                c2.markdown(f"**Verdict:** {emoji_label}")
                st.markdown(f"**Reason:** {entry['reason']}")
                if entry.get("policy_excerpt"):
                    st.markdown(
                        f"> 📜 *Policy: {entry['policy_excerpt']}*"
                    )

        # ── Download CSV ──────────────────────────────────────────────────────
        st.divider()
        import csv, io as _io
        buf = _io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Description", "Category", "Amount (₹)", "Quantity", "Verdict", "Reason", "Confidence"])
        for entry in result["coverage"]:
            item = entry["item"]
            writer.writerow([
                item["description"], item.get("category", ""),
                item["amount"], item.get("quantity", 1),
                entry["verdict"], entry["reason"],
                f"{entry['confidence']:.2f}",
            ])
        st.download_button(
            "⬇️ Download Report (CSV)",
            data=buf.getvalue(),
            file_name=f"claimguard_audit_{result['audit_id'][:8]}.csv",
            mime="text/csv",
        )
