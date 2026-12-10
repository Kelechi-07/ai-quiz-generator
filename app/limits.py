import threading
import time
from collections import defaultdict, deque


class RateLimitError(Exception):
    """Raised when a visitor or the whole service has used its allowance."""


class RateLimiter:
    """Sliding-window limiter kept in memory (fine for a single small server)."""

    def __init__(self, max_events, window_seconds):
        self.max_events = max_events
        self.window = window_seconds
        self._events = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key, now):
        events = self._events[key]
        while events and now - events[0] >= self.window:
            events.popleft()
        return events

    def peek(self, key, now=None):
        """Return (allowed, seconds_until_allowed) without recording."""
        now = time.time() if now is None else now
        with self._lock:
            events = self._prune(key, now)
            if len(events) < self.max_events:
                return True, 0
            return False, int(self.window - (now - events[0])) + 1

    def record(self, key, now=None):
        now = time.time() if now is None else now
        with self._lock:
            self._prune(key, now).append(now)


class GenerationLimits:
    """Protects the free AI quota: per workspace, per IP address and overall."""

    def __init__(self, per_workspace_hour=10, per_ip_hour=30, global_per_day=300):
        self.workspace = RateLimiter(per_workspace_hour, 3600)
        self.ip = RateLimiter(per_ip_hour, 3600)
        self.overall = RateLimiter(global_per_day, 86400)
        self.per_workspace_hour = per_workspace_hour

    def check(self, workspace_id, ip, now=None):
        """Raise RateLimitError if not allowed; otherwise record the attempt."""
        ok, _ = self.overall.peek("all", now)
        if not ok:
            raise RateLimitError(
                "The service has reached its daily generation limit to protect its "
                "free AI quota. Please try again tomorrow.")
        for limiter, key in ((self.workspace, workspace_id), (self.ip, ip)):
            ok, wait = limiter.peek(key, now)
            if not ok:
                minutes = max(1, round(wait / 60))
                raise RateLimitError(
                    f"You have used your {self.per_workspace_hour} quiz generations for "
                    f"this hour. Please try again in about {minutes} minute(s).")
        self.overall.record("all", now)
        self.workspace.record(workspace_id, now)
        self.ip.record(ip, now)