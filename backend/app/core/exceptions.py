class CodeAtlasError(Exception):
    """Base exception for application-specific errors."""


class GitError(CodeAtlasError):
    """Base exception for Git-related errors."""


class GitCloneError(GitError):
    """Raised when a Git repository cannot be cloned."""


class RepositoryPathError(CodeAtlasError):
    """Raised when a repository path is invalid."""


class RepositoryLimitError(CodeAtlasError):
    """Raised when a repository exceeds configured resource or account limits."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 413,
        code: str = "REPOSITORY_LIMIT_EXCEEDED",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class UnsupportedLanguageError(CodeAtlasError, ValueError):
    """Raised when a language is not supported by the parser."""


class UpstreamServiceError(CodeAtlasError):
    """Base exception for upstream service infrastructure failures."""


class UpstreamConnectionError(UpstreamServiceError):
    """Raised when connection to an upstream service fails."""


class UpstreamTimeoutError(UpstreamServiceError):
    """Raised when an upstream service request times out."""


class UpstreamResponseError(UpstreamServiceError):
    """Raised when an upstream service returns an error or invalid response."""


class LLMError(UpstreamServiceError):
    """Base exception for LLM text generation failures."""


class LLMConnectionError(UpstreamConnectionError, LLMError):
    """Raised when connecting to the LLM service fails."""


class LLMTimeoutError(UpstreamTimeoutError, LLMError):
    """Raised when an LLM request times out."""


class LLMResponseError(UpstreamResponseError, LLMError):
    """Raised when the LLM service returns an invalid or error response."""


class EmbeddingError(UpstreamServiceError):
    """Base exception for embedding generation failures."""


class EmbeddingConnectionError(UpstreamConnectionError, EmbeddingError):
    """Raised when connecting to the embedding service fails."""


class EmbeddingTimeoutError(UpstreamTimeoutError, EmbeddingError):
    """Raised when an embedding request times out."""


class EmbeddingResponseError(UpstreamResponseError, EmbeddingError):
    """Raised when the embedding service returns an invalid or error response."""
