"""Run an async use case from a sync CLI command, with the database open around it.

    run_with_database(IngestService().run, request, on_start=...)

The only place in the CLI that opens `Database`: commands and services never mention it.
One `asyncio.run` per command, so the engine lives in exactly one event loop and is disposed at
the end. A long-lived server does the same once, in its startup hook (a FastMCP lifespan).
"""

import asyncio
from collections.abc import Awaitable, Callable

from concierge.bootstrap import Database


def run_with_database[**P, T](
    fn: Callable[P, Awaitable[T]], /, *args: P.args, **kwargs: P.kwargs
) -> T:
    async def main() -> T:
        async with Database():
            return await fn(*args, **kwargs)

    return asyncio.run(main())
