"""Per-page message rotation.

Extracted from ``main.Application``, which had accumulated pool storage, index
bookkeeping and lookup alongside browser and orchestration concerns. Rotation is
pure logic with no I/O, so isolating it makes it directly testable and keeps the
orchestrator focused on sequencing.
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, List

import utils


def normalize_page_name(name: str) -> str:
    """Return the canonical key for *name* used by pools and indices.

    Pools are keyed case-insensitively (``[MSA Page]`` matches ``MSA Page``), so
    the rotation index must use the same key. Keying indices by the raw name
    while looking pools up case-insensitively meant two rows differing only in
    case shared a pool but advanced two independent counters.
    """
    return name.strip().lower()


class MessageRotation:
    """Serve each page its next message, cycling through that page's own pool."""

    def __init__(self, pools: Dict[str, List[str]]) -> None:
        self._pools = pools
        self._indices: Dict[str, int] = {}

    @property
    def pools(self) -> Dict[str, List[str]]:
        """The loaded pools, keyed by lower-cased section name."""
        return self._pools

    @property
    def total_messages(self) -> int:
        """Total number of configured messages across every pool."""
        return sum(len(messages) for messages in self._pools.values())

    def has_default(self) -> bool:
        """Whether a shared ``[default]`` fallback pool exists."""
        return utils.DEFAULT_MESSAGE_KEY in self._pools

    def missing_pages(self, page_names: Iterable[str]) -> List[str]:
        """Return the names among *page_names* that resolve to no pool at all."""
        if self.has_default():
            return []
        return [name for name in page_names if normalize_page_name(name) not in self._pools]

    def pool_for(self, page_name: str) -> List[str]:
        """Return the rotation pool for *page_name* (its own section or the default)."""
        key = normalize_page_name(page_name)
        pool = self._pools.get(key)
        if pool:
            return pool
        return self._pools[utils.DEFAULT_MESSAGE_KEY]

    def next_message(self, page_name: str) -> str:
        """Advance *page_name*'s rotation and return its message for this cycle.

        Each page steps through its own pool independently and wraps around, so a
        page never receives the same message two cycles in a row (given >= 2
        messages).
        """
        key = normalize_page_name(page_name)
        pool = self.pool_for(page_name)
        index = (self._indices.get(key, -1) + 1) % len(pool)
        self._indices[key] = index
        return pool[index]

    def position(self, page_name: str) -> int:
        """Return the 1-based index of the message last served to *page_name*."""
        return self._indices.get(normalize_page_name(page_name), -1) + 1

    def adopt_indices_from(self, previous: "MessageRotation") -> None:
        """Carry rotation positions over from *previous* after a config reload.

        ``messages.txt`` can be edited while the automation runs. Rebuilding the
        rotation from scratch would restart every page at its first message, so
        positions are preserved where the page still exists; an index past the
        end of a now-shorter pool wraps instead of raising.
        """
        for key, index in previous._indices.items():
            pool = self._pools.get(key) or self._pools.get(utils.DEFAULT_MESSAGE_KEY)
            if pool:
                self._indices[key] = index % len(pool)

    def warn_on_single_message_pools(
        self, page_names: Iterable[str], logger: logging.Logger
    ) -> None:
        """Warn for each page whose pool holds only one message."""
        for name in page_names:
            if len(self.pool_for(name)) == 1:
                logger.warning(
                    "Only one message for '%s'; it will repeat every cycle. Add "
                    "more lines under its section for per-cycle variety.",
                    name,
                )
