import argparse
import asyncio
import logging

from .repositories import purge_expired_security_tokens
from .session import async_session_maker, engine

logger = logging.getLogger(__name__)


async def run_purge_security_tokens(batch_limit: int = 1000) -> int:
    """Execute bounded cleanup of expired consumed_security_tokens rows."""
    async with async_session_maker() as session:
        deleted = await purge_expired_security_tokens(session, batch_limit=batch_limit)
        await session.commit()
    return deleted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CodeAtlas database maintenance commands")
    subparsers = parser.add_subparsers(dest="command", required=True)

    purge_parser = subparsers.add_parser(
        "purge-security-tokens",
        help="Delete expired consumed_security_tokens rows in bounded batches.",
    )
    purge_parser.add_argument(
        "--batch-limit",
        type=int,
        default=1000,
        help="Maximum number of expired rows to delete per invocation (default: 1000).",
    )

    args = parser.parse_args(argv)
    if args.command == "purge-security-tokens":

        async def _run() -> int:
            try:
                return await run_purge_security_tokens(batch_limit=args.batch_limit)
            finally:
                await engine.dispose()

        deleted = asyncio.run(_run())
        logger.info("Purged %d expired security token records.", deleted)
        print(f"Purged {deleted} expired security token records.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
