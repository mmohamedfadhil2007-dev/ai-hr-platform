"""Fast native resume text extraction, RapidOCR scanned-PDF fallback, and regex parsing.

Designed for safe execution inside a ThreadPoolExecutor on Windows (PyMuPDF releases
the GIL; RapidOCR uses a lazily initialized singleton guarded by locks).
"""

from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any

import pymupdf
from docx import Document

logger = logging.getLogger(__name__)

# Trigger OCR fallback only for pages that yield virtually no embedded text.
MIN_NATIVE_PAGE_CHARS = 30
# 250 DPI produces much cleaner inter-word spacing on RapidOCR v3 than 150-200 DPI.
OCR_DPI = 250
# Keep ONNX Runtime CPU threads bounded so 2 concurrent OCR workers share CPU smoothly.
ONNX_INTRA_OP_THREADS = 3
ONNX_INTER_OP_THREADS = 1

_ocr_engine: Any = None
_ocr_unavailable = False
_ocr_init_lock = threading.Lock()
_ocr_call_semaphore = threading.Semaphore(2)
_ort_patched = False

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
    "sample",
    "template",
    "designer",
    "developer",
    "engineer",
    "manager",
    "director",
    "crew",
    "member",
    "sales",
    "marketing",
    "web",
    "software",
    "analyst",
    "consultant",
    "specialist",
    "driving",
    "license",
    "licence",
    "passport",
    "certificate",
    "certification",
    "solutions",
    "services",
    "systems",
    "technologies",
    "technology",
    "company",
    "corporation",
    "corp",
    "inc",
    "llc",
    "ltd",
    "group",
    "global",
    "international",
    "agency",
    "university",
    "college",
    "school",
    "institute",
    "hospital",
    "street",
    "avenue",
    "road",
    "highway",
    "court",
    "lane",
    "career",
    "professional",
    "personal",
    "details",
    "information",
    "references",
    "languages",
    "interests",
    "hobbies",
    "achievements",
    "awards",
    "publications",
    "employment",
    "history",
    "work",
    "qualification",
    "qualifications",
}

PLACEHOLDER_NAMES = {
    "first last",
    "your name",
    "full name",
    "candidate name",
    "name surname",
    "insert name",
    "enter name",
    "first name",
    "last name",
    "unknown",
    "pending",
    "none",
    "null",
    "n/a",
    "na",
    "tbd",
    "anonymous",
    "applicant",
    "candidate",
}

GENERIC_FILENAME_STEMS = {
    "image",
    "img",
    "scan",
    "scanned",
    "doc",
    "document",
    "resume",
    "cv",
    "file",
    "upload",
    "page",
    "pdf",
    "docx",
    "untitled",
    "download",
    "screenshot",
    "photo",
    "copy",
    "sample",
    "template",
    "test",
    "final",
    "updated",
    "new",
}

# Common non-splitting prefixes in names like McDonald / MacLeod / DeSilva.
_CAMEL_KEEP_PREFIXES = ("mc", "mac")
_STATE_SUFFIX_RE = re.compile(r",\s*[A-Z]{2}\b")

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


def _patch_rapidocr_threads() -> None:
    """Bound ONNXRuntime thread count inside RapidOCR 1.2.3 (not exposed in its config.yaml)."""
    global _ort_patched
    if _ort_patched:
        return
    try:
        import rapidocr_onnxruntime.utils as rutils  # type: ignore

        orig_init = rutils.InferenceSession

        def _capped_session(path: Any, sess_options: Any = None, providers: Any = None, **kwargs: Any) -> Any:
            if sess_options is not None:
                sess_options.intra_op_num_threads = ONNX_INTRA_OP_THREADS
                sess_options.inter_op_num_threads = ONNX_INTER_OP_THREADS
            return orig_init(path, sess_options=sess_options, providers=providers, **kwargs)

        rutils.InferenceSession = _capped_session
        _ort_patched = True
    except Exception:
        pass


def _normalize_ocr_text(text: str) -> str:
    """Restore obvious missing spaces in RapidOCR output without corrupting emails/URLs."""
    # Protect emails and URLs with placeholders before spacing adjustments.
    protected: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        idx = len(protected)
        protected.append(match.group(0))
        return chr(0xE000 + idx)

    work = EMAIL_RE.sub(_stash, text)
    work = URL_RE.sub(_stash, work)

    # Space between punctuation and immediately following letter (e.g. "goals.Designed" -> "goals. Designed").
    work = re.sub(r"([.,;:])([A-Za-z])", r"\1 \2", work)
    # Space between lowercase and CamelCase word start (e.g. "WebDesigner" -> "Web Designer").
    work = re.sub(r"([a-z])([A-Z][a-z])", r"\1 \2", work)
    # Space around digit+plus tokens (e.g. "with6+years" -> "with 6+ years").
    work = re.sub(r"([A-Za-z])(\d+\+?)", r"\1 \2", work)
    work = re.sub(r"(\d+\+?)([A-Za-z])", r"\1 \2", work)
    # Collapse repeated spaces inside lines while preserving newlines.
    work = "\n".join(re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in work.splitlines())

    for idx, original in enumerate(protected):
        work = work.replace(chr(0xE000 + idx), original)
    return work


def _get_rapid_ocr() -> Any:
    global _ocr_engine, _ocr_unavailable
    if _ocr_engine is not None:
        return _ocr_engine
    if _ocr_unavailable:
        return None
    with _ocr_init_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        if _ocr_unavailable:
            return None
        try:
            _patch_rapidocr_threads()
            from rapidocr_onnxruntime import RapidOCR  # type: ignore

            engine = RapidOCR()
            # Disable 180-deg angle classifier on upright resumes (~20% faster CPU OCR).
            engine.use_angle_cls = False
            _ocr_engine = engine
            return _ocr_engine
        except ImportError:
            _ocr_unavailable = True
            return None
        except Exception as exc:
            logger.warning("Failed to initialize RapidOCR: %s", exc)
            _ocr_unavailable = True
            return None


def _join_ocr_boxes(result: list[Any]) -> str:
    """Group OCR boxes into visual lines and join adjacent boxes with explicit spaces."""
    if not result:
        return ""
    items: list[tuple[float, float, float, str]] = []
    for entry in result:
        if len(entry) < 2:
            continue
        box, txt = entry[0], str(entry[1]).strip()
        if not txt:
            continue
        ys = [float(pt[1]) for pt in box]
        xs = [float(pt[0]) for pt in box]
        y_center = sum(ys) / len(ys)
        h = max(ys) - min(ys) or 12.0
        items.append((y_center, min(xs), h, txt))

    if not items:
        return ""

    items.sort(key=lambda t: (t[0], t[1]))
    lines: list[list[tuple[float, float, float, str]]] = [[items[0]]]
    for item in items[1:]:
        prev_y = lines[-1][0][0]
        tol = max(lines[-1][0][2], item[2]) * 0.6
        if abs(item[0] - prev_y) <= tol:
            lines[-1].append(item)
        else:
            lines.append([item])

    out_lines: list[str] = []
    for line in lines:
        line.sort(key=lambda t: t[1])
        out_lines.append(" ".join(t[3] for t in line))
    return "\n".join(out_lines)


def _try_ocr_page(page: pymupdf.Page) -> str:
    """Attempt OCR on a scanned PDF page using thread-capped RapidOCR (250 DPI)."""
    png_bytes = page.get_pixmap(dpi=OCR_DPI).tobytes("png")

    ocr = _get_rapid_ocr()
    if ocr is not None:
        try:
            with _ocr_call_semaphore:
                result, _ = ocr(png_bytes)
            joined = _join_ocr_boxes(result or [])
            return _normalize_ocr_text(joined) if joined else ""
        except Exception as exc:
            logger.warning("RapidOCR failed on page: %s", exc)
            return ""

    # Fallback to pytesseract if RapidOCR is unavailable.
    try:
        import io
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore

        img = Image.open(io.BytesIO(png_bytes))
        raw = pytesseract.image_to_string(img) or ""
        return _normalize_ocr_text(raw) if raw else ""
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


def _resolve_file_path(file_path: str) -> str:
    """Resolve relative upload paths reliably even if CWD changed across restarts."""
    if os.path.isabs(file_path) and os.path.exists(file_path):
        return file_path
    if os.path.exists(file_path):
        return os.path.abspath(file_path)
    backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidate = os.path.normpath(os.path.join(backend_dir, file_path))
    if os.path.exists(candidate):
        return candidate
    return file_path


def split_glued_name(name: str) -> str:
    """Split glued CamelCase/PascalCase names (e.g. 'JenniferLopez' -> 'Jennifer Lopez')."""
    cleaned = re.sub(r"\s+", " ", (name or "").strip())
    if not cleaned:
        return ""
    tokens: list[str] = []
    for tok in cleaned.split():
        # Preserve prefixes like McDonald / MacLeod.
        if any(tok.lower().startswith(p) and len(tok) > len(p) + 1 for p in _CAMEL_KEEP_PREFIXES):
            tokens.append(tok)
            continue
        split_tok = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tok)
        tokens.extend(split_tok.split())
    return " ".join(tokens)


def _is_valid_person_name(name: str | None) -> bool:
    """Return True only when `name` looks like a real human person's name."""
    if not name or not isinstance(name, str):
        return False
    raw = re.sub(r"\s+", " ", name).strip()
    if len(raw) < 2 or len(raw) > 50:
        return False

    # Reject template placeholders and generic markers.
    low = raw.lower().strip(" .,:;")
    if low in PLACEHOLDER_NAMES or low in GENERIC_FILENAME_STEMS:
        return False

    # Reject emails, URLs, digits, and state/location patterns (", ME").
    if EMAIL_RE.search(raw) or URL_RE.search(raw) or any(ch.isdigit() for ch in raw):
        return False
    if _STATE_SUFFIX_RE.search(raw):
        return False

    # Reject stray punctuation (allow only letters, spaces, apostrophes, hyphens, and initial dots).
    if re.search(r"[^A-Za-z\s.'\-]", raw):
        return False
    if raw.endswith(".") and not re.search(r"\b[A-Za-z]\.$", raw):
        return False

    words = raw.split()
    if not (1 <= len(words) <= 4):
        return False

    # Reject single lowercase words (e.g. "return.", "summary", "profile").
    if len(words) == 1 and words[0].islower():
        return False

    # Reject single-letter-only garbage or words with no vowels at all unless initial.
    if all(len(w.strip(".'-")) < 2 for w in words):
        return False

    # Reject common section headers, document labels, company terms, and job titles.
    for w in words:
        wl = w.lower().strip(".'-")
        if wl in NON_NAME_HINTS:
            return False

    # Reject multi-word ALL-CAPS phrases that contain any short/header token or >= 3 words
    # (e.g. "DRIVING LICENSE", "CAREER OBJECTIVE", "HIGH SCHOOL DIPLOMA").
    if raw.isupper() and len(words) >= 3:
        return False

    # Reject names whose individual words look like ALL-CAPS section labels joined with hyphens.
    if "-" in raw and any(part.isupper() and len(part.strip()) >= 4 for part in raw.split("-")):
        if len(words) >= 2:
            return False

    return True


def _clean_filename_to_name(filename: str) -> str:
    """Derive a clean human name from a filename, returning '' if generic/invalid."""
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    # Strip optional bulk/hex prefixes added when storing files.
    stem = re.sub(r"^bulk_[0-9a-f]{8,12}_", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^[0-9a-f]{8,12}_", "", stem, flags=re.IGNORECASE)
    # Remove resume/cv tags, digits, and separators.
    stem = re.sub(r"(?:^|[\s\-_.])(resume|cv|final|updated|copy|draft|v\d+)(?=$|[\s\-_.])", " ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\d+", " ", stem)
    stem = re.sub(r"[\-_.]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem:
        return ""
    stem = split_glued_name(stem)
    # Reject generic stems like "Image", "Scan", "Doc", etc.
    words = stem.split()
    if all(w.lower() in GENERIC_FILENAME_STEMS for w in words):
        return ""
    candidate = stem.title() if stem.islower() or stem.isupper() else stem
    return candidate[:120] if _is_valid_person_name(candidate) else ""


def resolve_candidate_name(extracted_name: str | None, filename: str, fallback: str = "") -> str:
    """Pick the best valid human name: extracted -> cleaned filename -> fallback -> filename."""
    if extracted_name:
        cleaned = split_glued_name(extracted_name).strip(" |-•:\t")
        if _is_valid_person_name(cleaned):
            return (cleaned.title() if cleaned.isupper() else cleaned)[:255]
    from_file = _clean_filename_to_name(filename)
    if from_file:
        return from_file[:255]
    if fallback:
        cleaned_fb = split_glued_name(fallback).strip(" |-•:\t")
        if _is_valid_person_name(cleaned_fb):
            return (cleaned_fb.title() if cleaned_fb.isupper() else cleaned_fb)[:255]
    return os.path.basename(filename)[:255] if filename else "Unknown"


def extract_candidate_name(text: str, filename: str) -> str:
    for line in text.splitlines()[:14]:
        candidate = re.sub(r"\s+", " ", line).strip(" |-•:\t,")
        candidate = split_glued_name(candidate)
        if _is_valid_person_name(candidate):
            return (candidate.title() if candidate.isupper() else candidate)[:255]
    return _clean_filename_to_name(filename) or os.path.basename(filename)[:255] or "Unknown"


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


def needs_ocr_pdf(file_path: str) -> bool:
    """Fast check (<5ms) to decide whether a PDF needs OCR throttling."""
    resolved = _resolve_file_path(file_path)
    ext = os.path.splitext(resolved)[1].lower()
    if ext != ".pdf":
        return False
    try:
        with pymupdf.open(resolved) as pdf:
            for page in pdf:
                if len((page.get_text("text") or "").strip()) < MIN_NATIVE_PAGE_CHARS:
                    return True
        return False
    except Exception:
        return False


def parse_resume_file_fast(file_path: str, filename: str) -> dict[str, Any]:
    """Full Stage 1 worker entrypoint executed inside ThreadPoolExecutor."""
    resolved_path = _resolve_file_path(file_path)
    raw_text, ocr_pages = extract_text_smart(resolved_path)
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
