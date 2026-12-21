"""Conservative outreach text built only from verified candidate facts."""
from __future__ import annotations
import re

def build_subject(candidate: dict, recruiter: dict) -> str:
    return f"Opportunity inquiry – {recruiter.get('role','Software Developer')} – {candidate.get('name','Candidate')}"

def build_email_body(candidate: dict, recruiter: dict) -> str:
    skills = candidate.get("verified_skills", [])
    post = (recruiter.get("job_description") or "").lower()
    # Match whole skill phrases to avoid false positives such as "SQL" inside "NoSQL".
    matched = [
        skill for skill in skills
        if re.search(r"(?<![a-z0-9])" + re.escape(skill.lower()) + r"(?![a-z0-9])", post)
    ]
    skill_line = ", ".join(matched[:6]) if matched else ", ".join(skills[:4])
    name = candidate.get("name", "Candidate")
    role = recruiter.get("role", "the opportunity")
    location = candidate.get("location", "")
    experience = candidate.get("experience", "project-based development experience")
    return (
        f"Hello {recruiter.get('recruiter_name') or 'Recruiter'},\n\n"
        f"I saw your post about the {role} opportunity. My background includes {experience}. "
        f"Relevant skills from my verified profile include {skill_line}.\n\n"
        "Please let me know whether the position is still open and whether you would be willing "
        "to review my profile. I can share additional details if useful.\n\n"
        f"Candidate: {name}\nLocation: {location}\nEmail: {candidate.get('email','')}\n"
        f"Phone: {candidate.get('phone','')}\n\n"
        f"Regards,\n{name}\n"
    )
