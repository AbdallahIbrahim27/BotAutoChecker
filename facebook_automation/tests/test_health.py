"""Tests for per-page health tracking and alert transitions (H3)."""
from __future__ import annotations

from health import PageHealth, Transition


def test_healthy_page_never_alerts() -> None:
    health = PageHealth(threshold=2)
    for _ in range(5):
        assert health.record_reply("MSA Page") is None
    assert not health.is_down("MSA Page")


def test_alerts_once_when_threshold_reached() -> None:
    health = PageHealth(threshold=2)
    assert health.record_no_reply("MSA Page") is None            # 1 - below threshold
    assert health.record_no_reply("MSA Page") is Transition.WENT_DOWN   # 2 - fires


def test_does_not_re_alert_while_still_down() -> None:
    """One alert per outage, not one per cycle - repeated alerts get ignored."""
    health = PageHealth(threshold=2)
    health.record_no_reply("MSA Page")
    assert health.record_no_reply("MSA Page") is Transition.WENT_DOWN
    for _ in range(10):
        assert health.record_no_reply("MSA Page") is None
    assert health.consecutive_no_reply("MSA Page") == 12


def test_recovery_is_reported_once() -> None:
    health = PageHealth(threshold=1)
    assert health.record_no_reply("MSA Page") is Transition.WENT_DOWN
    assert health.record_reply("MSA Page") is Transition.RECOVERED
    assert health.record_reply("MSA Page") is None      # already healthy
    assert not health.is_down("MSA Page")


def test_reply_resets_the_silence_counter() -> None:
    health = PageHealth(threshold=3)
    health.record_no_reply("MSA Page")
    health.record_no_reply("MSA Page")
    health.record_reply("MSA Page")
    assert health.consecutive_no_reply("MSA Page") == 0
    assert health.record_no_reply("MSA Page") is None   # counting starts over


def test_can_go_down_again_after_recovering() -> None:
    health = PageHealth(threshold=1)
    assert health.record_no_reply("A") is Transition.WENT_DOWN
    assert health.record_reply("A") is Transition.RECOVERED
    assert health.record_no_reply("A") is Transition.WENT_DOWN


def test_skip_does_not_count_as_silence() -> None:
    """A page that can't be messaged is a config problem, not a dead chatbot."""
    health = PageHealth(threshold=2)
    health.record_no_reply("MSA Page")
    health.record_skip("MSA Page")
    assert health.consecutive_no_reply("MSA Page") == 0
    assert health.record_no_reply("MSA Page") is None   # threshold not reached


def test_pages_are_tracked_independently() -> None:
    health = PageHealth(threshold=1)
    assert health.record_no_reply("A") is Transition.WENT_DOWN
    assert health.record_reply("B") is None
    assert health.is_down("A")
    assert not health.is_down("B")


def test_down_pages_lists_only_alerted_pages() -> None:
    health = PageHealth(threshold=2)
    health.record_no_reply("A")
    health.record_no_reply("A")      # A is down
    health.record_no_reply("B")      # B is silent but under threshold
    health.record_reply("C")
    assert health.down_pages() == {"A": 2}
