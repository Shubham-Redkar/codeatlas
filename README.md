# CodeAtlas

> AI-powered codebase intelligence for understanding unfamiliar software repositories.

CodeAtlas is a developer tool that combines **static code analysis, AST parsing, dependency graphs, semantic retrieval, and LLM reasoning** to help developers understand large and unfamiliar codebases.

Instead of treating a repository as a collection of text files, CodeAtlas builds a structured representation of the codebase and uses it to provide **evidence-backed explanations, dependency exploration, execution-flow tracing, and change-impact analysis**.

---

## Why CodeAtlas?

Understanding an unfamiliar codebase is often harder than writing new code.

Developers usually have to:

- Search through hundreds of files
- Follow imports manually
- Trace function calls
- Understand unfamiliar abstractions
- Figure out where a feature actually starts and ends
- Determine what might break after changing a component

Traditional code search is useful, but it doesn't understand the relationships between different parts of a codebase.

CodeAtlas provides a higher-level layer of understanding by combining structural intelligence with semantic retrieval and LLM reasoning.

```mermaid
flowchart TD
    A[Codebase] --> B[Static Analysis & Tree-sitter]
    B --> C[AST Data & Symbols]
    B --> D[Code Dependency Graph]
    C --> E[pgvector Embeddings]
    C --> F[Hybrid Retrieval RRF]
    D --> F
    E --> F
    F --> G[Deterministic Reranking]
    G --> H[Context Budget Packing]
    H --> I[Ollama LLM Reasoning]
    I --> J[Citation Extraction & Validation]
    J --> K[Evidence-backed Answer + Validated Citations]

    classDef input fill:#1e1b4b,stroke:#4f46e5,color:#fff
    classDef core fill:#064e3b,stroke:#10b981,color:#fff
    class A input
    class B,C,D,E,F,G,H,I,J,K core
```

---

## Current Status

> **Development Status: MVP Complete (Phases 1–7 Verified)**

CodeAtlas supports end-to-end public GitHub repository ingestion, Tree-sitter AST indexing, file-level dependency graphs, hybrid semantic + graph retrieval, repository-aware LLM reasoning with deterministic citation validation, authentication (email/password, Google OAuth, GitHub OAuth), and unified account management.

### Implemented Capabilities

- **Authentication & Account Management:** Argon2id password hashing, in-memory JWT access tokens, HttpOnly rotating refresh cookies with reuse detection, Google OAuth/OIDC, GitHub OAuth, explicit identity linking/unlinking, and sensitive-operation reauthentication.
- **Repository Ingestion & Isolation:** Clone public GitHub HTTPS repositories (`https://github.com/<owner>/<repo>`) with SSRF, credential, symlink, and git-hook hardening, scoped per authenticated user (`user_id`).
- **Code Intelligence & AST Parsing:** Parse Python, JavaScript, and TypeScript using Tree-sitter. Extract symbols (functions, methods, classes), imports, calls, and inheritance relationships with database persistence.
- **Code Graph Construction:** Build file-level static import dependency graphs and symbol call graphs with cycle-safe direct and transitive traversal.
- **Code-Aware Chunking & Embeddings:** Chunk source code along symbol boundaries and generate 1024-dimensional embeddings via Ollama (`qwen3-embedding:0.6b`) stored in PostgreSQL `pgvector` (HNSW cosine index).
- **Hybrid Retrieval (RRF) & Reranking:** Combine `pgvector` cosine similarity and symbol graph BFS using Reciprocal Rank Fusion plus deterministic heuristic reranking.
- **LLM Reasoning & Citation Validation:** Grounded Q&A via Ollama (`qwen2.5-coder:7b`) with untrusted-code prompt boundaries and deterministic line-range citation verification (`path/to/file.py:10-25`).
- **Interactive Web Workspace:** Next.js + TypeScript + Tailwind CSS + shadcn/ui workspace featuring Repository Ingestion & Switching, Monaco Code Explorer, React Flow Dependency Graph, Hybrid Reasoning, and Account Settings in light and dark themes.

### Local Verification Benchmark (Small-Repository MVP Reference)

> *Measured locally on `https://github.com/keleshev/schema` (20 files, 169 chunks, 216 symbols) with local Ollama (`qwen3-embedding:0.6b` + `qwen2.5-coder:7b`) and PostgreSQL 19 + pgvector 1.0.0. These are local verification results, not general production SLAs.*

- **Full ingestion (clone + parse + graph + 169 embeddings):** `9.57 s` (100% embedding coverage)
- **Vector similarity search:** `195–199 ms`
- **Hybrid RRF search:** `239–260 ms`
- **LLM reasoning (`qwen2.5-coder:7b`):** `~27 s`

### Known MVP Limitations

- **Public GitHub repositories only:** Private repository cloning and non-GitHub hosts are not supported in the MVP.
- **Supported languages:** AST symbol and static import analysis covers Python, JavaScript, and TypeScript; dynamic/runtime imports are not resolved.
- **Synchronous ingestion:** Repository cloning and indexing run synchronously per request and are intended for small-to-medium repositories.
- **Local Ollama dependency:** Semantic search and reasoning require a reachable Ollama instance with `qwen3-embedding:0.6b` and `qwen2.5-coder:7b`; if unavailable during ingestion, structural indexing still succeeds (`Structural only` status).
- **GitHub-only account recovery:** Accounts created solely with GitHub OAuth cannot yet set an initial password or link Google until an email/password or Google method is present.

---

## Technical Architecture

CodeAtlas follows a strict four-layer architecture:

```text
API → Services → Repositories → Models
```

- **API Layer (`app/api/`):** FastAPI route handlers, Pydantic request/response schemas, exception handlers, and dependency injection (`AsyncSession`).
- **Service Layer (`app/services/`):** Plain async domain functions orchestrating ingestion, indexing, graph traversal, retrieval, reranking, prompt packing, reasoning, and citation validation.
- **Repository Layer (`app/database/repositories/`):** Plain async persistence functions executing SQLAlchemy queries against PostgreSQL.
- **Model Layer (`app/database/models/`):** Declarative SQLAlchemy ORM models representing repositories, files, symbols, relationships, dependencies, and code chunks.

### AI Reasoning Pipeline

```mermaid
flowchart TD
    Q[User Question] --> EMB[Ollama Embeddings]
    EMB --> VS[pgvector Cosine Search]
    Q --> GS[Symbol Graph BFS Traversal]
    VS --> RRF[Reciprocal Rank Fusion]
    GS --> RRF
    RRF --> RR[Code-Aware Heuristic Reranker]
    RR --> CP[Context Character Budget Packing]
    CP --> GEN[Ollama LLM Generation]
    GEN --> CV[Deterministic Citation Validator]
    CV --> RESP[Answer + Sources + Validated Citations]

    classDef core fill:#064e3b,stroke:#10b981,color:#fff
    class Q,EMB,VS,GS,RRF,RR,CP,GEN,CV,RESP core
```

---

## Tech Stack

### Backend & Core
- **Python 3.13**
- **FastAPI 0.142+** — Async REST API framework
- **Pydantic 2.13+ & Pydantic Settings** — Request/response validation and configuration
- **SQLAlchemy 2.x & asyncpg** — Async ORM and PostgreSQL driver
- **Alembic 1.20+** — Database migrations
- **HTTPX 0.28+** — Async HTTP client for Ollama API communication

### Code Intelligence
- **Tree-sitter 0.26+** — Concrete syntax tree parser
- **tree-sitter-python 0.25+**
- **tree-sitter-javascript 0.25+**
- **tree-sitter-typescript 0.23+**

### Database & Storage
- **PostgreSQL 16+**
- **pgvector 0.5+** — Vector similarity search extension

### AI & Local Models (Ollama)
- **Embedding Model:** `qwen3-embedding:0.6b` (1024-dimensional dense vectors)
- **Reasoning Model:** `qwen2.5-coder:7b` (code reasoning and synthesis)

### Frontend
- **Next.js 16 (App Router) & React 19**
- **TypeScript**
- **Tailwind CSS & shadcn/ui**
- **Monaco Editor**
- **React Flow (`@xyflow/react`)**

### Tooling & Quality
- **uv** — Fast Python package and environment manager
- **Ruff** — Linter and code formatter
- **Pyright** — Static type checker
- **Pytest & pytest-asyncio** — Test runner and async test suite

---

## Project Structure

```text
codeatlas/
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   └── env.py
│   ├── app/
│   │   ├── api/
│   │   │   ├── routes/
│   │   │   │   ├── dependency_graph.py
│   │   │   │   ├── repositories.py
│   │   │   │   └── router.py
│   │   │   ├── dependencies.py
│   │   │   └── exception_handlers.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── exceptions.py
│   │   │   └── logging.py
│   │   ├── database/
│   │   │   ├── models/
│   │   │   │   ├── base.py
│   │   │   │   ├── code_chunk.py
│   │   │   │   ├── file_dependency.py
│   │   │   │   ├── repository.py
│   │   │   │   ├── repository_file.py
│   │   │   │   ├── symbol.py
│   │   │   │   └── symbol_relationship.py
│   │   │   ├── repositories/
│   │   │   │   ├── code_chunk.py
│   │   │   │   ├── file_dependency.py
│   │   │   │   ├── repository.py
│   │   │   │   ├── repository_file.py
│   │   │   │   ├── symbol.py
│   │   │   │   └── symbol_relationship.py
│   │   │   └── session.py
│   │   ├── graph/
│   │   │   ├── dependency.py
│   │   │   └── symbol.py
│   │   ├── ingestion/
│   │   │   ├── files.py
│   │   │   ├── filters.py
│   │   │   ├── git.py
│   │   │   ├── indexing.py
│   │   │   └── languages.py
│   │   ├── llm/
│   │   │   ├── client.py
│   │   │   └── prompts.py
│   │   ├── parser/
│   │   │   ├── ast.py
│   │   │   ├── imports.py
│   │   │   ├── relationships.py
│   │   │   ├── symbols.py
│   │   │   └── tree_sitter.py
│   │   ├── retrieval/
│   │   │   ├── chunking.py
│   │   │   └── embedding.py
│   │   ├── schemas/
│   │   │   ├── dependency_graph.py
│   │   │   ├── reasoning.py
│   │   │   └── repositories.py
│   │   ├── services/
│   │   │   ├── citation_validation.py
│   │   │   ├── dependency_graph.py
│   │   │   ├── dependency_graph_details.py
│   │   │   ├── graph_search.py
│   │   │   ├── hybrid_search.py
│   │   │   ├── indexing.py
│   │   │   ├── reasoning.py
│   │   │   ├── repositories.py
│   │   │   ├── reranking.py
│   │   │   └── symbol_graph.py
│   │   └── main.py
│   ├── tests/
│   │   ├── api/
│   │   ├── database/
│   │   ├── graph/
│   │   ├── ingestion/
│   │   ├── llm/
│   │   ├── parser/
│   │   ├── retrieval/
│   │   └── services/
│   ├── pyproject.toml
│   └── uv.lock
├── frontend/                     # Planned (Phase 7)
├── evaluation/                   # Planned (Phase 8)
├── docker-compose.yml
├── Makefile
└── README.md
```

---

## API Documentation

Interactive OpenAPI documentation is available when running the application at:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

### System Endpoints
- `GET /` — Basic API service status.
- `GET /health` — Liveness check.
- `GET /health/ready` — Readiness check (verifies database connectivity).

### Repository Management
- `POST /api/v1/repositories` — Ingest, clone, parse, and index a Git repository.
  - **Body:** `{"url": "https://github.com/org/repo.git", "branch": "main"}`
  - **Response:** `201 Created` with repository ID, name, file count.

### Dependency Graph
- `GET /api/v1/repositories/files/{file_id}/dependencies` — Return direct and transitive dependencies and dependents for a file.

### Code Reasoning with Validated Citations
- `POST /api/v1/repositories/{repository_id}/query` — Ask a question about a repository codebase.

#### Request Schema
```json
{
  "query": "Where is user authentication handled?",
  "limit": 10
}
```

- `query` *(string, required)*: Natural language question (1–2000 characters).
- `limit` *(integer, optional)*: Maximum number of candidate code chunks to retrieve (1–100, default `10`).

#### Response Schema
```json
{
  "answer": "User authentication is handled in `src/auth/service.py:15-35` via the `AuthService.login` method.",
  "sources": [
    {
      "file_path": "src/auth/service.py",
      "start_line": 10,
      "end_line": 50,
      "language": "python",
      "symbol_name": "AuthService",
      "symbol_kind": "class",
      "parent_name": null,
      "score": 0.045,
      "rrf_score": 0.035,
      "rerank_score": 0.010,
      "vector_rank": 1,
      "graph_rank": 2,
      "vector_distance": 0.15,
      "graph_depth": 1,
      "graph_direction": "both"
    }
  ],
  "citations": [
    {
      "raw_text": "`src/auth/service.py:15-35`",
      "file_path": "src/auth/service.py",
      "start_line": 15,
      "end_line": 35,
      "status": "verified",
      "matched_source_path": "src/auth/service.py"
    }
  ]
}
```

#### Citation Status Classifications

| Status | Meaning |
|---|---|
| `verified` | The citation matches an eligible prompt-included source and its line range is fully contained in the retrieved chunk (`source.start_line <= citation.start_line` and `citation.end_line <= source.end_line`). |
| `out_of_bounds` | The file was retrieved in the prompt context, but the cited lines fall outside the retrieved chunk boundaries. *(Indicates the reference is not supported by the retrieved evidence, not proof that the lines do not exist in the full repository).* |
| `unretrieved_file` | The cited file was not among the prompt-included sources, or the cited basename was ambiguous across multiple distinct retrieved files. |
| `malformed` | The citation candidate has invalid line-range syntax (e.g. inverted range `50-20` or non-positive line `0`). |

> **Important Note on Citation Verification:** Citation verification confirms whether the LLM's file and line references are grounded in the specific code excerpts supplied in its prompt context. It does **not** prove that the entire natural language explanation is semantically or factually correct.

#### Error Responses
- **400 Bad Request (`CODE_ATLAS_ERROR` / `GIT_CLONE_ERROR`):** Invalid domain operations or clone failures.
- **422 Unprocessable Entity:** Request validation errors.
- **502 Bad Gateway (`BAD_GATEWAY`):** Upstream AI service returned an invalid HTTP status or malformed JSON payload.
- **503 Service Unavailable (`SERVICE_UNAVAILABLE`):** Failed to connect to Ollama.
- **504 Gateway Timeout (`GATEWAY_TIMEOUT`):** Ollama request timed out.
- **500 Internal Server Error (`INTERNAL_SERVER_ERROR`):** Unexpected unhandled errors.

---

## Configuration and Environment Variables

Configuration is loaded from environment variables (or a `backend/.env` file) using Pydantic Settings.

| Variable | Type | Default / Example | Description |
|---|---|---|---|
| `APP_NAME` | `str` | `"CodeAtlas"` | Application display name. |
| `ENVIRONMENT` | `Literal` | `"development"` | Environment (`development`, `testing`, `staging`, `production`). |
| `LOG_LEVEL` | `Literal` | `"INFO"` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |
| `DATABASE_URL` | `str` | `postgresql+asyncpg://...` | PostgreSQL async connection string. |
| `OLLAMA_BASE_URL` | `str` | `http://localhost:11434` | Base URL of the Ollama server. |
| `OLLAMA_EMBEDDING_MODEL` | `str` | `qwen3-embedding:0.6b` | Model used for 1024-d code embeddings (alias: `OLLAMA_EMBEDDING_API_KEY`). |
| `OLLAMA_LLM_MODEL` | `str` | `qwen2.5-coder:7b` | Model used for chat reasoning and code synthesis (alias: `OLLAMA_LLM_API_KEY`). |

*Never commit `.env` or production credentials to the repository.*

---

## Local Development Setup

### Prerequisites

- **Python 3.13**
- **uv** (Python package installer)
- **PostgreSQL 16+** with the **pgvector** extension installed
- **Ollama** installed and running locally with models pulled:
  ```bash
  ollama pull qwen3-embedding:0.6b
  ollama pull qwen2.5-coder:7b
  ```

### 1. Database Setup

Using Docker:
```bash
docker run -d \
  --name codeatlas-postgres \
  -e POSTGRES_USER=codeatlas \
  -e POSTGRES_PASSWORD=password \
  -e POSTGRES_DB=codeatlas \
  -p 5432:5432 \
  pgvector/pgvector:pg16
```

### 2. Backend Setup & Migrations

```bash
cd backend

# Install dependencies into virtual environment
uv sync

# Configure environment
cp .env.example .env

# Apply database migrations
uv run alembic upgrade head

# Start development server
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The server will be available at `http://127.0.0.1:8000`.

---

## Testing and Code Quality

Run tests and linters from the `backend/` directory:

```bash
cd backend

# Run the complete test suite
uv run pytest

# Run with coverage report
uv run pytest --cov=app

# Check linting and import sorting
uv run ruff check .

# Check formatting
uv run ruff format --check .

# Format code automatically
uv run ruff format .

# Run static type checking
uv run pyright
```

**Verification Status:**
- **361 automated tests passing** across API routes, database repositories, graph traversals, AST parsers, semantic chunking, embeddings, hybrid retrieval, reasoning services, and citation validation.
- **Ruff:** 0 errors.
- **Pyright:** 0 errors, 0 warnings.

---

## Development Roadmap

```mermaid
flowchart LR
    P1[1. Backend Foundation] --> P2[2. Ingestion] --> P3[3. Code Intelligence] --> P4[4. Code Graph]
    P4 --> P5[5. Semantic Retrieval] --> P6[6. LLM Reasoning] --> P7[7. Frontend] --> P8[8. Evaluation]

    style P1 fill:#064e3b,stroke:#10b981,color:#fff
    style P2 fill:#064e3b,stroke:#10b981,color:#fff
    style P3 fill:#064e3b,stroke:#10b981,color:#fff
    style P4 fill:#064e3b,stroke:#10b981,color:#fff
    style P5 fill:#064e3b,stroke:#10b981,color:#fff
    style P6 fill:#064e3b,stroke:#10b981,color:#fff
    style P7 fill:#1e1b4b,stroke:#4f46e5,color:#fff
    style P8 fill:#1e1b4b,stroke:#4f46e5,color:#fff
```

### Phase 1 — Backend Foundation (Complete)
- [x] FastAPI application foundation and health endpoints
- [x] PostgreSQL database setup with async SQLAlchemy 2.x
- [x] Alembic migration harness

### Phase 2 — Repository Ingestion (Complete)
- [x] Git repository ingestion and cloning
- [x] Repository creation API (`POST /api/v1/repositories`)
- [x] Repository file discovery and filtering
- [x] Language detection and content hashing for incremental indexing

### Phase 3 — Code Intelligence (Complete)
- [x] Tree-sitter AST parser integration for Python, JavaScript, and TypeScript
- [x] Symbol extraction (classes, functions, methods) with start/end line coordinates
- [x] Import extraction and caller/callee relationship analysis
- [x] Symbol persistence and incremental change management

### Phase 4 — Code Graph (Complete)
- [x] Cross-file dependency graph construction
- [x] Symbol relationship extraction and cross-file Python call resolution
- [x] Direct and transitive graph traversal with cycle safety
- [x] Symbol impact analysis
- [x] Dependency graph API (`GET /api/v1/repositories/files/{file_id}/dependencies`)

### Phase 5 — Semantic Retrieval (Complete)
- [x] Code-aware chunking preserving symbol boundaries
- [x] Local embedding generation via Ollama (`qwen3-embedding:0.6b`, 1024 dimensions)
- [x] PostgreSQL pgvector vector similarity search (cosine distance)
- [x] Graph-based code retrieval via bounded BFS
- [x] Hybrid retrieval using Reciprocal Rank Fusion (RRF)
- [x] Deterministic heuristic structural and lexical reranking

### Phase 6 — LLM Reasoning (Complete)
- [x] Local Ollama LLM client (`qwen2.5-coder:7b`) via direct async HTTPX
- [x] Context construction with character budget packing and chunk boundary formatting
- [x] Reasoning service orchestration (`answer_code_question`)
- [x] Upstream AI service error classification (502, 503, 504) with response sanitization
- [x] Deterministic citation extraction and verification against prompt-included source ranges
- [x] Reasoning API endpoint with validated citations (`POST /api/v1/repositories/{id}/query`)

### Phase 7 — Frontend (Planned)
- [ ] Next.js app with TypeScript, Tailwind CSS, and shadcn/ui
- [ ] Interactive repository dashboard and file explorer
- [ ] Monaco Editor code viewer with citation highlights
- [ ] React Flow interactive dependency graph visualization
- [ ] AI reasoning chat interface

### Phase 8 — Evaluation (Planned)
- [ ] Ground-truth evaluation dataset
- [ ] Retrieval metrics (Precision@K, Recall@K, MRR, NDCG)
- [ ] Answer accuracy and citation precision benchmarks
- [ ] End-to-end regression evaluation

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
