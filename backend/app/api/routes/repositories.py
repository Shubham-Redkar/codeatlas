from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import HttpUrl

from ...database.repositories import get_repository, get_repository_files
from ...schemas.reasoning import (
    CodeQueryRequest,
    CodeQueryResponse,
    RetrievedSourceResponse,
    ValidatedCitationResponse,
)
from ...schemas.repositories import (
    RepositoryCreateRequest,
    RepositoryFileContentResponse,
    RepositoryFileItemResponse,
    RepositoryResponse,
)
from ...services import (
    answer_code_question,
    get_repository_file_content,
    ingest_repository,
)
from ..dependencies import SessionDep

router = APIRouter(
    prefix="/repositories",
    tags=["repositories"],
)


@router.post(
    "",
    response_model=RepositoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_repository(
    request: RepositoryCreateRequest,
    session: SessionDep,
) -> RepositoryResponse:
    """Create and index a Git repository."""
    repository, file_count = await ingest_repository(
        session=session,
        url=str(request.url),
        branch=request.branch,
    )

    return RepositoryResponse(
        id=repository.id,
        name=repository.name,
        url=HttpUrl(repository.url),
        branch=repository.branch,
        file_count=file_count,
        commit_sha=getattr(repository, "commit_sha", None),
    )


@router.get(
    "/{repository_id}/files",
    response_model=list[RepositoryFileItemResponse],
    status_code=status.HTTP_200_OK,
)
async def list_repository_files(
    repository_id: UUID,
    session: SessionDep,
) -> list[RepositoryFileItemResponse]:
    """Return all indexed files for a repository."""
    repository = await get_repository(session, repository_id)
    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found.",
        )

    files = await get_repository_files(
        session=session,
        repository_id=repository_id,
    )

    return [
        RepositoryFileItemResponse(
            id=file.id,
            path=file.path,
            language=file.language,
            size_bytes=file.size_bytes,
        )
        for file in files
    ]


@router.get(
    "/{repository_id}/files/{file_id}/content",
    response_model=RepositoryFileContentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_repository_file_content_scoped(
    repository_id: UUID,
    file_id: UUID,
    session: SessionDep,
) -> RepositoryFileContentResponse:
    """Return raw source code content for an indexed repository file."""
    return await get_repository_file_content(session, file_id)


@router.post(
    "/{repository_id}/query",
    response_model=CodeQueryResponse,
    status_code=status.HTTP_200_OK,
)
async def query_repository(
    repository_id: UUID,
    request: CodeQueryRequest,
    session: SessionDep,
) -> CodeQueryResponse:
    """Answer a question about a repository using hybrid retrieval and LLM reasoning."""
    response = await answer_code_question(
        session=session,
        repository_id=repository_id,
        query=request.query,
        limit=request.limit,
    )

    return CodeQueryResponse(
        answer=response.answer,
        sources=[
            RetrievedSourceResponse(
                file_path=s.file_path,
                start_line=s.start_line,
                end_line=s.end_line,
                language=s.language,
                symbol_name=s.symbol_name,
                symbol_kind=s.symbol_kind,
                parent_name=s.parent_name,
                score=s.score,
                rrf_score=s.rrf_score,
                rerank_score=s.rerank_score,
                vector_rank=s.vector_rank,
                graph_rank=s.graph_rank,
                vector_distance=s.vector_distance,
                graph_depth=s.graph_depth,
                graph_direction=s.graph_direction,
            )
            for s in response.sources
        ],
        citations=[
            ValidatedCitationResponse(
                raw_text=c.raw_text,
                file_path=c.file_path,
                start_line=c.start_line,
                end_line=c.end_line,
                status=c.status,
                matched_source_path=c.matched_source_path,
            )
            for c in response.citations
        ],
    )
