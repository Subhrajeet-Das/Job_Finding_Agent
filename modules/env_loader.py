"""Small .env loader; never prints or logs secret values."""
from pathlib import Path
import os
import re

def read_env_text(env_path: Path) -> str:
    """Decode .env even if Windows saved it as UTF-16 (common with Notepad / PowerShell redirects)."""
    raw = env_path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    text = raw.decode("utf-8-sig", errors="replace")
    return text.replace("\x00", "")


def parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"') and value.count(value[0]) >= 2:
            value = value[1:value.index(value[0], 1)]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        if key:
            values[key] = value
    return values


def load_env(path: Path | None = None) -> None:
    env_path = path or Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    for key, value in parse_env(read_env_text(env_path)).items():
        # A variable that exists but is EMPTY (e.g. set blank in Windows) must not block the .env value.
        if not os.environ.get(key):
            os.environ[key] = value


def env_status(keys=("GMAIL_EMAIL", "GMAIL_APP_PASSWORD", "GEMINI_API_KEY")) -> list[str]:
    """Human-readable, secret-free report of what was loaded."""
    env_path = Path(__file__).resolve().parents[1] / ".env"
    lines = [f".env path read: {env_path} ({'found' if env_path.exists() else 'NOT FOUND'})"]
    for key in keys:
        value = os.environ.get(key, "")
        if key == "GMAIL_APP_PASSWORD":
            n = len(value.replace(" ", ""))
            note = "set" if n == 16 else (f"set but {n} characters (a Google app password is exactly 16)" if n else "EMPTY / missing")
        else:
            note = "set" if value.strip() else "EMPTY / missing"
        lines.append(f"{key}: {note}")
    return lines


def migrate_employment_types_setting(path: Path | None = None) -> bool:
    """Upgrade an old C2C-only .env setting while preserving other values.

    A missing setting receives the four-type default. An existing custom list
    other than C2C-only is respected. Returns True only when the file changed.
    """
    env_path = path or Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return False

    import re

    content = env_path.read_text(encoding="utf-8-sig", errors="replace")
    pattern = r"(?m)^([ \t]*ACCEPTED_EMPLOYMENT_TYPES[ \t]*=)(.*)$"
    matches = list(re.finditer(pattern, content))
    replacement = "ACCEPTED_EMPLOYMENT_TYPES=C2C,W2,FULL_TIME,CONTRACT"

    if not matches:
        updated = content.rstrip("\r\n") + "\n" + replacement + "\n"
    else:
        values = [match.group(2).strip().upper() for match in matches]
        if not all(value == "C2C" for value in values):
            return False
        updated = re.sub(pattern, replacement, content)

    if updated == content:
        return False
    env_path.write_text(updated, encoding="utf-8", newline="\n")
    return True
