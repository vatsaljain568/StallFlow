import threading
import time
from collections import defaultdict, deque

from app.common.errors import ApiError


class RateLimiter:
    """Per-process sliding window. One API container is deployed, so this is sufficient."""

    def __init__(self, limit: int, window_seconds: int = 60):
        self.limit, self.window = limit, window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> None:
        with self.lock:
            moment, hits = time.monotonic(), self.hits[key]
            while hits and hits[0] <= moment - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                raise ApiError(429, "RATE_LIMITED", "Too many attempts. Wait and try again.")
            hits.append(moment)
