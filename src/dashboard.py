import sys
from pathlib import Path
_SRC_DIR = str(Path(__file__).resolve().parent)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
import os
import re
import json
import subprocess
import sys
from pathlib import Path

import streamlit as st

from db import get_jobs_by_status, get_status_counts, init_db, update_job_fields
from discover import run_discovery
from tailor import tailor_all_approved, tailor_job

st.set_page_config(page_title="UK QA Auto-Apply Pipeline", layout="wide")
counts = get_status_counts()

init_db()

tab1, tab2, tab3, tab4 = st.tabs([
    f"Gate 1: Triage & Level ({counts['NEW']})",
    f"Gate 2: Tailor & Validate ({counts['APPROVED']})",
    f"Gate 3: Auto-Fill & Apply ({counts['READY_TO_APPLY']})",
    f"History ({counts['APPLIED']} Applied / {counts['SKIPPED']} Skipped)",
])

# ==================== GATE 1 ====================
def fetch_full_jd_for_url(url: str, existing_jd: str = "") -> str:
    import re, requests
    from bs4 import BeautifulSoup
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
    from discover import extract_jd_3_tier
    return extract_jd_3_tier(url, existing_jd)

with tab1:
    with st.expander("Add Job Link Manually (Scan & Score URL)", expanded=False):
        m_col1, m_col2 = st.columns([5, 1.5])
        manual_url = m_col1.text_input(
            "Paste Job URL (Greenhouse, Lever, Ashby, Workday, Reed, Company Careers, etc.)",
            placeholder="https://...",
            key="manual_jd_url",
            label_visibility="collapsed",
        )
        if m_col2.button("Scan & Add", type="primary", key="manual_jd_btn"):
            url_clean = manual_url.strip()
            if not url_clean.startswith("http"):
                st.error("Please enter a valid http/https job URL.")
            else:
                with st.spinner("Extracting JD (3-tier) & scoring..."):
                    import re, requests
                    from bs4 import BeautifulSoup
                    from discover import load_config, detect_ats_type, detect_level, make_dedup_hash, extract_jd_3_tier, score_jd
                    from db import insert_job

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
                    import json as _json, os as _os
                    from google import genai as _genai
                    final_title, final_company, final_loc, final_sal = guess_title, guess_company, "UK", ""
                    if jd_text.strip():
                        try:
                            _client = _genai.Client(api_key=_os.getenv("GEMINI_API_KEY"))
                            _resp = _client.models.generate_content(
                                model=cfg.get("llm", {}).get("model", "gemini-3.5-flash-lite"),
                                contents=(
                                    "Extract the exact job title, hiring company name, UK location, and salary from this job description. "
                                    "Return ONLY JSON: {\"title\": \"...\", \"company\": \"...\", \"location\": \"...\", \"salary\": \"...\"}.\n\n"
                                    + jd_text[:5000]
                                ),
                                config={"response_mime_type": "application/json"},
                            )
                            _meta = _json.loads(_resp.text or "{}")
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
                        "local_score": max(fit_score, 95), "ai_score": max(fit_score, 95),
                        "ai_rationale": f"Manually added URL (3-tier JD extracted, keyword score {fit_score}).",
                        "status": "NEW",
                    })
                if inserted:
                    st.success(f"Added {final_title} at {final_company} ({level.upper()}) to Gate 1!")
                    st.rerun()
                else:
                    import sqlite3
                    from pathlib import Path
                    db_path = Path(__file__).parent.parent / "jobs.db"
                    conn = sqlite3.connect(db_path)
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

    if st.button("Run Job Discovery", type="primary"):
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

    new_jobs = get_jobs_by_status("NEW")
    if not new_jobs:
        st.info("No NEW jobs awaiting triage. Click 'Run Job Discovery' above.")
    else:
        min_sc = st.slider("Filter by Minimum Local Score", 0, 150, 35, key="gate1_min_score")
        fixed_sources = ["manual", "google_jobs", "linkedin", "reed", "greenhouse_direct", "lever_direct", "ashby_direct"]
        chosen_sources = st.multiselect("Filter by Source", fixed_sources, default=fixed_sources, key="gate1_sources")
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
                col_chk, col_info, col_lvl, col_act = st.columns([0.5, 4.5, 1.5, 1.5])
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
                        "  \nAlso found on: " + " | ".join(f"[{a.get('source', 'link')}]({a.get('url', '')})" for a in _alts if a.get("url"))
                        if _alts else ""
                    )
                    st.markdown(f"**#{job['id']}** | **{job['title']}** — {job['company']}  \n"
                                f"Score: `{job['local_score']}` | Source: `{job['source']}` | ATS: `{job['ats_type']}` | "
                                f"Loc: {job['location']} | [Open JD]({job['url']}){_alt_str}")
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
                    if b1.button("Approve", key=f"app_{job['id']}"):
                        fields = {"status": "APPROVED"}
                        if len((job.get("jd_text") or "").strip()) < 250:
                            with st.spinner("Fetching full JD..."):
                                fetched_jd = fetch_full_jd_for_url(job["url"], job.get("jd_text") or "")
                                if fetched_jd:
                                    fields["jd_text"] = fetched_jd
                        update_job_fields(job["id"], fields)
                        st.rerun()
                    if b2.button("Reject", key=f"skp_{job['id']}"):
                        update_job_fields(job["id"], {"status": "SKIPPED"})
                        st.rerun()



        if selected_ids:
            with batch_placeholder.container():
                ba1, ba2, _ = st.columns([1.5, 1.5, 4])
                if ba1.button(f"Batch Approve ({len(selected_ids)})", type="primary"):
                    job_map = {j["id"]: j for j in filtered}
                    with st.spinner(f"Fetching JDs & approving {len(selected_ids)} job(s)..."):
                        for jid in selected_ids:
                            fields = {"status": "APPROVED"}
                            j_obj = job_map.get(jid, {})
                            if len((j_obj.get("jd_text") or "").strip()) < 250 and j_obj.get("url"):
                                fetched_jd = fetch_full_jd_for_url(j_obj["url"], j_obj.get("jd_text") or "")
                                if fetched_jd:
                                    fields["jd_text"] = fetched_jd
                            update_job_fields(jid, fields)
                    st.rerun()
                if ba2.button(f"Batch Reject ({len(selected_ids)})"):
                    for jid in selected_ids:
                        update_job_fields(jid, {"status": "SKIPPED"})
                    st.rerun()


# ==================== GATE 2 ====================
with tab2:
    approved_jobs = get_jobs_by_status("APPROVED")
    if st.button("Tailor All Approved Jobs (Gemini Single-Call)", type="primary", disabled=not approved_jobs):
        with st.spinner("Tailoring CVs & Cover Letters via Gemini..."):
            done_cnt = tailor_all_approved()
        st.success(f"Tailored {done_cnt} job(s).")
        st.rerun()

    if not approved_jobs:
        st.info("No APPROVED jobs waiting for tailoring.")
    else:
        for job in approved_jobs:
            with st.container(border=True):
                c_left, c_mid, c_right, c_rej = st.columns([4.5, 1.5, 1.5, 1.2])
                company_clean = re.sub(r'\s*\(Client:[^)]+\)', '', job['company'])
                c_left.markdown(f"**#{job['id']}** | **{job['title']}** — {company_clean} | Level: `{job['level'].upper()}` | [JD]({job['url']})")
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
                if c_right.button("Tailor Now", key=f"tlr_{job['id']}"):
                    with st.spinner(f"Tailoring {job['company']}..."):
                        tailor_job(job["id"])
                    st.rerun()
                if c_rej.button("Reject", key=f"g2_rej_{job['id']}"):
                    update_job_fields(job["id"], {"status": "SKIPPED"})
                    st.rerun()
                jd_len = len((job.get("jd_text") or "").strip())
                with st.expander(f"View / Edit JD ({jd_len} chars)", expanded=(jd_len < 250)):
                    edited_jd = st.text_area(
                        "Job Description Text",
                        value=job.get("jd_text") or "",
                        height=220,
                        key=f"g2_jd_{job['id']}",
                        label_visibility="collapsed",
                    )
                    jb1, jb2, _ = st.columns([1.5, 1.8, 5])
                    if jb1.button("Save JD", key=f"save_jd_{job['id']}"):
                        update_job_fields(job["id"], {"jd_text": edited_jd.strip()})
                        st.success("Saved updated JD!")
                        st.rerun()
                    if jb2.button("Re-Fetch JD", key=f"refetch_jd_{job['id']}"):
                        with st.spinner("Fetching JD from URL..."):
                            fresh_jd = fetch_full_jd_for_url(job["url"], job.get("jd_text") or "")
                        if fresh_jd:
                            update_job_fields(job["id"], {"jd_text": fresh_jd})
                            st.success(f"Fetched {len(fresh_jd)} chars!")
                            st.rerun()
                        else:
                            st.warning("Could not extract JD automatically — paste it above and click Save JD.")

# ==================== GATE 3 ====================
with tab3:
    if st.session_state.get("last_regen_msg"):
        st.success(st.session_state.pop("last_regen_msg"))
    ready_jobs = get_jobs_by_status("READY_TO_APPLY")
    if not ready_jobs:
        st.info("No READY_TO_APPLY jobs yet.")
    else:
        for job in ready_jobs:
            with st.container(border=True):
                c1, c2 = st.columns([4.5, 3.5])
                val_badge = "PASS" if job["validator_passed"] else "WARN"
                c1.markdown(
                    f"**#{job['id']}** | **{job['title']}** — **{job['company']}** (`{job['level'].upper()}`) | "
                    f"Loc: {job.get('location') or 'UK'} | ATS: `{job['ats_type']}` | [Open JD]({job['url']})  \n"
                    f"AI Fit: **{job['ai_score']}/10** | Validator: **{val_badge}** — _{job['validator_notes']}_  \n"
                    f"Rationale: {job['ai_rationale']}"
                )
                with c2:
                    edited_url = st.text_input(
                        "Application URL",
                        value=job["url"],
                        key=f"url_{job['id']}",
                        label_visibility="collapsed",
                    )
                    if edited_url.strip() and edited_url.strip() != job["url"]:
                        update_job_fields(job["id"], {"url": edited_url.strip()})
                        st.rerun()
                    p1, p2, p_dir, p3, p4, p5 = st.columns([1, 1, 1, 1.2, 1.3, 1])
                    if p1.button("Open CV", key=f"cv_{job['id']}") and job.get("cv_pdf_path"):
                        subprocess.Popen(["open", job["cv_pdf_path"]])
                    if p2.button("Open CL", key=f"cl_{job['id']}") and job.get("cl_pdf_path"):
                        subprocess.Popen(["open", job["cl_pdf_path"]])
                    if p_dir.button("Folder", key=f"dir_{job['id']}") and job.get("cv_pdf_path"):
                        subprocess.Popen(["open", str(Path(job["cv_pdf_path"]).parent)])
                    if p3.button("Auto-Fill", type="primary", key=f"fill_{job['id']}"):
                        subprocess.Popen([sys.executable, "src/filler.py", "--job-id", str(job["id"])])
                        st.toast(f"Launched Playwright filler for {job['company']} in Terminal/Chrome.")
                    if p4.button("Mark Applied", key=f"done_{job['id']}"):
                        update_job_fields(job["id"], {"status": "APPLIED"})
                        st.rerun()
                    if p5.button("Reject", key=f"g3_rej_{job['id']}"):
                        update_job_fields(job["id"], {"status": "SKIPPED"})
                        st.rerun()
                with st.expander("Regenerate CV & Cover Letter (with optional prompt)"):
                    custom_prompt = st.text_input(
                        "Optional revision instructions (e.g., 'Emphasise SQL & API testing more' or 'Shorten summary')",
                        key=f"regen_txt_{job['id']}",
                    )
                    if st.button("Regenerate PDFs", key=f"regen_btn_{job['id']}"):
                        with st.spinner(f"Regenerating {job['company']} PDFs..."):
                            tailor_job(job["id"], extra_instructions=custom_prompt)
                        st.session_state["last_regen_msg"] = f"Regenerated PDFs for {job['company']} ({job['title']})!"
                        st.rerun()


# ==================== HISTORY ====================
with tab4:
    for st_name in ["APPLIED", "SKIPPED"]:
        st.subheader(st_name)
        rows = get_jobs_by_status(st_name)
        for r in rows:
            st.write(f"- **#{r['id']}** {r['title']} @ {r['company']} (`{r['level']}`) — AI Fit: {r['ai_score'] or '-'}/10")
