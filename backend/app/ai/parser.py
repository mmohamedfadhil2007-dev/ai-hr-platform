import os
import json
import httpx
import pymupdf

from docx import Document
from app.core.config import settings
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

def parse_resume_with_ai(resume_text: str) -> dict:
    prompt = f"""
    Extract the following information from this resume:

    1. Candidate name
    2. Skills
    3. Years of experience
    4. Professional summary

    Return ONLY valid JSON in this format:
    {{
        "candidate_name": "Name",
        "skills": ["skill1", "skill2"],
        "experience_years": 0.0,
        "summary": "Short summary"
    }}

    Resume:
    {resume_text}
    """

    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/generate",
        json={
            "model": settings.OLLAMA_CHAT_MODEL,
            "prompt": prompt,
            "stream": False,
        },
        timeout=300,
    )

    response.raise_for_status()

    result = response.json()["response"]
    print("OLLAMA RAW RESPONSE:", repr(result))

    return json.loads(result)

def generate_embedding(text: str) -> list:
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/embeddings",
        json={
            "model": settings.OLLAMA_EMBED_MODEL,
            "prompt": text,
        },
        timeout=300,
    )

    response.raise_for_status()

    embedding = response.json()["embedding"]

    return embedding

def process_resume(file_path: str) -> dict:
    raw_text = extract_text(file_path)

    parsed_data = parse_resume_with_ai(raw_text)

    embedding = generate_embedding(raw_text)

    return {
        "raw_text": raw_text,
        "candidate_name": parsed_data["candidate_name"],
        "skills": parsed_data["skills"],
        "experience_years": parsed_data["experience_years"],
        "summary": parsed_data["summary"],
        "embedding": embedding,
    }
def generate_match_reason(jd_text: str, resume_text: str) -> str:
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

    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/generate",
        json={
            "model": settings.OLLAMA_CHAT_MODEL,
            "prompt": prompt,
            "stream": False,
        },
        timeout=300,
    )

    response.raise_for_status()

    return response.json()["response"].strip()