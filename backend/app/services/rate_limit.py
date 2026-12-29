"""Small in-memory rate limiter. Counts are per process, so use a shared
store such as Redis if the app is ever run with several workers."""
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, status

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def limit(key: str, times: int, seconds: int) -> None:
    now = time.monotonic()
    with _lock:
        if len(_hits) > 10_000:
            for old in [k for k, v in _hits.items() if not v or now - v[-1] > 3600]:
                del _hits[old]
        hits = _hits[key]
        while hits and now - hits[0] > seconds:
            hits.popleft()
        if len(hits) >= times:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please try again later.")
        hits.append(now)


def reset() -> None:
    with _lock:
        _hits.clear()
