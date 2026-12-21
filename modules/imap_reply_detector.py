"""Read-only Gmail IMAP reply detector using In-Reply-To and References headers."""
from __future__ import annotations
import email
import imaplib
import os
import re
from datetime import datetime, timedelta
from email.utils import parseaddr
from modules.storage import load_history, mark_replied_by_message_ids

MSGID_RE = re.compile(r"<[^<>\s]+>")

def extract_message_ids(value: str | None) -> set[str]:
    if not value:
        return set()
    return {x.strip("<>").lower() for x in MSGID_RE.findall(value)}

def check_replies() -> dict:
    username = os.getenv("GMAIL_EMAIL", "").strip()
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not username or not password:
        from modules.env_loader import env_status
        raise RuntimeError("Gmail credentials were not loaded from .env.\n  " + "\n  ".join(env_status()))
    sent = [r for r in load_history() if r.get("email_sent_status") == "sent" and r.get("replied","0") != "1"]
    dates = []
    for row in sent:
        try:
            dates.append(datetime.fromisoformat(row["timestamp"]))
        except Exception:
            pass
    since = min(dates).date() if dates else (datetime.now() - timedelta(days=30)).date()
    client = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    scanned = matched = 0
    senders = set()
    try:
        try:
            client.login(username, password)
        except imaplib.IMAP4.error as exc:
            raise RuntimeError(
                "Gmail rejected the login. Use a 16-character App Password (Google Account > Security > "
                "2-Step Verification > App passwords) for the SAME account as GMAIL_EMAIL; "
                "create a new one if it was revoked or you changed your Google password. "
                f"Server said: {exc}") from exc
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Gmail INBOX could not be opened read-only.")
        status, data = client.search(None, "SINCE", since.strftime("%d-%b-%Y"))
        if status != "OK":
            return {"since": str(since), "scanned": 0, "matched": 0, "senders": []}
        nums = data[0].split() if data and data[0] else []
        known = set()
        for row in sent:
            for f in ("message_id", "last_followup_message_id"):
                if row.get(f):
                    known.add(row[f].strip("<>").lower())
        for number in nums:
            status, payload = client.fetch(number, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE IN-REPLY-TO REFERENCES)])")
            if status != "OK":
                continue
            for part in payload:
                if not isinstance(part, tuple):
                    continue
                scanned += 1
                msg = email.message_from_bytes(part[1])
                refs = extract_message_ids(msg.get("In-Reply-To")) | extract_message_ids(msg.get("References"))
                if refs & known:
                    changed = mark_replied_by_message_ids(refs)
                    matched += changed
                    senders.add(parseaddr(msg.get("From", ""))[1].lower())
        return {"since": str(since), "scanned": scanned, "matched": matched, "senders": sorted(senders), "mode": "read-only"}
    finally:
        try:
            client.logout()
        except Exception:
            pass
