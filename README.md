# AI HR Platform (Prototype)

Local-first AI-powered HR recruitment prototype built with **FastAPI**, **PostgreSQL + pgvector**, **Ollama**, and **Next.js**.

## Team & Branches
- `main` — Demo-ready release branch
- `dev` — Active integration branch
- `feat/ai-shahrukh` — AI parsing, embeddings, JD builder, candidate search, folder watcher
- `feat/frontend-larel` — Next.js role-based UI

## Prerequisites

- Docker Desktop
- Python 3.11 or later
- Node.js 20 or later
- [Ollama](https://ollama.com/) running locally

## Docker database

From the repository root, start PostgreSQL with pgvector:

```bash
docker compose up -d
docker compose ps
```

The local database listens on `localhost:5432` with the prototype credentials defined in `docker-compose.yml`.

## Ollama models

Pull **both** local models required by the platform, then leave Ollama running:

```bash
ollama pull llama3.2:3b        # Structured candidate extraction, JD Builder & match explanations
ollama pull nomic-embed-text   # 768-dim vector embeddings for pgvector hybrid semantic search
ollama serve
```

> Make sure teammates pull both models after syncing from GitHub—`nomic-embed-text` is required for bulk embeddings & Candidate Search, and `llama3.2:3b` powers JD Builder and background candidate enrichment/renaming.

On Windows, the Ollama desktop application normally starts the local service automatically. The backend expects it at `http://localhost:11434`.

## Backend

```bash
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

The API health endpoint is available at `http://localhost:8000/health`. On first startup it creates the schema, enables pgvector, and seeds these prototype accounts:

- `admin` / `admin123`
- `sales` / `sales123`
- `authority` / `auth123`

Place PDF or DOCX files in `uploads/incoming/` to use the folder watcher, or upload them from the UI.

## Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The frontend calls `http://localhost:8000` by default. To use another API URL, create `frontend/.env.local` with:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
```

## Verification

```bash
cd frontend
npx tsc --noEmit
npm run lint
npm run build
```
