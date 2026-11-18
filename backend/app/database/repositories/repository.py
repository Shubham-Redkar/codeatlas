from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.repository import Repository


async def create_repository(
    session: AsyncSession,
    name: str,
    url: str,
    branch: str,
    commit_sha: str | None = None,
) -> Repository:
    """
    Create a repository record.
    """
    repository = Repository(
        name=name,
        url=url,
        branch=branch,
        commit_sha=commit_sha,
    )

    session.add(repository)
    await session.flush()

    return repository


async def get_repository(
    session: AsyncSession,
    repository_id: UUID,
) -> Repository | None:
    """
    Get a repository by ID.
    """
    result = await session.execute(select(Repository).where(Repository.id == repository_id))
    return result.scalar_one_or_none()
