# JobApply AI

**JobApply AI** is a **100% free, local-first**, human-in-the-loop career studio for automated job discovery, AI-tailored CV & cover letter generation, and AI-assisted browser form filling. Built to run at **zero cost** using Google AI Studio's free Gemini tier, it is adaptable to any role, industry, or tech stack via **Settings** and your uploaded CV.

---

## Screenshots

### Settings
![Settings](assets/settings.png)

### Triage
![Triage](assets/triage.png)
---

## Key Features

* **100% Free to Run:** No subscriptions, SaaS fees, or paid scrapers — runs entirely on your machine using a free Google Gemini API key.
* **3-Gate Human-in-the-Loop Workflow:**
  * **Gate 1 · Triage *(Deterministic — 0 AI Tokens Used)*:** Scrapes job boards and direct ATS career pages (Greenhouse, Lever, Ashby, Workday, LinkedIn, Google Jobs), applies location/keyword filters, and scores roles locally against your configured weights so you only spend AI tokens on jobs you approve. *(Note: Google Jobs discovery opens a visible Chrome window so you can solve a CAPTCHA if Google prompts for one.)*
  * **Gate 2 · Tailor *(AI Generation + Rule-Based Validation)*:** Uses Gemini AI to craft role-aligned CVs and cover letters from your Master CVs, then runs deterministic anti-fabrication and banned-word checks before rendering PDFs.
  * **Gate 3 · Auto-Fill *(AI-Assisted Chrome Co-Pilot)*:**
    1. **Launch:** Clicking **Auto-Fill** in the dashboard opens the job application URL in a persistent local Chrome window (`Playwright`) with a floating Co-Pilot toolbar (`Auto-Fill` and `Ask Question`).
    2. **Trigger on Demand:** Nothing is scanned or filled automatically on page load — AI field scanning and form filling run **only when you click the `Auto-Fill` button** on the Co-Pilot toolbar.
    3. **What the Co-Pilot fills:** Uploads your tailored CV and cover letter PDFs, populates standard profile fields (name, email, phone, location, LinkedIn, work authorization, notice period), and uses Gemini AI to map unfamiliar dropdowns or draft answers to screening questions.
    4. **Multi-Page & Human Control:** The Co-Pilot **never clicks any buttons on the website** (`Next`, `Continue`, or `Submit`). You handle any sign-ins, 2FA, or CAPTCHAs, review the filled fields, click **Next** to advance through multi-step forms (clicking **Auto-Fill** on the Co-Pilot toolbar on each new page as needed), and click **Submit** yourself.
* **One-Click AI Onboarding (`Settings`):** Configure your API keys, auto-generate `profile.json` and Master CVs from an uploaded PDF, and customize job search queries, target locations, and scoring weights directly in the UI.
* **100% Local & Private:** Your API keys, candidate profile, Master CVs, browser session, and SQLite database (`jobs.db`) stay strictly on your machine.

---

## Quickstart (5-Minute Setup)

### Prerequisites
* **Python 3.10+** and **Google Chrome** installed locally.
* A **Google Gemini API Key** from Google AI Studio.

### 1. Clone & Initialize
Run the one-command bootstrap script to create `.venv`, install dependencies, install Playwright Chromium, copy `.example` templates, register `jobapplyai`, and launch the dashboard automatically (pass `--no-run` to skip auto-launch):

    git clone https://github.com/alaincarvalho/jobapply-ai.git
    cd jobapply-ai
    python3 init.py

### 2. Configure Your Profile & Search Settings
1. Launch the dashboard with `jobapplyai dashboard` (if not already running) and select **Settings** in the left sidebar.
2. **API Keys & Credentials tab:** Enter your **`GEMINI_API_KEY`** (and optional job board / ATS login credentials) and click **Save**.
3. **Profile & CVs tab:** Upload your existing **CV (PDF)** and click **Auto-Generate Profile & Master CVs**, then review and customize the generated `profile.json` and `profiles/master_cv_*.md` tabs inline to ensure all details (such as work authorization, notice period, and dates) are accurate.
   * *Tip:* Use a text-selectable, single-column PDF with clear headings.
4. **Search & Scoring tab:** Customize your job search queries, target locations/radius (center coordinates update automatically), excluded keywords, and title/skill weights for your profession, then click **Save Search & Scoring**.

### 3. Launch Anytime
Open a new Terminal tab (or run `source ~/.zshrc`), then start the dashboard from any directory:

    jobapplyai dashboard

Once running, you can also open the app directly in your browser at `http://localhost:8501`.

---

## License

Distributed under the MIT License. See [LICENSE](LICENSE) for details.
