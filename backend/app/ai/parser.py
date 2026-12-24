
import os
import json
import math
import asyncio
import httpx
import pymupdf

from docx import Document
from app.core.config import settings


class OllamaServiceError(Exception):
    def __init__(self, detail: str, status_code: int = 503):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def extract_text(file_path: str) -> str:
    extension = os.path.splitext(file_path)[1].lower()

    if extension == ".pdf":
        text = ""
        pdf = pymupdf.open(file_path)

        for page in pdf:
            text += page.get_text()

        pdf.close()
        return text

    elif extension == ".docx":
        document = Document(file_path)

        text = ""
        for paragraph in document.paragraphs:
            text += paragraph.text + "\n"

        return text

    else:
        raise ValueError("Unsupported file format")


# Keep a single reusable HTTPX client per process/event-loop for connection pooling.
_ollama_client: httpx.AsyncClient | None = None
_ollama_client_loop: asyncio.AbstractEventLoop | None = None


def _get_ollama_client() -> httpx.AsyncClient:
    global _ollama_client, _ollama_client_loop
    loop = asyncio.get_running_loop()
    if _ollama_client is None or _ollama_client.is_closed or _ollama_client_loop is not loop:
        _ollama_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=90.0, write=30.0, pool=15.0),
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
        )
        _ollama_client_loop = loop
    return _ollama_client


def sanitize_for_ollama(text: str, max_chars: int = 6000) -> str:
    """Strip NUL bytes / control chars and truncate safely below nomic-embed-text's 2048-token limit."""
    cleaned = (text or "").replace("\x00", " ")
    cleaned = "".join(ch if ch in ("\n", "\r", "\t") or ord(ch) >= 32 else " " for ch in cleaned)
    cleaned = cleaned.strip()
    if not cleaned:
        return "empty resume"
    return cleaned[:max_chars]


async def _generate(
    prompt: str,
    model: str,
    output_format: str = None,
    keep_alive: str = "15m",
    options: dict | None = None,
    timeout: float | None = None,
) -> str:
    try:
        client = _get_ollama_client()
        payload_body: dict = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": keep_alive,
        }
        if output_format:
            payload_body["format"] = output_format
        if options:
            payload_body["options"] = options

        response = await client.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json=payload_body,
            timeout=timeout if timeout is not None else 90.0,
        )
        response.raise_for_status()
        payload = response.json()

    except httpx.TimeoutException as exc:
        raise OllamaServiceError(
            "Ollama timed out while processing the request"
        ) from exc

    except httpx.RequestError as exc:
        raise OllamaServiceError(
            "Ollama is unavailable. Start Ollama and verify its configured URL."
        ) from exc

    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200] if exc.response is not None else str(exc)
        raise OllamaServiceError(
            f"Ollama rejected the request ({exc.response.status_code}): {detail}",
            status_code=502,
        ) from exc

    except ValueError as exc:
        raise OllamaServiceError(
            "Ollama returned an invalid JSON response", status_code=502
        ) from exc

    result = payload.get("response")

    if not isinstance(result, str):
        raise OllamaServiceError(
            "Ollama response did not include generated text", status_code=502
        )

    return result


async def generate_text(prompt: str, chat_model: str) -> str:
    return (await _generate(prompt, chat_model)).strip()


async def parse_resume_with_ai(resume_text: str, chat_model: str) -> dict:
    prompt = f"""
    Extract structured information from this resume.
    Note: The text may come from OCR of a scanned PDF, so words may have missing
    spaces or minor typos, and the top lines may contain document titles, watermarks,
    logos, or headers (e.g. "Sample Sales Resume", "CV For Web Designer", "Qvetoknow").

    Extract:
    1. Candidate's ACTUAL full human name (NEVER a job title, header, watermark,
       filename, or website label; restore normal spaces if OCR glued the name together).
    2. Skills (clean, properly spaced standard skill names).
    3. Years of experience (number; infer from explicit statements like "6+ years"
       or from employment date ranges if present; use 0 if not mentioned).
    4. Professional summary (1-2 concise, readable sentences with normal spacing).

    Return ONLY valid JSON in this exact structure:
    {{
        "candidate_name": "Full Name",
        "skills": ["skill1", "skill2"],
        "experience_years": 0.0,
        "summary": "Short summary"
    }}

    Rules:
    - Do not include markdown or explanations.
    - Do not invent information.
    - If experience is not mentioned, use 0.
    - If a field is unavailable, use an empty string or empty list as appropriate.

    Resume:
    {resume_text}
    """

    result = await _generate(
        prompt,
        chat_model,
        output_format="json",
        keep_alive="15m",
        options={"temperature": 0, "num_predict": 512},
        timeout=90.0,
    )

    try:
        parsed_data = json.loads(result)

    except json.JSONDecodeError as exc:
        raise OllamaServiceError(
            "Ollama returned malformed resume JSON", status_code=502
        ) from exc

    required_fields = {
        "candidate_name",
        "skills",
        "experience_years",
        "summary",
    }

    if not isinstance(parsed_data, dict) or not required_fields.issubset(parsed_data):
        raise OllamaServiceError(
            "Ollama resume JSON is missing required fields", status_code=502
        )

    if not isinstance(parsed_data["skills"], list):
        raise OllamaServiceError(
            "Ollama resume skills must be a list", status_code=502
        )

    from app.ai.bulk_parser import _is_valid_person_name, split_glued_name

    raw_name = split_glued_name(str(parsed_data.get("candidate_name") or ""))
    parsed_data["candidate_name"] = raw_name if _is_valid_person_name(raw_name) else ""

    return parsed_data


def validate_embedding(embedding: object) -> list[float]:
    if not isinstance(embedding, list) or len(embedding) != 768:
        raise OllamaServiceError(
            "Ollama embedding must contain exactly 768 dimensions",
            status_code=502,
        )

    if not all(
        isinstance(value, (int, float)) and math.isfinite(value)
        for value in embedding
    ):
        raise OllamaServiceError(
            "Ollama embedding contains invalid values", status_code=502
        )

    return [float(value) for value in embedding]


async def generate_embeddings_batch(
    texts: list[str],
    embed_model: str,
    keep_alive: str = "15m",
) -> list[list[float]]:
    """Generate embeddings for multiple resume texts in a single Ollama /api/embed call.

    Uses a reusable keep-alive client, sanitizes control characters, caps text safely
    for nomic-embed-text's 2048-token context window, and falls back to /api/embeddings
    only on 404.
    """
    if not texts:
        return []

    safe_texts = [sanitize_for_ollama(t, max_chars=6000) for t in texts]

    try:
        client = _get_ollama_client()
        response = await client.post(
            f"{settings.OLLAMA_BASE_URL}/api/embed",
            json={
                "model": embed_model,
                "input": safe_texts,
                "keep_alive": keep_alive,
                "truncate": True,
            },
            timeout=120.0,
        )
        if response.status_code == 404:
            return [await generate_embedding(t, embed_model) for t in safe_texts]
        response.raise_for_status()
        payload = response.json()

    except httpx.TimeoutException as exc:
        raise OllamaServiceError(
            "Ollama timed out while generating batch embeddings"
        ) from exc

    except httpx.RequestError as exc:
        raise OllamaServiceError(
            "Ollama is unavailable. Start Ollama and verify its configured URL."
        ) from exc

    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200] if exc.response is not None else str(exc)
        raise OllamaServiceError(
            f"Ollama rejected batch embedding ({exc.response.status_code}): {detail}",
            status_code=502,
        ) from exc

    except ValueError as exc:
        raise OllamaServiceError(
            "Ollama returned an invalid batch embedding response", status_code=502
        ) from exc

    raw_embeddings = payload.get("embeddings")
    if not isinstance(raw_embeddings, list) or len(raw_embeddings) != len(safe_texts):
        raise OllamaServiceError(
            "Ollama batch embedding response count mismatch", status_code=502
        )

    return [validate_embedding(vec) for vec in raw_embeddings]


async def generate_embedding(text: str, embed_model: str) -> list[float]:
    safe_text = sanitize_for_ollama(text, max_chars=6000)
    try:
        client = _get_ollama_client()
        response = await client.post(
            f"{settings.OLLAMA_BASE_URL}/api/embed",
            json={
                "model": embed_model,
                "input": [safe_text],
                "keep_alive": "15m",
                "truncate": True,
            },
            timeout=60.0,
        )
        if response.status_code == 404:
            legacy = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                json={"model": embed_model, "prompt": safe_text, "keep_alive": "15m"},
                timeout=60.0,
            )
            legacy.raise_for_status()
            return validate_embedding(legacy.json().get("embedding"))
        response.raise_for_status()
        payload = response.json()

    except httpx.TimeoutException as exc:
        raise OllamaServiceError(
            "Ollama timed out while generating an embedding"
        ) from exc

    except httpx.RequestError as exc:
        raise OllamaServiceError(
            "Ollama is unavailable. Start Ollama and verify its configured URL."
        ) from exc

    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200] if exc.response is not None else str(exc)
        raise OllamaServiceError(
            f"Ollama rejected embedding ({exc.response.status_code}): {detail}",
            status_code=502,
        ) from exc

    except ValueError as exc:
        raise OllamaServiceError(
            "Ollama returned an invalid embedding response", status_code=502
        ) from exc

    embeddings = payload.get("embeddings")
    if isinstance(embeddings, list) and len(embeddings) == 1:
        return validate_embedding(embeddings[0])
    return validate_embedding(payload.get("embedding"))


async def process_resume(
    file_path: str,
    chat_model: str,
    embed_model: str,
) -> dict:
    try:
        raw_text = await asyncio.to_thread(extract_text, file_path)

    except (OSError, ValueError, RuntimeError) as exc:
        raise OllamaServiceError(
            "Unable to read the uploaded resume", status_code=422
        ) from exc

    parsed_data = await parse_resume_with_ai(raw_text, chat_model)
    embedding = await generate_embedding(raw_text, embed_model)

    return {
        "raw_text": raw_text,
        "candidate_name": parsed_data["candidate_name"],
        "skills": parsed_data["skills"],
        "experience_years": parsed_data["experience_years"],
        "summary": parsed_data["summary"],
        "embedding": embedding,
    }


async def generate_match_reason(
    jd_text: str,
    resume_text: str,
    chat_model: str,
) -> str:
    prompt = f"""
    Compare the candidate's resume with the job description.

    Explain briefly why the candidate matches the job.
    Mention relevant skills and experience.
    Do not invent information that is not in the resume.

    Job Description:
    {jd_text}

    Resume:
    {resume_text}

    Give only a short explanation.
    """

    return await generate_text(prompt, chat_model)

