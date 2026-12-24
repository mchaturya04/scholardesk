"""Send events to the browser as they happen, one JSON object per line."""
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from .jobs import ModelBusy, ModelLine

logger = logging.getLogger('scholardesk')

BUSY = 'The local AI is still helping other people. Please try again in a minute.'


def in_line(line: ModelLine, seconds: float, work: Callable[[], Iterator[dict]], failure: str) -> Iterator[dict]:
    """Wait for the model, reporting the place in line, then run the work and always give the model back."""
    try:
        for place in line.wait(seconds):
            yield {'type': 'queued', 'place': place}
    except ModelBusy:
        yield {'type': 'error', 'detail': BUSY}
        return
    try:
        yield from work()
    except Exception:
        logger.exception('Model job failed')
        yield {'type': 'error', 'detail': failure}
    finally:
        line.release()


class _EventStream(StreamingResponse):
    """Close the events however the response ends.

    When a reader presses Stop or closes the tab, Starlette abandons the iterator without closing it.
    The model, or that reader's place in line, would then stay taken and block everyone else.
    """

    def __init__(self, events: Iterator[dict]):
        self._events = events
        super().__init__(self._lines(), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})

    async def _lines(self) -> AsyncIterator[str]:
        while (event := await run_in_threadpool(next, self._events, None)) is not None:
            yield json.dumps(event, ensure_ascii=False) + '\n'

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._events.close()


def event_stream(events: Iterator[dict]) -> StreamingResponse:
    return _EventStream(events)
