"""Small asyncio helpers of the native search."""

import asyncio
from collections.abc import Coroutine, Iterable
from typing import Any


async def gather_all(coroutines: Iterable[Coroutine[Any, Any, object]]) -> None:
    """Run the coroutines together (the connection pool bounds the real concurrency).

    The first failure cancels the others and is re-raised as itself, not as an exception
    group; an outside cancellation cancels every coroutine.
    """
    try:
        async with asyncio.TaskGroup() as group:
            for coroutine in coroutines:
                group.create_task(coroutine)
    except ExceptionGroup as failures:
        raise failures.exceptions[0] from None
