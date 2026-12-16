from pathlib import Path

IGNORED_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        "coverage",
    }
)

IGNORED_SUFFIXES: frozenset[str] = frozenset(
    {
        ".pyc",
        ".pyo",
        ".o",
        ".so",
        ".class",
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
    }
)

SENSITIVE_FILENAMES: frozenset[str] = frozenset(
    {
        ".env",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        ".npmrc",
        ".pypirc",
        "credentials.json",
    }
)

ALLOWED_ENV_TEMPLATES: frozenset[str] = frozenset(
    {
        ".env.example",
        ".env.sample",
        ".env.template",
    }
)


def is_sensitive_file(path: Path) -> bool:
    """Return True for credential, key, or secret files that must not be indexed."""
    name = path.name.lower()
    if name in ALLOWED_ENV_TEMPLATES:
        return False
    if name in SENSITIVE_FILENAMES or name.startswith(".env."):
        return True
    return path.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".jks"}


def filter_files(
    files: list[Path],
) -> list[Path]:
    """
    Filter out files that should not be analyzed by CodeAtlas.
    """
    return [
        path
        for path in files
        if not any(directory in IGNORED_DIRECTORIES for directory in path.parts)
        and path.suffix.lower() not in IGNORED_SUFFIXES
        and not is_sensitive_file(path)
    ]
