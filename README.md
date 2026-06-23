# Internal SQL & coding assessment QA (Streamlit + Selenium + Claude)

Use this only on **environments you own** (for example internal staging) where automated checks are allowed.

## Setup

1. Python 3.10+ recommended.
2. Install Chrome (Chromium) — Selenium uses ChromeDriver via `webdriver-manager`.
3. Install dependencies:

```bash
cd assessment-sql-qa
pip install -r requirements.txt
```

4. Run the app:

```bash
streamlit run app.py
```

5. In the sidebar, paste your **Anthropic API key** (or set env `ANTHROPIC_API_KEY`). Pick a Claude model your key can access.

## What it does

1. Opens Chrome, then logs in with **username/password** or **phone + OTP** (see below).
2. Navigates to the **assessment edit URL** you provide.
3. Clicks through: **Get Access** → **Start** → **Start Section** (text) → **Start Section** (`examStartButton`), then **waits 60 seconds** before scanning questions.
4. Discovers **SQL** and **coding** questions via `[data-testid^="question-"]` and ancestor ids/classes (`sql-question-component-*` vs `coding-question-*` / `ide-question-*`, etc.).
5. For each item: reads `#mark-down`, calls Claude with a **SQL** or **coding** prompt (`generate_solution`), writes into the **Ace** instance scoped to that question card, and clicks the matching **Submit** control (`sql-submit-button` vs coding-specific `data-testid`s, then `#submitCode` fallback).
6. On failure: one automatic retry with the runner error message sent back to Claude.
7. Optional **rubric review** (same API): wording/errors, syllabus fit, difficulty vs audience — you paste syllabus and audience notes in the sidebar.
8. Download a **CSV** with per-question outcomes and review fields.

## Phone + OTP login

Uses `portal_login.py` — the same sequence as **Assessment Architect** `run_automation`:

1. Mobile: `//input[contains(@placeholder,'Number')]` (or **Phone field CSS**), value set via native `value` setter + `input`/`change` events.
2. **GET OTP**: `//button[contains(., 'GET OTP')]` (fallback: JS click on `[data-testid='getOTPButton']`).
3. Wait for **Verify** button.
4. OTP: Assessment Architect JS (`input[maxlength="1"]` ×6, then tel/text/number fallbacks), plus fallback for single `input.otp-input[maxlength='6']`.
5. **Verify**: `//button[contains(., 'Verify')]` (covers “Verify & Login”).

## Notes

- Selectors use `data-testid` and visible button text where possible; styled-components class names change often — if a step fails, use the browser window to complete that step once, or adjust selectors in `selenium_flow.py`.
- If your login flow uses SSO, increase **Extra wait after login** or complete steps manually in Chrome during the wait.
