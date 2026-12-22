"""Fast, CPU-only native resume text extraction and regex metadata parsing.

Designed to be safe to import and execute inside a ProcessPoolExecutor on Windows
(no FastAPI, SQLAlchemy, or async dependencies).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import pymupdf
from docx import Document

logger = logging.getLogger(__name__)

# Trigger OCR fallback only for pages that yield virtually no embedded text.
MIN_NATIVE_PAGE_CHARS = 30

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?)?\d{3,4}[\s.\-]?\d{4}"
)
EXP_RE = re.compile(
    r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\b(?:\s+of\s+(?:experience|exp))?",
    re.IGNORECASE,
)
URL_RE = re.compile(r"(?:https?://|www\.|linkedin\.com|github\.com)", re.IGNORECASE)
NON_NAME_HINTS = {
    "resume",
    "curriculum",
    "vitae",
    "cv",
    "profile",
    "summary",
    "contact",
    "objective",
    "experience",
    "education",
    "skills",
    "projects",
    "page",
}

# Curated keyword list for instant Stage 1 skill extraction (case-insensitive).
SKILL_KEYWORDS: tuple[str, ...] = (
    # Languages
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "C", "Go", "Golang",
    "Rust", "Ruby", "PHP", "Swift", "Kotlin", "Scala", "R", "MATLAB", "SQL", "Bash",
    "Shell", "PowerShell", "Perl", "Dart",
    # Web & Frameworks
    "React", "Next.js", "Vue", "Angular", "Svelte", "Node.js", "Express", "NestJS",
    "FastAPI", "Django", "Flask", "Spring Boot", "Spring", ".NET", "ASP.NET",
    "Laravel", "Ruby on Rails", "GraphQL", "REST", "REST API", "gRPC", "HTML", "CSS",
    "Tailwind CSS", "Bootstrap", "Sass", "Redux",
    # Data & AI/ML
    "Machine Learning", "Deep Learning", "NLP", "Natural Language Processing",
    "Computer Vision", "PyTorch", "TensorFlow", "Keras", "Scikit-learn", "Pandas",
    "NumPy", "SciPy", "Matplotlib", "Seaborn", "Hugging Face", "LangChain", "LLM",
    "RAG", "OpenAI", "Ollama", "Spark", "PySpark", "Hadoop", "Airflow", "dbt",
    "ETL", "Data Engineering", "Data Science", "Data Analysis", "Power BI", "Tableau",
    "Excel", "Looker", "Statistics",
    # Databases
    "PostgreSQL", "Postgres", "MySQL", "SQLite", "SQL Server", "Oracle", "MongoDB",
    "Redis", "Elasticsearch", "Cassandra", "DynamoDB", "Firebase", "Supabase",
    "Snowflake", "BigQuery", "Redshift", "pgvector", "Neo4j", "Kafka", "RabbitMQ",
    # Cloud & DevOps
    "AWS", "Azure", "GCP", "Google Cloud", "Docker", "Kubernetes", "Terraform",
    "Ansible", "Jenkins", "GitHub Actions", "GitLab CI", "CI/CD", "Linux", "Nginx",
    "Prometheus", "Grafana", "ELK", "Git", "GitHub", "GitLab", "Bitbucket",
    # Mobile & Testing & Other
    "React Native", "Flutter", "Android", "iOS", "Selenium", "Playwright", "Cypress",
    "Pytest", "Jest", "JUnit", "Figma", "Jira", "Agile", "Scrum", "Kanban",
    "Microservices", "System Design", "Cybersecurity", "OAuth", "JWT",
    # Business / Non-tech HR roles
    "Sales", "Marketing", "SEO", "SEM", "CRM", "Salesforce", "HubSpot",
    "Project Management", "Product Management", "Business Analysis", "Recruiting",
    "HR", "Human Resources", "Talent Acquisition", "Accounting", "Finance",
    "Communication", "Leadership",
)

# Pre-compile regex patterns safely (handles C++, C#, .NET, Node.js, etc.).
_SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = []
for _skill in SKILL_KEYWORDS:
    escaped = re.escape(_skill)
    pattern = re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)
    _SKILL_PATTERNS.append((_skill, pattern))


def _try_ocr_page(page: pymupdf.Page) -> str:
    """Attempt OCR on a scanned PDF page only when available; never crash if missing."""
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
        import io

        pix = page.get_pixmap(dpi=150)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img) or ""
    except ImportError:
        return ""
    except Exception:
        return ""


def extract_text_smart(file_path: str) -> tuple[str, int]:
    """Extract text natively; trigger OCR only on pages with minimal embedded text.

    Returns (extracted_text, ocr_pages_count).
    """
    ext = os.path.splitext(file_path)[1].lower()
    ocr_pages = 0

    if ext == ".pdf":
        parts: list[str] = []
        with pymupdf.open(file_path) as pdf:
            for page in pdf:
                page_text = page.get_text("text") or ""
                if len(page_text.strip()) < MIN_NATIVE_PAGE_CHARS:
                    ocr_text = _try_ocr_page(page)
                    if ocr_text.strip():
                        page_text = ocr_text
                        ocr_pages += 1
                if page_text.strip():
                    parts.append(page_text)
        return "\n".join(parts).strip(), ocr_pages

    if ext == ".docx":
        document = Document(file_path)
        parts = [p.text for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    parts.append(row_text)
        return "\n".join(parts).strip(), 0

    raise ValueError(f"Unsupported file format: {ext}")


def _clean_filename_to_name(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(filename))[0]
    # Strip optional 8-char hex prefix added when storing files.
    stem = re.sub(r"^[0-9a-f]{8}_", "", stem)
    stem = re.sub(r"[\-_.]+", " ", stem)
    stem = re.sub(r"\b(resume|cv|final|updated|v\d+)\b", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem.title()[:120] if stem else "Unknown"


def extract_candidate_name(text: str, filename: str) -> str:
    for line in text.splitlines()[:12]:
        candidate = re.sub(r"\s+", " ", line).strip(" |-•:\t")
        if not candidate or len(candidate) < 2 or len(candidate) > 60:
            continue
        if EMAIL_RE.search(candidate) or URL_RE.search(candidate):
            continue
        if any(ch.isdigit() for ch in candidate):
            continue
        words = candidate.split()
        if not (1 <= len(words) <= 4):
            continue
        if any(w.lower().strip(",.") in NON_NAME_HINTS for w in words):
            continue
        if re.fullmatch(r"[A-Za-z][A-Za-z.'\- ]+", candidate):
            return candidate.title() if candidate.isupper() else candidate
    return _clean_filename_to_name(filename)


def extract_email(text: str) -> str | None:
    match = EMAIL_RE.search(text)
    return match.group(0).lower() if match else None


def extract_phone(text: str) -> str | None:
    for match in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if 7 <= len(digits) <= 15:
            return match.group(0).strip()
    return None


def extract_experience_years(text: str) -> float:
    years: list[float] = []
    for match in EXP_RE.finditer(text):
        try:
            val = float(match.group(1))
        except ValueError:
            continue
        if 0.0 <= val <= 50.0:
            years.append(val)
    return max(years) if years else 0.0


def extract_skills(text: str) -> list[str]:
    found: list[str] = []
    seen_lower: set[str] = set()
    for skill, pattern in _SKILL_PATTERNS:
        if skill.lower() in seen_lower:
            continue
        if pattern.search(text):
            found.append(skill)
            seen_lower.add(skill.lower())
    return found


def build_fallback_summary(text: str, skills: list[str], experience_years: float) -> str:
    """Short non-LLM summary so UI cards and dossiers look complete before enrichment."""
    parts: list[str] = []
    if experience_years > 0:
        exp_str = f"{experience_years:g} yrs experience"
        parts.append(exp_str)
    if skills:
        parts.append(f"Skills: {', '.join(skills[:8])}")
    if parts:
        return " · ".join(parts)
    snippet = re.sub(r"\s+", " ", text).strip()[:240]
    return snippet


def parse_resume_file_fast(file_path: str, filename: str) -> dict[str, Any]:
    """Full Stage 1 worker entrypoint executed inside ProcessPoolExecutor."""
    raw_text, ocr_pages = extract_text_smart(file_path)
    skills = extract_skills(raw_text)
    experience_years = extract_experience_years(raw_text)
    return {
        "raw_text": raw_text,
        "candidate_name": extract_candidate_name(raw_text, filename),
        "email": extract_email(raw_text),
        "phone": extract_phone(raw_text),
        "skills": skills,
        "experience_years": experience_years,
        "summary": build_fallback_summary(raw_text, skills, experience_years),
        "ocr_pages": ocr_pages,
    }
