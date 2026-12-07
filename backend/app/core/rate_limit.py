from collections import defaultdict, deque
import ipaddress
import threading
import time
from typing import Callable, Deque, Dict

from fastapi import Depends, HTTPException, Request, status

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.models.user import User


class InMemoryRateLimiter:
    """Thread-safe sliding-window in-process rate limiter keyed by IP or user ID."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._checks_since_prune = 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._checks_since_prune = 0

    def _prune_stale_locked(self, cutoff: float) -> None:
        stale_keys = []
        for k, bucket in self._hits.items():
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                stale_keys.append(k)
        for k in stale_keys:
            del self._hits[k]

    def check(self, key: str, max_requests: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait a moment before trying again.",
                )
            bucket.append(now)
            self._checks_since_prune += 1
            if self._checks_since_prune >= 256:
                self._prune_stale_locked(cutoff)
                self._checks_since_prune = 0


rate_limiter = InMemoryRateLimiter()


def _is_trusted_proxy(peer_host: str, trusted_entries: list[str]) -> bool:
    if not trusted_entries:
        return False
    if "*" in trusted_entries:
        return True
    if peer_host in trusted_entries:
        return True
    try:
        peer_ip = ipaddress.ip_address(peer_host)
    except ValueError:
        return False
    for entry in trusted_entries:
        try:
            if "/" in entry:
                if peer_ip in ipaddress.ip_network(entry, strict=False):
                    return True
            elif peer_ip == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def _extract_client_ip(request: Request) -> str:
    peer_host = request.client.host if request.client else "unknown"
    settings = get_settings()
    if _is_trusted_proxy(peer_host, settings.trusted_proxies_list):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            candidate = forwarded.split(",")[0].strip()
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    return peer_host


def rate_limit(
    bucket_name: str, max_requests_getter: Callable[[], int]
) -> Callable[[Request], None]:
    """Per-IP sliding-window rate limiter for unauthenticated endpoints (login/signup)."""

    def _dependency(request: Request) -> None:
        settings = get_settings()
        if not settings.RATE_LIMIT_ENABLED:
            return
        client_ip = _extract_client_ip(request)
        limit = max_requests_getter()
        rate_limiter.check(
            f"{bucket_name}:{client_ip}", max_requests=limit, window_seconds=60
        )

    return _dependency


def rate_limit_user(
    bucket_name: str, max_requests_getter: Callable[[], int]
) -> Callable[[User], None]:
    """Per-user sliding-window rate limiter for authenticated compute/upload endpoints."""

    def _dependency(current_user: User = Depends(get_current_user)) -> None:
        settings = get_settings()
        if not settings.RATE_LIMIT_ENABLED:
            return
        limit = max_requests_getter()
        rate_limiter.check(
            f"{bucket_name}:{current_user.id}", max_requests=limit, window_seconds=60
        )

    return _dependency
