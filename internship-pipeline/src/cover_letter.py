"""Generate a tailored cover letter per role.

Two modes:
  - llm:      uses the Anthropic API (requires ANTHROPIC_API_KEY). Best quality.
  - template: deterministic, free, decent. Falls back here if no API key.
"""
from __future__ import annotations
import os
import textwrap

from .scrapers import Job
from .resume_parser import Resume


TEMPLATE = """\
Dear {company} Hiring Team,

I'm {name}, and I'm applying for the {role} position at {company}. {hook}

A bit about my background: my strongest areas are {top_skills}. {skill_match_sentence} You can see my work on GitHub at {github} and a few selected projects at {portfolio}.

What draws me to {company} specifically: {company_hook}

I'd love the chance to contribute. My resume is attached, and I'm available for interviews on short notice.

Best regards,
{name}
{email}{phone_line}
"""


def _phone_line(phone: str | None) -> str:
    return f"\n{phone}" if phone else ""


def _top_skills(skills: list[str], n: int = 5) -> str:
    if not skills:
        return "full-stack web development"
    return ", ".join(skills[:n])


def _skill_match_sentence(jd: str, applicant_skills: list[str]) -> str:
    jd_lower = jd.lower()
    matches = [s for s in applicant_skills if s.lower() in jd_lower]
    if not matches:
        return "I'm a fast learner and excited to pick up your stack."
    if len(matches) == 1:
        return f"I noticed the role uses {matches[0]}, which I've worked with extensively."
    head = ", ".join(matches[:3])
    return f"I noticed the role uses {head} — all of which are part of my day-to-day toolkit."


def _company_hook(company: str, yc_batch: str | None, tags: list[str] | None) -> str:
    tags = tags or []
    if yc_batch:
        return (f"the engineering culture YC alumni like {company} tend to have — "
                f"small teams, fast iteration, ownership over real product surface area "
                f"from day one — is exactly the environment I learn fastest in.")
    if "india" in tags:
        return (f"{company} is solving problems at India-scale, and I want to work on "
                f"systems that touch millions of users from the very first commit.")
    if "ai" in tags:
        return (f"the pace of work at {company} on real-world AI infrastructure is "
                f"unmatched, and I want to be in the room where those systems are built.")
    if "devtools" in tags:
        return (f"{company} makes tools I actually use, and contributing to something that "
                f"other engineers rely on is the kind of leverage I want early in my career.")
    return (f"{company} consistently ships work that engineers I respect talk about — "
            f"that's the signal I optimize my early career around.")


def template_letter(job: Job, resume: Resume, github: str, portfolio: str) -> str:
    hook = "I came across the listing while searching for SDE intern roles where I can contribute to production systems."
    return TEMPLATE.format(
        company=job.company,
        name=resume.name or "[Your Name]",
        role=job.title,
        hook=hook,
        top_skills=_top_skills(resume.all_skills),
        skill_match_sentence=_skill_match_sentence(job.description, resume.all_skills),
        github=github or "[your GitHub]",
        portfolio=portfolio or "[your portfolio]",
        company_hook=_company_hook(job.company, job.yc_batch, job.tags),
        email=resume.email or "[your email]",
        phone_line=_phone_line(resume.phone),
    )


# ----- LLM mode -----------------------------------------------------------

_LLM_SYSTEM = """\
You are writing concise, sincere cover letters for a software engineering internship applicant.
Voice: confident but not arrogant, specific not generic, ~180 words.
Rules:
- Open with one line stating the role and a *specific* reason this company.
- One short paragraph linking the candidate's actual skills to the JD (cite the JD).
- One short paragraph on a project or experience from the resume (be specific — use real project names if available).
- Close with availability and a sign-off.
- No filler phrases ("I am writing to express my interest"), no superlatives ("incredible opportunity"), no bullet points.
- Plain text, no markdown.
"""


def llm_letter(job: Job, resume: Resume, github: str, portfolio: str) -> str | None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:
        from anthropic import Anthropic
    except ImportError:
        return None

    client = Anthropic(api_key=api_key)
    user_prompt = textwrap.dedent(f"""\
        COMPANY: {job.company}{' (YC ' + job.yc_batch + ')' if job.yc_batch else ''}
        ROLE: {job.title}
        LOCATION: {job.location}

        JOB DESCRIPTION (excerpt):
        {job.description[:2500]}

        APPLICANT NAME: {resume.name or 'the applicant'}
        APPLICANT EMAIL: {resume.email or ''}
        GITHUB: {github}
        PORTFOLIO: {portfolio}

        RESUME TEXT (excerpt — use real projects and details from this):
        {resume.raw_text[:3000]}

        Write the cover letter now. Plain text only.
    """)

    try:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=600,
            system=_LLM_SYSTEM,
            messages=[{"role": "user", "content": user_prompt}],
        )
        # Concatenate text blocks
        parts = [b.text for b in msg.content if getattr(b, "type", "") == "text"]
        return "\n".join(parts).strip()
    except Exception as e:
        print(f"[cover_letter] LLM error: {e}; falling back to template.")
        return None


def generate(job: Job, resume: Resume, github: str, portfolio: str,
             prefer_llm: bool = True) -> tuple[str, str]:
    """Returns (cover_letter_text, mode_used)."""
    if prefer_llm:
        letter = llm_letter(job, resume, github, portfolio)
        if letter:
            return letter, "llm"
    return template_letter(job, resume, github, portfolio), "template"
