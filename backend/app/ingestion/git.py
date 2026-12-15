import asyncio
from pathlib import Path

from ..core.exceptions import GitCloneError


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

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        async with asyncio.timeout(300.0):
            _, stderr = await process.communicate()

    except TimeoutError as exc:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()

        raise GitCloneError(
            "Git clone operation timed out after 300 seconds.",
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
