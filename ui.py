import streamlit as st
import requests
import pandas as pd

API_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="DataGate", page_icon="🔒", layout="centered")

# ── global style ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .block-container { padding-top: 2rem; max-width: 760px; }
    h1 { font-size: 1.8rem; font-weight: 700; margin-bottom: 0; }
    .sub { color: #888; font-size: 0.9rem; margin-top: -0.3rem; margin-bottom: 1.5rem; }
    .stButton > button { border-radius: 6px; }
    .metric-box {
        background: #f7f7f8;
        border-radius: 8px;
        padding: 1rem 1.2rem;
        text-align: center;
    }
    .metric-label { font-size: 0.75rem; color: #888; text-transform: uppercase; letter-spacing: 0.05em; }
    .metric-value { font-size: 1.6rem; font-weight: 700; margin-top: 0.1rem; }
</style>
""", unsafe_allow_html=True)

# ── session state ─────────────────────────────────────────────────────────────
if "pending_upload" not in st.session_state:
    st.session_state.pending_upload = None
if "last_result" not in st.session_state:
    st.session_state.last_result = None

# ── header ────────────────────────────────────────────────────────────────────
st.markdown("<h1>DataGate</h1>", unsafe_allow_html=True)
st.markdown('<p class="sub">Validate any dataset against a contract before it hits storage.</p>', unsafe_allow_html=True)

# ── API health (quiet — only shows if down) ───────────────────────────────────
try:
    h = requests.get(f"{API_BASE}/health", timeout=3)
    api_ok = h.status_code == 200
except Exception:
    api_ok = False

if not api_ok:
    st.error("API is offline. Start the server with: `uvicorn app.main:app --reload`")
    st.stop()

# ── upload section ────────────────────────────────────────────────────────────
st.markdown("### Upload")

col1, col2 = st.columns(2, gap="medium")
with col1:
    data_file = st.file_uploader("Data file — CSV or Parquet", type=["csv", "parquet"])
with col2:
    contract_yaml = st.file_uploader("Contract — YAML (optional)", type=["yaml", "yml"])

# ── contract selector ─────────────────────────────────────────────────────────
selected_contract = None
if contract_yaml is None:
    try:
        saved = requests.get(f"{API_BASE}/contracts", timeout=5).json().get("contracts", [])
    except Exception:
        saved = []

    if saved:
        selected_contract = st.selectbox("Saved contract", options=saved, index=0)
    else:
        st.caption("No saved contracts — upload a YAML contract file above.")
else:
    st.caption(f"Using uploaded contract: {contract_yaml.name}")

st.markdown("")

# ── upload helper ─────────────────────────────────────────────────────────────
def _do_upload(df_file, yaml_file, named_contract, force=False):
    files = {"file": (df_file.name, df_file.getvalue(), df_file.type or "text/csv")}
    params = {"force": str(force).lower()}

    if yaml_file is not None:
        files["contract_file"] = (yaml_file.name, yaml_file.getvalue(), "application/x-yaml")
    elif named_contract:
        params["contract"] = named_contract

    with st.spinner("Validating…"):
        try:
            resp = requests.post(f"{API_BASE}/upload", files=files, params=params, timeout=30)
        except requests.exceptions.ConnectionError:
            st.error("Could not reach the API.")
            return

    if resp.status_code == 409:
        st.session_state.pending_upload = {
            "data_file": df_file,
            "contract_yaml": yaml_file,
            "selected_contract": named_contract,
        }
        st.rerun()
        return

    if resp.status_code == 200:
        st.session_state.last_result = resp.json()
        st.rerun()
    else:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        st.error(f"Error {resp.status_code}: {detail}")


# ── duplicate warning ─────────────────────────────────────────────────────────
if st.session_state.pending_upload is not None:
    st.warning("This file was already uploaded. Upload again?")
    c1, c2, _ = st.columns([1, 1, 3])
    with c1:
        if st.button("Upload anyway", type="primary"):
            p = st.session_state.pending_upload
            st.session_state.pending_upload = None
            _do_upload(p["data_file"], p["contract_yaml"], p["selected_contract"], force=True)
    with c2:
        if st.button("Cancel"):
            st.session_state.pending_upload = None
            st.rerun()
else:
    if st.button("Validate & Upload", type="primary", use_container_width=False):
        if data_file is None:
            st.warning("Upload a data file first.")
        elif contract_yaml is None and selected_contract is None:
            st.warning("Provide a YAML contract or pick a saved one.")
        else:
            _do_upload(data_file, contract_yaml, selected_contract, force=False)


# ── results ───────────────────────────────────────────────────────────────────
if st.session_state.last_result:
    r = st.session_state.last_result
    st.divider()
    st.markdown("### Results")

    status = r.get("status", "unknown")
    status_color = {"accepted": "green", "accepted_with_rejects": "orange", "file_rejected": "red"}.get(status, "gray")
    status_label = {"accepted": "All valid", "accepted_with_rejects": "Partial", "file_rejected": "Rejected"}.get(status, status)

    summary = r.get("summary", {})
    valid_n   = summary.get("valid_rows", 0)
    reject_n  = summary.get("rejected_rows", 0)
    total_n   = valid_n + reject_n

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Status</div><div class="metric-value" style="color:{status_color}">{status_label}</div></div>', unsafe_allow_html=True)
    with m2:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Total rows</div><div class="metric-value">{total_n}</div></div>', unsafe_allow_html=True)
    with m3:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Valid</div><div class="metric-value" style="color:green">{valid_n}</div></div>', unsafe_allow_html=True)
    with m4:
        st.markdown(f'<div class="metric-box"><div class="metric-label">Rejected</div><div class="metric-value" style="color:{"red" if reject_n else "gray"}">{reject_n}</div></div>', unsafe_allow_html=True)

    st.markdown("")

    # contract + filename
    info_col1, info_col2 = st.columns(2)
    with info_col1:
        st.markdown(f"**File** — `{r.get('filename', '—')}`")
    with info_col2:
        st.markdown(f"**Contract** — `{r.get('contract', '—')}`")

    # file errors
    file_errors = r.get("file_errors", [])
    if file_errors:
        st.markdown("**File errors**")
        for err in file_errors:
            st.error(err)

    # rule violations + unique rows stat
    reasons = summary.get("reasons", {})
    if reasons:
        total_violations = sum(reasons.values())
        st.markdown("")
        stat1, stat2, stat3 = st.columns(3)
        with stat1:
            st.markdown(f'<div class="metric-box"><div class="metric-label">Rule violations</div><div class="metric-value" style="color:{"red" if total_violations else "gray"}">{total_violations}</div></div>', unsafe_allow_html=True)
        with stat2:
            st.markdown(f'<div class="metric-box"><div class="metric-label">Unique rows rejected</div><div class="metric-value" style="color:{"red" if reject_n else "gray"}">{reject_n}</div></div>', unsafe_allow_html=True)
        with stat3:
            reject_rate = summary.get("reject_rate_pct", 0.0)
            st.markdown(f'<div class="metric-box"><div class="metric-label">Reject rate</div><div class="metric-value" style="color:{"red" if reject_rate else "gray"}">{reject_rate}%</div></div>', unsafe_allow_html=True)

        st.markdown("")
        with st.expander("Rejection breakdown — which rules fired"):
            st.caption("One row can break multiple rules. Rule violations > unique rows rejected means some rows had multiple issues.")
            for rule, count in reasons.items():
                st.markdown(f"- `{rule}` — {count} row{'s' if count != 1 else ''}")

    st.markdown("")
    if st.button("Clear"):
        st.session_state.last_result = None
        st.rerun()


# ── quarantine list ───────────────────────────────────────────────────────────
st.divider()
st.markdown("### Quarantine")

q_files = []
try:
    q_resp = requests.get(f"{API_BASE}/quarantine", timeout=10)
    if q_resp.status_code == 200:
        q_files = q_resp.json().get("quarantine_files", [])
    else:
        st.error(f"Could not load quarantine files (error {q_resp.status_code}).")
except Exception:
    st.error("Could not reach the API to load quarantine files.")

if not q_files:
    st.caption("No quarantined files yet. Upload a file with rejected rows to see it here.")
else:
    cols = ["filename", "uploaded_at", "status", "rejected_rows",
            "total_rows", "contract", "upload_id"]
    q_df = pd.DataFrame(q_files).reindex(columns=cols)
    q_df["uploaded_at"] = q_df["uploaded_at"].str[:19].str.replace("T", " ")
    q_df = q_df.sort_values("uploaded_at", ascending=False).reset_index(drop=True)

    event = st.dataframe(
        q_df,
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
    )

    selected = event.selection.rows
    if not selected:
        st.caption("Click a row above to see its rejected rows.")
    else:
        chosen = q_df.iloc[selected[0]]
        chosen_id = chosen["upload_id"]
        st.markdown(f"#### Rejected rows — `{chosen['filename']}`")
        st.caption(f"Upload ID: {chosen_id}")

        reason_filter = st.text_input(
            "Filter by rejection reason",
            placeholder="e.g. email, quantity, total_price",
        )
        params = {"limit": 1000}
        if reason_filter.strip():
            params["reason"] = reason_filter.strip()

        try:
            rr = requests.get(
                f"{API_BASE}/quarantine/{chosen_id}", params=params, timeout=15
            )
        except Exception:
            rr = None

        if rr is None:
            st.error("Could not reach the API.")
        elif rr.status_code != 200:
            st.error(f"Could not load rejected rows (error {rr.status_code}).")
        else:
            body = rr.json()
            rows = body.get("rows", [])
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                st.caption(body.get("note", "No rejected rows to show."))