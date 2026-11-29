"""A small in-memory rate limiter for the endpoints that spend Gemini quota.

A public URL that calls an LLM can be spammed, which would use up the free quota for
everyone. This allows each client a few expensive calls per minute.
Limits are per server process: fine for one small instance, not for a large fleet
(that would need a shared store like Redis).
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(
        self, max_calls: int, per_seconds: float, clock=time.monotonic, max_clients: int = 1000
    ):
        self.max_calls = max_calls
        self.per_seconds = per_seconds
        self.clock = clock
        self.max_clients = max_clients  # sweep old entries once this many IPs are tracked
        self.calls: dict[str, deque[float]] = defaultdict(deque)

    def _sweep(self, now: float) -> None:
        """Forget clients with no calls in the current window, so memory can't grow forever."""
        quiet = [k for k, q in self.calls.items() if not q or now - q[-1] >= self.per_seconds]
        for key in quiet:
            del self.calls[key]

    def check(self, key: str) -> None:
        now = self.clock()
        if len(self.calls) >= self.max_clients:
            self._sweep(now)
        recent = self.calls[key]
        while recent and now - recent[0] >= self.per_seconds:
            recent.popleft()
        if len(recent) >= self.max_calls:
            retry = int(self.per_seconds - (now - recent[0])) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Too many requests. Try again in {retry} seconds.",
                headers={"Retry-After": str(retry)},
            )
        recent.append(now)


def client_key(request: Request) -> str:
    """The caller's IP. Behind a proxy (Render), it's in the X-Forwarded-For header.

    Use the LAST address, not the first: a client can send its own X-Forwarded-For
    with any fake IPs, and the proxy appends the real address at the end. Trusting the
    first entry would let anyone bypass the rate limit with a new fake IP per request.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"
