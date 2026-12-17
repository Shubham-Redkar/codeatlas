import asyncio
import os
from pathlib import Path

from ..core.config import get_settings
from ..core.exceptions import GitCloneError, RepositoryLimitError


def _measure_directory_bytes(root: Path) -> int:
    total = 0
    for dirpath, _, filenames in os.walk(root, followlinks=False):
        for filename in filenames:
            file_path = Path(dirpath) / filename
            try:
                if not file_path.is_symlink():
                    total += file_path.stat().st_size
            except OSError:
                continue
    return total


async def clone_repository(
    url: str,
    destination: Path,
    branch: str | None = None,
) -> Path:
    """
    Clone a Git repository into the given destination.
    """
    destination_exists = await asyncio.to_thread(
        destination.exists,
    )

    if destination_exists:
        raise GitCloneError(
            f"Clone destination already exists: {destination}",
        )

    await asyncio.to_thread(
        destination.parent.mkdir,
        parents=True,
        exist_ok=True,
    )

    command = [
        "git",
        "clone",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.symlinks=false",
        "--depth",
        "1",
        "--single-branch",
        "--no-recurse-submodules",
    ]
    if url.startswith(("http://", "https://")):
        command.extend(["-c", "protocol.file.allow=never", "-c", "http.followRedirects=false"])

    if branch is not None:
        command.extend(["--branch", branch])

    command.extend(["--", url, str(destination)])

    process: asyncio.subprocess.Process | None = None
    settings = get_settings()
    clone_timeout = float(settings.git_clone_timeout_seconds)

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        async with asyncio.timeout(clone_timeout):
            communicate_task = asyncio.create_task(process.communicate())
            try:
                while not communicate_task.done():
                    if await asyncio.to_thread(destination.exists):
                        clone_bytes = await asyncio.to_thread(
                            _measure_directory_bytes,
                            destination,
                        )
                        if clone_bytes > settings.max_clone_disk_bytes:
                            if process.returncode is None:
                                process.kill()
                                await process.wait()
                            communicate_task.cancel()
                            limit_mb = settings.max_clone_disk_bytes / (1024 * 1024)
                            raise RepositoryLimitError(
                                f"Cloned repository size exceeds the {limit_mb:.0f} MiB "
                                "clone disk limit.",
                                status_code=413,
                                code="REPOSITORY_CLONE_TOO_LARGE",
                            )
                    await asyncio.sleep(0.15)
                _, stderr = await communicate_task
            except asyncio.CancelledError:
                if not communicate_task.done():
                    communicate_task.cancel()
                raise

    except TimeoutError as exc:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()

        raise GitCloneError(
            f"Git clone operation timed out after {settings.git_clone_timeout_seconds} seconds.",
        ) from exc

    except asyncio.CancelledError:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise

    except OSError as exc:
        raise GitCloneError(
            f"Failed to execute Git while cloning repository: {url}",
        ) from exc

    if process.returncode != 0:
        error = stderr.decode(errors="replace").strip()

        raise GitCloneError(
            f"Failed to clone repository '{url}': {error}",
        )

    clone_bytes = await asyncio.to_thread(_measure_directory_bytes, destination)
    if clone_bytes > settings.max_clone_disk_bytes:
        limit_mb = settings.max_clone_disk_bytes / (1024 * 1024)
        raise RepositoryLimitError(
            f"Cloned repository size ({clone_bytes / (1024 * 1024):.1f} MiB) exceeds the "
            f"{limit_mb:.0f} MiB clone disk limit.",
            status_code=413,
            code="REPOSITORY_CLONE_TOO_LARGE",
        )

    return destination


async def get_repository_commit_sha(
    destination: Path,
) -> str:
    """
    Get the commit SHA of HEAD for the cloned repository.
    """
    process: asyncio.subprocess.Process | None = None

    try:
        process = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(destination),
            "rev-parse",
            "HEAD",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=30.0,
        )

    except TimeoutError as exc:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()

        raise GitCloneError(
            "Timed out while determining repository commit SHA.",
        ) from exc

    except asyncio.CancelledError:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise

    except OSError as exc:
        raise GitCloneError(
            "Failed to execute Git while determining repository commit SHA",
        ) from exc

    if process.returncode != 0:
        error = stderr.decode(errors="replace").strip()
        raise GitCloneError(
            f"Failed to determine repository commit SHA: {error}",
        )

    sha = stdout.decode(errors="replace").strip()
    if not sha:
        raise GitCloneError(
            "Repository commit SHA could not be determined",
        )

    return sha
