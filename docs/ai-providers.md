# CodeAtlas — AI Provider Configuration & Verification Guide

CodeAtlas supports independent configuration of **embedding** and **reasoning (LLM)** providers while preserving PostgreSQL `pgvector(1024)` storage and deterministic citation validation.

## 1. Supported Providers

| Role | Local Dev Default | Hosted Free-Tier Production |
|---|---|---|
| **Embeddings (`AI_EMBEDDING_PROVIDER`)** | `ollama` (`qwen3-embedding:0.6b`, 1024 dims) | `gemini` (`gemini-embedding-001`, `outputDimensionality=1024`, L2-normalized) |
| **Reasoning (`AI_LLM_PROVIDER`)** | `ollama` (`qwen2.5-coder:7b` configured default; `qwen2.5:7b` verified locally) | `groq` (`openai/gpt-oss-20b`, `max_completion_tokens=1024`) |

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
GROQ_MAX_OUTPUT_TOKENS=1024
GROQ_MAX_CONTEXT_CHARS=12000

# Deadlines & Timeouts (seconds)
AI_REQUEST_TIMEOUT_SECONDS=60
HOSTED_INGESTION_DEADLINE_SECONDS=90
HOSTED_REASONING_DEADLINE_SECONDS=60
```

- When `ENVIRONMENT=production`, `localhost`/`127.0.0.1` Ollama URLs are rejected so production never silently falls back to a missing local daemon.
- `EMBEDDING_DIMENSIONS` must remain `1024` to match `code_chunks.embedding vector(1024)`.

## 3. Embedding Compatibility & Model Switching
- Ollama repositories store `Repository.embedding_model` as the Ollama model name (e.g. `qwen3-embedding:0.6b`).
- Gemini repositories store `gemini:<model>:dim=1024` (e.g. `gemini:gemini-embedding-001:dim=1024`).
- At retrieval time, `hybrid_search` compares `Repository.embedding_model` against the active provider identity **before** making external query embedding requests or executing `pgvector` search, raising `EmbeddingResponseError` on mismatch.
- Switching embedding providers on an existing repository resets stored embeddings and clears `Repository.embedding_model` until all new batches succeed. Partial or failed embedding runs leave `Repository.embedding_model = None` while preserving structural Code Explorer and Dependency Graph access.

## 4. Official Provider Documentation & Live Verification (Verified 2026-12-16)
- **Gemini `gemini-embedding-001`** ([ai.google.dev/gemini-api/docs/embeddings](https://ai.google.dev/gemini-api/docs/embeddings)):
  - Uses `batchEmbedContents` with `x-goog-api-key` header, `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`, and `outputDimensionality=1024`, followed by explicit L2 normalization (`v / ||v||_2`).
  - **Live observed:** Controlled 4-chunk batch (`1071.8 ms`, `dims=1024`, `norm=1.000000`), query embedding (`627.9 ms`), and `pgvector` cosine retrieval (`15.6 ms`, Top-1 match `distance=0.2205`). During full `keleshev/schema` ingestion (`169` chunks), `6` batches (`96` chunks) succeeded (`200 OK`) before hitting Gemini's free-tier `429 Too Many Requests` rate limit (`30,000 TPM`), cleanly preserving structural indexing with `Partial Embeddings (96/169)`.
- **Groq `openai/gpt-oss-20b`** ([console.groq.com/docs/models](https://console.groq.com/docs/models)):
  - Uses `https://api.groq.com/openai/v1/chat/completions` with `reasoning_effort="low"`, `include_reasoning=False`, `max_completion_tokens=1024`, and prompt context bounded to `12,000` chars (`GROQ_MAX_CONTEXT_CHARS`) for Groq's `8,000 TPM` free-tier limit (`10 RPM`, `100 RPD`, `200,000 TPD`).
  - **Live observed:** Direct connectivity (`692.0 ms`, `prompt_tokens=76`, `completion_tokens=18`, `total_tokens=94`, `finish_reason=stop`, `has_reasoning_field=False`); grounded fixture reasoning (`1372.6 ms`); and end-to-end browser reasoning on `keleshev/schema` (`200 OK`).

## 5. Deadlines, Retries & External AI Privacy
- Hosted embedding (`HOSTED_INGESTION_DEADLINE_SECONDS=90`) and reasoning (`HOSTED_REASONING_DEADLINE_SECONDS=60`) operations enforce monotonic deadlines (`time.monotonic()`) across batches and retries, staying below Vercel's `120s` proxied request ceiling without impacting local Ollama workflows.
- Permanent errors (`400`/`401`/`403`/`404`) and daily quota exhaustion are never retried; transient `429`/`502`/`503`/`504` responses use bounded retries (`MAX_RETRIES=2`) only when remaining deadline budget permits.
- Public repository chunks and questions are sent over TLS to configured hosted providers; Gemini free-tier terms may allow Google to use submitted content for product improvement. CodeAtlas excludes `.env`, `.env.*` (except `.env.example`/`.sample`/`.template`), `.pem`, `.key`, `.p12`, `.pfx`, `.jks`, `id_rsa`, `id_ed25519`, `id_ecdsa`, `.npmrc`, `.pypirc`, and `credentials.json` during ingestion (`app/ingestion/filters.py`), though filename-based filtering cannot detect every embedded secret.
