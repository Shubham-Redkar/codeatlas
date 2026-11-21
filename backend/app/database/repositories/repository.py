from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.repository import Repository


async def create_repository(
    session: AsyncSession,
    name: str,
    url: str,
    branch: str,
    commit_sha: str | None = None,
    embedding_model: str | None = None,
    user_id: UUID | None = None,
) -> Repository:
    """
    Create a repository record.
    """
    repository = Repository(
        name=name,
        url=url,
        branch=branch,
        commit_sha=commit_sha,
        embedding_model=embedding_model,
        user_id=user_id,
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


async def get_repositories_for_user(
    session: AsyncSession,
    user_id: UUID,
) -> list[Repository]:
    """
    List repositories owned by a specific authenticated user.
    Strictly returns only repositories where Repository.user_id == user_id.
    """
    query = (
        select(Repository)
        .options(selectinload(Repository.files))
        .where(Repository.user_id == user_id)
        .order_by(Repository.created_at.desc())
    )
    result = await session.execute(query)
    return list(result.scalars().all())
