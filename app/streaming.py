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


def event_stream(events: Iterator[dict]) -> StreamingResponse:
    async def body() -> AsyncIterator[str]:
        try:
            while (event := await run_in_threadpool(next, events, None)) is not None:
                yield json.dumps(event, ensure_ascii=False) + '\n'
        finally:
            # Runs when the reader presses Stop or closes the tab too, which stops the model and frees the line.
            events.close()

    return StreamingResponse(body(), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})
