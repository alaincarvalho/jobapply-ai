import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import random
import hashlib
import json
import os
import re
import time
from typing import Any, Dict, List
from urllib.parse import quote_plus, unquote, urlparse

import requests
import yaml
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from jobspy import scrape_jobs

from db import init_db, insert_job

load_dotenv()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}


def load_config() -> Dict[str, Any]:
    with open("config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def detect_ats_type(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if "myworkdayjobs.com" in host:
        return "workday"
    if "greenhouse.io" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq.com" in host:
        return "ashby"
    if "reed.co.uk" in host:
        return "reed"
    if "linkedin.com" in host:
        return "linkedin"
    return "external"


GENERIC_COMPANIES = {"unknown", "confidential", "directemployer", "recruitment", "agency", "hiringcompany", "company", "na", "none", ""}

def make_dedup_hash(company: str, title: str, url: str = "") -> str:
    norm_u = (url or "").strip().rstrip("/").lower()
    if norm_u:
        return hashlib.sha256(f"url::{norm_u}".encode("utf-8")).hexdigest()[:24]
    norm_c = re.sub(r"[^a-z0-9]", "", (company or "").lower())
    norm_t = re.sub(r"[^a-z0-9]", "", (title or "").lower())
    return hashlib.sha256(f"{norm_c}::{norm_t}".encode("utf-8")).hexdigest()[:24]


def detect_level(title: str, cfg: Dict[str, Any]) -> str:
    t_low = f" {title.lower()} "
    for kw in cfg.get("level_detection", {}).get("senior_title_keywords", []):
        if kw.lower() in t_low:
            return "senior"
    return "mid"


NON_SOFTWARE_QA_TERMS = (
    # Automotive / mechanical / physical / games
    "mot tester", "mot ", "vehicle tester", "automotive", "mechanic",
    "materials tester", "soil tester", "concrete tester", "asphalt tester",
    "food tester", "taste tester", "sensory tester", "beta tester",
    "user researcher", "usability participant", "mystery shopper",
    # Security / penetration testing
    "penetration", "pen tester", "pentester", "ethical hacker", "offensive security",
    "application security", "security testing", "appsec",
    # Embedded / hardware / electronics / electrical
    "embedded", "electronics", "electronic", "electrical", "firmware",
    "pat tester", "hardware", "pcb", "avionics", "technician",
    "pv ", "onboard", "precision",
    # Security clearance restricted (defence / govt)
    "sc cleared", "sc-cleared", "dv cleared", "dv-cleared", "edv cleared",
    "security cleared",
    # Niche ERP / CRM platforms
    "sap ", "salesforce", "tosca", "dynamics 365",
    # Wrong seniority tiers
    "junior", "graduate", "intern", "apprentice"
)

def is_blocked(company: str, title: str, cfg: Dict[str, Any]) -> bool:
    c_low = company.lower().strip()
    t_low = title.lower().strip()
    if any(bad in t_low for bad in NON_SOFTWARE_QA_TERMS):
        return True
    for b_comp in cfg.get("filtering", {}).get("blocked_companies", []):
        if b_comp.lower() in c_low:
            return True
    for b_title in cfg.get("filtering", {}).get("blocked_title_keywords", []):
        if b_title.lower() in t_low:
            return True
    return False


from geopy.geocoders import Nominatim
from geopy.distance import geodesic

NON_UK_TERMS = (
    "usa", "united states", "u.s.", "san francisco", "new york", "austin",
    "seattle", "boston", "chicago", "los angeles", "canada", "toronto",
    "vancouver", "india", "pune", "bangalore", "bengaluru", "hyderabad",
    "germany", "berlin", "munich", "poland", "warsaw", "spain", "madrid",
    "barcelona", "france", "paris", "netherlands", "amsterdam", "ireland",
    "dublin", "australia", "sydney", "melbourne", "singapore", "brazil"
)

_GEOCODER = Nominatim(user_agent="uk_qa_auto_apply_local")
_CACHE_PATH = os.path.join(os.path.dirname(__file__), "location_cache.json")

def _load_loc_cache() -> Dict[str, Any]:
    if os.path.exists(_CACHE_PATH):
        try:
            with open(_CACHE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def _save_loc_cache(cache: Dict[str, Any]) -> None:
    try:
        with open(_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
    except Exception:
        pass

def is_within_london_radius(location: str, center: tuple = (51.5074, -0.1278), max_miles: float = 30.0) -> bool:
    l_low = (location or "").lower().strip()
    if not l_low or any(bad in l_low for bad in NON_UK_TERMS):
        return False
    if "london" in l_low:
        return True

    cache = _load_loc_cache()
    if l_low not in cache:
        try:
            query = l_low if ("uk" in l_low or "united kingdom" in l_low) else f"{l_low}, United Kingdom"
            geo = _GEOCODER.geocode(query, country_codes="gb", timeout=5)
            cache[l_low] = [geo.latitude, geo.longitude] if geo else None
            _save_loc_cache(cache)
            time.sleep(1.0)
        except Exception:
            return False

    coords = cache.get(l_low)
    if not coords:
        return False
    return geodesic(center, tuple(coords)).miles <= max_miles

def is_allowed_uk_location(location: str, title: str = "", jd_text: str = "", source: str = "", cfg: Dict[str, Any] = None) -> bool:
    l_low = (location or "").lower().strip()
    t_low = (title or "").lower()
    jd_head = (jd_text or "")[:1500].lower()

    if any(bad in l_low for bad in NON_UK_TERMS):
        return False

    disc = (cfg or {}).get("discovery", {})
    center = tuple(disc.get("center_coords", [51.5074, -0.1278]))
    max_miles = float(disc.get("max_radius_miles", 30.0))

    if is_within_london_radius(l_low, center=center, max_miles=max_miles):
        return True

    is_uk = (source == "reed") or ("uk" in l_low) or ("united kingdom" in l_low) or is_within_london_radius(l_low, max_miles=600.0)
    is_remote = ("remote" in l_low) or ("remote" in t_low) or ("fully remote" in jd_head) or ("100% remote" in jd_head)
    return is_uk and is_remote

def score_jd(title: str, jd_text: str, cfg: Dict[str, Any]) -> int:
    t_low = title.lower()
    combined = f"{title}\n{jd_text}".lower()

    # Apply strongest positive title match + any negative non-QA title penalties
    pos_title = [int(w) for kw, w in cfg.get("title_weights", {}).items() if int(w) > 0 and kw.lower() in t_low]
    neg_title = [int(w) for kw, w in cfg.get("title_weights", {}).items() if int(w) < 0 and kw.lower() in t_low]
    score = (max(pos_title) if pos_title else 0) + sum(neg_title)

    # Add Master CV keyword weights from title + JD
    for kw, weight in cfg.get("scoring_weights", {}).items():
        if kw.lower() in combined:
            score += int(weight)
    return score

def clean_html_to_text(raw_html: str) -> str:
    soup = BeautifulSoup(raw_html, "lxml")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_jd_3_tier(url: str, existing_jd: str = "") -> str:
    if existing_jd and len(existing_jd.strip()) >= 200 and "turn on javascript" not in existing_jd.lower():
        return clean_html_to_text(existing_jd) if ("<" in existing_jd and ">" in existing_jd) else existing_jd.strip()

    if not url or not url.startswith("http"):
        return existing_jd.strip()

    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        m_li = re.search(r"linkedin\.com/jobs/view/(?:[^/]+-)?(\d+)", url)
        if m_li and (resp.status_code != 200 or "join or sign in to find your next job" in resp.text.lower()):
            guest_job_url = "https://www." + "linkedin.com" + f"/jobs-guest/jobs/api/jobPosting/{m_li.group(1)}"
            g_resp = requests.get(guest_job_url, headers=HEADERS, timeout=12)
            if g_resp.status_code == 200:
                resp = g_resp
        if resp.status_code != 200:
            return existing_jd.strip()
        soup = BeautifulSoup(resp.text, "lxml")

        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if isinstance(item, dict) and item.get("@type") == "JobPosting":
                        desc = item.get("description", "")
                        if desc:
                            cleaned = clean_html_to_text(desc)
                            if len(cleaned) >= 250:
                                return cleaned
            except Exception:
                continue

        selectors = [
            "[data-automation-id='jobPostingDescription']",
            "#content .section-wrapper",
            ".job-post-content",
            "[data-qa='job-description']",
            ".ashby-job-posting-brief-description",
            ".show-more-less-html__markup",
            "article",
            "main",
            ".job-description",
            "#job-description",
        ]
        for sel in selectors:
            el = soup.select_one(sel)
            if el:
                cleaned = clean_html_to_text(str(el))
                if len(cleaned) >= 250:
                    return cleaned

        body = soup.find("body")
        if body:
            return clean_html_to_text(str(body))[:12000]
    except Exception:
        pass

    return existing_jd.strip()

def fetch_jobspy_sources(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    disc = cfg["discovery"]
    sources_cfg = disc["sources"]
    active_sites = [
        site for site in ["linkedin", "google", "indeed", "glassdoor"]
        if sources_cfg.get(site, False)
    ]
    if not active_sites:
        return []

    results: List[Dict[str, Any]] = []
    li_locs = disc.get("locations", ["London, UK"])
    li_qs = disc.get("search_queries", [])
    li_total = max(len(li_locs) * len(li_qs), 1)
    li_step = 0
    for loc in li_locs:
        for query in li_qs:
            li_step += 1
            pct = 5 + int((li_step / li_total) * 30)
            print(f"[PROGRESS] {pct} | LinkedIn: {query} ({loc})...", flush=True)
            print(f"[JobSpy] Querying '{query}' in '{loc}' across {active_sites}...", flush=True)
            try:
                df = scrape_jobs(
                    site_name=active_sites,
                    search_term=query,
                    google_search_term=f"{query} jobs in {loc}",
                    location=loc,
                    results_wanted=disc.get("results_per_query", 25),
                    hours_old=disc.get("hours_old", 72),
                    country_indeed=disc.get("country", "UK"),
                    fetch_description=False,
                )
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        company = str(row.get("company") or "").strip()
                        title = str(row.get("title") or "").strip()
                        direct_url = str(row.get("job_url_direct") or "").strip()
                        job_url = direct_url if direct_url.startswith("http") else str(row.get("job_url") or "").strip()
                        if not company or not title or not job_url:
                            continue

                        sal_min = row.get("min_amount")
                        sal_max = row.get("max_amount")
                        salary_raw = f"{sal_min}-{sal_max}" if sal_min and sal_max else ""

                        results.append({
                            "source": str(row.get("site") or "jobspy"),
                            "company": company,
                            "title": title,
                            "location": str(row.get("location") or loc),
                            "salary_raw": salary_raw,
                            "url": job_url,
                            "jd_text": str(row.get("description") or ""),
                        })
            except Exception as e:
                print(f"  [!] JobSpy warning for '{query}' ({loc}): {e}")
            time.sleep(random.uniform(10.0, 15.0))
    return results

def _source_cfg(cfg: Dict[str, Any], name: str, legacy_name: str = "") -> tuple[bool, int]:
    sources = (cfg or {}).get("discovery", {}).get("sources", {})
    raw = sources.get(name)
    if raw is None and legacy_name:
        raw = sources.get(legacy_name)
    default_hours = int((cfg or {}).get("discovery", {}).get("hours_old", 72))
    if isinstance(raw, dict):
        return bool(raw.get("enabled", False)), int(raw.get("hours_old", default_hours))
    return bool(raw), default_hours

_PROG_STATE = {"done": 0, "total": 1}

def _emit_query_progress(label: str) -> None:
    _PROG_STATE["done"] += 1
    frac = min(_PROG_STATE["done"] / max(_PROG_STATE["total"], 1), 1.0)
    pct = 5 + int(frac * 70)
    print(f"[PROGRESS] {pct} | {label}", flush=True)

def fetch_reed_api(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    reed_enabled, reed_hours = _source_cfg(cfg, "reed")
    if not reed_enabled:
        return []
    api_key = os.getenv("REED_API_KEY", "").strip()
    if not api_key or "your_reed" in api_key:
        print("[Reed] REED_API_KEY not configured; skipping Reed API.")
        return []

    results: List[Dict[str, Any]] = []
    base = "https://www.reed." + "co.uk/api/1.0"
    for loc in cfg["discovery"].get("locations", ["London"]):
        is_rem_loc = "remote" in loc.lower()
        loc_clean = "" if is_rem_loc else loc.replace(", UK", "").strip()
        for query in cfg["discovery"].get("search_queries", []):
            r_kw = f"{query} remote" if is_rem_loc else query
            r_params = {"keywords": r_kw, "resultsToTake": 50}
            if loc_clean:
                r_params["locationName"] = loc_clean
            _emit_query_progress(f"Reed: {r_kw} ({loc_clean or 'Remote UK'})...")
            print(f"[Reed] Querying '{r_kw}' in '{loc_clean or 'Remote UK'}'...")
            try:
                resp = requests.get(
                    f"{base}/search",
                    params=r_params,
                    auth=(api_key, ""),
                    timeout=12,
                )
                if resp.status_code != 200:
                    continue
                from datetime import datetime, timedelta
                cutoff_dt = datetime.now() - timedelta(hours=reed_hours)
                for item in resp.json().get("results", []):
                    raw_d = (item.get("date") or "").strip()
                    if raw_d:
                        try:
                            if datetime.strptime(raw_d, "%d/%m/%Y") < cutoff_dt.replace(hour=0, minute=0, second=0, microsecond=0):
                                continue
                        except Exception:
                            pass
                    job_id = item.get("jobId")
                    full_desc = item.get("jobDescription", "")
                    try:
                        d_resp = requests.get(f"{base}/jobs/{job_id}", auth=(api_key, ""), timeout=10)
                        if d_resp.status_code == 200:
                            full_desc = d_resp.json().get("jobDescription", full_desc)
                    except Exception:
                        pass

                    s_min = item.get("minimumSalary")
                    s_max = item.get("maximumSalary")
                    sal = f"£{s_min}-£{s_max}" if s_min and s_max else ""

                    results.append({
                        "source": "reed",
                        "company": str(item.get("employerName") or "").strip(),
                        "title": str(item.get("jobTitle") or "").strip(),
                        "location": str(item.get("locationName") or loc_clean),
                        "salary_raw": sal,
                        "url": str(item.get("jobUrl") or f"https://reed.co.uk{job_id}"),
                        "jd_text": clean_html_to_text(full_desc),
                    })
            except Exception as e:
                print(f"  [!] Reed warning for '{query}': {e}")
    return results

def is_uk_role_match(title: str, location: str, cfg: Dict[str, Any]) -> bool:
    t_low = title.lower()
    queries = (cfg or {}).get("discovery", {}).get("search_queries", [])
    tokens = {tok.lower() for q in queries for tok in q.split() if len(tok) >= 2}
    if not tokens:
        tokens = {"qa", "quality", "test", "sdet", "automation"}
    return any(tok in t_low for tok in tokens) and is_allowed_uk_location(location, title, cfg=cfg)

def fetch_direct_ats_boards(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    ats_enabled, ats_hours = _source_cfg(cfg, "direct_ats", "ats_direct")
    if not ats_enabled:
        return []
    boards = cfg["discovery"].get("ats_boards", {})
    results: List[Dict[str, Any]] = []

    gh_base = "https://boards-api." + "green" + "house.io/v1/boards"
    for slug in boards.get("greenhouse", []):
        _emit_query_progress(f"ATS (Greenhouse): {slug}...")
        try:
            r = requests.get(f"{gh_base}/{slug}/jobs?content=true", headers=HEADERS, timeout=10)
            if r.status_code == 200:
                for j in r.json().get("jobs", []):
                    title = j.get("title", "")
                    loc = (j.get("location") or {}).get("name", "")
                    if is_uk_role_match(title, loc, cfg):
                        results.append({
                            "source": "greenhouse_direct",
                            "company": slug.capitalize(),
                            "title": title,
                            "location": loc,
                            "salary_raw": "",
                            "url": j.get("absolute_url", ""),
                            "jd_text": clean_html_to_text(j.get("content", "")),
                        })
        except Exception:
            pass

    lv_base = "https://api." + "lev" + "er.co/v0/postings"
    for slug in boards.get("lever", []):
        _emit_query_progress(f"ATS (Lever): {slug}...")
        try:
            r = requests.get(f"{lv_base}/{slug}?mode=json", headers=HEADERS, timeout=10)
            if r.status_code == 200:
                for j in r.json():
                    title = j.get("text", "")
                    loc = (j.get("categories") or {}).get("location", "")
                    if is_uk_role_match(title, loc, cfg):
                        results.append({
                            "source": "lever_direct",
                            "company": slug.capitalize(),
                            "title": title,
                            "location": loc,
                            "salary_raw": "",
                            "url": j.get("hostedUrl", ""),
                            "jd_text": clean_html_to_text(j.get("descriptionPlain") or j.get("description", "")),
                        })
        except Exception:
            pass

    ash_base = "https://api." + "ashbyhq.com"
    for slug in boards.get("ashby", []):
        _emit_query_progress(f"ATS (Ashby): {slug}...")
        try:
            r = requests.get(f"{ash_base}/{slug}", headers=HEADERS, timeout=10)
            if r.status_code == 200:
                for j in r.json().get("jobs", []):
                    title = j.get("title", "")
                    loc = j.get("location", "")
                    if is_uk_role_match(title, loc, cfg):
                        results.append({
                            "source": "ashby_direct",
                            "company": slug.capitalize(),
                            "title": title,
                            "location": loc,
                            "salary_raw": "",
                            "url": j.get("jobUrl", ""),
                            "jd_text": clean_html_to_text(j.get("descriptionHtml") or j.get("descriptionPlain", "")),
                        })
        except Exception:
            pass

    print(f"[ATS Direct] Found {len(results)} matching UK QA roles across configured boards.")
    return results


from playwright.sync_api import sync_playwright

def fetch_google_jobs_playwright(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    g_enabled, g_hours = _source_cfg(cfg, "google_playwright")
    if not g_enabled:
        return []
    results: List[Dict[str, Any]] = []
    seen_keys = set()
    user_data_dir = os.path.abspath("chrome_profile")
    g_home_url = "https://www." + "google.com"
    g_search_url = g_home_url + "/search"

    print(f"[PROGRESS] 70 | Searching Google Jobs in Chrome ({g_hours}h, up to 50/query)...", flush=True)
    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            channel="chrome",
            headless=False,
            ignore_default_args=["--enable-automation", "--no-sandbox"],
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1360, "height": 920},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(g_home_url, wait_until="domcontentloaded", timeout=20000)
        time.sleep(1.5)

        for sel in ["#L2AGLb", "button:has-text('Accept all')", "button:has-text('Reject all')"]:
            btn = page.locator(sel).first
            if btn.count() > 0 and btn.is_visible():
                try:
                    btn.click(timeout=2000)
                    time.sleep(1.0)
                    break
                except Exception:
                    pass

        queries = cfg["discovery"].get("search_queries", [])
        locs = cfg["discovery"].get("locations", ["London, UK"])
        total_steps = max(len(queries) * len(locs), 1)
        step_idx = 0

        for loc in locs:
            for query in queries:
                step_idx += 1
                _emit_query_progress(f"Google Jobs: {query} ({loc})...")
                q_str = quote_plus(f"{query} jobs in {loc}")
                try:
                    page.goto(f"{g_search_url}?q={q_str}&udm=8", wait_until="domcontentloaded", timeout=25000)
                    time.sleep(2.5)

                    if "/sorry/" in page.url.lower() or page.locator("iframe[src*='recaptcha'], #captcha-form").count() > 0:
                        print("[PROGRESS] 75 | Solve CAPTCHA in Chrome to continue...", flush=True)
                        for _ in range(30):
                            time.sleep(2)
                            if "/sorry/" not in page.url.lower() and page.locator("iframe[src*='recaptcha'], #captcha-form").count() == 0:
                                time.sleep(2)
                                break

                    # Select Google Jobs date filter matching configured google_playwright.hours_old
                    try:
                        dp_btn = page.locator("div[role='button']:has-text('Date posted'), button:has-text('Date posted')").first
                        if dp_btn.count() > 0 and dp_btn.is_visible():
                            dp_btn.click(timeout=3000)
                            time.sleep(1.0)
                            if g_hours <= 24:
                                opt_el = page.locator("a[aria-label='Add Past day'], a.qSvskb:has-text('Past day')").first
                            elif g_hours <= 72:
                                opt_el = page.locator("a[aria-label='Add Last 3 days'], a.qSvskb:has-text('Last 3 days')").first
                            else:
                                opt_el = page.locator("a[aria-label='Add Past week'], a.qSvskb:has-text('Past week')").first
                            if opt_el.count() > 0 and opt_el.is_visible():
                                opt_el.click(timeout=3000)
                                time.sleep(2.5)
                    except Exception:
                        pass

                    # Scroll left-hand job list to load up to 50 cards
                    for _ in range(4):
                        page.mouse.move(320, 500)
                        page.mouse.wheel(0, 2200)
                        time.sleep(0.9)

                    cards = page.locator("[role='treeitem'], div[data-share-url], li:has(div[role='heading'])")
                    count = min(cards.count(), 50)
                    q_captured = 0

                    for idx in range(count):
                        card = cards.nth(idx)
                        try:
                            if not card.is_visible():
                                continue
                            lines = [l.strip() for l in card.inner_text().splitlines() if l.strip()]
                            if len(lines) < 2:
                                continue
                            title = lines[0][:120]
                            company = lines[1][:100]
                            job_loc = lines[2][:100] if len(lines) > 2 else loc

                            card_blob = " ".join(lines).lower()
                            if re.search(r"\b([4-9]|[1-9]\d+)\s+days?\s+ago\b|\b\d+\s+(weeks?|months?)\s+ago\b", card_blob):
                                continue
                            if is_blocked(company, title, cfg):
                                continue
                            dedup = f"{company.lower()}::{title.lower()}"
                            if dedup in seen_keys:
                                continue
                            seen_keys.add(dedup)

                            card.click(timeout=2000)
                            time.sleep(1.3)

                            apply_url = page.evaluate(
                                r"""() => {
                                    const anchors = Array.from(document.querySelectorAll('a[href^="http"]'));
                                    for (const a of anchors) {
                                        const txt = (a.innerText || '').trim().toLowerCase();
                                        const aria = (a.getAttribute('aria-label') || '').toLowerCase();
                                        const href = a.href || '';
                                        if (href.includes('google.com')) continue;
                                        if (txt.includes('apply') || aria.includes('apply')) return href;
                                    }
                                    return '';
                                }"""
                            ) or page.url

                            jd_txt = page.evaluate(
                                r"""() => {
                                    const blocks = Array.from(document.querySelectorAll('div[jsname], section, article'))
                                        .map(el => (el.innerText || '').trim())
                                        .filter(t => t.length > 350 && t.length < 25000);
                                    blocks.sort((a, b) => b.length - a.length);
                                    return blocks[0] || '';
                                }"""
                            )

                            results.append({
                                "source": "google_jobs",
                                "company": company,
                                "title": title,
                                "location": job_loc,
                                "salary_raw": "",
                                "url": apply_url,
                                "jd_text": jd_txt,
                            })
                            q_captured += 1
                        except Exception:
                            continue

                    print(f"  [Google Jobs PW] '{query}' ({loc}) -> captured {q_captured} jobs (scanned {count} cards)", flush=True)
                except Exception as e:
                    print(f"  [!] Google Jobs PW warning for '{query}': {e}", flush=True)
        context.close()

    print(f"[Google Jobs PW] Extracted {len(results)} total {g_hours}h listings.", flush=True)
    return results

def fetch_linkedin_api(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    li_enabled, li_hours = _source_cfg(cfg, "linkedin_api", "linkedin_playwright")
    if not li_enabled:
        return []
    f_tpr = f"r{max(li_hours, 1) * 3600}"
    results: List[Dict[str, Any]] = []
    seen_urls = set()
    guest_api = "https://www." + "linkedin.com" + "/jobs-guest/jobs/api/seeMoreJobPostings/search"

    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
        "Referer": "https://www." + "linkedin.com",
    })

    queries = cfg["discovery"].get("search_queries", [])
    locs = cfg["discovery"].get("locations", ["London, UK"])
    total = max(len(queries) * len(locs), 1)
    step = 0

    print(f"[PROGRESS] 10 | Searching LinkedIn Jobs ({li_hours}h guest feed, up to 50/query)...", flush=True)
    for loc in locs:
        for query in queries:
            step += 1
            _emit_query_progress(f"LinkedIn: {query} ({loc})...")
            q_count = 0

            for start in (0, 10, 20, 30, 40):
                resp = None
                for attempt in range(3):
                    try:
                        is_rem_q = "remote" in loc.lower()
                        li_params = {
                            "keywords": query,
                            "location": "United Kingdom" if is_rem_q else loc,
                            "f_TPR": f_tpr,
                            "start": start,
                        }
                        if is_rem_q:
                            li_params["f_WT"] = "2"
                        r = s.get(
                            guest_api,
                            params=li_params,
                            timeout=15,
                        )
                        if r.status_code == 200:
                            resp = r
                            break
                        if r.status_code == 429:
                            wait_s = 6 * (attempt + 1)
                            print(f"  [!] LinkedIn 429 on '{query}' (start={start}), retrying in {wait_s}s...", flush=True)
                            time.sleep(wait_s)
                    except Exception:
                        time.sleep(2)
                if not resp:
                    break

                soup = BeautifulSoup(resp.text, "html.parser")
                cards = soup.select("div.base-card")
                if not cards:
                    break

                for card in cards:
                    a_el = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
                    comp_el = card.select_one("h4.base-search-card__subtitle, a.hidden-nested-link")
                    loc_el = card.select_one("span.job-search-card__location")
                    if not (a_el and comp_el):
                        continue
                    href = (a_el.get("href") or "").split("?")[0].strip()
                    m_li_id = re.search(r"linkedin\.com/jobs/view/(?:[^/?]+-)?(\d+)", href)
                    if m_li_id:
                        href = "https://www." + "linkedin.com" + f"/jobs/view/{m_li_id.group(1)}/"
                    title = a_el.get_text(" ", strip=True)
                    company = comp_el.get_text(" ", strip=True)
                    job_loc = loc_el.get_text(" ", strip=True) if loc_el else loc
                    if is_rem_q and job_loc.lower().strip() in ("united kingdom", "uk", "england, united kingdom"):
                        job_loc = f"Remote ({job_loc})"
                    if not (title and company and href.startswith("http")) or href in seen_urls:
                        continue
                    seen_urls.add(href)
                    if is_blocked(company, title, cfg):
                        continue

                    results.append({
                        "source": "linkedin",
                        "company": company,
                        "title": title,
                        "location": job_loc,
                        "salary_raw": "",
                        "url": href,
                        "jd_text": "",
                    })
                    q_count += 1
                time.sleep(3.5)

            print(f"  [LinkedIn Guest] '{query}' ({loc}) -> captured {q_count} unique {li_hours}h jobs", flush=True)

    print(f"[LinkedIn Guest] Extracted {len(results)} total {li_hours}h listings.", flush=True)
    return results

def run_discovery() -> Dict[str, int]:
    init_db()
    cfg = load_config()
    min_score = cfg.get("filtering", {}).get("min_local_score", 15)

    n_q = max(len(cfg.get("discovery", {}).get("search_queries", [])), 1)
    n_l = max(len(cfg.get("discovery", {}).get("locations", [])), 1)
    boards_cfg = cfg.get("discovery", {}).get("ats_boards", {})
    n_boards = sum(len(boards_cfg.get(k, [])) for k in ("greenhouse", "lever", "ashby"))
    total_q_steps = 0
    if _source_cfg(cfg, "linkedin_api", "linkedin_playwright")[0]:
        total_q_steps += n_q * n_l
    if _source_cfg(cfg, "reed")[0]:
        total_q_steps += n_q * n_l
    if _source_cfg(cfg, "direct_ats", "ats_direct")[0]:
        total_q_steps += max(n_boards, 1)
    if _source_cfg(cfg, "google_playwright")[0]:
        total_q_steps += n_q * n_l
    _PROG_STATE["done"] = 0
    _PROG_STATE["total"] = max(total_q_steps, 1)

    raw_jobs: List[Dict[str, Any]] = []
    raw_jobs.extend(fetch_jobspy_sources(cfg))
    raw_jobs.extend(fetch_linkedin_api(cfg))
    raw_jobs.extend(fetch_reed_api(cfg))
    raw_jobs.extend(fetch_direct_ats_boards(cfg))
    raw_jobs.extend(fetch_google_jobs_playwright(cfg))
    print(f"[PROGRESS] 75 | Filtering & scoring {len(raw_jobs)} fetched listings...", flush=True)

    stats = {"fetched": len(raw_jobs), "inserted": 0, "blocked": 0, "low_score": 0, "duplicate": 0}
    seen_hashes = set()
    total_raw = max(len(raw_jobs), 1)

    for idx_raw, item in enumerate(raw_jobs, 1):
        if idx_raw == 1 or idx_raw % 3 == 0 or idx_raw == total_raw:
            sc_pct = 75 + int((idx_raw / total_raw) * 24)
            print(f"[PROGRESS] {sc_pct} | Scoring {idx_raw}/{total_raw}: {item['title'][:36]} ({item['company'][:24]})...", flush=True)
        company = item["company"]
        title = item["title"]
        if is_blocked(company, title, cfg):
            stats["blocked"] += 1
            continue

        d_hash = make_dedup_hash(company, title, item["url"])
        if d_hash in seen_hashes:
            stats["duplicate"] += 1
            continue
        seen_hashes.add(d_hash)

        import sqlite3
        from pathlib import Path as _Path
        _db_check = sqlite3.connect(_Path(__file__).parent.parent / "jobs.db")
        _already_url = _db_check.execute("SELECT id FROM jobs WHERE url = ?", (item["url"],)).fetchone()
        _db_check.close()
        if _already_url:
            stats["duplicate"] += 1
            continue

        jd_clean = extract_jd_3_tier(item["url"], item.get("jd_text", ""))
        if not is_allowed_uk_location(item.get("location", ""), title, jd_clean, item.get("source", ""), cfg):
            stats["low_score"] += 1
            continue
        score = score_jd(title, jd_clean, cfg)
        if score < min_score:
            stats["low_score"] += 1
            continue

        level = detect_level(title, cfg)
        ats_type = detect_ats_type(item["url"])

        import sqlite3
        from pathlib import Path
        db_path = Path(__file__).parent.parent / "jobs.db"
        _c = sqlite3.connect(db_path)
        # 1. Exact URL match -> always skip as true duplicate
        _url_hit = _c.execute("SELECT id FROM jobs WHERE url = ?", (item["url"],)).fetchone()
        if _url_hit:
            _c.close()
            stats["duplicate"] += 1
            continue

        # 2. Same company+title+location on a DIFFERENT URL -> aggregate into alt_urls on existing row
        _hash_hit = _c.execute(
            "SELECT id, status, alt_urls FROM jobs WHERE dedup_hash = ?",
            (d_hash,),
        ).fetchone()
        if _hash_hit:
            _jid, _st, _raw_alts = _hash_hit
            try:
                _alts = json.loads(_raw_alts or "[]")
            except Exception:
                _alts = []
            if not any(a.get("url") == item["url"] for a in _alts):
                _alts.append({"source": item["source"], "url": item["url"]})
            _c.execute("UPDATE jobs SET alt_urls = ? WHERE id = ?", (json.dumps(_alts), _jid))
            _c.commit()
            _c.close()
            stats["duplicate"] += 1
            continue
        _c.close()

        inserted = insert_job({
            "dedup_hash": d_hash,
            "source": item["source"],
            "company": company,
            "title": title,
            "location": item.get("location", ""),
            "salary_raw": item.get("salary_raw", ""),
            "url": item["url"],
            "ats_type": ats_type,
            "level": level,
            "local_score": score,
            "jd_text": jd_clean,
        })
        if inserted:
            stats["inserted"] += 1
        else:
            stats["duplicate"] += 1

    print("[PROGRESS] 100 | Complete!", flush=True)
    print(f"\n[Discovery Summary] {stats}", flush=True)
    return stats

if __name__ == "__main__":
    run_discovery()
