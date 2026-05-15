"""Parse a resume PDF: extract text and structured fields."""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from pypdf import PdfReader


# Keyword bank used both for skill extraction and for matching against job descriptions.
SKILL_BANK = {
    "languages": [
        "python", "javascript", "typescript", "java", "c++", "c#", "go", "golang",
        "rust", "ruby", "php", "swift", "kotlin", "scala", "r", "sql", "bash",
    ],
    "frontend": [
        "react", "vue", "angular", "svelte", "next.js", "nextjs", "nuxt", "remix",
        "tailwind", "css", "html", "redux", "webpack", "vite", "sass", "styled-components",
    ],
    "backend": [
        "node.js", "nodejs", "django", "flask", "fastapi", "express", "nestjs",
        "spring", "rails", "graphql", "rest", "grpc", "postgres", "postgresql",
        "mysql", "mongodb", "redis", "kafka", "rabbitmq", "elasticsearch",
    ],
    "devops": [
        "docker", "kubernetes", "k8s", "aws", "gcp", "azure", "terraform", "jenkins",
        "github actions", "circleci", "gitlab ci", "ansible",
    ],
    "ml": [
        "pytorch", "tensorflow", "scikit-learn", "sklearn", "pandas", "numpy",
        "huggingface", "transformers", "langchain", "llm",
    ],
    "mobile": ["react native", "flutter", "swiftui", "android", "ios"],
}


@dataclass
class Resume:
    raw_text: str
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    skills: dict[str, list[str]] = field(default_factory=dict)
    all_skills: list[str] = field(default_factory=list)
    pdf_path: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _extract_text(pdf_path: str) -> str:
    reader = PdfReader(pdf_path)
    chunks = []
    for page in reader.pages:
        try:
            chunks.append(page.extract_text() or "")
        except Exception:
            continue
    return "\n".join(chunks)


def _extract_email(text: str) -> str | None:
    m = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text)
    return m.group(0) if m else None


def _extract_phone(text: str) -> str | None:
    # Match international or Indian phone numbers
    m = re.search(
        r"(\+?\d{1,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}",
        text,
    )
    return m.group(0).strip() if m else None


def _extract_name(text: str) -> str | None:
    # Heuristic: top of resume usually has the name as a short Title Case line.
    for line in text.splitlines()[:10]:
        line = line.strip()
        if not line or "@" in line or any(c.isdigit() for c in line):
            continue
        words = line.split()
        if not (2 <= len(words) <= 4):
            continue
        if all(w[0].isupper() for w in words if w):
            return line
    return None


def _extract_skills(text: str) -> tuple[dict[str, list[str]], list[str]]:
    lower = text.lower()
    found: dict[str, list[str]] = {}
    flat: list[str] = []
    for category, skills in SKILL_BANK.items():
        hits = []
        for s in skills:
            # Word-boundary match where possible (handles c++, node.js etc.)
            pattern = re.escape(s)
            if re.search(rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])", lower):
                hits.append(s)
        if hits:
            found[category] = hits
            flat.extend(hits)
    return found, flat


def parse_resume(pdf_path: str | Path) -> Resume:
    pdf_path = str(pdf_path)
    text = _extract_text(pdf_path)
    skills, flat = _extract_skills(text)
    return Resume(
        raw_text=text,
        name=_extract_name(text),
        email=_extract_email(text),
        phone=_extract_phone(text),
        skills=skills,
        all_skills=flat,
        pdf_path=pdf_path,
    )


if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        print("Usage: python -m src.resume_parser path/to/resume.pdf")
        sys.exit(1)
    r = parse_resume(sys.argv[1])
    out = r.to_dict()
    out["raw_text"] = out["raw_text"][:500] + "..."  # truncate for readability
    print(json.dumps(out, indent=2))
