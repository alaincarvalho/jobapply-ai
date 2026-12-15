DEFAULT_BANNED_AI_WORDS = ['delve', 'tapestry', 'testament', 'spearheaded', 'orchestrated', 'synergy', 'visionary', 'game-changer', 'cutting-edge', 'unparalleled', 'relentless', 'transformative', 'harnessing', 'spearhead', 'pioneered', 'state-of-the-art', 'best-in-class', 'proven track record', 'track record of success', 'strong communicator', 'team player', 'fast learner', 'self-starter', 'go-getter', 'holistic', 'innovative solutions', 'paradigm', 'ecosystem', 'detail-oriented', 'highly motivated', 'seamless', 'thrives in', 'excels at', 'adept at', 'well-versed in', 'i am confident', 'i believe', 'i am excited', 'plays a critical role', 'instrumental in', 'integral part of', 'this demonstrates', 'this reflects', 'mid-level', 'mid level']

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import time
import html
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml
from dotenv import load_dotenv
from google import genai
from google.genai import types
from playwright.sync_api import sync_playwright
from pydantic import BaseModel, Field

from db import get_job, get_jobs_by_status, init_db, update_job_fields

load_dotenv()

class ExperienceItem(BaseModel):
    role_title: str
    company: str
    dates_and_location: str
    bullets: List[str]

class TailoredBundle(BaseModel):
    ai_fit_score: int = Field(ge=1, le=10)
    fit_rationale: str
    extracted_company: str
    extracted_role_title: str
    headline: str
    summary: str
    skills: List[str]
    experience: List[ExperienceItem]
    education: List[str]
    cover_letter_paragraphs: List[str]

def load_config() -> Dict[str, Any]:
    with open("config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def load_profile() -> Dict[str, Any]:
    with open("profile.json", "r", encoding="utf-8") as f:
        return json.load(f)

def load_master_cv(level: str) -> str:
    path = Path("profiles") / ("master_cv_senior.md" if level == "senior" else "master_cv_mid.md")
    return path.read_text(encoding="utf-8")

def parse_master_facts(master_md: str) -> List[Tuple[str, str, str]]:
    """Extracts exact (role_title, company, dates_line) tuples from ### headings in Master CV."""
    facts: List[Tuple[str, str, str]] = []
    lines = [l.strip() for l in master_md.splitlines()]
    for i, line in enumerate(lines):
        if line.startswith("### ") and "|" in line:
            header = line[4:].strip()
            parts = [p.strip() for p in header.split("|", 1)]
            role_title, company = parts[0], parts[1]
            dates_line = ""
            if i + 1 < len(lines) and lines[i + 1].startswith("*"):
                dates_line = lines[i + 1].strip("*").strip()
            facts.append((role_title, company, dates_line))
    return facts


LLM_LEAK_PHRASES = [
    "i am sorry", "i apologize", "here is the corrected", "here is the revised",
    "here is the updated", "here is my", "below is the", "as requested",
    "note:", "disclaimer:", "important:", "i have rewritten", "i have updated",
    "per your feedback", "the following resume", "the following cover letter",
]

FABRICATION_WATCHLIST = {
    "c#", "c++", "golang", "rust", "ruby", "kotlin", "swift", "scala", "matlab",
    "spring", "django", "rails", "angular", "vue", "svelte",
    "pmp", "scrum master", "aws certified",
}

def sanitize_text(text: str) -> str:
    text = text.replace(" \u2014 ", ", ").replace("\u2014", ", ")
    text = text.replace("\u2013", "-")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    replacements = [
        (r"\butilizing\b", "using"),
        (r"\butilize\b", "use"),
        (r"\bFurthermore,\s*", "Also, "),
        (r"\bMoreover,\s*", "Also, "),
        (r"\bAdditionally,\s*", "Also, "),
        (r"\beager to\b", "looking forward to"),
        (r"\bcross-functional collaboration\b", "collaboration across teams"),
        (r"\brobust\b", "reliable"),
    ]
    for pat, rep in replacements:
        text = re.sub(pat, rep, text)
    return text.strip()

def sanitize_bundle(bundle: TailoredBundle) -> TailoredBundle:
    bundle.headline = sanitize_text(bundle.headline)
    bundle.headline = re.sub(r"\bmid[-\s]?level\b\s*[-:|]?\s*", "", bundle.headline, flags=re.IGNORECASE).strip()
    bundle.headline = re.sub(r"^mid\s+(?=(?:qa|test|software|automation)\b)", "", bundle.headline, flags=re.IGNORECASE).strip()
    bundle.summary = sanitize_text(bundle.summary)
    bundle.summary = re.sub(r"\bmid[-\s]?level\b\s*", "", bundle.summary, flags=re.IGNORECASE).strip()
    bundle.skills = [sanitize_text(s) for s in bundle.skills]
    for exp in bundle.experience:
        exp.role_title = sanitize_text(exp.role_title)
        exp.company = sanitize_text(exp.company)
        exp.dates_and_location = sanitize_text(exp.dates_and_location)
        exp.bullets = [sanitize_text(b) for b in exp.bullets]
    bundle.education = [sanitize_text(e) for e in bundle.education]
    bundle.cover_letter_paragraphs = [
        re.sub(r"\bmid[-\s]?level\b\s*", "", sanitize_text(p), flags=re.IGNORECASE).strip()
        for p in bundle.cover_letter_paragraphs
    ]
    return bundle

def validate_tailored_output(
    bundle: TailoredBundle, master_md: str, cfg: Dict[str, Any]
) -> Tuple[bool, str]:
    """Deterministic multi-layer validator: facts, dates, fabrication watchlist, LLM leaks, banned words, and CL rules."""
    issues: List[str] = []
    expected_facts = parse_master_facts(master_md)
    master_lower = master_md.lower()

    if len(bundle.experience) != len(expected_facts):
        issues.append(
            f"Experience count mismatch: expected {len(expected_facts)}, got {len(bundle.experience)}"
        )

    for idx, (exp_role, exp_comp, exp_dates) in enumerate(expected_facts):
        if idx >= len(bundle.experience):
            break
        got = bundle.experience[idx]
        if exp_comp.lower() not in got.company.lower():
            issues.append(f"Company altered at #{idx+1}: expected '{exp_comp}', got '{got.company}'")
        if exp_role.lower() not in got.role_title.lower():
            issues.append(f"Title altered at #{idx+1}: expected '{exp_role}', got '{got.role_title}'")
        exp_date_part = exp_dates.split("|")[0].strip().lower()
        if exp_date_part and exp_date_part not in got.dates_and_location.lower():
            issues.append(
                f"Dates altered at #{idx+1}: expected '{exp_date_part}', got '{got.dates_and_location}'"
            )

    cv_text = " ".join(
        [bundle.headline, bundle.summary]
        + bundle.skills
        + [b for e in bundle.experience for b in e.bullets]
    ).lower()
    cl_text = " ".join(bundle.cover_letter_paragraphs).lower()
    full_text = f"{cv_text} {cl_text}"

    # 1. Fabrication watchlist (flag tools/certs not present in Master CV)
    for fake in FABRICATION_WATCHLIST:
        if fake not in master_lower and re.search(rf"\b{re.escape(fake)}\b", full_text):
            issues.append(f"Fabricated skill/cert not in Master CV: '{fake}'")

    # 2. LLM self-talk leak detection
    found_leaks = [p for p in LLM_LEAK_PHRASES if p in full_text]
    if found_leaks:
        issues.append(f"LLM self-talk leak: '{found_leaks[0]}'")

    # 3. Banned AI filler words
    banned = cfg.get("validation", {}).get("banned_ai_words", DEFAULT_BANNED_AI_WORDS)
    found_banned = [w for w in banned if re.search(rf"\b{re.escape(w.lower())}\b", full_text)]
    if found_banned:
        issues.append(f"Banned words: {', '.join(found_banned[:6])}")

    # 4. Cover letter checks
    if bundle.cover_letter_paragraphs:
        first_para = bundle.cover_letter_paragraphs[0].strip().lower()
        if not first_para.startswith("dear"):
            issues.append("Cover letter must start with 'Dear Hiring Manager,'")
        cl_words = len(cl_text.split())
        if cl_words > 260:
            issues.append(f"Cover letter too long ({cl_words} words; max 260)")

    if issues:
        return False, "; ".join(issues)
    return True, "All facts, dates, fabrication, and vocabulary checks passed."

def sanitize_slug(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9]+", "_", name.strip()).strip("_")
    return clean or "Company"

def call_gemini_single(master_cv: str, jd_text: str, level: str, cfg: Dict[str, Any], extra_instructions: str = '') -> TailoredBundle:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or "your_google" in api_key:
        raise RuntimeError("GEMINI_API_KEY is missing in .env. Add your Google AI Studio key first.")

    client = genai.Client(api_key=api_key)
    banned_list = ", ".join(cfg.get("validation", {}).get("banned_ai_words", DEFAULT_BANNED_AI_WORDS))

    rev_block = f'--- USER REVISION / VALIDATION FIX INSTRUCTIONS (MUST FOLLOW) ---\n{extra_instructions}' if extra_instructions.strip() else ''

    prompt = f"""You are a senior UK Software QA technical recruiter tailoring a candidate's CV and Cover Letter to pass a 6-second recruiter scan and ATS screening.

SCORING & FIT CRITERIA (ai_fit_score 1-10):
- 9-10: Direct experience in nearly all required QA tools, languages, and domain responsibilities.
- 7-8: Strong match with core automation/testing skills; minor gaps easily bridged.
- 5-6: Moderate match; overlaps on general QA but misses key stack requirements.
- 1-4: Weak or unrelated role.

STRICT TAILORING & VOICE RULES:
1. ZERO FABRICATION: Keep exact company names, past job titles, employment date ranges, and locations identical to the Master CV. Never invent tools, frameworks, certifications, or metrics not in the Master CV.
2. DYNAMIC HEADLINE: Rewrite `headline` to match the target JD's exact role focus and top 2-3 matching technologies from the Master CV (do NOT copy the generic Master CV headline verbatim, and NEVER include 'Mid' or 'Mid-Level').
3. JD-TARGETED SUMMARY: Rewrite `summary` (2-3 crisp sentences) from scratch leading with the 1-2 skills that matter most for THIS JD. NEVER write 'mid-level' or 'mid level'.
4. CATEGORISED SINGLE-LINE SKILLS (4–5 LINES TOTAL): Format `skills` as 4 to 5 concise category strings in the exact format 'Category Name: skill1, skill2, skill3', ordering categories and skills so the JD's must-have tools appear first (using ONLY real skills from the Master CV).
5. KEEP ALL EXPERIENCE BULLETS (REORDER & REFRAME, NEVER DROP): Retain EVERY SINGLE bullet point from the Master CV under each role—do NOT omit, merge, or delete any bullet. Reorder bullets under each role so the most relevant achievements to this JD come first, and rephrase bullets using strong active verbs + what was built + quantified impact to mirror the JD's terminology.
6. ENGINEER VOICE & PUNCTUATION: Write like a real senior engineer—short, direct, concrete. No em dashes (use commas, periods, or hyphens). Use British English (organisation, prioritised, behaviour).
7. BANNED WORDS (USING ANY = VALIDATION FAILURE): Never use any of these words or phrases: {banned_list}.
8. COVER LETTER NAMING & LENGTH RULE: Write 3 concise paragraphs (under 220 words total) mapping the candidate's real achievements directly to the JD's key requirements, WITHOUT mentioning the target company, consultancy, recruitment agency, or client name anywhere in the CV or Cover Letter. Always open paragraph 1 with 'Dear Hiring Manager,' and refer to 'your team' or 'this role'.

--- MASTER CV ({level.upper()}) ---
{master_cv}

--- TARGET JOB DESCRIPTION ---
{jd_text[:9000]}

{rev_block}
"""

    primary = cfg["gemini"]["model"]
    fallback = cfg["gemini"].get("fallback_model", "gemini-2.5-flash")
    temp = cfg["gemini"].get("temperature", 0.2)
    models_to_try = [(primary, 2)] + ([(fallback, 1)] if fallback and fallback != primary else [])

    last_err = None
    for idx_m, (model_name, max_tries) in enumerate(models_to_try):
        if idx_m > 0:
            print(f"  [->] Switching to fallback model '{model_name}'...", flush=True)
        for attempt in range(1, max_tries + 1):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=TailoredBundle,
                        temperature=temp,
                    ),
                )
                return TailoredBundle.model_validate_json(resp.text)
            except Exception as e:
                last_err = e
                print(f"  [!] Gemini '{model_name}' attempt {attempt}/{max_tries} failed: {e}", flush=True)
                if attempt < max_tries:
                    time.sleep(1.5)
    raise RuntimeError(f"Gemini models ({', '.join(m for m, _ in models_to_try)}) temporarily unavailable ({last_err}). Please try again in a moment.")

def render_pdfs(bundle: TailoredBundle, profile: Dict[str, Any], level: str, job_id: int = 0) -> Tuple[str, str]:
    p = profile["personal"]
    def _clean_val(val: Any) -> str:
        s = str(val or "").strip()
        if not s or (s.startswith("<") and s.endswith(">")):
            return ""
        return re.sub(r"^<|>$", "", s).strip()

    city_val = _clean_val(p.get("city"))
    loc_str = f"{city_val}, UK" if city_val else ""
    raw_parts = [
        loc_str,
        _clean_val(p.get("phone")),
        _clean_val(p.get("email")),
        _clean_val(p.get("linkedin_url")),
        _clean_val(p.get("github_url")),
    ]
    contact_line = " | ".join(html.escape(x) for x in raw_parts if x)

    skill_rows = []
    for s in bundle.skills:
        if ":" in s:
            cat, items = s.split(":", 1)
            skill_rows.append(f'<p class="skill-row"><strong>{html.escape(cat.strip())}:</strong> {html.escape(items.strip())}</p>')
        else:
            skill_rows.append(f'<p class="skill-row">{html.escape(s.strip())}</p>')
    skills_html = "\n".join(skill_rows)
    edu_html = "\n".join(f"<li>{html.escape(e)}</li>" for e in bundle.education)

    exp_blocks = []
    for item in bundle.experience:
        bullets = "\n".join(f"<li>{html.escape(b)}</li>" for b in item.bullets)
        exp_blocks.append(
            f'<div class="role-header"><span>{html.escape(item.role_title)} | {html.escape(item.company)}</span></div>'
            f'<div class="role-meta">{html.escape(item.dates_and_location)}</div>'
            f"<ul>{bullets}</ul>"
        )

    cv_tpl = Path("templates/cv.html").read_text(encoding="utf-8")
    cv_html = (
        cv_tpl.replace("{{FULL_NAME}}", html.escape(p["full_name"]))
        .replace("{{HEADLINE}}", html.escape(bundle.headline))
        .replace("{{CONTACT_LINE}}", contact_line)
        .replace("{{SUMMARY}}", html.escape(bundle.summary))
        .replace("{{SKILLS_HTML}}", skills_html)
        .replace("{{EXPERIENCE_HTML}}", "\n".join(exp_blocks))
        .replace("{{EDUCATION_HTML}}", edu_html)
    )

    cl_tpl = Path("templates/cover_letter.html").read_text(encoding="utf-8")
    cl_paras = "\n".join(f"<p>{html.escape(para)}</p>" for para in bundle.cover_letter_paragraphs)
    date_str = datetime.now().strftime("%-d %B %Y")
    cl_html = (
        cl_tpl.replace("{{FULL_NAME}}", html.escape(p["full_name"]))
        .replace("{{CONTACT_LINE}}", contact_line)
        .replace("{{DATE_STR}}", date_str)
        .replace("{{COMPANY_NAME}}", html.escape(bundle.extracted_company))
        .replace("{{ROLE_TITLE}}", html.escape(bundle.extracted_role_title))
        .replace("{{BODY_PARAGRAPHS_HTML}}", cl_paras)
    )

    comp_slug = sanitize_slug(bundle.extracted_company)
    lvl_label = "Senior" if level == "senior" else "Mid"
    suffix = f"_{job_id}" if job_id else ""
    out_dir = Path("output") / f"{lvl_label}_{comp_slug}{suffix}"
    out_dir.mkdir(parents=True, exist_ok=True)

    name_slug = sanitize_slug(p["full_name"])
    cv_pdf = out_dir / f"{name_slug}_CV.pdf"
    cl_pdf = out_dir / f"{name_slug}_Cover_Letter.pdf"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(cv_html, wait_until="networkidle")
        page.pdf(path=str(cv_pdf), format="A4", print_background=True)
        page.set_content(cl_html, wait_until="networkidle")
        page.pdf(path=str(cl_pdf), format="A4", print_background=True)
        browser.close()

    return str(cv_pdf), str(cl_pdf)


def merge_company_name(orig: str, extracted: str) -> str:
    return (orig or extracted or "").strip()


def clean_company_name(company: str, jd_text: str = "") -> str:
    return re.sub(r"\s*\(Client:[^)]+\)", "", company, flags=re.IGNORECASE).strip()

def tailor_job(job_id: int, extra_instructions: str = '') -> bool:
    cfg = load_config()
    profile = load_profile()
    job = get_job(job_id)
    if not job:
        print(f"[!] Job ID {job_id} not found.")
        return False

    level = job["level"]
    print(f"[Tailor] Processing Job #{job_id}: {job['company']} — {job['title']} (level={level})...")
    master_cv = load_master_cv(level)
    attempt_notes = extra_instructions.strip()
    bundle = None
    passed = False
    notes = ""

    for attempt in range(1, 3):
        bundle = call_gemini_single(master_cv, job["jd_text"], level, cfg, extra_instructions=attempt_notes)
        if (job.get("title") or "").strip():
            bundle.extracted_role_title = job["title"].strip()
        bundle = sanitize_bundle(bundle)
        passed, notes = validate_tailored_output(bundle, master_cv, cfg)
        if passed:
            break
        print(f"  [!] Validation retry {attempt}/2 triggered: {notes}")
        attempt_notes = (
            f"{extra_instructions.strip()}\nAVOID THESE EXACT VALIDATION ERRORS FROM PREVIOUS ATTEMPT: {notes}"
        ).strip()
    cv_pdf, cl_pdf = render_pdfs(bundle, profile, level, job_id=job_id)

    update_job_fields(
        job_id,
        {
            "company": merge_company_name(clean_company_name(job["company"], job.get("jd_text", "")), bundle.extracted_company),
            "title": (job.get("title") or bundle.extracted_role_title).strip(),
            "ai_score": bundle.ai_fit_score,
            "ai_rationale": bundle.fit_rationale,
            "validator_passed": 1 if passed else 0,
            "validator_notes": notes,
            "cv_pdf_path": cv_pdf,
            "cl_pdf_path": cl_pdf,
            "tailored_json": bundle.model_dump_json(),
            "status": "READY_TO_APPLY",
        },
    )
    print(f"  -> AI Score: {bundle.ai_fit_score}/10 | Validator: {'PASS' if passed else 'WARN'} ({notes})")
    print(f"  -> PDFs: {cv_pdf}, {cl_pdf}")
    return True

def tailor_all_approved() -> Tuple[int, List[str]]:
    init_db()
    approved = get_jobs_by_status("APPROVED")
    if not approved:
        print("[Tailor] No APPROVED jobs found in jobs.db.")
        return 0, []
    count = 0
    failed: List[str] = []
    for j in approved:
        try:
            if tailor_job(j["id"]):
                count += 1
        except Exception as e:
            print(f"  [!] Failed tailoring Job #{j['id']} ({j['company']}): {e}")
            failed.append(f"#{j['id']} {j['company']}: {e}")
    return count, failed

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", type=int, help="Tailor a single job ID")
    args = parser.parse_args()
    init_db()
    if args.job_id:
        tailor_job(args.job_id)
    else:
        tailor_all_approved()


def generate_profile_and_cvs(raw_cv_text: str, api_key: str) -> dict:
    """Extract profile.json and generate faithful senior & mid Master CVs from raw PDF text."""
    import json, re, yaml
    from pathlib import Path
    from google import genai

    schema_str = Path("profile.example.json").read_text(encoding="utf-8") if Path("profile.example.json").exists() else "{}"
    cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")) if Path("config.yaml").exists() else {}
    g_cfg = (cfg or {}).get("gemini", {})
    primary_m = g_cfg.get("model", "gemini-3.5-flash-lite")
    fallback_m = g_cfg.get("fallback_model", "gemini-3.5-flash")

    prompt = (
        "You are an expert career assistant. Read this candidate's CV text and extract/generate:\n"
        "STRICT RULE: Never invent, fabricate, or inflate job titles, companies, employment dates, or metrics. Keep 100% of facts faithful to the uploaded CV.\n"
        "1. profile_json (JSON object matching this exact schema and preserving ALL keys. Populate empty \"\" personal/experience fields ONLY when explicitly stated in the CV; leave any field not found in the CV as \"\" and keep the standard UK defaults unchanged—NEVER output <> angle brackets anywhere: " + schema_str + ").\n"
        "2. master_cv_senior (Markdown text starting with # Full Name, **Headline**, contact info, ## Professional Summary, ## Core Skills, ## Experience with ### Role | Company and *MM/YYYY - MM/YYYY | Location* headers, and ## Education & Certifications. Keep exact titles from the CV—do NOT add Senior/Lead prefixes if the candidate is junior/mid).\n"
        "3. master_cv_mid (Hands-on individual-contributor variant using the exact same Markdown structure. If the candidate has Senior or Lead titles, you MUST: (a) remove \"Senior\" and \"Lead\" from the **Headline**, ## Professional Summary, and every ### Role | Company header—e.g. \"### Senior Test Engineer | Collibra\" becomes \"### Test Engineer | Collibra\"; and (b) reframe the summary and bullets around hands-on technical execution, automation, and delivery rather than management/strategy/mentoring so they do not appear overqualified—while keeping 100% of companies, dates, tools, and metrics faithful. If the candidate is already junior/mid, keep exact titles).\n\n"
        "Return STRICT JSON with keys: profile_json (object), master_cv_senior (string), master_cv_mid (string).\n\n"
        + raw_cv_text[:12000]
    )

    client = genai.Client(api_key=api_key)
    try:
        resp = client.models.generate_content(
            model=primary_m,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
    except Exception:
        resp = client.models.generate_content(
            model=fallback_m,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )

    data = json.loads(resp.text or "{}")
    if data.get("master_cv_mid"):
        mid_clean = data["master_cv_mid"]
        mid_clean = re.sub(r"(\*{2})\s*(?:Senior|Lead)\s+", r"\1", mid_clean)
        mid_clean = re.sub(r"(###\s+)(?:Senior|Lead)\s+", r"\1", mid_clean)
        data["master_cv_mid"] = mid_clean
    return data
