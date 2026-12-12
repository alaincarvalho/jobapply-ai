# JobApply AI

**JobApply AI** is a local-first, human-in-the-loop career studio for automated job discovery, ATS-tailored CV & cover letter generation, and browser-assisted form filling — adaptable to any role, industry, or tech stack via `config.yaml` and your uploaded CV.

---

## Key Features

* **3-Gate Human-in-the-Loop Workflow:**
  * **Gate 1 · Triage:** Discovers roles from job boards and direct ATS career pages (Greenhouse, Lever, Ashby, Workday, LinkedIn, Google Jobs), scores them against your configured skills, and lets you approve or skip roles before spending AI tokens.
  * **Gate 2 · Tailor:** Generates role-aligned CVs and cover letters strictly grounded in your Master CVs with deterministic anti-fabrication and banned-word validation.
  * **Gate 3 · Auto-Fill:** Launches a persistent local Chrome Co-Pilot (`Playwright`) to populate application forms, attach your tailored PDFs, and answer screening questions while keeping final submission in your hands.
* **One-Click Onboarding (`Settings`):** Paste your Gemini API key and upload your existing CV PDF in the UI to auto-generate `profile.json` and tailored Master CV templates.
* **100% Local & Private:** Your API keys, candidate profile, Master CVs, browser session, and application database (`jobs.db`) stay strictly on your machine.

---

## Quickstart (5-Minute Setup)

### Prerequisites
* **Python 3.10+** and **Google Chrome** installed locally.
* A **Google Gemini API Key** from [Google AI Studio](https://google.com).

### 1. Clone & Initialize
Run the one-command bootstrap script to create `.venv`, install dependencies, install Playwright Chromium, copy `.example` templates, and register the `jobapplyai` CLI command:

    git clone https://github.com<your-username>/jobapply-ai.git
    cd jobapply-ai
    python3 init.py

### 2. Configure Your Profile & API Key
1. Open the dashboard (`http://localhost:8501`) and select **Settings** in the left sidebar.
2. Enter your **`GEMINI_API_KEY`** (and optional job board / ATS login credentials) and click **Save**.
3. Upload your existing **CV (PDF)** and click **Auto-Generate Profile & Master CVs** (or customize `profile.json` and `profiles/master_cv_*.md` inline).
4. *(Optional)* Edit `config.yaml` to customize `search_queries`, `locations`, `ats_boards`, and `scoring_weights` for your target profession.

### 3. Launch Anytime
From any directory in Terminal:

    jobapplyai dashboard
