from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from uuid import UUID

from ..database.session import async_session_maker, engine
from ..services.backfill_source_content import (
    BackfillRepositoryNotFoundError,
    backfill_repository_source_content,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Safely backfill RepositoryFile.content for legacy NULL rows at exact commit SHA."
        ),
    )
    parser.add_argument(
        "--repository-id",
        type=UUID,
        required=True,
        help="Target repository UUID.",
    )
    parser.add_argument(
        "--user-id",
        type=UUID,
        default=None,
        help="Optional owning user UUID to enforce ownership isolation.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and report eligible/skipped files without writing to the database.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of file updates per database transaction batch (default: 50).",
    )
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> int:
    try:
        async with async_session_maker() as session:
            summary = await backfill_repository_source_content(
                session=session,
                repository_id=args.repository_id,
                user_id=args.user_id,
                dry_run=args.dry_run,
                batch_size=args.batch_size,
            )
    except BackfillRepositoryNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: Backfill failed: {exc}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()

    mode = "DRY-RUN" if summary.dry_run else "COMMITTED"
    print(
        f"[{mode}] repository={summary.repository_id} commit={summary.commit_sha} "
        f"null_rows={summary.total_null_rows} eligible={summary.eligible_files} "
        f"backfilled={summary.backfilled_files} "
        f"skipped_unsupported={summary.skipped_unsupported} "
        f"skipped_binary={summary.skipped_binary} "
        f"skipped_missing={summary.skipped_missing_in_checkout} "
        f"skipped_hash_mismatch={summary.skipped_hash_mismatch} "
        f"skipped_unsafe={summary.skipped_unsafe_path} "
        f"skipped_oversized={summary.skipped_oversized}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    args = _parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
