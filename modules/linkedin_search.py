"""Open LinkedIn search pages for manual, user-controlled research.

This module intentionally does not automate login, scrape profiles/posts, or
collect contact data. The user copies publicly offered job/post information
into the app or imports a CSV they prepared.
"""
from __future__ import annotations
import webbrowser
from urllib.parse import quote_plus
from config import LINKEDIN_BASE


def build_content_search_url(query: str) -> str:
    query = (query or "").strip()
    if not query:
        raise ValueError("Search query cannot be empty.")
    return f"{LINKEDIN_BASE}/search/results/content/?keywords={quote_plus(query)}"


def open_linkedin_search(query: str) -> tuple[str, bool]:
    url = build_content_search_url(query)
    opened = bool(webbrowser.open_new_tab(url))
    return url, opened
