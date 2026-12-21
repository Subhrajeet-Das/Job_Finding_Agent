# Job Finding Agent

A Windows / PowerShell app that finds **US and worldwide-remote tech jobs**, tailors your CV to each one, and emails applications through your own Gmail after you approve each message.

India-located jobs are **off by default** (they stay saved, just hidden). Set `INCLUDE_INDIA_JOBS=1` in `.env` to show and search them again.
CREATE AN .ENV FILE
```# Gemini AI Configuration
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite

# Optional fallback providers
OPENROUTER_API_KEY=
OPENROUTER_MODEL=

GROQ_API_KEY=
GROQ_MODEL=
# Gmail Configuration
GMAIL_EMAIL=
GMAIL_APP_PASSWORD=

TEAM_LEAD_EMAIL=
ADMIN_BCC_EMAIL=

# Extra job sources
# Jooble (jooble.org/api/about)
JOOBLE_API_KEY=7b1ebb1a-bebb-4724-b008-b60f25c990d1
# JSearch via RapidAPI (optional, LinkedIn/Indeed/Glassdoor listings)
JSEARCH_API_KEY=
ACCEPTED_EMPLOYMENT_TYPES=C2C,W2,FULL_TIME,CONTRACT
```

## Start

```powershell
.\setup_windows.bat                      # first time only
.\.venv\Scripts\python.exe main.py
```

Put your keys in `.env` (copy `.env.example`). Needed: `GMAIL_EMAIL` and `GMAIL_APP_PASSWORD` (a 16-character Google App Password). Restart the app after editing `.env`.

## Menu

| # | What it does |
|---|---|
| 1 | View your profile |
| 2 | **Job Finder.** Scope: US + worldwide remote, or remote only. Sources: Remote OK, Remotive, Himalayas, Jobicy, Hacker News "Who is hiring" (posts that give an apply-by email); Jooble, JSearch, Adzuna, USAJOBS when their keys are set |
| 3 | Review and rank jobs, approve or skip, show only jobs with an email |
| 4 | Tailor your CV for a job |
| 5 | Make a cover letter and open the official application page |
| 6 | Check Gmail for replies (read-only) |
| 9 | LinkedIn / Indeed searches, recruiter search for a saved job, and **paste a hiring post to save its email as a lead** |
| 10 | System health check |
| 12 | Send a test email to yourself |
| 13 | Open the local dashboard (http://127.0.0.1:8765) |
| 14 | **Apply by email.** Pick a job (jobs with an email are listed first), or type `ALL` for every approved job that has one |
| 15 | Email any recruiter address you found, with your CV attached |
| 16 | Exit |

Option numbers 7, 8 and 11 no longer exist.

## Safety rules

- Nothing is sent until you read the preview and type `SEND` (or `SEND ALL`).
- Emails go only to addresses a job post published or that you typed yourself. The agent never guesses addresses and never scrapes LinkedIn.
- Duplicate addresses are blocked, and `DAILY_SEND_LIMIT` (default 10) applies.
- The agent never claims US work authorisation. US-located roles carry an eligibility warning.

## Optional keys in `.env`

`GEMINI_API_KEY` (writes the email paragraph from your verified facts), `JOOBLE_API_KEY`, `JSEARCH_API_KEY` (RapidAPI), `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`, `USAJOBS_API_KEY` with `USAJOBS_USER_EMAIL`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
