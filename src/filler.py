import re
import argparse
import json
import os
import sqlite3
import subprocess
import time
from typing import Any, Dict, List, Optional

import yaml
from dotenv import load_dotenv
from google import genai
from playwright.sync_api import Page, sync_playwright

load_dotenv()


def load_config() -> Dict[str, Any]:
    with open("config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_profile() -> Dict[str, Any]:
    with open("profile.json", "r", encoding="utf-8") as f:
        return json.load(f)


def get_job(job_id: int) -> Optional[Dict[str, Any]]:
    from pathlib import Path
    db_path = Path(__file__).parent.parent / "jobs.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def dismiss_cookie_banners(page: Page) -> None:
    for sel in [
        "#onetrust-accept-btn-handler",
        "button:has-text('Accept all cookies')",
        "button:has-text('Accept All Cookies')",
        "button:has-text('Accept all')",
        "button:has-text('Accept cookies')",
        "button:has-text('I agree')",
        "button:has-text('Reject all')",
    ]:
        try:
            btn = page.locator(sel).first
            if btn.count() > 0 and btn.is_visible():
                btn.click(timeout=1000)
                time.sleep(0.3)
                break
        except Exception:
            continue


def collect_dom_snapshot(page: Page) -> List[Dict[str, Any]]:
    """Collects visible form fields across main document, iframes, and open shadowRoots (never buttons/links)."""
    elements: List[Dict[str, Any]] = []
    next_id = 0
    for f_idx, frame in enumerate(page.frames):
        try:
            chunk = frame.evaluate(
                r"""(startId) => {
                    const allRoots = [document];
                    const walkRoots = (root) => {
                        root.querySelectorAll('*').forEach(el => {
                            if (el.shadowRoot) {
                                allRoots.push(el.shadowRoot);
                                walkRoots(el.shadowRoot);
                            }
                        });
                    };
                    walkRoots(document);

                    allRoots.forEach(r => r.querySelectorAll('[data-ai-id]').forEach(e => e.removeAttribute('data-ai-id')));

                    const isVis = (el) => {
                        const r = el.getBoundingClientRect();
                        const st = window.getComputedStyle(el);
                        return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
                    };

                    const getLabel = (el, root) => {
                        if (el.id) {
                            const l = (root.querySelector ? root.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null)
                                || document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                            if (l && l.innerText.trim()) return l.innerText.trim();
                        }
                        const aria = el.getAttribute('aria-label') || el.getAttribute('placeholder') || '';
                        if (aria.trim()) return aria.trim();
                        const wrap = el.closest('fieldset, [role="radiogroup"], .form-group, [class*="field"], [class*="question"], label');
                        if (wrap && wrap.innerText) {
                            const lines = wrap.innerText.split('\n').map(s => s.trim()).filter(Boolean);
                            if (lines.length) return lines.slice(0, 2).join(' | ');
                        }
                        return (el.name || el.id || '').trim();
                    };

                    const out = [];
                    let id = startId;
                    for (const root of allRoots) {
                        const nodes = Array.from(root.querySelectorAll(
                            'input, textarea, select, [role="combobox"], [role="radio"], [role="checkbox"], [aria-haspopup="listbox"], .select2-choice, [class*="select__control"]'
                        ));
                        for (const el of nodes) {
                            if (el.closest('#__ai_copilot_dock')) continue;
                            const tag = el.tagName.toLowerCase();
                            const type = (el.getAttribute('type') || '').toLowerCase();
                            if (type === 'hidden' || type === 'submit' || type === 'button') continue;
                            if (el.disabled || el.readOnly) continue;
                            if (type !== 'file' && !isVis(el)) continue;

                            const aiId = id++;
                            el.setAttribute('data-ai-id', String(aiId));
                            let val = '';
                            let options = [];
                            if (tag === 'select') {
                                val = el.options[el.selectedIndex] ? el.options[el.selectedIndex].text.trim() : '';
                                options = Array.from(el.options).map(o => o.text.trim()).filter(Boolean).slice(0, 40);
                            } else if (type === 'checkbox' || type === 'radio' || el.getAttribute('role') === 'radio' || el.getAttribute('role') === 'checkbox') {
                                val = (el.checked || el.getAttribute('aria-checked') === 'true') ? 'checked' : 'unchecked';
                            } else if (type === 'file') {
                                val = (el.files && el.files.length > 0) ? el.files[0].name : '';
                            } else if (tag === 'input' || tag === 'textarea') {
                                val = (el.value || '').trim();
                            } else {
                                val = (el.innerText || '').trim();
                            }

                            out.push({
                                id: aiId,
                                tag,
                                type: type || el.getAttribute('role') || tag,
                                label: getLabel(el, root).slice(0, 220),
                                value: val.slice(0, 120),
                                options,
                            });
                        }
                    }
                    return out;
                }""",
                next_id,
            )
            for item in chunk:
                item["_frame_idx"] = f_idx
                elements.append(item)
            if chunk:
                next_id = max(x["id"] for x in chunk) + 1
        except Exception as e:
            if f_idx == 0:
                print(f"  [!] Frame 0 snapshot warning: {e}", flush=True)
    return elements


def locate_by_ai_id(page: Page, ai_id: int, frame_idx: int):
    frames = page.frames
    ordered = [frames[frame_idx]] + [f for i, f in enumerate(frames) if i != frame_idx] if 0 <= frame_idx < len(frames) else frames
    for fr in ordered:
        try:
            loc = fr.locator(f"[data-ai-id='{ai_id}']").first
            if loc.count() > 0:
                return loc
        except Exception:
            continue
    return None


def execute_field_actions(page: Page, actions: List[Dict[str, Any]], id_to_frame: Dict[int, int], cv_path: str = '', cl_path: str = '') -> int:
    """Fills fields strictly on the current page with bounded 1.5s timeouts. Never clicks navigation/submit buttons."""
    filled_count = 0
    for act in actions:
        kind = str(act.get("action") or "").lower()
        if kind not in ("fill", "select", "check", "upload_cv", "upload_cl"):
            continue
        ai_id = act.get("id")
        val = str(act.get("value") or "").strip()
        if ai_id is None or (kind not in ('upload_cv', 'upload_cl') and not val):
            continue
        ai_id = int(ai_id)
        loc = locate_by_ai_id(page, ai_id, id_to_frame.get(ai_id, 0))
        if not loc:
            continue

        try:
            if kind == "fill":
                loc.fill(val, timeout=1500)
                filled_count += 1
                print(f"  [+] Filled #{ai_id} -> '{val[:60]}'", flush=True)

            elif kind == "select":
                tag = loc.evaluate("el => el.tagName.toLowerCase()")
                if tag == "select":
                    try:
                        loc.select_option(label=val, timeout=1500)
                    except Exception:
                        # Fuzzy partial match on native <select> option text
                        matched = loc.evaluate(
                            """(el, target) => {
                                const t = target.toLowerCase();
                                const opt = Array.from(el.options).find(o => o.text.trim().toLowerCase().includes(t));
                                if (opt) { el.value = opt.value; el.dispatchEvent(new Event('change', {bubbles: true})); return true; }
                                return false;
                            }""",
                            val,
                        )
                        if not matched:
                            continue
                else:
                    loc.click(timeout=1200)
                    time.sleep(0.35)
                    opt = page.locator(
                        f"[role='option']:has-text('{val}'):visible, "
                        f"li.select2-results__option:has-text('{val}'):visible, "
                        f"[role='listbox'] li:has-text('{val}'):visible, "
                        f"[role='listbox'] div:has-text('{val}'):visible"
                    ).first
                    if opt.count() > 0:
                        opt.click(timeout=1200)
                    else:
                        page.keyboard.press("Escape")
                        continue
                filled_count += 1
                print(f"  [+] Selected #{ai_id} -> '{val[:60]}'", flush=True)

            elif kind == "upload_cv" and cv_path and os.path.exists(cv_path):
                loc.set_input_files(cv_path, timeout=1500)
                filled_count += 1
                print(f"  [+] Attached CV PDF on #{ai_id}", flush=True)

            elif kind == "upload_cl" and cl_path and os.path.exists(cl_path):
                loc.set_input_files(cl_path, timeout=1500)
                filled_count += 1
                print(f"  [+] Attached Cover Letter PDF on #{ai_id}", flush=True)

            elif kind == "check":
                if val.lower() in ("true", "yes", "check", "checked", "1"):
                    try:
                        if not loc.is_checked(timeout=800):
                            loc.check(timeout=1200)
                            filled_count += 1
                            print(f"  [+] Checked #{ai_id}", flush=True)
                    except Exception:
                        loc.click(timeout=1200)
                        filled_count += 1
                        print(f"  [+] Toggled #{ai_id}", flush=True)
        except Exception as e:
            print(f"  [!] Skipped #{ai_id} ({kind}) after timeout/error: {str(e).splitlines()[0]}", flush=True)
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
    return filled_count


def fill_current_page(
    page: Page,
    client: genai.Client,
    model_name: str,
    profile: Dict[str, Any],
    job: Dict[str, Any],
    ats_email: str,
    ats_password: str,
) -> int:
    dismiss_cookie_banners(page)
    snapshot = collect_dom_snapshot(page)
    if not snapshot:
        print("  [Co-Pilot] No visible form fields detected on this page.", flush=True)
        return 0

    id_to_frame = {el["id"]: el["_frame_idx"] for el in snapshot}
    clean_elements = [{k: v for k, v in el.items() if k != "_frame_idx"} for el in snapshot]
    print(f"\n[Co-Pilot] Scanning {len(clean_elements)} form controls on {page.url}...", flush=True)

    _tailored = {}
    try:
        _tailored = json.loads(job.get("tailored_json") or "{}")
    except Exception:
        pass
    _lvl = (job.get("level") or "senior").upper()
    _tailored_summary = _tailored.get("summary") or ""
    _tailored_cl = "\n\n".join(_tailored.get("cover_letter_paragraphs") or [])

    prompt = (
        "You are a precision job-application form-filling assistant. Populate ONLY the empty form controls on the current page.\n"
        f"Candidate Profile: {json.dumps(profile)}\n"
        f"Portal Credentials (only if Login/Register inputs exist): email='{ats_email}', password='{ats_password}'\n"
        f"Target Role: {job['title']} at {job['company']} | Target Level: {_lvl}\n"
        f"Tailored CV Summary (USE THIS EXACT SUMMARY FOR ANY 'Summary' / 'Bio' / 'About You' FIELD): {_tailored_summary}\n"
        f"Tailored Cover Letter (USE THIS FOR ANY 'Cover Letter' / 'Additional Information' TEXTAREA): {_tailored_cl}\n\n"
        "STRICT RULES:\n"
        "1. NEVER output button clicks, navigation actions, or submit actions. Use ONLY: fill, select, check, upload_cv, upload_cl.\n"
        "2. Do NOT overwrite fields that already have a valid non-empty value. If Target Level is 'MID', NEVER describe the candidate as 'Senior' or mention '16 years'—use the Tailored CV Summary verbatim.\n"
        "3. For EDI / Diversity questions (gender, ethnicity, sexuality, disability, religion, veteran), choose 'Prefer not to say' (or 'No' for disability/veteran).\n"
        "4. Right to Work in UK -> 'Yes'; Visa Sponsorship required -> 'No'; Consent/Privacy agreement -> 'Yes' / checked; Country/Phone Code -> '+44' or 'United Kingdom'.\n"
        "5. Attach CV (upload_cv) and Cover Letter (upload_cl) to matching <input type=\"file\"> controls if empty.\n"
        "6. Return ONLY a JSON array: [{\"action\": \"fill|select|check|upload_cv|upload_cl\", \"id\": <element_id>, \"value\": \"<value>\"}].\n\n"
        f"Visible Form Controls:\n{json.dumps(clean_elements)}"
    )

    try:
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        actions = json.loads(resp.text or "[]")
    except Exception as e:
        print(f"  [!] Gemini error: {e}", flush=True)
        return 0

    return execute_field_actions(page, actions, id_to_frame, job.get('cv_pdf_path') or '', job.get('cl_pdf_path') or '')


def answer_application_question(
    client: genai.Client,
    model_name: str,
    profile: Dict[str, Any],
    job: Dict[str, Any],
    question: str,
) -> str:
    tailored_raw = job.get("tailored_json") or "{}"
    jd_text = (job.get("jd_text") or "")[:6000]
    prompt = (
        "You are helping a UK Software QA Automation candidate answer a job application question concisely and persuasively.\n"
        "RULES:\n"
        "- Use British English.\n"
        "- Ground every claim strictly in the candidate's Profile and Tailored CV data below—never invent employers, dates, or fake metrics.\n"
        "- Do NOT mention recruitment agencies or third-party clients.\n"
        "- Keep the response natural, direct, and ready to paste (80–160 words unless a shorter answer like salary/notice period is asked).\n\n"
        f"Target Role: {job.get('title')} at {job.get('company')}\n"
        f"Candidate Profile: {json.dumps(profile)}\n"
        f"Tailored CV & Cover Letter Context: {tailored_raw[:5000]}\n"
        f"Job Description:\n{jd_text}\n\n"
        f"Application Question: {question}\n"
    )
    try:
        resp = client.models.generate_content(model=model_name, contents=prompt)
        return (resp.text or "").strip()
    except Exception as e:
        return f"Error generating answer: {e}"


DOCK_JS = r"""() => {
    if (document.getElementById('__ai_copilot_dock') || !document.documentElement) return;

    const dock = document.createElement('div');
    dock.id = '__ai_copilot_dock';
    Object.assign(dock.style, {
        position: 'fixed', bottom: '16px', right: '16px', zIndex: '2147483647',
        backgroundColor: '#0f172a', color: '#f8fafc', fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
        fontSize: '13px', borderRadius: '10px', padding: '10px 14px',
        boxShadow: '0 8px 24px rgba(0,0,0,0.4)', border: '1px solid #334155',
        display: 'flex', flexDirection: 'column', gap: '8px', maxWidth: '380px'
    });

    const topRow = document.createElement('div');
    Object.assign(topRow.style, { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' });

    const statusSpan = document.createElement('span');
    statusSpan.id = '__ai_dock_status';
    statusSpan.textContent = 'Co-Pilot Ready';
    Object.assign(statusSpan.style, { fontWeight: '600', color: '#93c5fd', marginRight: '4px' });

    const fillBtn = document.createElement('button');
    fillBtn.id = '__ai_fill_btn';
    fillBtn.textContent = '▶ Auto-Fill';
    Object.assign(fillBtn.style, {
        backgroundColor: '#16a34a', color: '#ffffff', border: 'none', borderRadius: '6px',
        padding: '6px 11px', fontWeight: '700', cursor: 'pointer'
    });
    fillBtn.onclick = () => {
        window.__aiTriggerFill = true;
        statusSpan.textContent = '⏳ Scanning & filling...';
        fillBtn.disabled = true;
        fillBtn.style.opacity = '0.65';
    };

    const askToggleBtn = document.createElement('button');
    askToggleBtn.textContent = '💬 Ask Question';
    Object.assign(askToggleBtn.style, {
        backgroundColor: '#2563eb', color: '#ffffff', border: 'none', borderRadius: '6px',
        padding: '6px 11px', fontWeight: '700', cursor: 'pointer'
    });

    const qaBox = document.createElement('div');
    Object.assign(qaBox.style, {
        display: 'none', flexDirection: 'column', gap: '6px',
        borderTop: '1px solid #334155', paddingTop: '8px'
    });

    askToggleBtn.onclick = () => {
        qaBox.style.display = qaBox.style.display === 'none' ? 'flex' : 'none';
    };

    const qInput = document.createElement('textarea');
    qInput.placeholder = 'Paste question (e.g., Why do you want to work here?)...';
    qInput.rows = 2;
    Object.assign(qInput.style, {
        width: '100%', boxSizing: 'border-box', borderRadius: '6px', border: '1px solid #475569',
        backgroundColor: '#1e293b', color: '#f8fafc', padding: '6px 8px', fontSize: '12px', resize: 'vertical'
    });

    const qActionRow = document.createElement('div');
    Object.assign(qActionRow.style, { display: 'flex', gap: '6px', alignItems: 'center' });

    const sendQBtn = document.createElement('button');
    sendQBtn.textContent = 'Generate Answer';
    Object.assign(sendQBtn.style, {
        backgroundColor: '#3b82f6', color: '#fff', border: 'none', borderRadius: '5px',
        padding: '5px 10px', fontWeight: '600', cursor: 'pointer', fontSize: '12px'
    });

    const copyBtn = document.createElement('button');
    copyBtn.textContent = '📋 Copy';
    copyBtn.style.display = 'none';
    Object.assign(copyBtn.style, {
        backgroundColor: '#334155', color: '#f8fafc', border: '1px solid #475569', borderRadius: '5px',
        padding: '5px 9px', fontWeight: '600', cursor: 'pointer', fontSize: '12px'
    });

    const ansBox = document.createElement('div');
    Object.assign(ansBox.style, {
        display: 'none', backgroundColor: '#1e293b', color: '#e2e8f0', padding: '8px',
        borderRadius: '6px', fontSize: '12px', lineHeight: '1.45', maxHeight: '180px',
        overflowY: 'auto', whiteSpace: 'pre-wrap', border: '1px solid #334155'
    });

    sendQBtn.onclick = async () => {
        const q = (qInput.value || '').trim();
        if (!q || !window.__askCopilot) return;
        sendQBtn.disabled = true;
        sendQBtn.textContent = 'Thinking...';
        ansBox.style.display = 'block';
        ansBox.textContent = 'Generating tailored answer from JD & CV...';
        copyBtn.style.display = 'none';
        try {
            const reply = await window.__askCopilot(q);
            ansBox.textContent = reply;
            copyBtn.style.display = 'inline-block';
        } catch (err) {
            ansBox.textContent = 'Error: ' + err;
        } finally {
            sendQBtn.disabled = false;
            sendQBtn.textContent = 'Generate Answer';
        }
    };

    copyBtn.onclick = () => {
        navigator.clipboard.writeText(ansBox.textContent || '');
        copyBtn.textContent = '✅ Copied';
        setTimeout(() => { copyBtn.textContent = '📋 Copy'; }, 1500);
    };

    qActionRow.appendChild(sendQBtn);
    qActionRow.appendChild(copyBtn);
    qaBox.appendChild(qInput);
    qaBox.appendChild(qActionRow);
    qaBox.appendChild(ansBox);

    topRow.appendChild(statusSpan);
    topRow.appendChild(fillBtn);
    topRow.appendChild(askToggleBtn);
    dock.appendChild(topRow);
    dock.appendChild(qaBox);
    document.documentElement.appendChild(dock);
}"""


def run_filler(job_id: int) -> None:
    cfg = load_config()
    profile = load_profile()
    job = get_job(job_id)
    if not job:
        raise RuntimeError(f"Job #{job_id} not found in jobs.db")

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or "your_google" in api_key:
        raise RuntimeError("GEMINI_API_KEY is missing in .env")

    client = genai.Client(api_key=api_key)
    model_name = cfg["gemini"]["model"]
    user_data_dir = os.path.abspath("chrome_profile")
    ats_email = os.getenv("WORKDAY_EMAIL", "").strip()
    ats_password = os.getenv("WORKDAY_PASSWORD", "").strip()

    print(f"[Co-Pilot] Opening Chrome for Job #{job_id}: {job['company']} — {job['title']} ({job['level'].upper()})", flush=True)

    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            channel="chrome",
            headless=False,
            ignore_default_args=["--enable-automation", "--no-sandbox"],
            args=[],
            viewport={"width": 1320, "height": 920},
        )
        context.expose_function(
            "__askCopilot",
            lambda q: answer_application_question(client, model_name, profile, job, q),
        )

        page = context.pages[0] if context.pages else context.new_page()
        def _attach_dl_handler(pg):
            pg.on(
                "download",
                lambda dl: dl.save_as(os.path.join(os.path.expanduser("~/Downloads"), dl.suggested_filename)),
            )

        _attach_dl_handler(page)
        context.on("page", _attach_dl_handler)
        target_url = job["url"]
        m_li_url = re.search(r"linkedin\.com/jobs/view/(?:[^/?]+-)?(\d+)", target_url)
        if m_li_url:
            target_url = "https://www." + "linkedin.com" + f"/jobs/view/{m_li_url.group(1)}/"
        page.goto(target_url, wait_until="domcontentloaded", timeout=30000)

        while len(context.pages) > 0:
            page = context.pages[-1]
            try:
                if page.is_closed():
                    time.sleep(0.4)
                    continue
                page.evaluate(DOCK_JS)
                triggered = page.evaluate(
                    """() => {
                        if (window.__aiTriggerFill) {
                            window.__aiTriggerFill = false;
                            return true;
                        }
                        return false;
                    }"""
                )
                if triggered:
                    count = fill_current_page(page, client, model_name, profile, job, ats_email, ats_password)
                    try:
                        subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"])
                    except Exception:
                        pass
                    page.evaluate(
                        """(cnt) => {
                            const st = document.getElementById('__ai_dock_status');
                            const btn = document.getElementById('__ai_fill_btn');
                            if (st) st.textContent = `✅ Filled ${cnt} field(s)`;
                            if (btn) { btn.disabled = false; btn.style.opacity = '1'; }
                        }""",
                        count,
                    )
                page.wait_for_timeout(450)
            except Exception:
                time.sleep(0.45)

        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", type=int, required=True)
    args = parser.parse_args()
    run_filler(args.job_id)
