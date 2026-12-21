"""Conservative resume tailoring: preserves source content and adds a compact, truthful role alignment."""
from __future__ import annotations

import re
import os
import json
import urllib.request
from datetime import datetime
from pathlib import Path


# These aliases map job-description terms to the exact, conservative label held
# in the candidate's verified profile.  For example, a JD asking for Power BI
# can match the candidate's verified "Power BI fundamentals" level, but the
# output never upgrades that to advanced/professional Power BI experience.
_SKILL_JOB_PATTERNS: dict[str, tuple[str, ...]] = {
    "Power BI fundamentals": (r"\bpower\s*bi\b",),
    "DAX fundamentals": (r"\bdax\b",),
    "REST APIs": (r"\brest(?:ful)?\s+apis?\b", r"\brest\s+api\b"),
    "Exploratory Data Analysis": (r"\bexploratory\s+data\s+analysis\b", r"\beda\b"),
    "Data Cleaning": (r"\bdata\s+cleaning\b", r"\bcleaning\s+data\b"),
}

_TITLE_LABEL_RE = re.compile(
    r"(?im)^\s*(?:job\s*title|position(?:\s*title)?|role|opening|title)\s*[:\-–]\s*(?P<title>[^\r\n]{3,120})\s*$"
)
_PLACEHOLDER_RE = re.compile(
    r"\[(?:\s*(?:paste|insert|use\s+the\s+actual|actual\s+requirement|actual\s+experience|company\s+name|actual\s+company|fill\s+in)\b[^\]]*)\]",
    re.IGNORECASE,
)


def _read_docx_text(path: Path) -> str:
    """Extract paragraph and table text; skills are commonly stored in tables."""
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                value = cell.text.strip()
                if value:
                    parts.append(value)
    # Textboxes are not exposed by python-docx's high-level API; paragraphs and
    # tables cover the bundled candidate resumes.
    return "\n".join(parts)


def _read_pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _clean_title(value: str) -> str:
    title = re.sub(r"\s+", " ", value).strip(" \t-–|:;,.\u2022")
    # Remove common trailing metadata that is often attached to a title line.
    title = re.split(r"\s+[|•]\s+", title, maxsplit=1)[0].strip()
    return title[:100]


def extract_target_role(job_description: str, fallback_role: str = "Relevant opportunity") -> tuple[str, str]:
    """Return (role, source), preferring an explicitly labelled JD title."""
    text = (job_description or "").strip()
    match = _TITLE_LABEL_RE.search(text)
    if match:
        title = _clean_title(match.group("title"))
        if title:
            return title, "job_description"

    # If the first meaningful line itself looks like a concise title, use it.
    ignored_prefixes = (
        "company:", "location:", "employment type:", "employment types:",
        "responsibilities:", "required skills:", "experience:", "about us:",
    )
    for line in text.splitlines():
        candidate = _clean_title(line)
        if not candidate:
            continue
        if len(candidate) <= 75 and not candidate.casefold().startswith(ignored_prefixes):
            if not re.search(r"\b(?:we are|we're|our team|responsibilities|requirements)\b", candidate, re.I):
                # Avoid selecting generic labels or bullet points as a title.
                if not candidate.endswith((":", ".")) and len(candidate.split()) <= 9:
                    return candidate, "job_description_first_line"
        break

    default = _clean_title(fallback_role) or "Relevant opportunity"
    return default, "candidate_default"


def _skill_is_in_text(skill: str, text_lower: str) -> bool:
    patterns = _SKILL_JOB_PATTERNS.get(skill, (rf"\b{re.escape(skill)}\b",))
    return any(re.search(pattern, text_lower, flags=re.IGNORECASE) for pattern in patterns)


def _verified_skill_matches(candidate: dict, job_description: str, resume_text: str) -> list[str]:
    jd = job_description.casefold()
    resume = resume_text.casefold()
    matches: list[str] = []
    for skill in candidate.get("verified_skills", []):
        # A skill must be verified in BOTH the candidate profile and the source
        # resume.  The JD alias only affects matching, never the displayed level.
        if skill.casefold() not in resume:
            continue
        if _skill_is_in_text(skill, jd):
            matches.append(skill)
    return matches


def _rank_verified_skills_with_gemini(matched_skills: list[str], job_description: str) -> list[str]:
    """Optionally rank only whitelisted skills; deterministic overlap is the fallback."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or not matched_skills:
        return matched_skills
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        "Rank the most relevant skills for the job from this exact allowed list. "
        'Return JSON only: {"skills": [..]}. Never add, remove, or modify a skill. '
        "The list is already verified against the candidate's source resume. "
        f"Allowed skills: {json.dumps(matched_skills)}\n"
        f"Job description:\n{job_description[:7000]}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            data = json.loads(response.read().decode("utf-8"))
        raw = data["candidates"][0]["content"]["parts"][0]["text"]
        selected = json.loads(raw).get("skills", [])
        allowed = {item.casefold(): item for item in matched_skills}
        ranked: list[str] = []
        for item in selected:
            key = str(item).casefold()
            if key in allowed and allowed[key] not in ranked:
                ranked.append(allowed[key])
        return ranked or matched_skills
    except Exception:
        return matched_skills


def _add_compact_alignment(doc, target_role: str, matched_skills: list[str]) -> None:
    """Append a compact, inline alignment note rather than forcing a blank page."""
    from docx.shared import Pt, RGBColor

    heading = doc.add_paragraph()
    heading.paragraph_format.space_before = Pt(5)
    heading.paragraph_format.space_after = Pt(1)
    heading.paragraph_format.keep_with_next = True
    run = heading.add_run("TARGET ROLE: ")
    run.bold = True
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(20, 67, 101)
    role_run = heading.add_run(target_role)
    role_run.bold = True
    role_run.font.size = Pt(9)
    role_run.font.color.rgb = RGBColor(20, 67, 101)

    detail = doc.add_paragraph()
    detail.paragraph_format.space_before = Pt(0)
    detail.paragraph_format.space_after = Pt(2)
    detail.paragraph_format.keep_together = True
    label = detail.add_run("Verified skill overlap: ")
    label.bold = True
    label.font.size = Pt(8)
    label.font.color.rgb = RGBColor(70, 78, 88)
    value = ", ".join(matched_skills) if matched_skills else "None identified; review the job requirements manually."
    value_run = detail.add_run(value)
    value_run.font.size = Pt(8)
    value_run.font.color.rgb = RGBColor(70, 78, 88)


def tailor_resume(
    resume_path: str | Path,
    job_description: str,
    candidate: dict,
    ai_enabled: bool = True,
    output_dir: str | Path | None = None,
) -> dict:
    source = Path(resume_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Resume not found: {source}")
    jd = (job_description or "").strip()
    if len(jd) < 40:
        raise ValueError("Please paste a complete job description (at least 40 characters).")
    if _PLACEHOLDER_RE.search(jd):
        raise ValueError("The job description still contains placeholder text in square brackets. Replace it with the actual recruiter details before tailoring.")
    if source.suffix.lower() not in {".docx", ".pdf"}:
        raise ValueError("Resume must be a DOCX or PDF.")

    content = _read_docx_text(source) if source.suffix.lower() == ".docx" else _read_pdf_text(source)
    if not content.strip():
        raise ValueError("Could not extract readable text from the source resume.")

    target_role, target_role_source = extract_target_role(jd, candidate.get("primary_role", "Relevant opportunity"))
    matched = _verified_skill_matches(candidate, jd, content)
    if ai_enabled:
        matched = _rank_verified_skills_with_gemini(matched, jd)

    outdir = (
        Path(output_dir).expanduser()
        if output_dir is not None
        else Path(__file__).resolve().parents[1] / "output" / "customized_resumes"
    )
    outdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_docx = outdir / f"{source.stem}_tailored_{stamp}.docx"

    from docx import Document
    if source.suffix.lower() == ".docx":
        doc = Document(str(source))
    else:
        # A PDF cannot preserve its editable source layout.  Preserve extracted
        # content in an editable document and label the conversion honestly.
        doc = Document()
        doc.add_heading(candidate.get("name", "Candidate"), 0)
        note = doc.add_paragraph("SOURCE PDF TEXT CONVERSION — VERIFY FORMATTING BEFORE USE")
        if note.runs:
            note.runs[0].italic = True
        for line in content.splitlines():
            if line.strip():
                doc.add_paragraph(line.strip())

    _add_compact_alignment(doc, target_role, matched)
    doc.save(out_docx)

    out_pdf = outdir / f"{source.stem}_tailored_{stamp}.pdf"
    pdf_status = "PDF export not configured"
    try:
        from docx2pdf import convert
        convert(str(out_docx), str(out_pdf))
        if out_pdf.exists():
            pdf_status = "PDF exported"
    except Exception as exc:
        pdf_status = f"PDF export unavailable: {type(exc).__name__}"

    return {
        "docx": str(out_docx),
        "pdf": str(out_pdf) if out_pdf.exists() else "",
        "matched_skills": matched,
        "target_role": target_role,
        "target_role_source": target_role_source,
        "pdf_status": pdf_status,
        "source_preserved": True,
    }
