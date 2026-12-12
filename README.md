# UK QA Auto-Apply Pipeline (3-Gate HITL)

An advanced, privacy-first, local-execution AI recruitment automation pipeline designed specifically for QA Engineers in the United Kingdom. Powered by Google Gemini (Flash-Lite / Flash), Streamlit, Playwright, and JobSpy, this application manages the full job search lifecycle through a strict **Human-In-The-Loop (HITL)** 3-gate workflow.

---

## 🌟 Key Features

1. **Strict Personal Data & Secret Isolation (`.gitignore` & Sanitized Examples):**
   - Keeps your personal `profile.json`, `jobs.db`, browser session data (`chrome_profile/`), and generated outputs strictly private and git-ignored.
   - Provides clean template files (`.env.example`, `profile.example.json`, `profiles/master_cv_senior.example.md`, `profiles/master_cv_mid.example.md`) for seamless onboarding.
2. **One-Command Python Bootstrap (`init.py`):**
   - Standard-library-only initialization script that sets up `.venv`, installs requirements, configures Playwright Chromium, and seeds example templates automatically.
3. **Dedicated Settings & Setup (⚙️):**
   - Built-in `.env` manager for secure API keys (Gemini, Reed, Workday credentials).
   - **One-Click CV PDF Onboarding:** Upload any existing CV PDF; Gemini automatically parses and generates your `profile.json`, `master_cv_senior.md`, and `master_cv_mid.md`.
4. **3-Gate Human-In-The-Loop Workflow:**
   - **Gate 1 (Triage & Level):** Automated 3-tier job discovery (LinkedIn, Reed API, Direct ATS boards for Greenhouse, Lever, Ashby, Workday, and Google Jobs) with heuristic scoring and senior vs. mid-level detection. Review and approve/skip jobs.
   - **Gate 2 (Tailor & Validate):** AI-powered CV and Cover Letter tailoring matched against job descriptions, strictly validated against hallucinated buzzwords.
   - **Gate 3 (Auto-Fill & Apply):** Intelligent browser automation (Playwright) that navigates application forms, logs in (Workday), answers questions using your profile, and lets you review before final submission.

---

## 🚀 Quickstart Guide

### Step 1: Clone & Initialize
```bash
git clone https://github.com/YOUR_USERNAME/uk-qa-auto-apply.git
cd uk-qa-auto-apply
python3 init.py
```

### Step 2: Configure API Key & Profile
Activate your virtual environment and run the Streamlit dashboard:
```bash
source .venv/bin/activate
streamlit run src/dashboard.py
```
Open the **⚙️ Settings & Setup** expander at the top of the dashboard to:
1. Enter and save your **`GEMINI_API_KEY`** (get one free from [Google AI Studio](https://aistudio.google.com/)).
2. Upload your existing CV PDF to auto-generate your `profile.json` and Master CV markdown files.

---

## 🛠️ Tech Stack
- **AI Engine:** Google GenAI SDK (`google-genai` with `gemini-3.5-flash-lite`)
- **UI:** Streamlit (`streamlit`)
- **Browser Automation:** Playwright (`playwright`)
- **Job Discovery:** Python JobSpy (`python-jobspy`) & custom ATS scrapers
- **Database:** SQLite with WAL mode (`sqlite3`)
- **PDF Parsing:** PyPDF (`pypdf`)

---

## 📄 License
Distributed under the MIT License. See `LICENSE` for details.
