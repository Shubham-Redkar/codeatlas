from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from ...database.models import Repository, RepositoryFile
from ...database.repositories import get_repository, get_repository_file
from ...schemas.dependency_graph import FileDependencyResponse
from ...schemas.repositories import RepositoryFileContentResponse
from ...services import get_file_dependency_details, get_repository_file_content
from ..dependencies import CurrentUserDep, HttpClientDep, SessionDep

router = APIRouter(
    prefix="/repositories/files",
    tags=["dependency graph"],
)


async def _verify_file_access(
    session: SessionDep,
    file_id: UUID,
    current_user: CurrentUserDep,
) -> tuple[RepositoryFile, Repository]:
    """Verify that a file exists and belongs to a repository owned by the authenticated user.
    Returns HTTP 404 if the file, repository, or ownership is invalid or unauthorized.
    """
    file = await get_repository_file(session=session, repository_file_id=file_id)
    if file is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository file not found.",
        )

    repository = await get_repository(session=session, repository_id=file.repository_id)
    if repository is None or repository.user_id is None or repository.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository file not found.",
        )

    return file, repository


@router.get(
    "/{file_id}/dependencies",
    response_model=FileDependencyResponse,
    status_code=status.HTTP_200_OK,
)
async def get_file_dependencies(
    file_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> FileDependencyResponse:
    """Return direct and transitive dependencies and dependents for an authorized file."""
    file, _ = await _verify_file_access(session, file_id, current_user)

    details = await get_file_dependency_details(
        session=session,
        repository_file_id=file.id,
    )

    if details is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository file not found.",
        )

    return FileDependencyResponse(
        file_id=file.id,
        path=file.path,
        dependencies=[item.path for item in details["dependencies"]],
        transitive_dependencies=[item.path for item in details["transitive_dependencies"]],
        dependents=[item.path for item in details["dependents"]],
        transitive_dependents=[item.path for item in details["transitive_dependents"]],
    )


@router.get(
    "/{file_id}/content",
    response_model=RepositoryFileContentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_file_content(
    file_id: UUID,
    session: SessionDep,
    http_client: HttpClientDep,
    current_user: CurrentUserDep,
) -> RepositoryFileContentResponse:
    """Return raw verified source code content for an authorized repository file."""
    file, repository = await _verify_file_access(session, file_id, current_user)

    return await get_repository_file_content(
        session=session,
        file_id=file.id,
        repository_id=repository.id,
        http_client=http_client,
    )
