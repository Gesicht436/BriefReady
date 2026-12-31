from collections import defaultdict, deque
from time import monotonic

from fastapi import HTTPException, Request, status

_WINDOW_SECONDS = 60
_MAX_REQUESTS = 60
_requests: dict[str, deque[float]] = defaultdict(deque)


def enforce_rate_limit(request: Request) -> None:
    forwarded = request.headers.get("x-vercel-forwarded-for", "").strip()
    if forwarded:
        client_key = forwarded.split(",", 1)[0].strip()
    else:
        client_key = request.client.host if request.client else "unknown"
    now = monotonic()
    recent = _requests[client_key]
    while recent and now - recent[0] >= _WINDOW_SECONDS:
        recent.popleft()
    if len(recent) >= _MAX_REQUESTS:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests")
    recent.append(now)