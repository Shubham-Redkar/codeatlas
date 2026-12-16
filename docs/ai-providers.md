# CodeAtlas — AI Provider Configuration Guide

CodeAtlas supports independent configuration of **embedding** and **reasoning (LLM)** providers while preserving PostgreSQL `pgvector(1024)` storage and deterministic citation validation.

## 1. Supported Providers

| Role | Local Dev Default | Hosted Free-Tier Production |
|---|---|---|
| **Embeddings (`AI_EMBEDDING_PROVIDER`)** | `ollama` (`qwen3-embedding:0.6b`, 1024 dims) | `gemini` (`gemini-embedding-001`, `outputDimensionality=1024`, L2-normalized) |
| **Reasoning (`AI_LLM_PROVIDER`)** | `ollama` (`qwen2.5-coder:7b`) | `groq` (`openai/gpt-oss-20b`, `max_completion_tokens=1024`) |

## 2. Environment Variables

```dotenv
# Select providers independently
AI_EMBEDDING_PROVIDER=ollama   # "ollama" | "gemini"
AI_LLM_PROVIDER=ollama         # "ollama" | "groq"

# Local Ollama (default)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_EMBEDDING_MODEL=qwen3-embedding:0.6b
OLLAMA_LLM_MODEL=qwen2.5-coder:7b

# Hosted Gemini Embeddings (backend-only; never expose in NEXT_PUBLIC_*)
GEMINI_API_KEY=
GEMINI_EMBEDDING_MODEL=gemini-embedding-001

# Hosted Groq Reasoning (backend-only; never expose in NEXT_PUBLIC_*)
GROQ_API_KEY=
GROQ_LLM_MODEL=openai/gpt-oss-20b
```

- When `ENVIRONMENT=production`, `localhost`/`127.0.0.1` Ollama URLs are rejected so production never silently falls back to a missing local daemon.
- `EMBEDDING_DIMENSIONS` must remain `1024` to match `code_chunks.embedding vector(1024)`.

## 3. Embedding Compatibility & Model Switching
- Ollama repositories store `Repository.embedding_model` as the Ollama model name (e.g. `qwen3-embedding:0.6b`).
- Gemini repositories store `gemini:<model>:dim=1024` (e.g. `gemini:gemini-embedding-001:dim=1024`).
- At retrieval time, `hybrid_search` compares `Repository.embedding_model` against the active provider identity and **rejects mismatched providers** before executing vector search.
- Switching embedding providers on an existing repository triggers a full embedding reset and re-embed during reindexing; never mix vectors from different models or providers.

## 4. Official Provider Documentation & Free-Tier Notes (Verified 2026-12-15)
- **Gemini `gemini-embedding-001`:** Official Gemini API docs (`ai.google.dev`) — `batchEmbedContents` with `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY` and `outputDimensionality=1024`. Because `gemini-embedding-001` only auto-normalizes at `3072` dimensions, CodeAtlas applies explicit L2 normalization (`v / ||v||_2`) for `1024`-dim vectors. Free tier: `100 RPM`, `30,000 TPM`, `1,000 RPD`.
- **Groq `openai/gpt-oss-20b`:** Official Groq API docs (`console.groq.com` / `api.groq.com/openai/v1/chat/completions`) — `reasoning_effort="low"`, `include_reasoning=False`, `max_completion_tokens=1024`, and prompt context bounded to `12,000` chars (`GROQ_MAX_CONTEXT_CHARS`) to stay within Groq's `8,000 TPM` free-tier limit (`10 RPM`, `100 RPD`, `200,000 TPD`).

## 5. External AI Processing & Privacy Safeguards
- When hosted providers (`gemini` / `groq`) are enabled, retrieved public repository code chunks and user questions are transmitted over TLS to those providers. Gemini free-tier terms may allow Google to use submitted content for product improvement.
- CodeAtlas excludes `.env`, `.env.*` (except `.env.example`/`.sample`/`.template`), `.pem`, `.key`, `.p12`, `.pfx`, `.jks`, `id_rsa`, `id_ed25519`, `.npmrc`, `.pypirc`, and `credentials.json` during ingestion (`app/ingestion/filters.py`), though secret exclusion in public repositories is best-effort and not exhaustive.
- Application secrets (`GEMINI_API_KEY`, `GROQ_API_KEY`, `JWT_SECRET_KEY`, cookies) are never placed in prompts, URLs, frontend env vars, logs, or error responses.
