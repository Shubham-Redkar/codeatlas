from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import CodeChunkRecord, Symbol
from ..database.repositories import get_repository_code_chunks, get_repository_symbols
from .symbol_graph import get_repository_symbol_graph


@dataclass(frozen=True, slots=True)
class GraphSearchResult:
    """A search result retrieved through symbol graph traversal."""

    chunk: CodeChunkRecord
    symbol_id: UUID
    seed_symbol_id: UUID
    depth: int
    relationship_kind: str
    direction: str


async def search_related_code_chunks(
    session: AsyncSession,
    repository_id: UUID,
    seed_chunk_ids: list[UUID] | None = None,
    seed_symbol_ids: list[UUID] | None = None,
    max_depth: int = 1,
    direction: Literal["outgoing", "incoming", "both"] = "both",
    limit: int = 20,
) -> list[GraphSearchResult]:
    """Retrieve code chunks related to seed chunks or symbols via graph traversal."""
    if (seed_chunk_ids is None or len(seed_chunk_ids) == 0) and (
        seed_symbol_ids is None or len(seed_symbol_ids) == 0
    ):
        raise ValueError("At least one of seed_chunk_ids or seed_symbol_ids must be provided.")

    if not isinstance(max_depth, int) or max_depth < 1 or max_depth > 3:
        raise ValueError(f"max_depth must be an integer between 1 and 3, got {max_depth}.")

    if not isinstance(limit, int) or limit < 1 or limit > 100:
        raise ValueError(f"limit must be an integer between 1 and 100, got {limit}.")

    if direction not in ("outgoing", "incoming", "both"):
        raise ValueError(
            f"direction must be one of 'outgoing', 'incoming', or 'both', got {direction!r}."
        )

    # 1. Load symbols and chunks scoped to repository
    repository_symbols = await get_repository_symbols(session, repository_id)
    repository_chunks = await get_repository_code_chunks(session, repository_id)

    chunks_by_id = {chunk.id: chunk for chunk in repository_chunks}
    symbols_by_id = {symbol.id: symbol for symbol in repository_symbols}

    # 2. Validate seed IDs belong to this repository
    if seed_chunk_ids:
        missing_chunks = [cid for cid in seed_chunk_ids if cid not in chunks_by_id]
        if missing_chunks:
            raise ValueError(
                f"Seed chunk IDs not found in repository {repository_id}: {missing_chunks}"
            )

    if seed_symbol_ids:
        missing_symbols = [sid for sid in seed_symbol_ids if sid not in symbols_by_id]
        if missing_symbols:
            raise ValueError(
                f"Seed symbol IDs not found in repository {repository_id}: {missing_symbols}"
            )

    # 3. Build symbol lookup index for mapping seed chunks to symbols
    symbols_by_file_and_bytes: dict[tuple[UUID, int, int], Symbol] = {
        (s.repository_file_id, s.start_byte, s.end_byte): s for s in repository_symbols
    }
    symbols_by_file_and_name: dict[tuple[UUID, str, str | None], list[Symbol]] = {}
    for s in repository_symbols:
        symbols_by_file_and_name.setdefault(
            (s.repository_file_id, s.name, s.parent_name), []
        ).append(s)

    resolved_seed_symbols: list[UUID] = []

    # Map seed chunk IDs to symbols
    if seed_chunk_ids:
        for cid in seed_chunk_ids:
            chunk = chunks_by_id[cid]
            # Primary match: exact byte coordinates
            sym = symbols_by_file_and_bytes.get(
                (chunk.repository_file_id, chunk.start_byte, chunk.end_byte)
            )
            if sym is None:
                # Name and parent match fallback
                named = symbols_by_file_and_name.get(
                    (chunk.repository_file_id, chunk.symbol_name, chunk.parent_name)
                )
                if named:
                    sym = named[0]
            if sym is not None:
                resolved_seed_symbols.append(sym.id)

    # Add directly provided seed symbols
    if seed_symbol_ids:
        resolved_seed_symbols.extend(seed_symbol_ids)

    # Deduplicate seed symbols
    unique_seed_symbols = list(dict.fromkeys(resolved_seed_symbols))
    if not unique_seed_symbols:
        return []

    # 4. Build repository symbol graph
    graph = await get_repository_symbol_graph(session, repository_id)

    # 5. Execute bounded traversal
    traversed_symbols = graph.traverse_bounded(
        seed_symbol_ids=unique_seed_symbols,
        kind="calls",
        max_depth=max_depth,
        direction=direction,
    )
    if not traversed_symbols:
        return []

    # 6. Build chunk lookup index for mapping reached symbols back to chunks
    chunks_by_file_and_bytes: dict[tuple[UUID, int, int], CodeChunkRecord] = {
        (c.repository_file_id, c.start_byte, c.end_byte): c for c in repository_chunks
    }
    chunks_by_file_and_parent: dict[tuple[UUID, str], list[CodeChunkRecord]] = {}
    chunks_by_file: dict[UUID, list[CodeChunkRecord]] = {}
    for c in repository_chunks:
        if c.parent_name:
            chunks_by_file_and_parent.setdefault((c.repository_file_id, c.parent_name), []).append(
                c
            )
        chunks_by_file.setdefault(c.repository_file_id, []).append(c)

    def map_symbol_to_chunks(symbol: Symbol) -> list[CodeChunkRecord]:
        # Primary match: same repository_file_id and exact byte coordinates
        primary = chunks_by_file_and_bytes.get(
            (symbol.repository_file_id, symbol.start_byte, symbol.end_byte)
        )
        if primary is not None:
            return [primary]

        # Fallback A: Class symbol without its own chunk -> method chunks with matching parent_name
        if symbol.kind == "class":
            method_chunks = chunks_by_file_and_parent.get(
                (symbol.repository_file_id, symbol.name), []
            )
            if method_chunks:
                return method_chunks

        # Fallback B: Nested function -> enclosing function chunk using source byte containment
        file_chunks = chunks_by_file.get(symbol.repository_file_id, [])
        enclosing = [
            c
            for c in file_chunks
            if c.start_byte <= symbol.start_byte and c.end_byte >= symbol.end_byte
        ]
        if enclosing:
            # Innermost enclosing chunk
            return [min(enclosing, key=lambda c: c.end_byte - c.start_byte)]

        return []

    # Track seed chunk IDs to exclude them from related results
    excluded_chunk_ids = set(seed_chunk_ids or [])
    for seed_sym_id in unique_seed_symbols:
        seed_sym = symbols_by_id.get(seed_sym_id)
        if seed_sym:
            for c in map_symbol_to_chunks(seed_sym):
                excluded_chunk_ids.add(c.id)

    # 7. Deduplicate reached chunks: retain shortest depth, then deterministic tie-breaker
    best_chunk_results: dict[UUID, tuple[GraphSearchResult, tuple[int, int, str, str]]] = {}

    for traversed in traversed_symbols:
        sym = symbols_by_id.get(traversed.symbol_id)
        if sym is None:
            continue

        matched_chunks = map_symbol_to_chunks(sym)
        for chunk in matched_chunks:
            if chunk.id in excluded_chunk_ids:
                continue

            candidate = GraphSearchResult(
                chunk=chunk,
                symbol_id=traversed.symbol_id,
                seed_symbol_id=traversed.seed_symbol_id,
                depth=traversed.depth,
                relationship_kind=traversed.relationship_kind,
                direction=traversed.direction,
            )
            tie_key = (
                candidate.depth,
                0 if candidate.direction == "outgoing" else 1,
                str(candidate.seed_symbol_id),
                str(candidate.symbol_id),
            )

            if chunk.id not in best_chunk_results:
                best_chunk_results[chunk.id] = (candidate, tie_key)
            else:
                _, existing_key = best_chunk_results[chunk.id]
                if tie_key < existing_key:
                    best_chunk_results[chunk.id] = (candidate, tie_key)

    # 8. Sort results deterministically: depth asc, file_path, start_line, start_byte, chunk.id
    sorted_results = sorted(
        (item[0] for item in best_chunk_results.values()),
        key=lambda r: (
            r.depth,
            r.chunk.file_path,
            r.chunk.start_line,
            r.chunk.start_byte,
            str(r.chunk.id),
        ),
    )

    # 9. Enforce limit
    return sorted_results[:limit]
