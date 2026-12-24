"""One model job at a time, with a fair waiting line instead of an immediate refusal."""
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager


class ModelBusy(Exception):
    """Raised when the model did not become free in time."""


class ModelLine:
    """First come, first served access to the model. One job at a time avoids memory spikes on a laptop."""

    def __init__(self, capacity: int = 16):
        self.capacity = capacity
        self.lock = threading.Lock()
        self._guard = threading.Lock()
        self._tickets = deque()

    def busy(self) -> bool:
        return self.lock.locked()

    def _place(self, ticket: object) -> int:
        with self._guard:
            return self._tickets.index(ticket) + 1

    def wait(self, seconds: float, poll: float = 0.5) -> Iterator[int]:
        """Yield this caller's place in line while waiting. The caller holds the model once iteration ends.

        A full line refuses at once, because each waiting request holds a server thread.
        """
        ticket, deadline = object(), time.monotonic() + seconds
        with self._guard:
            if len(self._tickets) >= self.capacity:
                raise ModelBusy
            self._tickets.append(ticket)
        try:
            while True:
                place = self._place(ticket)
                if place == 1 and self.lock.acquire(timeout=poll if seconds else 0):
                    return
                if time.monotonic() >= deadline:
                    raise ModelBusy
                yield place
                if place > 1:
                    time.sleep(poll)
        finally:
            with self._guard:
                self._tickets.remove(ticket)

    def release(self) -> None:
        self.lock.release()

    @contextmanager
    def turn(self, seconds: float = 0) -> Iterator[None]:
        for _ in self.wait(seconds):
            pass
        try:
            yield
        finally:
            self.release()
