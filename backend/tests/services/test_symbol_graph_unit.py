from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.database.models import SymbolRelationship
from app.services.symbol_graph import (
    get_repository_symbol_graph,
    get_symbol_impact,
)


@pytest.mark.asyncio
async def test_get_repository_symbol_graph_unit() -> None:
    session = AsyncMock()
    repo_id = uuid4()
    s1 = uuid4()
    s2 = uuid4()

    mock_rel = SymbolRelationship(
        id=uuid4(),
        source_symbol_id=s1,
        target_symbol_id=s2,
        kind="calls",
    )

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_rel]
    session.execute = AsyncMock(return_value=mock_result)

    graph = await get_repository_symbol_graph(session, repo_id)
    assert graph.get_relationships(s1, "calls") == frozenset({s2})


@pytest.mark.asyncio
async def test_get_symbol_impact_unit() -> None:
    session = AsyncMock()
    repo_id = uuid4()
    caller = uuid4()
    callee = uuid4()

    mock_rel = SymbolRelationship(
        id=uuid4(),
        source_symbol_id=caller,
        target_symbol_id=callee,
        kind="calls",
    )

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_rel]
    session.execute = AsyncMock(return_value=mock_result)

    impact = await get_symbol_impact(session, repo_id, callee)
    assert caller in impact
