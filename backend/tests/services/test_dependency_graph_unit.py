from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.database.models import RepositoryFile
from app.graph import Dependency
from app.services.dependency_graph import (
    get_transitive_dependencies,
    get_transitive_dependents,
)
from app.services.dependency_graph_details import get_file_dependency_details


@pytest.mark.asyncio
async def test_transitive_dependencies_and_dependents_unit() -> None:
    session = AsyncMock()
    repo_id = uuid4()
    file_a_id = uuid4()
    file_b_id = uuid4()

    file_a = RepositoryFile(id=file_a_id, repository_id=repo_id, path="app/a.py", size_bytes=100)
    file_b = RepositoryFile(id=file_b_id, repository_id=repo_id, path="app/b.py", size_bytes=200)

    # 1. Nonexistent file returns []
    with patch("app.services.dependency_graph.get_repository_file", return_value=None):
        assert await get_transitive_dependencies(session, uuid4()) == []
        assert await get_transitive_dependents(session, uuid4()) == []

    # 2. Existing file with transitive dependencies
    dep = Dependency(source="app/a.py", target="app/b.py")
    with (
        patch("app.services.dependency_graph.get_repository_file", return_value=file_a),
        patch("app.services.dependency_graph.get_repository_dependencies", return_value=[dep]),
        patch("app.services.dependency_graph.get_repository_files_by_paths", return_value=[file_b]),
    ):
        results = await get_transitive_dependencies(session, file_a_id)
        assert results == [file_b]

    # 3. Existing file with transitive dependents
    with (
        patch("app.services.dependency_graph.get_repository_file", return_value=file_b),
        patch("app.services.dependency_graph.get_repository_dependencies", return_value=[dep]),
        patch("app.services.dependency_graph.get_repository_files_by_paths", return_value=[file_a]),
    ):
        dependents = await get_transitive_dependents(session, file_b_id)
        assert dependents == [file_a]


@pytest.mark.asyncio
async def test_get_file_dependency_details_unit() -> None:
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()

    # 1. Nonexistent file returns None
    with patch("app.services.dependency_graph_details.get_repository_file", return_value=None):
        assert await get_file_dependency_details(session, file_id) is None

    # 2. Existing file
    target_file = RepositoryFile(id=file_id, repository_id=repo_id, path="main.py", size_bytes=50)
    dep_file = RepositoryFile(id=uuid4(), repository_id=repo_id, path="util.py", size_bytes=60)

    target_details = "app.services.dependency_graph_details"
    with (
        patch(f"{target_details}.get_repository_file", return_value=target_file),
        patch(f"{target_details}.get_file_dependencies", return_value=[dep_file]),
        patch(f"{target_details}.get_file_dependents", return_value=[]),
        patch(f"{target_details}.get_transitive_dependencies", return_value=[dep_file]),
        patch(f"{target_details}.get_transitive_dependents", return_value=[]),
    ):
        details = await get_file_dependency_details(session, file_id)
        assert details is not None
        assert details["file"] == target_file
        assert details["dependencies"] == [dep_file]
        assert details["transitive_dependencies"] == [dep_file]
        assert details["dependents"] == []
        assert details["transitive_dependents"] == []
