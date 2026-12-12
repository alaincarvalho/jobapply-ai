# JobApply AI — Phase 2 Implementation Plan

## 1. Dynamic Master CV Level Tracks (`Junior`, `Mid`, `Senior`)

### Goal
Allow candidates at any career stage to choose which Master CV tracks (`junior`, `mid`, `senior`) are generated during onboarding and dynamically adapt Settings tabs, Gate 1 leveling, Gate 2 tailoring, and Gate 3 validation to whichever `profiles/master_cv_*.md` files exist.

### Implementation Steps
1. **Settings Onboarding UI (`src/dashboard.py`):**
   * Add three checkboxes above **Auto-Generate Profile & Master CVs**: `Junior`, `Mid`, and `Senior` (defaulting to `Mid` and `Senior` checked).
   * Pass only the selected levels to the Gemini onboarding prompt.
   * Enforce strict anti-inflation guardrails: never invent or upgrade job titles, companies, dates, or metrics. For `mid`/`junior` tracks on a senior CV, strip `Senior`/`Lead` title prefixes while keeping all factual history intact.
   * Dynamically render editor tabs in `Settings` only for existing `profiles/master_cv_<level>.md` files.
2. **Dynamic Level Detection (`src/discover.py`):**
   * Check which `profiles/master_cv_*.md` files exist on disk.
   * Map `junior` / `graduate` / `entry` title keywords to `junior` when `profiles/master_cv_junior.md` exists; map `senior` / `lead` / `principal` / `staff` / `head` / `manager` to `senior` when `profiles/master_cv_senior.md` exists; fall back to `mid` (or the highest/lowest available track).
3. **Dynamic Level Dropdowns (`src/dashboard.py` — Gate 1 & Gate 2):**
   * Populate the Gate 1 and Gate 2 level `st.selectbox` dynamically from the available `profiles/master_cv_*.md` tracks instead of hardcoding `["senior", "mid"]`.
4. **Tailoring & Validation (`src/tailor.py`):**
   * Resolve `profiles/master_cv_{level}.md` dynamically for any selected track (`junior`, `mid`, `senior`), falling back gracefully if a track file was removed.

---

## 2. Optional Future Enhancements
* **Multi-LLM Provider Abstraction:** Replace direct `google-genai` calls with a provider wrapper (`litellm` or OpenAI-compatible client) supporting Gemini (Free), OpenAI, Claude, and local Ollama via `config.yaml`.
* **Application Analytics:** Track response rates, interview conversions, and ATS platform success metrics in History.
