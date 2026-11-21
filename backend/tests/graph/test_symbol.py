from uuid import UUID

import pytest

from app.graph.symbol import (
    SymbolEdge,
    TraversedSymbol,
    build_symbol_graph,
)


def test_symbol_graph_returns_direct_outgoing_and_incoming_edges() -> None:
    caller_id = UUID("00000000-0000-0000-0000-000000000001")
    callee_id = UUID("00000000-0000-0000-0000-000000000002")
    other_id = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(caller_id, callee_id, "calls"),
            SymbolEdge(other_id, callee_id, "calls"),
        ]
    )

    assert graph.get_relationships(caller_id, "calls") == frozenset({callee_id})
    assert graph.get_related_symbols(callee_id, "calls") == frozenset({caller_id, other_id})


def test_symbol_graph_traversal_is_transitive_and_cycle_safe() -> None:
    first_id = UUID("00000000-0000-0000-0000-000000000001")
    second_id = UUID("00000000-0000-0000-0000-000000000002")
    third_id = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(first_id, second_id, "calls"),
            SymbolEdge(second_id, third_id, "calls"),
            SymbolEdge(third_id, first_id, "calls"),
        ]
    )

    assert graph.get_transitive_relationships(first_id, "calls") == frozenset({second_id, third_id})
    assert first_id not in graph.get_transitive_relationships(
        first_id,
        "calls",
    )


def test_symbol_graph_traversal_filters_by_relationship_kind() -> None:
    first_id = UUID("00000000-0000-0000-0000-000000000001")
    second_id = UUID("00000000-0000-0000-0000-000000000002")
    third_id = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(first_id, second_id, "calls"),
            SymbolEdge(second_id, third_id, "contains"),
        ]
    )

    assert graph.get_transitive_relationships(first_id, "calls") == frozenset({second_id})


def test_symbol_graph_finds_transitive_callers() -> None:
    caller_id = UUID("00000000-0000-0000-0000-000000000001")
    middle_id = UUID("00000000-0000-0000-0000-000000000002")
    changed_id = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(caller_id, middle_id, "calls"),
            SymbolEdge(middle_id, changed_id, "calls"),
        ]
    )

    assert graph.get_transitive_dependents(
        changed_id,
        "calls",
    ) == frozenset({caller_id, middle_id})


def test_traverse_bounded_direct_outgoing() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    callee1 = UUID("00000000-0000-0000-0000-000000000002")
    callee2 = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(seed, callee1, "calls"),
            SymbolEdge(seed, callee2, "calls"),
        ]
    )

    results = graph.traverse_bounded([seed], direction="outgoing", max_depth=1)
    assert len(results) == 2
    assert results == [
        TraversedSymbol(
            symbol_id=callee1,
            seed_symbol_id=seed,
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        ),
        TraversedSymbol(
            symbol_id=callee2,
            seed_symbol_id=seed,
            depth=1,
            relationship_kind="calls",
            direction="outgoing",
        ),
    ]


def test_traverse_bounded_direct_incoming() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    caller = UUID("00000000-0000-0000-0000-000000000002")

    graph = build_symbol_graph(
        [
            SymbolEdge(caller, seed, "calls"),
        ]
    )

    results = graph.traverse_bounded([seed], direction="incoming", max_depth=1)
    assert results == [
        TraversedSymbol(
            symbol_id=caller,
            seed_symbol_id=seed,
            depth=1,
            relationship_kind="calls",
            direction="incoming",
        ),
    ]


def test_traverse_bounded_bidirectional() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    caller = UUID("00000000-0000-0000-0000-000000000002")
    callee = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(caller, seed, "calls"),
            SymbolEdge(seed, callee, "calls"),
        ]
    )

    results = graph.traverse_bounded([seed], direction="both", max_depth=1)
    assert len(results) == 2
    # Outgoing prioritized over incoming in sort order
    assert results[0].symbol_id == callee
    assert results[0].direction == "outgoing"
    assert results[1].symbol_id == caller
    assert results[1].direction == "incoming"


def test_traverse_bounded_two_hop() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    hop1 = UUID("00000000-0000-0000-0000-000000000002")
    hop2 = UUID("00000000-0000-0000-0000-000000000003")
    hop3 = UUID("00000000-0000-0000-0000-000000000004")

    graph = build_symbol_graph(
        [
            SymbolEdge(seed, hop1, "calls"),
            SymbolEdge(hop1, hop2, "calls"),
            SymbolEdge(hop2, hop3, "calls"),
        ]
    )

    depth_1_results = graph.traverse_bounded([seed], direction="outgoing", max_depth=1)
    assert [r.symbol_id for r in depth_1_results] == [hop1]

    depth_2_results = graph.traverse_bounded([seed], direction="outgoing", max_depth=2)
    assert [r.symbol_id for r in depth_2_results] == [hop1, hop2]
    assert depth_2_results[0].depth == 1
    assert depth_2_results[1].depth == 2

    depth_3_results = graph.traverse_bounded([seed], direction="outgoing", max_depth=3)
    assert [r.symbol_id for r in depth_3_results] == [hop1, hop2, hop3]


def test_traverse_bounded_maximum_depth_enforcement() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    graph = build_symbol_graph([])

    with pytest.raises(ValueError, match="max_depth must be an integer between 1 and 3"):
        graph.traverse_bounded([seed], max_depth=0)

    with pytest.raises(ValueError, match="max_depth must be an integer between 1 and 3"):
        graph.traverse_bounded([seed], max_depth=4)

    with pytest.raises(ValueError, match="Invalid direction"):
        graph.traverse_bounded([seed], direction="sideways")  # type: ignore[arg-type]


def test_traverse_bounded_cycle_prevention() -> None:
    first = UUID("00000000-0000-0000-0000-000000000001")
    second = UUID("00000000-0000-0000-0000-000000000002")
    third = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(first, second, "calls"),
            SymbolEdge(second, third, "calls"),
            SymbolEdge(third, first, "calls"),
        ]
    )

    results = graph.traverse_bounded([first], direction="both", max_depth=3)
    # Seed itself must never appear in results
    result_ids = {r.symbol_id for r in results}
    assert first not in result_ids
    assert result_ids == {second, third}


def test_traverse_bounded_duplicate_prevention_retains_shortest_depth() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    target = UUID("00000000-0000-0000-0000-000000000002")
    intermediate = UUID("00000000-0000-0000-0000-000000000003")

    # Path 1: seed -> target (depth 1)
    # Path 2: seed -> intermediate -> target (depth 2)
    graph = build_symbol_graph(
        [
            SymbolEdge(seed, target, "calls"),
            SymbolEdge(seed, intermediate, "calls"),
            SymbolEdge(intermediate, target, "calls"),
        ]
    )

    results = graph.traverse_bounded([seed], direction="outgoing", max_depth=2)
    target_results = [r for r in results if r.symbol_id == target]
    assert len(target_results) == 1
    assert target_results[0].depth == 1


def test_traverse_bounded_filters_by_relationship_kind() -> None:
    seed = UUID("00000000-0000-0000-0000-000000000001")
    callee = UUID("00000000-0000-0000-0000-000000000002")
    child = UUID("00000000-0000-0000-0000-000000000003")

    graph = build_symbol_graph(
        [
            SymbolEdge(seed, callee, "calls"),
            SymbolEdge(seed, child, "contains"),
        ]
    )

    results = graph.traverse_bounded([seed], kind="calls", max_depth=1)
    assert [r.symbol_id for r in results] == [callee]


def test_symbol_graph_edge_cases() -> None:
    # Test line 122: empty seeds
    empty_graph = build_symbol_graph([])
    assert empty_graph.traverse_bounded([]) == []

    # Test line 90: cycle back to starting symbol in get_transitive_dependents
    s1 = UUID("00000000-0000-0000-0000-000000000001")
    s2 = UUID("00000000-0000-0000-0000-000000000002")
    cycle_graph = build_symbol_graph(
        [
            SymbolEdge(s1, s2, "calls"),
            SymbolEdge(s2, s1, "calls"),
        ]
    )
    deps = cycle_graph.get_transitive_dependents(s1, "calls")
    assert deps == frozenset({s2})

    # Test line 156 & 168 & 190: multi-seed traversal reaching seed and tie-breaking
    s3 = UUID("00000000-0000-0000-0000-000000000003")
    s4 = UUID("00000000-0000-0000-0000-000000000004")
    # s1 calls s3, s2 calls s3, s3 calls s1 (cycle to seed), s1 calls s4, s4 calls s3
    complex_graph = build_symbol_graph(
        [
            SymbolEdge(s1, s3, "calls"),
            SymbolEdge(s2, s3, "calls"),
            SymbolEdge(s3, s1, "calls"),
            SymbolEdge(s1, s4, "calls"),
            SymbolEdge(s4, s3, "calls"),
        ]
    )
    traversed = complex_graph.traverse_bounded([s1, s2], direction="outgoing", max_depth=2)
    assert any(t.symbol_id == s3 for t in traversed)
