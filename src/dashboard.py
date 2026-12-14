import html
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parent)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import requests
import streamlit as st
from bs4 import BeautifulSoup
from google import genai
from pypdf import PdfReader

from db import get_jobs_by_status, get_status_counts, init_db, insert_job, update_job_fields
from discover import (
    detect_ats_type,
    detect_level,
    extract_jd_3_tier,
    load_config,
    make_dedup_hash,
    score_jd,
)
from tailor import tailor_all_approved, tailor_job

st.set_page_config(
    page_title="JobApply AI",
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_db()

# ==================== STUDIO CSS ====================
st.markdown(
    """<style>
    .stApp {
        background-color: #0f101a !important;
    }
    .block-container {
        padding-top: 3.4rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1380px !important;
    }
    section[data-testid="stSidebar"] {
        background-color: #141624 !important;
        border-right: 1px solid #222538 !important;
        min-width: 265px !important;
        max-width: 265px !important;
        transform: none !important;
    }
    [data-testid="stSidebarCollapseButton"],
    [data-testid="stExpandSidebarButton"],
    [data-testid="collapsedControl"] {
        display: none !important;
    }
    /* Sidebar stacked navigation buttons — native Material icons & exact spacing */
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {
        gap: 0.35rem !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button {
        display: flex !important;
        align-items: center !important;
        width: 100% !important;
        min-height: 44px !important;
        justify-content: flex-start !important;
        text-align: left !important;
        border-radius: 13px !important;
        padding: 9px 15px !important;
        transition: all 0.16s ease !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button > div {
        width: 100% !important;
        display: flex !important;
        align-items: center !important;
        justify-content: flex-start !important;
        gap: 13px !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button p {
        text-align: left !important;
        margin: 0 !important;
        font-size: 14.5px !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"] {
        background: transparent !important;
        border: 1px solid transparent !important;
        color: #c4c9de !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"] span[data-testid="stIconMaterial"] {
        color: #8b91a8 !important;
        font-size: 19px !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"]:hover {
        background: #1b1e30 !important;
        color: #ffffff !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"]:hover span[data-testid="stIconMaterial"] {
        color: #ffffff !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] {
        background: linear-gradient(90deg, #6d4df6 0%, #8e6df8 100%) !important;
        color: #ffffff !important;
        font-weight: 600 !important;
        box-shadow: 0 6px 20px rgba(116, 86, 247, 0.32) !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] span[data-testid="stIconMaterial"] {
        color: #ffffff !important;
        font-size: 19px !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"]::after {
        content: "›";
        font-size: 20px;
        line-height: 1;
        margin-left: auto;
        color: #ffffff;
        font-weight: 400;
    }
    /* Primary purple gradient buttons & active nav pill */
    div[data-testid="stButton"] button[kind="primary"],
    div[data-testid="stFormSubmitButton"] button[kind="primary"] {
        background: linear-gradient(90deg, #6e4ff6 0%, #9b7bf9 100%) !important;
        border: none !important;
        color: #ffffff !important;
        font-weight: 600 !important;
        border-radius: 10px !important;
        box-shadow: 0 4px 16px rgba(124, 93, 250, 0.28) !important;
    }
    div[data-testid="stButton"] button[kind="primary"]:hover,
    div[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
        filter: brightness(1.07);
    }
    div[data-testid="stButton"] button[kind="secondary"] {
        background: #191c2c !important;
        border: 1px solid #2a2e45 !important;
        color: #e2e5f1 !important;
        border-radius: 10px !important;
    }
    div[data-testid="stButton"] button[kind="secondary"]:hover {
        border-color: #6e4ff6 !important;
        color: #ffffff !important;
    }
    button[kind] p, div[data-testid="stButton"] button p {
        white-space: nowrap !important;
    }
    /* Sleek cards & expanders */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #161828 !important;
        border: 1px solid #25283d !important;
        border-radius: 14px !important;
        padding: 6px 10px !important;
        transition: border-color 0.15s ease;
    }
    div[data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: #463d7c !important;
    }
    div[data-testid="stExpander"] {
        background-color: #161828 !important;
        border: 1px solid #25283d !important;
        border-radius: 12px !important;
    }
    /* Eyebrow stage pill & gradient title accent */
    .stage-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: #1c1f33;
        border: 1px solid #2d314d;
        color: #c8cde0;
        padding: 3px 11px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
        margin-bottom: 6px;
    }
    .hero-title {
        font-size: 2.1rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: #f4f6fb;
        margin: 0 0 4px 0;
        line-height: 1.18;
    }
    .hero-accent {
        background: linear-gradient(90deg, #8b6ef9 0%, #b59dff 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .hero-sub {
        font-size: 0.96rem;
        color: #9ba1b8;
        margin-bottom: 16px;
    }
    /* Pill badges on job cards */
    .studio-pill {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 11.5px;
        font-weight: 600;
        margin-right: 6px;
        line-height: 1.5;
        border: 1px solid #2c3049;
        background: #1b1e30;
        color: #c4c9de;
    }
    .pill-blue {
        background: rgba(124, 93, 250, 0.16);
        border-color: rgba(139, 110, 249, 0.4);
        color: #b49eff;
    }
    .pill-green {
        background: rgba(52, 211, 153, 0.14);
        border-color: rgba(52, 211, 153, 0.35);
        color: #6ee7b7;
    }
    .pill-amber {
        background: rgba(251, 191, 36, 0.14);
        border-color: rgba(251, 191, 36, 0.35);
        color: #fcd34d;
    }
    /* Sidebar brand, snapshot dots & Pro Tip box */
    .brand-wrap {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-bottom: 16px;
        padding: 2px 4px;
    }
    .brand-bolt {
        font-size: 24px;
        background: linear-gradient(135deg, #7c5dfa, #b794f4);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .studio-brand {
        font-size: 18px;
        font-weight: 700;
        color: #f4f6fb;
        line-height: 1.2;
    }
    .studio-sub {
        font-size: 11.5px;
        color: #8b91a8;
    }
    .stat-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 12.5px;
        color: #9ba1b8;
        padding: 5px 4px;
    }
    .stat-left {
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        display: inline-block;
    }
    .stat-val {
        font-weight: 700;
        color: #f1f3f9;
    }
    .pro-tip-card {
        margin-top: 14px;
        background: linear-gradient(135deg, #1b1834 0%, #17192b 100%);
        border: 1px solid #2e2954;
        border-radius: 12px;
        padding: 11px 12px;
    }
    .pro-tip-title {
        font-size: 12.5px;
        font-weight: 700;
        color: #a78bfa;
        margin-bottom: 3px;
    }
    .pro-tip-body {
        font-size: 11.5px;
        color: #9ba1b8;
        line-height: 1.35;
    }
    </style>""",
    unsafe_allow_html=True,
)

def fetch_full_jd_for_url(url: str, existing_jd: str = "") -> str:
    if "linkedin." in (url or "").lower():
        m = re.search(r"-(\d+)(?:[/?#]|$)", url) or re.search(r"/view/(\d+)", url)
        if m:
            guest_url = "https://www." + "linkedin." + f"com/jobs-guest/jobs/api/jobPosting/{m.group(1)}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept-Language": "en-GB,en;q=0.9",
            }
            try:
                r = requests.get(guest_url, headers=headers, timeout=15)
                if r.status_code == 200:
                    soup = BeautifulSoup(r.text, "html.parser")
                    desc = soup.select_one("div.show-more-less-html__markup, section.description")
                    if desc:
                        clean = desc.get_text("\n", strip=True)
                        if len(clean) >= 150:
                            return clean
            except Exception:
                pass
    return extract_jd_3_tier(url, existing_jd)

counts = get_status_counts()

# ==================== LEFT STUDIO RAIL ====================
with st.sidebar:
    st.markdown(
        '<div class="brand-wrap">'
        '<span class="brand-bolt">⚡</span>'
        '<div><div class="studio-brand">JobApply AI</div>'
        '<div class="studio-sub">3-Gate Career Studio</div></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    if "active_tab" not in st.session_state:
        st.session_state["active_tab"] = "gate1"

    nav_items = [
        ("gate1", ":material/auto_awesome:", f"Gate 1: Triage ({counts['NEW']})"),
        ("gate2", ":material/edit:", f"Gate 2: Tailor ({counts['APPROVED']})"),
        ("gate3", ":material/rocket_launch:", f"Gate 3: Auto-Fill ({counts['READY_TO_APPLY']})"),
        ("history", ":material/history:", f"History ({counts['APPLIED']})"),
        ("settings", ":material/settings:", "Settings"),
    ]
    for tab_key, tab_icon, tab_label in nav_items:
        is_active = st.session_state["active_tab"] == tab_key
        if st.button(
            tab_label,
            icon=tab_icon,
            key=f"nav_{tab_key}",
            type="primary" if is_active else "secondary",
            use_container_width=True,
        ):
            st.session_state["active_tab"] = tab_key
            st.rerun()

    active_tab = st.session_state["active_tab"]

    st.divider()
    st.caption("PIPELINE SNAPSHOT")
    st.markdown(
        f'<div class="stat-row"><span class="stat-left"><span class="dot" style="background:#8b91a8"></span>Discovered</span><span class="stat-val">{counts["NEW"]}</span></div>'
        f'<div class="stat-row"><span class="stat-left"><span class="dot" style="background:#60a5fa"></span>Approved</span><span class="stat-val">{counts["APPROVED"]}</span></div>'
        f'<div class="stat-row"><span class="stat-left"><span class="dot" style="background:#a78bfa"></span>Ready to Apply</span><span class="stat-val">{counts["READY_TO_APPLY"]}</span></div>'
        f'<div class="stat-row"><span class="stat-left"><span class="dot" style="background:#34d399"></span>Applied</span><span class="stat-val">{counts["APPLIED"]}</span></div>'
        f'<div class="stat-row"><span class="stat-left"><span class="dot" style="background:#64748b"></span>Skipped</span><span class="stat-val">{counts["SKIPPED"]}</span></div>'
        ,
        unsafe_allow_html=True,
    )

# ==================== GATE 1 ====================
if active_tab == "gate1":
    h_left, h_right = st.columns([4.2, 2.2], vertical_alignment="center")
    h_left.markdown(
        '<div class="hero-title">Gate 1: <span class="hero-accent">Triage</span></div>'
        '<div class="hero-sub">Review discovered roles, set target seniority, and approve matches for AI tailoring.</div>',
        unsafe_allow_html=True,
    )
    run_disc = h_right.button("Run Job Discovery", type="primary", use_container_width=True)

    if run_disc:
        prog_bar = st.progress(0, text="0% — Starting Job Discovery...")
        proc = subprocess.Popen(
            [sys.executable, "-u", "src/discover.py"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        for line in proc.stdout:
            clean = line.strip()
            if clean:
                print(clean, flush=True)
            if clean.startswith("[PROGRESS]"):
                parts = clean.replace("[PROGRESS]", "", 1).strip().split("|", 1)
                try:
                    pct = max(0, min(100, int(parts[0].strip())))
                    label = parts[1].strip() if len(parts) > 1 else ""
                    prog_bar.progress(pct / 100.0, text=f"{pct}% — {label}")
                except ValueError:
                    pass
        proc.wait()
        prog_bar.progress(1.0, text="100% — Discovery Complete!")
        st.rerun()

    with st.expander("➕ Add Job Link Manually (Scan & Score URL)", expanded=False):
        m_col1, m_col2 = st.columns([5, 1.4])
        manual_url = m_col1.text_input(
            "Paste Job URL",
            placeholder="https://greenhouse.io... or LinkedIn / Lever / Ashby / Workday URL",
            key="manual_jd_url",
            label_visibility="collapsed",
        )
        if m_col2.button("Scan & Add", type="primary", key="manual_jd_btn", use_container_width=True):
            url_clean = manual_url.strip()
            if not url_clean.startswith("http"):
                st.error("Please enter a valid http/https job URL.")
            else:
                with st.spinner("Extracting JD & scoring..."):
                    cfg = load_config()
                    guess_title, guess_company = "QA Engineer", "Direct Employer"
                    try:
                        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
                        resp = requests.get(url_clean, headers=headers, timeout=15)
                        soup = BeautifulSoup(resp.text, "html.parser")
                        page_title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
                        parts = [x.strip() for x in re.split(r"\s+[|\-–—@]\s+|\s+at\s+", page_title) if x.strip()]
                        if parts:
                            guess_title = parts[0][:120]
                        if len(parts) > 1:
                            guess_company = parts[1][:100]
                    except Exception:
                        pass

                    jd_text = extract_jd_3_tier(url_clean, "")
                    if guess_title in ("QA Engineer", "Careers", "Jobs", "Job Details") and jd_text:
                        first_line = next((l.strip() for l in jd_text.splitlines() if 4 <= len(l.strip()) <= 90), "")
                        if first_line:
                            guess_title = first_line

                    final_title, final_company, final_loc, final_sal = guess_title, guess_company, "UK", ""
                    if jd_text.strip():
                        try:
                            _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
                            _resp = _client.models.generate_content(
                                model=cfg.get("gemini", {}).get("model", "gemini-3.5-flash-lite"),
                                contents=(
                                    "Extract the exact job title, hiring company name, UK location, and salary from this job description. "
                                    "Return ONLY JSON: {\"title\": \"...\", \"company\": \"...\", \"location\": \"...\", \"salary\": \"...\"}.\n\n"
                                    + jd_text[:5000]
                                ),
                                config={"response_mime_type": "application/json"},
                            )
                            _meta = json.loads(_resp.text or "{}")
                            if _meta.get("title"):
                                final_title = _meta["title"].strip()[:120]
                            if _meta.get("company"):
                                final_company = _meta["company"].strip()[:100]
                            if _meta.get("location"):
                                final_loc = _meta["location"].strip()[:100]
                            if _meta.get("salary"):
                                final_sal = _meta["salary"].strip()[:80]
                        except Exception:
                            pass

                    fit_score = score_jd(final_title, jd_text, cfg)
                    level = detect_level(final_title, cfg)
                    dedup_key = make_dedup_hash(final_company, final_title, url_clean)

                    inserted = insert_job({
                        "dedup_hash": dedup_key,
                        "source": "manual",
                        "ats_type": detect_ats_type(url_clean),
                        "company": final_company,
                        "title": final_title,
                        "location": final_loc,
                        "salary_raw": final_sal,
                        "url": url_clean,
                        "jd_text": jd_text,
                        "level": level,
                        "local_score": max(fit_score, 95),
                        "ai_score": max(fit_score, 95),
                        "ai_rationale": f"Manually added URL (keyword score {fit_score}).",
                        "status": "NEW",
                    })
                if inserted:
                    st.success(f"Added {final_title} at {final_company} ({level.upper()}) to Gate 1!")
                    st.rerun()
                else:
                    conn = sqlite3.connect("jobs.db")
                    row = conn.execute(
                        "SELECT id, status, title, company FROM jobs WHERE url = ? OR dedup_hash = ?",
                        (url_clean, make_dedup_hash(final_company, final_title, url_clean)),
                    ).fetchone()
                    if row and row[1] == "SKIPPED":
                        conn.execute(
                            "UPDATE jobs SET status = 'NEW', url = ?, jd_text = ? WHERE id = ?",
                            (url_clean, jd_text, row[0]),
                        )
                        conn.commit()
                        conn.close()
                        st.success(f"Restored #{row[0]} ({row[2]} — {row[3]}) back to Gate 1!")
                        st.rerun()
                    else:
                        conn.close()
                        st.warning(f"Already in jobs.db as #{row[0]} ({row[2]} — {row[3]}) with status '{row[1]}'.")

    new_jobs = sorted(get_jobs_by_status("NEW"), key=lambda j: j["id"], reverse=True)
    if not new_jobs:
        st.info("No NEW jobs awaiting triage. Click **Run Job Discovery** above or paste a direct job URL.")
    else:
        f_col1, f_col2 = st.columns([2, 4])
        min_sc = f_col1.slider("Minimum Local Score", 0, 150, 35, key="gate1_min_score")
        fixed_sources = ["manual", "google_jobs", "linkedin", "reed", "greenhouse_direct", "lever_direct", "ashby_direct"]
        chosen_sources = f_col2.multiselect("Sources", fixed_sources, default=fixed_sources, key="gate1_sources")
        filtered = [j for j in new_jobs if j["local_score"] >= min_sc and j["source"] in chosen_sources]

        def _toggle_all_gate1():
            target = st.session_state.get("gate1_select_all", False)
            for _j in filtered:
                st.session_state[f"chk_{_j['id']}"] = target

        st.checkbox(f"Select All ({len(filtered)} jobs)", key="gate1_select_all", on_change=_toggle_all_gate1)
        batch_placeholder = st.empty()
        selected_ids = []

        for job in filtered:
            with st.container(border=True):
                col_chk, col_info, col_lvl, col_act = st.columns([0.35, 4.3, 1.25, 2.2])
                with col_chk:
                    if st.checkbox("Select", key=f"chk_{job['id']}", label_visibility="collapsed"):
                        selected_ids.append(job["id"])
                with col_info:
                    _alts = []
                    try:
                        _alts = json.loads(job.get("alt_urls") or "[]")
                    except Exception:
                        pass
                    _alt_str = (
                        " · Also on: " + " | ".join(f"[{a.get('source', 'link')}]({a.get('url', '')})" for a in _alts if a.get("url"))
                        if _alts else ""
                    )
                    st.markdown(
                        f"**#{job['id']}** · **{job['title']}** — {job['company']} &nbsp;([Open JD]({job['url']}){_alt_str})"
                    )
                    st.markdown(
                        f'<span class="studio-pill pill-blue">Score {job["local_score"]}</span>'
                        f'<span class="studio-pill">{html.escape(job["source"])}</span>'
                        f'<span class="studio-pill">{html.escape(job["ats_type"])}</span>'
                        f'<span class="studio-pill">📍 {html.escape(job["location"] or "UK")}</span>',
                        unsafe_allow_html=True,
                    )
                with col_lvl:
                    curr_idx = 0 if job["level"] == "senior" else 1
                    chosen_lvl = st.selectbox(
                        "Level",
                        ["senior", "mid"],
                        index=curr_idx,
                        key=f"lvl_{job['id']}",
                        label_visibility="collapsed",
                    )
                    if chosen_lvl != job["level"]:
                        update_job_fields(job["id"], {"level": chosen_lvl})
                        st.rerun()
                with col_act:
                    b1, b2 = st.columns(2)
                    if b1.button("Approve", key=f"app_{job['id']}", use_container_width=True):
                        fields = {"status": "APPROVED"}
                        if len((job.get("jd_text") or "").strip()) < 250:
                            with st.spinner("Fetching full JD..."):
                                fetched_jd = fetch_full_jd_for_url(job["url"], job.get("jd_text") or "")
                                if fetched_jd:
                                    fields["jd_text"] = fetched_jd
                        update_job_fields(job["id"], fields)
                        st.rerun()
                    if b2.button("Skip", key=f"skp_{job['id']}", use_container_width=True):
                        update_job_fields(job["id"], {"status": "SKIPPED"})
                        st.rerun()

        if selected_ids:
            with batch_placeholder.container():
                ba1, ba2, _ = st.columns([1.6, 1.6, 4])
                if ba1.button(f"Batch Approve ({len(selected_ids)})", type="primary", use_container_width=True):
                    job_map = {j["id"]: j for j in filtered}
                    with st.spinner(f"Approving {len(selected_ids)} job(s)..."):
                        for jid in selected_ids:
                            fields = {"status": "APPROVED"}
                            j_obj = job_map.get(jid, {})
                            if len((j_obj.get("jd_text") or "").strip()) < 250 and j_obj.get("url"):
                                fetched_jd = fetch_full_jd_for_url(j_obj["url"], j_obj.get("jd_text") or "")
                                if fetched_jd:
                                    fields["jd_text"] = fetched_jd
                            update_job_fields(jid, fields)
                    st.rerun()
                if ba2.button(f"Batch Skip ({len(selected_ids)})", use_container_width=True):
                    for jid in selected_ids:
                        update_job_fields(jid, {"status": "SKIPPED"})
                    st.rerun()

# ==================== GATE 2 ====================
elif active_tab == "gate2":
    approved_jobs = sorted(get_jobs_by_status("APPROVED"), key=lambda j: j["id"], reverse=True)
    h_left, h_right = st.columns([4.2, 2.2], vertical_alignment="center")
    h_left.markdown(
        '<div class="hero-title">Gate 2: <span class="hero-accent">Tailor</span></div>'
        '<div class="hero-sub">Generate ATS-tailored CVs and Cover Letters grounded strictly in your Master CV.</div>',
        unsafe_allow_html=True,
    )
    if st.session_state.get("tailor_error_msg"):
        st.error(st.session_state.pop("tailor_error_msg"))
    if st.session_state.get("tailor_success_msg"):
        st.success(st.session_state.pop("tailor_success_msg"))

    if h_right.button("Tailor All Approved", type="primary", disabled=not approved_jobs, use_container_width=True):
        with st.spinner("Tailoring CVs & Cover Letters via Gemini..."):
            done_cnt, failed_list = tailor_all_approved()
        if done_cnt:
            st.session_state["tailor_success_msg"] = f"Tailored {done_cnt} job(s)."
        if failed_list:
            st.session_state["tailor_error_msg"] = f"Could not tailor {len(failed_list)} job(s) (Gemini busy/unavailable). Please retry in a moment. ({failed_list[0]})"
        st.rerun()

    if not approved_jobs:
        st.info("No APPROVED jobs waiting for tailoring. Approve roles in **Gate 1** first.")
    else:
        for job in approved_jobs:
            with st.container(border=True):
                c_left, c_mid, c_right, c_rej = st.columns([4.2, 1.25, 1.65, 1.25])
                clean_comp = re.sub(r"\s*\(Client:[^)]+\)", "", job["company"])
                c_left.markdown(f"**#{job['id']}** · **{job['title']}** — {clean_comp} &nbsp;([Open JD]({job['url']}))")
                c_left.markdown(
                    f'<span class="studio-pill pill-blue">{job["level"].upper()}</span>'
                    f'<span class="studio-pill">{html.escape(job["ats_type"])}</span>',
                    unsafe_allow_html=True,
                )
                new_lvl = c_mid.selectbox(
                    "Override Level",
                    ["senior", "mid"],
                    index=0 if job["level"] == "senior" else 1,
                    key=f"g2_lvl_{job['id']}",
                    label_visibility="collapsed",
                )
                if new_lvl != job["level"]:
                    update_job_fields(job["id"], {"level": new_lvl})
                    st.rerun()
                if c_right.button("Tailor Now", key=f"tlr_{job['id']}", type="primary", use_container_width=True):
                    with st.spinner(f"Tailoring {clean_comp}..."):
                        try:
                            tailor_job(job["id"])
                            st.session_state["tailor_success_msg"] = f"Tailored {job['title']} at {clean_comp}!"
                        except Exception as e:
                            st.session_state["tailor_error_msg"] = f"Tailoring failed for {clean_comp}: {e}"
                    st.rerun()
                if c_rej.button("Skip", key=f"g2_rej_{job['id']}", use_container_width=True):
                    update_job_fields(job["id"], {"status": "SKIPPED"})
                    st.rerun()

                jd_len = len((job.get("jd_text") or "").strip())
                with st.expander(f"View / Edit Job Description ({jd_len} chars)", expanded=(jd_len < 250)):
                    edited_jd = st.text_area(
                        "Job Description Text",
                        value=job.get("jd_text") or "",
                        height=200,
                        key=f"g2_jd_{job['id']}",
                        label_visibility="collapsed",
                    )
                    jb1, jb2, _ = st.columns([1.4, 1.6, 5])
                    if jb1.button("Save JD", key=f"save_jd_{job['id']}", use_container_width=True):
                        update_job_fields(job["id"], {"jd_text": edited_jd.strip()})
                        st.success("Saved updated JD!")
                        st.rerun()
                    if jb2.button("Re-Fetch JD", key=f"refetch_jd_{job['id']}", use_container_width=True):
                        with st.spinner("Fetching JD from URL..."):
                            fresh_jd = fetch_full_jd_for_url(job["url"], job.get("jd_text") or "")
                        if fresh_jd:
                            update_job_fields(job["id"], {"jd_text": fresh_jd})
                            st.success(f"Fetched {len(fresh_jd)} chars!")
                            st.rerun()
                        else:
                            st.warning("Could not extract JD automatically — paste it above and click Save JD.")

# ==================== GATE 3 ====================
elif active_tab == "gate3":
    st.markdown(
        '<div class="hero-title">Gate 3: <span class="hero-accent">Auto-Fill</span></div>'
        '<div class="hero-sub">Inspect tailored PDFs, launch the Chrome Co-Pilot, and log submitted applications.</div>',
        unsafe_allow_html=True,
    )

    if st.session_state.get("last_regen_msg"):
        st.success(st.session_state.pop("last_regen_msg"))

    ready_jobs = sorted(get_jobs_by_status("READY_TO_APPLY"), key=lambda j: j["id"], reverse=True)
    if not ready_jobs:
        st.info("No READY_TO_APPLY jobs yet. Tailor approved roles in **Gate 2** first.")
    else:
        for job in ready_jobs:
            with st.container(border=True):
                c1, c2 = st.columns([4.0, 4.3])
                val_ok = bool(job["validator_passed"])
                val_cls = "pill-green" if val_ok else "pill-amber"
                val_lbl = "PASS" if val_ok else "WARN"

                c1.markdown(
                    f"**#{job['id']}** · **{job['title']}** — **{job['company']}** &nbsp;([Open JD]({job['url']}))"
                )
                c1.markdown(
                    f'<span class="studio-pill pill-blue">AI Fit {job["ai_score"]}/10</span>'
                    f'<span class="studio-pill {val_cls}">Validator {val_lbl}</span>'
                    f'<span class="studio-pill">{job["level"].upper()}</span>'
                    f'<span class="studio-pill">{html.escape(job["ats_type"])}</span>'
                    f'<span class="studio-pill">📍 {html.escape(job.get("location") or "UK")}</span>',
                    unsafe_allow_html=True,
                )
                c1.caption(f"{job['ai_rationale']} · _{job['validator_notes']}_")

                with c2:
                    edited_url = st.text_input(
                        "Auto-Fill Target URL",
                        value=job["url"],
                        key=f"url_{job['id']}",
                        help="Opens when you click Auto-Fill. If this is a job board link, paste the direct company apply URL here to avoid login.",
                    )
                    if edited_url.strip() and edited_url.strip() != job["url"]:
                        update_job_fields(job["id"], {"url": edited_url.strip()})
                        st.rerun()

                    p1, p2, p_dir, p3, p4, p5 = st.columns([0.9, 0.9, 1.15, 1.55, 1.45, 1.15])
                    if p1.button("CV", key=f"cv_{job['id']}", use_container_width=True) and job.get("cv_pdf_path"):
                        subprocess.Popen(["open", job["cv_pdf_path"]])
                    if p2.button("CL", key=f"cl_{job['id']}", use_container_width=True) and job.get("cl_pdf_path"):
                        subprocess.Popen(["open", job["cl_pdf_path"]])
                    if p_dir.button("Folder", key=f"dir_{job['id']}", use_container_width=True) and job.get("cv_pdf_path"):
                        subprocess.Popen(["open", str(Path(job["cv_pdf_path"]).parent)])
                    if p3.button("Auto-Fill", type="primary", key=f"fill_{job['id']}", use_container_width=True):
                        subprocess.Popen([sys.executable, "src/filler.py", "--job-id", str(job["id"])])
                        st.toast(f"Launched Chrome Co-Pilot for {job['company']}.")
                    if p4.button("Applied", key=f"done_{job['id']}", use_container_width=True):
                        update_job_fields(job["id"], {"status": "APPLIED"})
                        st.rerun()
                    if p5.button("Skip", key=f"g3_rej_{job['id']}", use_container_width=True):
                        update_job_fields(job["id"], {"status": "SKIPPED"})
                        st.rerun()

                with st.expander("Regenerate CV & Cover Letter (with optional prompt)"):
                    custom_prompt = st.text_input(
                        "Optional revision instructions (e.g., 'Emphasise SQL & API testing more')",
                        key=f"regen_txt_{job['id']}",
                    )
                    if st.button("Regenerate PDFs", key=f"regen_btn_{job['id']}"):
                        with st.spinner(f"Regenerating {job['company']} PDFs..."):
                            try:
                                tailor_job(job["id"], extra_instructions=custom_prompt)
                                st.session_state["last_regen_msg"] = f"Regenerated PDFs for {job['company']} ({job['title']})!"
                            except Exception as e:
                                st.error(f"Regeneration failed: {e}")
                                st.stop()
                        st.rerun()

# ==================== HISTORY ====================
elif active_tab == "history":
    st.markdown(
        '<div class="hero-title">History</div>'
        '<div class="hero-sub">Track submitted applications and previously skipped roles.</div>',
        unsafe_allow_html=True,
    )
    h_tab1, h_tab2 = st.tabs([f"Applied ({counts['APPLIED']})", f"Skipped ({counts['SKIPPED']})"])
    with h_tab1:
        rows = sorted(get_jobs_by_status("APPLIED"), key=lambda j: j["id"], reverse=True)
        if not rows:
            st.info("No applications marked as Applied yet.")
        for r in rows:
            with st.container(border=True):
                st.markdown(
                    f"**#{r['id']}** · **{r['title']}** — {r['company']} &nbsp;([JD]({r['url']}))  \n"
                    f'<span class="studio-pill pill-green">APPLIED</span>'
                    f'<span class="studio-pill">{r["level"].upper()}</span>'
                    f'<span class="studio-pill">AI Fit {r["ai_score"] or "-"}/10</span>',
                    unsafe_allow_html=True,
                )
    with h_tab2:
        rows = sorted(get_jobs_by_status("SKIPPED"), key=lambda j: j["id"], reverse=True)
        if not rows:
            st.info("No skipped roles.")
        for r in rows:
            st.write(f"- **#{r['id']}** {r['title']} @ {r['company']} (`{r['level']}`)")

# ==================== SETTINGS ====================
else:
    st.markdown(
        '<div class="hero-title">Settings</div>'
        '<div class="hero-sub">Manage your API keys, candidate profile, Master CVs, and job search scoring rules.</div>',
        unsafe_allow_html=True,
    )

    set_tab1, set_tab2, set_tab3 = st.tabs([
        ":material/key: API Keys & Credentials",
        ":material/description: Profile & CVs",
        ":material/tune: Search & Scoring",
    ])

    with set_tab1:
        with st.container(border=True):
            st.subheader("API Keys and Credentials")
            env_path = Path(".env")
            current_env = {}
            if env_path.exists():
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        k, v = line.split("=", 1)
                        current_env[k.strip()] = v.strip()

            with st.form("env_form"):
                gemini_key = st.text_input(
                    "GEMINI_API_KEY (Required)",
                    value=os.getenv("GEMINI_API_KEY", current_env.get("GEMINI_API_KEY", "")),
                    type="password",
                )
                reed_key = st.text_input(
                    "REED_API_KEY (Optional)",
                    value=os.getenv("REED_API_KEY", current_env.get("REED_API_KEY", "")),
                    type="password",
                )
                workday_email = st.text_input(
                    "WORKDAY_EMAIL (Optional)",
                    value=os.getenv("WORKDAY_EMAIL", current_env.get("WORKDAY_EMAIL", "")),
                )
                workday_password = st.text_input(
                    "WORKDAY_PASSWORD (Optional)",
                    value=os.getenv("WORKDAY_PASSWORD", current_env.get("WORKDAY_PASSWORD", "")),
                    type="password",
                )

                if st.form_submit_button("Save", type="primary", use_container_width=True):
                    new_env_content = (
                        "# Environment Variables\n"
                        f"GEMINI_API_KEY={gemini_key.strip()}\n"
                        f"REED_API_KEY={reed_key.strip()}\n"
                        f"WORKDAY_EMAIL={workday_email.strip()}\n"
                        f"WORKDAY_PASSWORD={workday_password.strip()}\n"
                    )
                    env_path.write_text(new_env_content, encoding="utf-8")
                    os.environ["GEMINI_API_KEY"] = gemini_key.strip()
                    os.environ["REED_API_KEY"] = reed_key.strip()
                    os.environ["WORKDAY_EMAIL"] = workday_email.strip()
                    os.environ["WORKDAY_PASSWORD"] = workday_password.strip()
                    st.success("Saved credentials to .env!")

    with set_tab2:
        with st.container(border=True):
            st.subheader("Profile and CVs")
            if st.session_state.get("onboarding_success_msg"):
                st.success(st.session_state.pop("onboarding_success_msg"))

            uploaded_cv = st.file_uploader(
                "Upload your existing CV (PDF)",
                type=["pdf"],
                key="onboarding_cv_upload",
            )
            if st.button("Auto-Generate Profile & Master CVs", type="primary", use_container_width=True):
                if not uploaded_cv:
                    st.error("Please upload a PDF CV first.")
                else:
                    api_key = os.getenv("GEMINI_API_KEY", "").strip()
                    if not api_key or "your_google" in api_key:
                        st.error("Please enter and save a valid GEMINI_API_KEY in the API Keys tab first.")
                    else:
                        with st.spinner("Generating profile & Master CVs..."):
                            try:
                                from tailor import generate_profile_and_cvs
                                reader = PdfReader(io.BytesIO(uploaded_cv.read()))
                                raw_cv_text = "\n".join([page.extract_text() or "" for page in reader.pages])
                                data = generate_profile_and_cvs(raw_cv_text, api_key)
                                Path("profiles").mkdir(exist_ok=True)
                                if data.get("profile_json"):
                                    formatted_prof = json.dumps(data["profile_json"], indent=2, ensure_ascii=False)
                                    Path("profile.json").write_text(formatted_prof, encoding="utf-8")
                                    st.session_state["edit_prof_json"] = formatted_prof
                                if data.get("master_cv_senior"):
                                    Path("profiles/master_cv_senior.md").write_text(data["master_cv_senior"], encoding="utf-8")
                                    st.session_state["edit_sen_md"] = data["master_cv_senior"]
                                if data.get("master_cv_mid"):
                                    Path("profiles/master_cv_mid.md").write_text(data["master_cv_mid"], encoding="utf-8")
                                    st.session_state["edit_mid_md"] = data["master_cv_mid"]
                                st.session_state["onboarding_success_msg"] = "Generated profile.json and Master CVs!"
                                st.rerun()
                            except Exception as e:
                                st.error(f"Error: {e}")

            st.divider()
            ed_tab1, ed_tab2, ed_tab3 = st.tabs(["profile.json", "master_cv_senior.md", "master_cv_mid.md"])
            prof_path = Path("profile.json")
            sen_path = Path("profiles/master_cv_senior.md")
            mid_path = Path("profiles/master_cv_mid.md")

            with ed_tab1:
                st.caption("Fill in your personal details (or auto-generate from your PDF CV above) and review your UK eligibility & salary defaults, then click Save.")
                prof_txt = st.text_area(
                    "profile.json",
                    value=prof_path.read_text(encoding="utf-8") if prof_path.exists() else "{}",
                    height=260,
                    key="edit_prof_json",
                    label_visibility="collapsed",
                )
                if st.button("Save profile.json", key="save_prof_json"):
                    try:
                        json.loads(prof_txt)
                        prof_path.write_text(prof_txt, encoding="utf-8")
                        st.success("Saved profile.json")
                    except json.JSONDecodeError as je:
                        st.error(f"Invalid JSON: {je}")

            with ed_tab2:
                sen_txt = st.text_area(
                    "master_cv_senior.md",
                    value=sen_path.read_text(encoding="utf-8") if sen_path.exists() else "",
                    height=260,
                    key="edit_sen_md",
                    label_visibility="collapsed",
                )
                if st.button("Save Senior CV", key="save_sen_md"):
                    Path("profiles").mkdir(exist_ok=True)
                    sen_path.write_text(sen_txt, encoding="utf-8")
                    st.success("Saved master_cv_senior.md")

            with ed_tab3:
                mid_txt = st.text_area(
                    "master_cv_mid.md",
                    value=mid_path.read_text(encoding="utf-8") if mid_path.exists() else "",
                    height=260,
                    key="edit_mid_md",
                    label_visibility="collapsed",
                )
                if st.button("Save Mid CV", key="save_mid_md"):
                    Path("profiles").mkdir(exist_ok=True)
                    mid_path.write_text(mid_txt, encoding="utf-8")
                    st.success("Saved master_cv_mid.md")

    with set_tab3:
        with st.container(border=True):
            import yaml
            st.subheader("Search & Scoring")
            st.caption("Configure job search queries, target locations, excluded keywords, and scoring weights for Gate 1 discovery.")
            cfg_path = Path("config.yaml")
            cfg_data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
            disc_cfg = cfg_data.setdefault("discovery", {})
            filt_cfg = cfg_data.setdefault("filtering", {})

            q_col, l_col = st.columns(2)
            queries_txt = q_col.text_area(
                "Job Search Queries (one per line)",
                value="\n".join(disc_cfg.get("search_queries", [])),
                height=130,
                key="cfg_queries",
            )
            locs_txt = l_col.text_area(
                "Locations (one per line, e.g. London, UK)",
                value="\n".join(disc_cfg.get("locations", [])),
                height=90,
                key="cfg_locs",
            )
            radius_val = l_col.number_input(
                "Max Radius from Primary City (miles)",
                min_value=5.0,
                max_value=200.0,
                value=float(disc_cfg.get("max_radius_miles", 30.0)),
                step=5.0,
                key="cfg_radius",
            )

            src_cfg = disc_cfg.setdefault("sources", {})
            def _get_src(name: str, legacy: str, default_h: int) -> tuple[bool, int]:
                v = src_cfg.get(name, src_cfg.get(legacy, {}))
                if isinstance(v, dict):
                    return bool(v.get("enabled", True)), int(v.get("hours_old", default_h))
                return bool(v) if v is not None else True, default_h

            li_en_def, li_h_def = _get_src("linkedin_api", "linkedin_playwright", 24)
            reed_en_def, reed_h_def = _get_src("reed", "", 24)
            g_en_def, g_h_def = _get_src("google_playwright", "", 72)
            ats_en_def, ats_h_def = _get_src("direct_ats", "ats_direct", 72)

            h_c1, h_c2, h_c3, h_c4 = st.columns(4)
            li_en_val = h_c1.checkbox("Enable LinkedIn API", value=li_en_def, key="cfg_li_en")
            li_h_val = h_c1.number_input("LinkedIn Lookback (hrs)", min_value=1, max_value=720, value=li_h_def, step=24, key="cfg_li_h")

            reed_en_val = h_c2.checkbox("Enable Reed API", value=reed_en_def, key="cfg_reed_en")
            reed_h_val = h_c2.number_input("Reed Lookback (hrs)", min_value=1, max_value=720, value=reed_h_def, step=24, key="cfg_reed_h")

            g_en_val = h_c3.checkbox("Enable Google Jobs", value=g_en_def, key="cfg_g_en")
            g_h_val = h_c3.number_input("Google Jobs Lookback (hrs)", min_value=1, max_value=720, value=g_h_def, step=24, key="cfg_g_h")

            ats_en_val = h_c4.checkbox("Enable Direct ATS", value=ats_en_def, key="cfg_ats_en")
            ats_h_val = h_c4.number_input("Direct ATS Lookback (hrs)", min_value=1, max_value=720, value=ats_h_def, step=24, key="cfg_ats_h")

            ex_title_txt = st.text_area(
                "Excluded Title Keywords (comma-separated)",
                value=", ".join(filt_cfg.get("blocked_title_keywords", [])),
                height=85,
                key="cfg_ex_title",
            )
            ex_jd_txt = st.text_area(
                "Excluded JD Keywords (comma-separated)",
                value=", ".join(filt_cfg.get("blocked_jd_keywords", [])),
                height=75,
                key="cfg_ex_jd",
            )

            w_col1, w_col2 = st.columns(2)
            title_w_lines = [f"{k}: {v}" for k, v in cfg_data.get("title_weights", {}).items()]
            skill_w_lines = [f"{k}: {v}" for k, v in cfg_data.get("scoring_weights", {}).items()]

            title_w_txt = w_col1.text_area(
                "Title Weights (keyword: points)",
                value="\n".join(title_w_lines),
                height=160,
                key="cfg_title_w",
            )
            skill_w_txt = w_col2.text_area(
                "Skill & Keyword Weights (keyword: points)",
                value="\n".join(skill_w_lines),
                height=160,
                key="cfg_skill_w",
            )

            if st.button("Save Search & Scoring", type="primary", key="save_search_scoring"):
                try:
                    def _parse_weights(raw: str) -> dict:
                        out = {}
                        for line in raw.splitlines():
                            if ":" in line:
                                k, v = line.split(":", 1)
                                k_clean = k.strip().lower()
                                if k_clean:
                                    out[k_clean] = int(float(v.strip()))
                        return out

                    new_queries = [x.strip() for x in queries_txt.splitlines() if x.strip()]
                    new_locs = [x.strip() for x in locs_txt.splitlines() if x.strip()]
                    new_ex_title = [x.strip().lower() for x in ex_title_txt.split(",") if x.strip()]
                    new_ex_jd = [x.strip().lower() for x in ex_jd_txt.split(",") if x.strip()]

                    disc_cfg["search_queries"] = new_queries
                    disc_cfg["locations"] = new_locs
                    disc_cfg["max_radius_miles"] = float(radius_val)
                    disc_cfg.pop("hours_old", None)
                    def _set_src(name: str, legacy: str, en: bool, hrs: int):
                        src_cfg.pop(legacy, None)
                        src_cfg[name] = {"enabled": bool(en), "hours_old": int(hrs)}
                    _set_src("linkedin_api", "linkedin_playwright", li_en_val, li_h_val)
                    _set_src("reed", "", reed_en_val, reed_h_val)
                    _set_src("google_playwright", "", g_en_val, g_h_val)
                    _set_src("direct_ats", "ats_direct", ats_en_val, ats_h_val)
                    filt_cfg["blocked_title_keywords"] = new_ex_title
                    filt_cfg["blocked_jd_keywords"] = new_ex_jd
                    cfg_data["title_weights"] = _parse_weights(title_w_txt)
                    cfg_data["scoring_weights"] = _parse_weights(skill_w_txt)

                    primary_city = next((loc for loc in new_locs if "remote" not in loc.lower()), "")
                    geo_msg = ""
                    if primary_city:
                        try:
                            from geopy.geocoders import Nominatim
                            geo = Nominatim(user_agent="jobapply_ai_settings").geocode(primary_city, timeout=5)
                            if geo:
                                disc_cfg["center_coords"] = [round(geo.latitude, 4), round(geo.longitude, 4)]
                                geo_msg = f" (Center coordinates auto-set for {primary_city}: {disc_cfg['center_coords']})"
                        except Exception:
                            pass

                    cfg_path.write_text(yaml.safe_dump(cfg_data, sort_keys=False), encoding="utf-8")
                    st.success(f"Saved Search & Scoring settings!{geo_msg}")
                except Exception as se:
                    st.error(f"Could not save settings: {se}")
