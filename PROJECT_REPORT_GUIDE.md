# Project report guide — India + US Tech Job Finder & Application Agent

## Abstract

The project is a Python-based, terminal-only job discovery and application-preparation assistant. It searches public job sources for India and US technology roles, filters selected role families and unsuitable senior/unrelated titles, ranks results against verified candidate skills, stores findings in a local CSV database, customises a resume, and drafts a cover letter. The candidate opens the employer's official application page and reviews/submits the application personally.

## Problem statement

Searching across multiple job boards and comparing requirements with a candidate's skill set is repetitive. Manually tracking source links, dates, skill matches, countries and application status can also lead to duplicate work. This project automates repeatable discovery and matching while leaving final eligibility checks and application submission under the candidate's control.

## Objectives

- Integrate public job feeds and optional authenticated job-search APIs.
- Search India, the United States, or both from one terminal workflow.
- Let the user select Python/Backend, Data/BI, and Java/Full Stack role families.
- Exclude clearly senior management and unrelated sales/marketing/recruiting titles for the junior candidate profile.
- Rank suitable listings against verified skills and show transparent score reasons.
- Extract recruiter/contact information only when it is explicitly published in the listing.
- Save jobs, deduplicate repeat listings, and preserve review statuses.
- Tailor a resume and generate a truthful cover-letter draft.
- Provide terminal analytics and local health checks.

## Technology stack

- Python 3.11+
- Requests for HTTPS JSON API integration
- CSV and JSON for local storage and caching
- python-docx and pypdf for resume processing
- Rich for terminal tables and panels
- SMTP/IMAP modules retained for self-test and read-only reply detection

## System architecture

`Candidate profile -> Market and role selection -> Public job-source adapters -> Normalisation -> Country and role filters -> Skill scoring -> Duplicate detection -> Local CSV database -> Human review -> Resume tailoring / cover-letter preparation -> Official application page`

## Public data sources

- Remote OK public JSON feed (`https://remoteok.com/api`). Original links and source names are retained.
- Remotive public jobs API (`https://remotive.com/api/remote-jobs`). The implementation caches the response for at least six hours, attributes Remotive, and retains each source link.
- Himalayas public remote-jobs API (`https://himalayas.app/jobs/api/search`), which supports country-filtered remote search for India and the United States. It returns location restrictions and application links; the app preserves source attribution. Basic use does not require an API key. Documentation: https://himalayas.app/api.
- Optional Adzuna India/US job-search API; requires an app ID and app key.
- Optional USAJOBS API for US government roles; requires a registered API key and user-agent email.

Without Adzuna credentials, India coverage is primarily remote listings from public feeds and will not include every on-site opening on Indian job portals.

## Matching logic

The user selects one or more job role families. The agent rejects senior titles such as Senior, Staff, Principal, Lead, Manager, Director, Head, VP and Architect for the early-career profile. It also rejects unrelated Sales, Account Executive, Business Development, Marketing, Recruiting and Customer Success titles. The word "analytics" by itself is not enough to match an analyst role. Remaining jobs are scored using selected title family, verified skills and junior/entry-level title signals. The score is a heuristic used for sorting, not a probability of being hired.

## Data storage

- `database/jobs.csv` stores normalised job results, target market, eligibility note, match score and review status.
- `database/source_cache/` stores API responses with per-query freshness timestamps.
- `output/customized_resumes/` stores tailored copies.
- `output/applications/` stores cover-letter drafts.

## Safety, accuracy and limitations

- No LinkedIn scraping, login automation or private profile harvesting is used.
- Recruiter emails are not guessed. A contact email is stored only when the listing's text explicitly presents it as an application/contact route; otherwise the app keeps the job and its official link without a recruiter email.
- Public APIs do not guarantee recruiter identities. This tool is a job finder and application assistant, not a guaranteed recruiter directory.
- US jobs may require US residence, citizenship, clearance, visa sponsorship or work authorization. The candidate remains located in India and no US authorization is inferred.
- Worldwide remote labels still require checking the employer's eligible countries.
- The app does not automatically submit application forms or send recruiter emails. It prepares materials and opens the application page; the candidate reviews and submits.
- The fictional demo profile remains isolated from real applications.

## Recommended search selection

For the current candidate profile, the recommended settings are:

- Market: **3 — India + United States**.
- Role groups: **1,2 — Python/Backend and Data Analytics/Power BI**.
- Add group **3 — Java/Spring Boot/Full Stack** for a broader secondary search.

## Demonstration sequence

1. Run `setup_windows.bat`, then `run_project.bat`.
2. Option 1: show candidate profile and verified skills.
3. Option 2: choose candidate 1, market 3, role groups 1,2, and a 30-day freshness window.
4. Option 3: review a discovered result, its source link, score and eligibility notes.
5. Option 4: tailor a resume against a stored listing.
6. Option 5: generate a cover-letter draft and open the official job page.
7. Option 7: show analytics.
8. Option 8: run the offline filter demonstration.

## Testing

Run `python -m unittest discover -s tests -v`. Local tests use mocked API responses and synthetic records; successful unit tests do not guarantee live API uptime or current vacancies.

## Future improvements

- Add user-managed employer ATS board identifiers for official Greenhouse/Lever/Workable career pages.
- Add optional calendar reminders for application deadlines.
- Add configurable skill weights and seniority rules.
- Add export to a spreadsheet and application-status history.
