from pathlib import Path

from ..core.exceptions import RepositoryPathError


def discover_files(
    repository_path: Path,
) -> list[Path]:
    """
    Discover all files inside a repository recursively.
    """
    if not repository_path.is_dir():
        raise RepositoryPathError(
            f"Repository directory not found: {repository_path}",
        )

    repo_root = repository_path.resolve()
    return [
        path
        for path in repository_path.rglob("*")
        if not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(repo_root)
    ]
