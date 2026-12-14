import re
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

URL_PATTERN = re.compile(
    r"(?:https?://|www\.|(?:[a-z0-9-]+\.)+[a-z]{2,})[^\s<>()]*",
    re.IGNORECASE,
)


def find_blocked_urls(content: str, allowed_domains: list[str]) -> list[str]:
    allowed = {domain.casefold().strip(".") for domain in allowed_domains}
    blocked = []
    for candidate in URL_PATTERN.findall(content):
        normalized = candidate if "://" in candidate else f"https://{candidate}"
        hostname = (urlparse(normalized.rstrip(".,!?;:")).hostname or "").casefold()
        if not any(hostname == domain or hostname.endswith(f".{domain}") for domain in allowed):
            blocked.append(candidate)
    return blocked


class MessageRateLimiter:
    def __init__(self) -> None:
        self._messages: dict[tuple[int, int], deque[float]] = defaultdict(deque)

    def exceeded(
        self, guild_id: int, user_id: int, limit: int, interval_seconds: int
    ) -> bool:
        now = time.monotonic()
        key = (guild_id, user_id)
        timestamps = self._messages[key]
        while timestamps and now - timestamps[0] > interval_seconds:
            timestamps.popleft()
        timestamps.append(now)
        return len(timestamps) == limit + 1

    def forget_user(self, guild_id: int, user_id: int) -> None:
        self._messages.pop((guild_id, user_id), None)


class JoinRateLimiter:
    def __init__(self) -> None:
        self._joins: dict[int, deque[float]] = defaultdict(deque)

    def exceeded(self, guild_id: int, limit: int, interval_seconds: int) -> bool:
        now = time.monotonic()
        timestamps = self._joins[guild_id]
        while timestamps and now - timestamps[0] > interval_seconds:
            timestamps.popleft()
        timestamps.append(now)
        return len(timestamps) == limit
