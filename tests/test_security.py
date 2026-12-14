import unittest

from nexus.security import (
    JoinRateLimiter,
    MessageRateLimiter,
    find_blocked_urls,
)


class LinkFilterTests(unittest.TestCase):
    def test_allowed_domain_includes_subdomains_but_not_lookalikes(self) -> None:
        blocked = find_blocked_urls(
            "https://shop.example.com and https://example.com.evil.test",
            ["example.com"],
        )
        self.assertEqual(blocked, ["https://example.com.evil.test"])

    def test_www_link_is_checked(self) -> None:
        self.assertEqual(find_blocked_urls("www.evil.test", []), ["www.evil.test"])

    def test_bare_domain_is_checked(self) -> None:
        self.assertEqual(find_blocked_urls("Visit evil.test now", []), ["evil.test"])


class RateLimiterTests(unittest.TestCase):
    def test_spam_only_triggers_when_limit_is_crossed(self) -> None:
        limiter = MessageRateLimiter()
        results = [
            limiter.exceeded(1, 2, limit=2, interval_seconds=30)
            for _ in range(4)
        ]
        self.assertEqual(results, [False, False, True, False])

    def test_raid_alert_triggers_once_at_threshold(self) -> None:
        limiter = JoinRateLimiter()
        results = [
            limiter.exceeded(1, limit=3, interval_seconds=30)
            for _ in range(4)
        ]
        self.assertEqual(results, [False, False, True, False])


if __name__ == "__main__":
    unittest.main()
