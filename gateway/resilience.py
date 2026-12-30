"""Per-service fault isolation: 3-state circuit breaker, concurrency bulkhead, timeouts, bounded retries, and idempotency cache."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple


DEFAULT_SERVICE_TIMEOUTS: Dict[str, float] = {
    "toolskim": 2.5,
    "memseal": 2.5,
    "sigpass": 2.5,
    "clearsip": 2.5,
    "brefin": 10.0,
    "vestmd": 3.0,
    "safedok": 3.0,
    "knokup": 3.0,
    "relaypad": 3.0,
    "kaged": 5.0,
    "wayve": 25.0,
    "ufq-id": 3.0,
    "rolemd": 3.0,
    "agentapis": 3.0,
    "syncdok": 4.0,
    "fromfive": 4.0,
    "leowser": 10.0,
    "vroker": 3.0,
    "gorigate": 2.0,
    "cellvane": 2.5,
    "siftdex": 2.5,
    "spanproof": 2.5,
    "mimeroom": 2.5,
    "podtap": 2.5,
    "keyhelm": 2.5,
    "seednow": 3.0,
    "askbay": 5.0,
    "folkdex": 2.5,
    "tiltmo": 2.5,
}


class CircuitOpenError(RuntimeError):
    def __init__(self, service: str, retry_after_sec: int):
        super().__init__(f"Circuit breaker open for service '{service}'")
        self.service = service
        self.retry_after_sec = retry_after_sec


class BulkheadFullError(RuntimeError):
    def __init__(self, service: str):
        super().__init__(f"Concurrency bulkhead saturated for service '{service}'")
        self.service = service


@dataclass
class _BreakerState:
    state: str = "closed"  # closed | open | half_open
    consecutive_failures: int = 0
    opened_at: float = 0.0
    total_trips: int = 0
    total_failures: int = 0
    total_successes: int = 0
    last_error: str = ""
    inflight: int = 0


class CircuitBreakerRegistry:
    """Thread-safe per-service circuit breaker + concurrency semaphore bulkhead + timeout policy."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_sec: float = 15.0,
        max_inflight: int = 16,
        timeouts: Optional[Dict[str, float]] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.failure_threshold = max(1, int(failure_threshold))
        self.cooldown_sec = max(0.2, float(cooldown_sec))
        self.max_inflight = max(1, int(max_inflight))
        self.timeouts = dict(DEFAULT_SERVICE_TIMEOUTS)
        if timeouts:
            self.timeouts.update(timeouts)
        self.clock = clock
        self._lock = threading.Lock()
        self._states: Dict[str, _BreakerState] = {}

    def timeout_for(self, service: str) -> float:
        return float(self.timeouts.get(service, 5.0))

    def max_retries_for(self, method: str, *, idempotent: bool = False) -> int:
        if method.upper() in ("GET", "HEAD") or idempotent:
            return 1
        return 0

    def _state(self, service: str) -> _BreakerState:
        st = self._states.get(service)
        if st is None:
            st = _BreakerState()
            self._states[service] = st
        return st

    def acquire(self, service: str) -> None:
        now = self.clock()
        with self._lock:
            st = self._state(service)
            if st.state == "open":
                elapsed = now - st.opened_at
                if elapsed < self.cooldown_sec:
                    retry_after = max(1, int(round(self.cooldown_sec - elapsed)))
                    raise CircuitOpenError(service, retry_after)
                st.state = "half_open"
            if st.inflight >= self.max_inflight:
                raise BulkheadFullError(service)
            st.inflight += 1

    def release_success(self, service: str) -> None:
        with self._lock:
            st = self._state(service)
            st.inflight = max(0, st.inflight - 1)
            st.consecutive_failures = 0
            st.state = "closed"
            st.total_successes += 1

    def release_failure(self, service: str, error: str = "") -> None:
        now = self.clock()
        with self._lock:
            st = self._state(service)
            st.inflight = max(0, st.inflight - 1)
            st.consecutive_failures += 1
            st.total_failures += 1
            st.last_error = str(error)[:160]
            if st.state == "half_open" or st.consecutive_failures >= self.failure_threshold:
                st.state = "open"
                st.opened_at = now
                st.total_trips += 1

    def release_neutral(self, service: str) -> None:
        """Release bulkhead slot without tripping breaker (e.g., deterministic 4xx client errors)."""
        with self._lock:
            st = self._state(service)
            st.inflight = max(0, st.inflight - 1)

    def snapshot(self) -> Dict[str, Any]:
        now = self.clock()
        out: Dict[str, Any] = {}
        with self._lock:
            all_names = sorted(set(self.timeouts.keys()) | set(self._states.keys()))
            for name in all_names:
                st = self._states.get(name, _BreakerState())
                rem = 0.0
                eff_state = st.state
                if st.state == "open":
                    rem = max(0.0, self.cooldown_sec - (now - st.opened_at))
                    if rem == 0.0:
                        eff_state = "half_open"
                out[name] = {
                    "state": eff_state,
                    "consecutiveFailures": st.consecutive_failures,
                    "inflight": st.inflight,
                    "maxInflight": self.max_inflight,
                    "timeoutSec": self.timeout_for(name),
                    "retryAfterSec": int(round(rem)) if eff_state == "open" else 0,
                    "totalTrips": st.total_trips,
                    "totalSuccesses": st.total_successes,
                    "totalFailures": st.total_failures,
                    "lastError": st.last_error,
                }
        return {
            "failureThreshold": self.failure_threshold,
            "cooldownSec": self.cooldown_sec,
            "maxInflight": self.max_inflight,
            "services": out,
        }


class IdempotencyCache:
    """Bounded thread-safe LRU cache preventing duplicate execution on retried loop requests."""

    def __init__(self, *, max_entries: int = 1024, ttl_sec: float = 600.0, clock: Callable[[], float] = time.monotonic):
        self.max_entries = max(1, int(max_entries))
        self.ttl_sec = max(1.0, float(ttl_sec))
        self.clock = clock
        self._lock = threading.Lock()
        self._entries: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()

    def get(self, key: Optional[str]) -> Optional[Dict[str, Any]]:
        k = (key or "").strip()
        if not k:
            return None
        now = self.clock()
        with self._lock:
            entry = self._entries.get(k)
            if not entry:
                return None
            exp, val = entry
            if exp <= now:
                self._entries.pop(k, None)
                return None
            self._entries.move_to_end(k)
            copied = dict(val)
            copied["replayed"] = True
            return copied

    def put(self, key: Optional[str], value: Dict[str, Any]) -> None:
        k = (key or "").strip()
        if not k:
            return
        now = self.clock()
        with self._lock:
            self._entries[k] = (now + self.ttl_sec, dict(value))
            self._entries.move_to_end(k)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
