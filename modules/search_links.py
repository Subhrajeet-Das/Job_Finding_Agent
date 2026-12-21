"""Search links that open in the user's own browser.

Nothing here logs in, scrapes, or guesses contact details. The links only open normal search pages
(LinkedIn, Indeed, Naukri, Google...) so the user can look for jobs and for recruiters who have
publicly posted how to apply. If a site changes its URL format, a link may open a generic page;
searching by hand on that site still works.
"""
from __future__ import annotations

import re
import webbrowser
from urllib.parse import quote_plus

LOCATION = {"IN": "India", "US": "United States", "REMOTE": "Worldwide"}
TAG = {"IN": "India", "US": "United States", "REMOTE": "Remote"}


def _where(market: str) -> str:
    return "remote" if market == "REMOTE" else LOCATION[market]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def linkedin_jobs_url(term: str, market: str) -> str:
    # f_TPR=r604800 -> past week; f_E=1,2,3 -> internship, entry level, associate; sortBy=DD -> most recent
    url = ("https://www.linkedin.com/jobs/search/?keywords=" + quote_plus(term) +
           "&location=" + quote_plus(LOCATION[market]) + "&f_TPR=r604800&f_E=1%2C2%2C3&sortBy=DD")
    return url + "&f_WT=2" if market == "REMOTE" else url          # f_WT=2 -> remote only


def linkedin_hiring_posts_url(term: str, market: str) -> str:
    query = f'{term} hiring "send resume" {_where(market)}'
    return ("https://www.linkedin.com/search/results/content/?keywords=" + quote_plus(query) +
            "&datePosted=%22past-week%22&sortBy=%22date_posted%22")


def google_hiring_posts_url(term: str, market: str) -> str:
    query = f'site:linkedin.com/posts "{term}" hiring ("email" OR "send your resume" OR "@gmail.com") {_where(market)}'
    return "https://www.google.com/search?q=" + quote_plus(query) + "&tbs=qdr:w"


def indeed_url(term: str, market: str) -> str:
    host = "in.indeed.com" if market == "IN" else "www.indeed.com"
    place = "Remote" if market == "REMOTE" else LOCATION[market]
    return f"https://{host}/jobs?q={quote_plus(term)}&l={quote_plus(place)}&fromage=7"


def naukri_url(term: str) -> str:
    return f"https://www.naukri.com/{_slug(term)}-jobs?k={quote_plus(term)}&l=india"


def foundit_url(term: str) -> str:
    return f"https://www.foundit.in/srp/results?query={quote_plus(term)}&locations=India"


def job_board_links(term: str, markets) -> list[tuple[str, str]]:
    """(label, url) pairs for one role term across the selected markets."""
    markets = [m for m in dict.fromkeys(str(x).upper() for x in markets) if m in LOCATION]
    links: list[tuple[str, str]] = []
    for m in markets:
        tag = f" ({TAG[m]})" if len(markets) > 1 else ""
        links.append((f"LinkedIn jobs{tag}", linkedin_jobs_url(term, m)))
        links.append((f"LinkedIn hiring posts{tag}", linkedin_hiring_posts_url(term, m)))
        links.append((f"Google: LinkedIn posts with apply-by-email{tag}", google_hiring_posts_url(term, m)))
        links.append((f"Indeed{tag}", indeed_url(term, m)))
    if "IN" in markets:
        links.append(("Naukri (India)", naukri_url(term)))
        links.append(("Foundit (India)", foundit_url(term)))
    return links


def recruiter_links(company: str, title: str = "") -> list[tuple[str, str]]:
    """Where to look for the people at a company who handle hiring, using public pages only."""
    company = (company or "").strip()
    if not company:
        raise ValueError("Company name is required.")
    people = f'{company} recruiter OR "talent acquisition" OR "HR" OR "hiring manager"'
    posts = f"{company} hiring {title}".strip()
    google_posts = f'site:linkedin.com/posts "{company}" hiring ("email" OR "send your resume")'
    return [
        (f"LinkedIn people: recruiters / HR at {company}",
         "https://www.linkedin.com/search/results/people/?keywords=" + quote_plus(people)),
        (f"LinkedIn posts: {company} hiring",
         "https://www.linkedin.com/search/results/content/?keywords=" + quote_plus(posts) +
         "&datePosted=%22past-month%22&sortBy=%22date_posted%22"),
        (f"Google: public hiring posts mentioning {company}",
         "https://www.google.com/search?q=" + quote_plus(google_posts) + "&tbs=qdr:m"),
        (f"Google: {company} careers / contact page",
         "https://www.google.com/search?q=" + quote_plus(f'"{company}" careers contact HR')),
    ]


def open_links(urls: list[str]) -> int:
    """Open https links in the default browser; returns how many were opened."""
    opened = 0
    for url in urls:
        if url.startswith("https://") and webbrowser.open_new_tab(url):
            opened += 1
    return opened
