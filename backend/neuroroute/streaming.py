"""Bridge an event producer to SSE without depending on a successful terminal write."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from neuroroute.execution import Emit
from neuroroute.journal import TERMINAL


async def stream_run(
    run_id: str, producer: Callable[[Emit], Awaitable[dict[str, Any]]]
) -> AsyncIterator[str]:
    # At most two validated, <=16-node plans per run. Buffer is per response.
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    last = 0

    async def sink(kind: str, event: dict[str, Any]) -> None:
        queue.put_nowait(event)

    async def drive() -> None:
        try:
            await producer(sink)
        except Exception:
            # Never leak raw database/provider errors. EOF below carries an explicit
            # transport failure when the journal did not deliver a terminal event.
            pass
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(drive())
    try:
        while True:
            event = await queue.get()
            if event is None:
                event = {
                    "run_id": run_id,
                    "seq": last + 1,
                    "type": "run_failed",
                    "data": {
                        "run_id": run_id,
                        "status": "failed",
                        "error": "stream_interrupted",
                        "answer": "Run outcome unavailable. Check run history.",
                        "durability": "unknown",
                    },
                }
            last = event["seq"]
            yield f"id: {last}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
            if event["type"] in TERMINAL:
                break
    finally:
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
