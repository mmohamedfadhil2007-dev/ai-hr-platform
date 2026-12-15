# AI HR Platform (Prototype)

Local-first AI-powered HR recruitment prototype built with **FastAPI**, **PostgreSQL + pgvector**, **Ollama**, and **Next.js**.

## Team & Branches
- `main` — Demo-ready release branch
- `dev` — Active integration branch
- `feat/ai-shahrukh` — AI parsing, embeddings, JD builder, candidate search, folder watcher
- `feat/frontend-larel` — Next.js role-based UI

## Quick Setup (Backend + DB)
1. Start PostgreSQL + `pgvector`:
   ```bash
   docker compose up -d