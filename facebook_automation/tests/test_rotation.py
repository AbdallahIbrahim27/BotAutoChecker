"""Tests for per-page message rotation."""
from __future__ import annotations

import logging

import pytest

from rotation import MessageRotation, normalize_page_name


def make_rotation() -> MessageRotation:
    return MessageRotation(
        {
            "default": ["d1", "d2"],
            "msa page": ["m1", "m2", "m3"],
        }
    )


def test_rotation_cycles_through_a_pages_own_pool() -> None:
    rotation = make_rotation()
    served = [rotation.next_message("MSA Page") for _ in range(4)]
    assert served == ["m1", "m2", "m3", "m1"]     # wraps around


def test_rotation_never_repeats_consecutively() -> None:
    """The core promise: a page gets a different message than the cycle before."""
    rotation = make_rotation()
    served = [rotation.next_message("MSA Page") for _ in range(9)]
    assert all(a != b for a, b in zip(served, served[1:]))


def test_pages_rotate_independently() -> None:
    rotation = make_rotation()
    assert rotation.next_message("MSA Page") == "m1"
    assert rotation.next_message("Other Page") == "d1"     # falls back to default
    assert rotation.next_message("MSA Page") == "m2"       # unaffected by the other
    assert rotation.next_message("Other Page") == "d2"


def test_lookup_is_case_insensitive_and_shares_one_index() -> None:
    """Pools are matched case-insensitively, so indices must be too (L2)."""
    rotation = make_rotation()
    assert rotation.next_message("MSA Page") == "m1"
    assert rotation.next_message("msa page") == "m2"       # continues, not restarts
    assert rotation.next_message("  MSA PAGE  ") == "m3"


def test_pool_for_falls_back_to_default() -> None:
    rotation = make_rotation()
    assert rotation.pool_for("Unknown Page") == ["d1", "d2"]
    assert rotation.pool_for("MSA Page") == ["m1", "m2", "m3"]


def test_missing_pages_reported_only_without_default() -> None:
    with_default = make_rotation()
    assert with_default.missing_pages(["Anything"]) == []

    without_default = MessageRotation({"msa page": ["m1"]})
    assert without_default.missing_pages(["MSA Page", "Ghost Page"]) == ["Ghost Page"]


def test_position_reports_one_based_index() -> None:
    rotation = make_rotation()
    assert rotation.position("MSA Page") == 0     # nothing served yet
    rotation.next_message("MSA Page")
    assert rotation.position("MSA Page") == 1
    rotation.next_message("MSA Page")
    assert rotation.position("MSA Page") == 2


def test_total_messages_counts_every_pool() -> None:
    assert make_rotation().total_messages == 5


def test_adopt_indices_preserves_position_across_reload() -> None:
    """A config reload must not restart every page at its first message (M15)."""
    old = make_rotation()
    old.next_message("MSA Page")
    old.next_message("MSA Page")          # index now 1

    new = make_rotation()
    new.adopt_indices_from(old)
    assert new.next_message("MSA Page") == "m3"   # continues from where it was


def test_adopt_indices_wraps_when_pool_shrank() -> None:
    """An index past the end of a now-shorter pool must wrap, not raise."""
    old = make_rotation()
    for _ in range(3):
        old.next_message("MSA Page")      # index 2

    shrunk = MessageRotation({"default": ["d1"], "msa page": ["only"]})
    shrunk.adopt_indices_from(old)
    assert shrunk.next_message("MSA Page") == "only"


def test_adopt_indices_ignores_pages_that_disappeared() -> None:
    old = make_rotation()
    old.next_message("Ghost Page")

    new = MessageRotation({"msa page": ["m1"]})       # no default, no ghost
    new.adopt_indices_from(old)                        # must not raise
    assert new.next_message("MSA Page") == "m1"


def test_warns_only_for_single_message_pools(caplog) -> None:
    rotation = MessageRotation({"solo page": ["only"], "msa page": ["a", "b"]})
    logger = logging.getLogger("rotation_warn")
    logger.propagate = True
    with caplog.at_level(logging.WARNING, logger="rotation_warn"):
        rotation.warn_on_single_message_pools(["Solo Page", "MSA Page"], logger)
    messages = [record.getMessage() for record in caplog.records]
    assert any("Solo Page" in m for m in messages)
    assert not any("MSA Page" in m for m in messages)


@pytest.mark.parametrize(
    "raw,expected",
    [("MSA Page", "msa page"), ("  Spaced  ", "spaced"), ("UPPER", "upper")],
)
def test_normalize_page_name(raw: str, expected: str) -> None:
    assert normalize_page_name(raw) == expected
