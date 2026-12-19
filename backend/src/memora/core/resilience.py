"""Circuit breakers and cost-budget guards for external provider resilience (TRD §14.4, §16.2)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from memora.core.telemetry import record_security_event

BreakerState = Literal["closed", "open", "half_open"]


class CircuitOpenError(RuntimeError):
    """Raised when a downstream provider circuit breaker is open."""

    def __init__(self, service_name: str, retry_after_seconds: int) -> None:
        self.service_name = service_name
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"Circuit breaker open for {service_name}")


class CircuitBreaker:
    """Thread-safe closed/open/half_open circuit breaker."""

    def __init__(
        self,
        service_name: str,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.service_name = service_name
        self.failure_threshold = max(1, failure_threshold)
        self.recovery_timeout_seconds = max(1.0, recovery_timeout_seconds)
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._state: BreakerState = "closed"
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._half_open_in_flight = False

    @property
    def state(self) -> BreakerState:
        with self._lock:
            self._maybe_transition_to_half_open(self._clock())
            return self._state

    def reset(self) -> None:
        with self._lock:
            self._state = "closed"
            self._consecutive_failures = 0
            self._opened_at = None
            self._half_open_in_flight = False

    def before_call(self) -> None:
        now = self._clock()
        with self._lock:
            self._maybe_transition_to_half_open(now)
            if self._state == "open":
                remaining = (
                    int(self.recovery_timeout_seconds - (now - (self._opened_at or now))) + 1
                )
                record_security_event(
                    event_type="circuit_breaker_rejected",
                    outcome="throttled",
                    route_class=self.service_name,
                )
                raise CircuitOpenError(self.service_name, max(1, remaining))
            if self._state == "half_open":
                if self._half_open_in_flight:
                    raise CircuitOpenError(self.service_name, 5)
                self._half_open_in_flight = True

    def record_success(self) -> None:
        with self._lock:
            self._state = "closed"
            self._consecutive_failures = 0
            self._opened_at = None
            self._half_open_in_flight = False

    def record_failure(self) -> None:
        now = self._clock()
        tripped = False
        with self._lock:
            self._half_open_in_flight = False
            if self._state == "half_open":
                self._state = "open"
                self._opened_at = now
                tripped = True
            else:
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.failure_threshold:
                    self._state = "open"
                    self._opened_at = now
                    tripped = True
        if tripped:
            record_security_event(
                event_type="circuit_breaker_open",
                outcome="tripped",
                route_class=self.service_name,
            )

    def _maybe_transition_to_half_open(self, now: float) -> None:
        if (
            self._state == "open"
            and self._opened_at is not None
            and (now - self._opened_at) >= self.recovery_timeout_seconds
        ):
            self._state = "half_open"
            self._half_open_in_flight = False


class CircuitBreakerRegistry:
    """Shared registry of provider circuit breakers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(
        self,
        service_name: str,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ) -> CircuitBreaker:
        with self._lock:
            breaker = self._breakers.get(service_name)
            if breaker is None:
                breaker = CircuitBreaker(
                    service_name,
                    failure_threshold=failure_threshold,
                    recovery_timeout_seconds=recovery_timeout_seconds,
                )
                self._breakers[service_name] = breaker
            return breaker

    def reset_all(self) -> None:
        with self._lock:
            for breaker in self._breakers.values():
                breaker.reset()


class DailyTokenBudget:
    """Bounded daily token budget guard to mitigate AI cost-denial (TRD §14.4)."""

    def __init__(self, *, max_daily_tokens: int = 2_000_000) -> None:
        self._max_daily_tokens = max(1000, max_daily_tokens)
        self._lock = threading.Lock()
        self._date_key = datetime.now(UTC).date()
        self._used_tokens = 0

    def configure(self, max_daily_tokens: int) -> None:
        with self._lock:
            self._max_daily_tokens = max(1000, max_daily_tokens)

    def reset(self) -> None:
        with self._lock:
            self._date_key = datetime.now(UTC).date()
            self._used_tokens = 0

    def check_and_reserve(
        self, estimated_tokens: int = 1500, *, reservation: UUID | None = None
    ) -> bool:
        with self._lock:
            today = datetime.now(UTC).date()
            if self._date_key != today:
                self._date_key = today
                self._used_tokens = 0
            if (
                self._used_tokens + estimated_tokens > self._max_daily_tokens
                or estimated_tokens <= 0
            ):
                return False
            self._used_tokens += estimated_tokens
            return True

    def record_actual(
        self, total_tokens: int, *, estimated_reserved: int = 1500, reservation: UUID | None = None
    ) -> None:
        with self._lock:
            if self._date_key == datetime.now(UTC).date():
                self._used_tokens = max(
                    0, self._used_tokens + max(0, total_tokens) - estimated_reserved
                )


class PostgresBudget:
    """Each cost mutation commits independently of the external call."""

    def __init__(self, engine: Engine, limit: int):
        self.engine = engine
        self.limit = limit

    def _call(self, sql: str, params: dict) -> bool:
        try:
            with self.engine.begin() as conn:
                conn.execute(text("SET LOCAL ROLE memora_worker"))
                conn.execute(text("SET LOCAL lock_timeout = '2s'"))
                return bool(conn.scalar(text(sql), params))
        except SQLAlchemyError:
            record_security_event(
                event_type="ai_budget_unavailable", outcome="error", route_class="openrouter"
            )
            return False

    def check_and_reserve(self, estimated_tokens: int, *, reservation: UUID) -> bool:
        return self._call(
            "SELECT public.memora_reserve_ai(:id,:cost,:ceiling)",
            {"id": reservation, "cost": estimated_tokens, "ceiling": self.limit},
        )

    def record_actual(
        self, total_tokens: int, *, estimated_reserved: int, reservation: UUID
    ) -> None:
        self._call(
            "SELECT public.memora_reconcile_ai(:id,:cost)",
            {"id": reservation, "cost": total_tokens},
        )


CIRCUIT_BREAKERS = CircuitBreakerRegistry()
AI_TOKEN_BUDGET = DailyTokenBudget()
