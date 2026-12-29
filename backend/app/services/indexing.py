import logging
import time
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..core.exceptions import RepositoryLimitError
from ..database.models import Repository
from ..database.repositories import (
    create_repository_file,
    delete_repository_file,
    get_indexed_files,
    get_repository_files_by_paths,
    get_repository_symbols,
    get_unembedded_code_chunks_page,
    replace_code_chunks,
    replace_file_dependencies,
    replace_symbol_relationships,
    replace_symbols,
    reset_repository_embeddings,
    update_code_chunk_embeddings,
    update_repository_file,
)
from ..graph import build_python_dependency_graph, resolve_python_import
from ..ingestion import (
    FileChange,
    FileChangeType,
    build_current_file_state,
    compare_files,
    detect_language,
    discover_files,
    filter_files,
)
from ..parser import (
    SupportedLanguage,
    extract_imports,
    extract_relationships,
    extract_symbols,
    parse_source,
)
from ..retrieval import chunk_source, embed_chunks, get_embedding_identity

logger = logging.getLogger(__name__)


def validate_repository_resource_limits(
    repository_path: Path,
    settings: Settings | None = None,
) -> tuple[int, int]:
    """Enforce file count, byte size, chunk count, and token budget limits before indexing.

    Returns ``(chunk_count, estimated_embedding_tokens)`` when within limits.
    """
    app_settings = settings or get_settings()
    discovered_files = discover_files(repository_path)
    filtered_files = filter_files(discovered_files)

    if len(filtered_files) > app_settings.max_repository_files:
        raise RepositoryLimitError(
            f"Repository contains {len(filtered_files)} supported files, exceeding the "
            f"{app_settings.max_repository_files}-file limit.",
            status_code=413,
            code="REPOSITORY_FILE_LIMIT_EXCEEDED",
        )

    total_bytes = 0
    total_chunks = 0
    estimated_tokens = 0

    for file_path in filtered_files:
        file_size = file_path.stat().st_size
        if file_size > app_settings.max_repository_file_bytes:
            rel_path = file_path.relative_to(repository_path).as_posix()
            raise RepositoryLimitError(
                f"File '{rel_path}' ({file_size // 1024} KiB) exceeds the "
                f"{app_settings.max_repository_file_bytes // 1024} KiB per-file limit.",
                status_code=413,
                code="REPOSITORY_FILE_TOO_LARGE",
            )

        total_bytes += file_size
        if total_bytes > app_settings.max_repository_total_bytes:
            raise RepositoryLimitError(
                f"Repository supported source size exceeds the "
                f"{app_settings.max_repository_total_bytes // (1024 * 1024)} MiB total limit.",
                status_code=413,
                code="REPOSITORY_SIZE_LIMIT_EXCEEDED",
            )

        detected_language = detect_language(file_path)
        if detected_language is None:
            continue

        source = file_path.read_bytes()
        supported_language = SupportedLanguage(detected_language.value)
        tree = parse_source(source, supported_language)
        symbols = extract_symbols(tree.root_node, supported_language.value)
        rel_path = file_path.relative_to(repository_path).as_posix()
        chunks = chunk_source(
            source=source,
            file_path=rel_path,
            language=supported_language.value,
            symbols=symbols,
        )
        total_chunks += len(chunks)
        if total_chunks > app_settings.max_repository_chunks:
            raise RepositoryLimitError(
                f"Repository produces more than {app_settings.max_repository_chunks} code chunks, "
                "exceeding the free-tier indexing limit.",
                status_code=413,
                code="REPOSITORY_CHUNK_LIMIT_EXCEEDED",
            )

        for chunk in chunks:
            estimated_tokens += max(1, len(chunk.content) // 4)

        if estimated_tokens > app_settings.max_repository_embedding_tokens:
            raise RepositoryLimitError(
                f"Repository estimated embedding size ({estimated_tokens:,} tokens) exceeds the "
                f"{app_settings.max_repository_embedding_tokens:,}-token free-tier budget.",
                status_code=413,
                code="REPOSITORY_TOKEN_BUDGET_EXCEEDED",
            )

    return total_chunks, estimated_tokens


async def index_repository(
    session: AsyncSession,
    repository: Repository,
    repository_path: Path,
    http_client: httpx.AsyncClient | None = None,
    settings: Settings | None = None,
) -> list[FileChange]:
    """
    Synchronize repository file state with the database.
    """
    app_settings = settings or get_settings()
    validate_repository_resource_limits(repository_path, app_settings)
    discovered_files = discover_files(repository_path)
    filtered_files = filter_files(discovered_files)

    current_files = build_current_file_state(
        repository_path=repository_path,
        files=filtered_files,
    )

    async with session.begin():
        indexed_files = await get_indexed_files(
            session=session,
            repository_id=repository.id,
        )

        changes = compare_files(
            current_files=current_files,
            indexed_files=indexed_files,
        )

        for change in changes:
            match change.change_type:
                case FileChangeType.NEW | FileChangeType.CHANGED:
                    file_path = repository_path / change.path
                    size_bytes = file_path.stat().st_size
                    content_hash = current_files[change.path]
                    detected_lang = detect_language(file_path)
                    source: bytes | None = None
                    persisted_content: str | None = None
                    persisted_encoding: str | None = None

                    if detected_lang is not None:
                        raw_bytes = file_path.read_bytes()
                        if b"\x00" not in raw_bytes:
                            source = raw_bytes
                            persisted_content = raw_bytes.decode("utf-8", errors="replace")
                            persisted_encoding = "utf-8"

                    if change.change_type is FileChangeType.NEW:
                        repository_file = await create_repository_file(
                            session=session,
                            repository_id=repository.id,
                            path=change.path,
                            content_hash=content_hash,
                            size_bytes=size_bytes,
                            content=persisted_content,
                            encoding=persisted_encoding,
                        )
                    else:
                        repository_file = await update_repository_file(
                            session=session,
                            repository_id=repository.id,
                            path=change.path,
                            content_hash=content_hash,
                            size_bytes=size_bytes,
                            content=persisted_content,
                            encoding=persisted_encoding,
                        )

                    if (
                        repository_file is None
                        or repository_file.language is None
                        or source is None
                    ):
                        continue

                    language = SupportedLanguage(repository_file.language)
                    tree = parse_source(source, language)
                    symbols = extract_symbols(tree.root_node, language.value)
                    relationships = extract_relationships(tree.root_node, language.value)

                    chunks = chunk_source(
                        source=source,
                        file_path=change.path,
                        language=language.value,
                        symbols=symbols,
                    )

                    await replace_code_chunks(
                        session=session,
                        repository_file_id=repository_file.id,
                        chunks=chunks,
                    )

                    persisted_symbols = await replace_symbols(
                        session=session,
                        repository_file_id=repository_file.id,
                        symbols=symbols,
                    )

                    symbol_ids_by_name: dict[str, list[UUID]] = {}
                    for symbol in persisted_symbols:
                        symbol_ids_by_name.setdefault(symbol.name, []).append(symbol.id)

                    relationship_edges = []
                    for relationship in relationships:
                        source_ids = symbol_ids_by_name.get(relationship.source, [])
                        target_ids = symbol_ids_by_name.get(relationship.target, [])

                        if len(source_ids) != 1 or len(target_ids) != 1:
                            continue

                        relationship_edges.append(
                            (
                                source_ids[0],
                                target_ids[0],
                                relationship.kind.value,
                                relationship.line,
                            )
                        )

                    await replace_symbol_relationships(
                        session=session,
                        repository_file_id=repository_file.id,
                        relationships=relationship_edges,
                    )

                case FileChangeType.DELETED:
                    await delete_repository_file(
                        session=session,
                        repository_id=repository.id,
                        path=change.path,
                    )

                case FileChangeType.UNCHANGED:
                    pass

        repository_files = await get_repository_files_by_paths(
            session=session,
            repository_id=repository.id,
            paths=current_files.keys(),
        )

        repository_files_by_path = {
            repository_file.path: repository_file for repository_file in repository_files
        }

        persisted_symbols = await get_repository_symbols(
            session=session,
            repository_id=repository.id,
        )

        file_paths_by_id = {
            repository_file.id: repository_file.path for repository_file in repository_files
        }

        symbols_by_file_and_name: dict[tuple[str, str], list[UUID]] = {}

        for symbol in persisted_symbols:
            symbol_path = file_paths_by_id.get(symbol.repository_file_id)

            if symbol_path is not None:
                symbols_by_file_and_name.setdefault(
                    (symbol_path, symbol.name),
                    [],
                ).append(symbol.id)

        imports_by_file = {}
        available_files = set(current_files)

        for file_path in filtered_files:
            detected_language = detect_language(file_path)

            if detected_language is None or detected_language.value != "python":
                continue

            relative_path = file_path.relative_to(repository_path).as_posix()
            repository_file = repository_files_by_path.get(relative_path)

            if repository_file is None:
                continue

            source = file_path.read_bytes()
            tree = parse_source(source, SupportedLanguage.PYTHON)

            imports = extract_imports(
                tree.root_node,
                SupportedLanguage.PYTHON.value,
            )
            imports_by_file[relative_path] = imports

            imported_symbols: dict[str, tuple[str, str]] = {}

            for import_statement in imports:
                target_path = resolve_python_import(
                    import_statement,
                    available_files,
                    source=relative_path,
                )

                if target_path is None:
                    continue

                aliases = dict(import_statement.aliases)

                for imported_name in import_statement.imported_names:
                    if imported_name == "*":
                        continue

                    local_name = aliases.get(imported_name, imported_name)

                    imported_symbols[local_name] = (
                        target_path,
                        imported_name,
                    )

            relationships = extract_relationships(
                tree.root_node,
                SupportedLanguage.PYTHON.value,
            )

            relationship_edges = []

            for relationship in relationships:
                source_ids = symbols_by_file_and_name.get(
                    (relative_path, relationship.source),
                    [],
                )

                if len(source_ids) != 1:
                    continue

                target_ids = symbols_by_file_and_name.get(
                    (relative_path, relationship.target),
                    [],
                )

                if len(target_ids) > 1:
                    continue

                if len(target_ids) == 1:
                    target_id = target_ids[0]
                else:
                    imported_target = imported_symbols.get(relationship.target)

                    if imported_target is None:
                        continue

                    target_path, target_name = imported_target

                    imported_target_ids = symbols_by_file_and_name.get(
                        (target_path, target_name),
                        [],
                    )

                    if len(imported_target_ids) != 1:
                        continue

                    target_id = imported_target_ids[0]

                relationship_edges.append(
                    (
                        source_ids[0],
                        target_id,
                        relationship.kind.value,
                        relationship.line,
                    )
                )

            await replace_symbol_relationships(
                session=session,
                repository_file_id=repository_file.id,
                relationships=relationship_edges,
            )

        dependency_graph = build_python_dependency_graph(
            imports_by_file=imports_by_file,
            available_files=set(current_files),
        )

        await replace_file_dependencies(
            session=session,
            repository_id=repository.id,
            dependencies=dependency_graph.dependencies,
        )

    # ---------------------------------------------------------------------------
    # Phase B: Embedding Generation (Staged outside the structural transaction)
    # ---------------------------------------------------------------------------
    # IMPORTANT: SQLAlchemy 2.x uses autobegin=True by default.  After Phase A's
    # session.begin() context exits (commit), the session._transaction is None.
    # Any call to session.execute() will begin a new IMPLICIT transaction that
    # stays open until explicitly committed or rolled back.  Calling
    # 'async with session.begin()' while that implicit tx is live raises
    # InvalidRequestError("A transaction is already begun on this Session.").
    #
    # To avoid holding a database connection open during Ollama HTTP requests
    # and to avoid the autobegin conflict, every DB interaction in Phase B is
    # wrapped in its own explicit 'async with session.begin():' context so that
    # each context immediately commits and clears session._transaction before the
    # next operation.
    # ---------------------------------------------------------------------------
    app_settings = settings or get_settings()
    current_model = get_embedding_identity(app_settings)

    try:
        # 1. Model consistency check: if the repository was previously embedded
        # with a different model, reset embeddings so incompatible vectors are never mixed.
        if repository.embedding_model is not None and repository.embedding_model != current_model:
            logger.info(
                "Embedding model changed from '%s' to '%s' for repo '%s'. Resetting embeddings.",
                repository.embedding_model,
                current_model,
                repository.id,
            )
            async with session.begin():
                await reset_repository_embeddings(session, repository.id)
                repository.embedding_model = None

        # 2. Retrieve un-embedded chunks in bounded pages (keyset pagination).
        #    Each page is fetched inside its own short read transaction so that
        #    no DB connection is held open during Ollama embedding calls.
        #    Keyset pagination on (file_path, start_byte, id) is safe even when
        #    earlier rows are updated (embedding set to non-NULL) during iteration,
        #    because updated rows are excluded by the 'embedding IS NULL' filter
        #    and the cursor advances past already-processed IDs.
        from ..api.dependencies import get_http_client

        client = http_client or get_http_client()
        PAGE_SIZE = 32  # Fetch and embed one page at a time for bounded memory
        embedding_deadline = (
            time.monotonic() + app_settings.hosted_ingestion_deadline_seconds
            if app_settings.ai_embedding_provider == "gemini"
            else None
        )

        # Keyset cursor: (last_file_path, last_start_byte, last_id)
        cursor: tuple[str, int, UUID] | None = None
        total_embedded = 0

        while True:
            # --- Read phase: fetch next page inside a short transaction ---
            async with session.begin():
                page = await get_unembedded_code_chunks_page(
                    session=session,
                    repository_id=repository.id,
                    page_size=PAGE_SIZE,
                    after_cursor=cursor,
                )

            if not page:
                break  # No more un-embedded chunks

            # Update cursor to the last record of this page for the next iteration
            last = page[-1]
            cursor = (last.file_path, last.start_byte, last.id)

            # --- Embedding phase: call AI provider with NO open DB transaction ---
            batch_contents = [record.content for record in page]
            if embedding_deadline is not None:
                batch_vectors = await embed_chunks(
                    contents=batch_contents,
                    settings=app_settings,
                    http_client=client,
                    batch_size=PAGE_SIZE,
                    deadline_monotonic=embedding_deadline,
                )
            else:
                batch_vectors = await embed_chunks(
                    contents=batch_contents,
                    settings=app_settings,
                    http_client=client,
                    batch_size=PAGE_SIZE,
                )

            # --- Write phase: persist embeddings in a short transaction ---
            async with session.begin():
                await update_code_chunk_embeddings(session, page, batch_vectors)

            total_embedded += len(page)
            logger.debug(
                "Embedded %d/%d chunks so far for repository '%s'.",
                total_embedded,
                total_embedded,  # exact total unknown until done
                repository.id,
            )

        # 3. Record embedding model on the repository (even if zero chunks).
        #    Only reached if all pages completed without exception.
        async with session.begin():
            repository.embedding_model = current_model
            session.add(repository)
            if total_embedded:
                logger.info(
                    "Successfully embedded %d code chunks for repository '%s' with model '%s'.",
                    total_embedded,
                    repository.id,
                    current_model,
                )
            else:
                logger.info(
                    "No un-embedded chunks found for repository '%s'; model recorded as '%s'.",
                    repository.id,
                    current_model,
                )

    except Exception as exc:
        logger.error(
            "Embedding incomplete for repo '%s': %s. Structural indexing is preserved.",
            repository.id,
            exc,
        )

    return changes
