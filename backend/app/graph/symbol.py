from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class SymbolEdge:
    source: UUID
    target: UUID
    kind: str


@dataclass(frozen=True, slots=True)
class TraversedSymbol:
    symbol_id: UUID
    seed_symbol_id: UUID
    depth: int
    relationship_kind: str
    direction: str


@dataclass(frozen=True, slots=True)
class SymbolGraph:
    edges: tuple[SymbolEdge, ...]

    def get_relationships(
        self,
        symbol_id: UUID,
        kind: str,
    ) -> frozenset[UUID]:
        """Return symbols directly reached by outgoing relationships."""
        return frozenset(
            edge.target for edge in self.edges if edge.source == symbol_id and edge.kind == kind
        )

    def get_related_symbols(
        self,
        symbol_id: UUID,
        kind: str,
    ) -> frozenset[UUID]:
        """Return symbols with incoming relationships to this symbol."""
        return frozenset(
            edge.source for edge in self.edges if edge.target == symbol_id and edge.kind == kind
        )

    def get_transitive_relationships(
        self,
        symbol_id: UUID,
        kind: str,
    ) -> frozenset[UUID]:
        """Return all reachable symbols, excluding the starting symbol."""
        adjacency: dict[UUID, set[UUID]] = defaultdict(set)
        for edge in self.edges:
            if edge.kind == kind:
                adjacency[edge.source].add(edge.target)

        visited: set[UUID] = set()
        pending = deque(adjacency[symbol_id])

        while pending:
            current = pending.popleft()
            if current == symbol_id or current in visited:
                continue

            visited.add(current)
            pending.extend(adjacency[current] - visited)

        return frozenset(visited)

    def get_transitive_dependents(
        self,
        symbol_id: UUID,
        kind: str,
    ) -> frozenset[UUID]:
        """Return all symbols that transitively lead to this symbol."""
        reverse_adjacency: dict[UUID, set[UUID]] = defaultdict(set)

        for edge in self.edges:
            if edge.kind == kind:
                reverse_adjacency[edge.target].add(edge.source)

        visited: set[UUID] = set()
        pending = deque(reverse_adjacency[symbol_id])

        while pending:
            current = pending.popleft()
            if current == symbol_id or current in visited:
                continue

            visited.add(current)
            pending.extend(reverse_adjacency[current] - visited)

        return frozenset(visited)

    def traverse_bounded(
        self,
        seed_symbol_ids: Iterable[UUID],
        kind: str = "calls",
        max_depth: int = 1,
        direction: Literal["outgoing", "incoming", "both"] = "both",
    ) -> list[TraversedSymbol]:
        """Perform bounded BFS traversal from seed symbols.

        Traverses edges of the specified `kind` up to `max_depth` (1 <= max_depth <= 3)
        along `direction` ('outgoing', 'incoming', or 'both').
        Returns reached symbols with traversal metadata, excluding seed symbols.
        When multiple paths reach the same symbol, the path with the shortest depth is retained,
        with deterministic tie-breaking.
        """
        if not (1 <= max_depth <= 3):
            raise ValueError(f"max_depth must be an integer between 1 and 3, got {max_depth}.")

        if direction not in ("outgoing", "incoming", "both"):
            raise ValueError(
                f"Invalid direction: {direction!r}. Must be 'outgoing', 'incoming', or 'both'."
            )

        unique_seeds = tuple(dict.fromkeys(seed_symbol_ids))
        if not unique_seeds:
            return []

        outgoing_adjacency: dict[UUID, list[UUID]] = defaultdict(list)
        incoming_adjacency: dict[UUID, list[UUID]] = defaultdict(list)

        for edge in self.edges:
            if edge.kind == kind:
                outgoing_adjacency[edge.source].append(edge.target)
                incoming_adjacency[edge.target].append(edge.source)

        visited_seeds = set(unique_seeds)

        # best_results maps symbol_id to TraversedSymbol
        best_results: dict[UUID, TraversedSymbol] = {}

        # BFS queue elements: (current_node, origin_seed, current_depth, current_direction)
        queue: deque[tuple[UUID, UUID, int, str]] = deque()

        for seed in unique_seeds:
            if direction in ("outgoing", "both"):
                for target in outgoing_adjacency[seed]:
                    if target not in visited_seeds:
                        queue.append((target, seed, 1, "outgoing"))
            if direction in ("incoming", "both"):
                for source in incoming_adjacency[seed]:
                    if source not in visited_seeds:
                        queue.append((source, seed, 1, "incoming"))

        enqueued_min_depth: dict[tuple[UUID, str], int] = {}

        while queue:
            current, seed_origin, depth, path_direction = queue.popleft()

            if current in visited_seeds:
                continue

            tie_key = (depth, 0 if path_direction == "outgoing" else 1, str(seed_origin))

            if current in best_results:
                existing = best_results[current]
                existing_tie_key = (
                    existing.depth,
                    0 if existing.direction == "outgoing" else 1,
                    str(existing.seed_symbol_id),
                )
                if tie_key < existing_tie_key:
                    best_results[current] = TraversedSymbol(
                        symbol_id=current,
                        seed_symbol_id=seed_origin,
                        depth=depth,
                        relationship_kind=kind,
                        direction=path_direction,
                    )
            else:
                best_results[current] = TraversedSymbol(
                    symbol_id=current,
                    seed_symbol_id=seed_origin,
                    depth=depth,
                    relationship_kind=kind,
                    direction=path_direction,
                )

            if depth < max_depth:
                expansion_key = (current, path_direction)
                if (
                    expansion_key in enqueued_min_depth
                    and enqueued_min_depth[expansion_key] <= depth
                ):
                    continue
                enqueued_min_depth[expansion_key] = depth

                if path_direction == "outgoing":
                    for nxt in outgoing_adjacency[current]:
                        if nxt not in visited_seeds:
                            queue.append((nxt, seed_origin, depth + 1, "outgoing"))
                elif path_direction == "incoming":
                    for nxt in incoming_adjacency[current]:
                        if nxt not in visited_seeds:
                            queue.append((nxt, seed_origin, depth + 1, "incoming"))

        return sorted(
            best_results.values(),
            key=lambda item: (
                item.depth,
                0 if item.direction == "outgoing" else 1,
                str(item.seed_symbol_id),
                str(item.symbol_id),
            ),
        )


def build_symbol_graph(
    edges: list[SymbolEdge],
) -> SymbolGraph:
    """Build an immutable symbol graph from relationship edges."""
    return SymbolGraph(edges=tuple(edges))
