"""Principal, IP-risk, and operation-cost rate limiting (API §18.2, TRD §14.3)."""

from __future__ import annotations

import base64
import hashlib
import inspect
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Literal

from fastapi import Request

from memora.api.security import get_authenticated_request
from memora.core.telemetry import normalize_route_class, record_security_event

LimitCategory = Literal[
    "privacy_sensitive",
    "ingestion_costly",
    "report_submission",
    "auth_sensitive",
    "mutation",
    "read",
    "health",
    "ip_unauthenticated",
]


@dataclass(frozen=True, slots=True)
class QuotaRule:
    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    category: LimitCategory
    retry_after_seconds: int = 0


DEFAULT_QUOTAS: dict[LimitCategory, QuotaRule] = {
    "privacy_sensitive": QuotaRule(limit=8, window_seconds=60),
    "ingestion_costly": QuotaRule(limit=15, window_seconds=60),
    "report_submission": QuotaRule(limit=12, window_seconds=60),
    "auth_sensitive": QuotaRule(limit=12, window_seconds=60),
    "mutation": QuotaRule(limit=60, window_seconds=60),
    "read": QuotaRule(limit=180, window_seconds=60),
    "health": QuotaRule(limit=300, window_seconds=60),
    "ip_unauthenticated": QuotaRule(limit=90, window_seconds=60),
}


def classify_operation_cost(method: str, route_class: str) -> LimitCategory:
    """Classify an incoming request into its API §18.2 cost category."""
    upper_method = method.upper()
    if route_class.startswith("/health"):
        return "health"
    if route_class.startswith("/v1/privacy/"):
        if upper_method == "POST" or route_class.endswith("/download"):
            return "privacy_sensitive"
        return "read"
    if route_class.startswith("/v1/learning-updates"):
        if upper_method == "POST":
            return "ingestion_costly"
        return "mutation" if upper_method in {"PATCH", "PUT", "DELETE"} else "read"
    if upper_method == "POST" and "/reports" in route_class:
        return "report_submission"
    if route_class == "/v1/session/revoke" and upper_method == "POST":
        return "auth_sensitive"
    if upper_method in {"POST", "PUT", "PATCH", "DELETE"}:
        return "mutation"
    return "read"


def extract_client_ip(request: Request, *, trust_proxy_headers: bool = False) -> str:
    """Resolve client IP safely without trusting spoofable headers unless enabled."""
    if trust_proxy_headers:
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
        real_ip = request.headers.get("X-Real-IP", "").strip()
        if real_ip:
            return real_ip[:64]
    client = request.client
    return (client.host if client and client.host else "unknown")[:64]


def _override_principal_subject(request: Request) -> str | None:
    """Resolve principal subject from an active FastAPI auth override (e.g. test harness)."""
    app = request.scope.get("app")
    overrides = getattr(app, "dependency_overrides", None)
    if not isinstance(overrides, dict):
        return None
    override = overrides.get(get_authenticated_request)
    if override is None or not callable(override):
        return None
    try:
        sig = inspect.signature(override)
        for param in sig.parameters.values():
            if param.default is inspect.Parameter.empty and param.kind not in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                return None
        resolved = override()
    except Exception:
        return None
    context = getattr(resolved, "context", resolved)
    subject = getattr(context, "subject", None) or getattr(context, "user_id", None)
    if isinstance(subject, str) and subject:
        return subject
    return None


def extract_principal_bucket(request: Request) -> str | None:
    """Derive a non-reversible principal key without storing raw JWTs."""
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if not token:
            return None
        parts = token.split(".")
        if len(parts) == 3:
            try:
                padded = parts[1] + "=" * (-len(parts[1]) % 4)
                claims = json.loads(
                    base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
                )
                sub = claims.get("sub")
                if isinstance(sub, str) and sub:
                    digest = hashlib.sha256(sub.encode("utf-8")).hexdigest()[:24]
                    return f"sub:{digest}"
            except Exception:
                pass
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:24]
        return f"tok:{digest}"

    override_subject = _override_principal_subject(request)
    if override_subject is not None:
        digest = hashlib.sha256(override_subject.encode("utf-8")).hexdigest()[:24]
        return f"sub:{digest}"
    return None


class SlidingWindowRateLimiter:
    """Thread-safe, memory-bounded sliding-window rate limiter."""

    def __init__(
        self,
        *,
        quotas: dict[LimitCategory, QuotaRule] | None = None,
        max_buckets: int = 10_000,
    ) -> None:
        self._quotas = dict(quotas or DEFAULT_QUOTAS)
        self._max_buckets = max(100, max_buckets)
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def configure(self, quotas: dict[LimitCategory, QuotaRule]) -> None:
        with self._lock:
            self._quotas = dict(quotas)
            self._buckets.clear()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check(
        self,
        *,
        category: LimitCategory,
        principal: str | None,
        client_ip: str,
        now: float | None = None,
    ) -> RateLimitDecision:
        """Evaluate principal and IP-risk buckets and return rate-limit decision."""
        current = time.monotonic() if now is None else now
        checks: list[tuple[LimitCategory, str]] = []

        if principal is not None:
            checks.append((category, f"p:{category}:{principal}"))
            # Secondary per-IP backstop at 2x quota to blunt credential stuffing across principals.
            checks.append((category, f"ip2x:{category}:{client_ip}"))
        else:
            if category == "health":
                checks.append(("health", f"ip:health:{client_ip}"))
            else:
                checks.append(("ip_unauthenticated", f"ip:anon:{client_ip}"))

        with self._lock:
            if len(self._buckets) > self._max_buckets:
                self._evict_stale(current)

            for idx, (rule_category, bucket_key) in enumerate(checks):
                rule = self._quotas[rule_category]
                effective_limit = (
                    rule.limit * 2 if (principal is not None and idx == 1) else rule.limit
                )
                queue = self._buckets.setdefault(bucket_key, deque())
                cutoff = current - rule.window_seconds
                while queue and queue[0] <= cutoff:
                    queue.popleft()
                if len(queue) >= effective_limit:
                    oldest = queue[0]
                    retry_after = max(1, int(rule.window_seconds - (current - oldest)) + 1)
                    return RateLimitDecision(
                        allowed=False,
                        category=rule_category,
                        retry_after_seconds=retry_after,
                    )

            for _, bucket_key in checks:
                self._buckets.setdefault(bucket_key, deque()).append(current)

        return RateLimitDecision(allowed=True, category=category)

    def _evict_stale(self, now: float) -> None:
        max_window = max(rule.window_seconds for rule in self._quotas.values())
        cutoff = now - max_window
        stale_keys = [
            key for key, queue in self._buckets.items() if not queue or queue[-1] <= cutoff
        ]
        for key in stale_keys:
            self._buckets.pop(key, None)
        if len(self._buckets) > self._max_buckets:
            # Drop oldest keys if still above cap to guarantee bounded memory.
            excess = len(self._buckets) - self._max_buckets
            for key in list(self._buckets.keys())[:excess]:
                self._buckets.pop(key, None)


RATE_LIMITER = SlidingWindowRateLimiter()


def evaluate_request_rate_limit(
    request: Request,
    *,
    limiter: SlidingWindowRateLimiter = RATE_LIMITER,
    trust_proxy_headers: bool = False,
) -> RateLimitDecision:
    """Classify and check rate limits for a FastAPI Request."""
    route_class = normalize_route_class(request)
    category = classify_operation_cost(request.method, route_class)
    principal = extract_principal_bucket(request)
    client_ip = extract_client_ip(request, trust_proxy_headers=trust_proxy_headers)
    decision = limiter.check(category=category, principal=principal, client_ip=client_ip)
    if not decision.allowed:
        record_security_event(
            event_type="rate_limited",
            outcome="throttled",
            route_class=route_class,
            limit_category=decision.category,
        )
    return decision
