"""Reply detection for an open Messenger conversation.

The detector reads only the **active thread's message list** — the ``role="grid"``
of message rows that sits above the composer — and never the left-hand
conversation list. This is crucial: that sidebar lists every chat by name and
shows a *preview* of its latest message, so scanning it causes one
conversation's text to be mis-attributed as a reply in another (e.g. MSA's
tuition answer surfacing as a B.well "reply", or a question sent to B.well
surfacing under MSA). Reading only inside the message grid excludes it.

Sender direction is inferred from geometry, which is language-independent and
resilient to Facebook's changing class names: the page's incoming messages are
left-aligned, while our outgoing messages sit at or right of the column centre
(defined by the message composer). A reply is a *newly appeared* incoming
message — pages such as universities show an automated greeting the moment a
chat opens, so the incoming messages already present before we send are recorded
as a baseline and excluded.
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional

from playwright.async_api import Page

# Returns the OPEN thread's text bubbles, each tagged as incoming (from the page)
# or not, in top-to-bottom document order. All geometry is computed in-page.
#
# The critical filter: skip any text that lives inside a *conversation link*
# (``<a href=".../t/<id>">``). Every row in the left conversation sidebar is such
# a link (clicking it opens that chat), and its name + last-message preview would
# otherwise be read as a reply in whatever thread is currently open. Real message
# bubbles in the open thread are NOT wrapped in a conversation link, so this
# removes the sidebar regardless of how Facebook nests its containers. Direction
# is then geometry: left of the composer's column centre => incoming (from page).
_READ_BUBBLES_JS = r"""
() => {
  const main = document.querySelector('[role="main"]');
  if (!main) return [];
  const composer = main.querySelector('[contenteditable="true"][role="textbox"]')
                || main.querySelector('div[role="textbox"]')
                || document.querySelector('[contenteditable="true"][role="textbox"]');
  let colLeft, colRight;
  if (composer) {
    const c = composer.getBoundingClientRect();
    colLeft = c.left; colRight = c.right;
  } else {
    const m = main.getBoundingClientRect();
    colLeft = m.left; colRight = m.right;
  }
  const colCenter = (colLeft + colRight) / 2;
  const margin = Math.max(30, (colRight - colLeft) * 0.10);

  // True when el is inside a link that navigates to another conversation, i.e.
  // a sidebar row (or a "jump to chat" link) rather than a real message bubble.
  const inConversationLink = (el) => {
    const a = el.closest('a[href]');
    if (!a) return false;
    const href = a.getAttribute('href') || '';
    return href.includes('/t/') || href.includes('/messages/');
  };

  const result = [];
  const seen = new Set();
  main.querySelectorAll('div[dir="auto"]').forEach((el) => {
    if (el.querySelector('div[dir="auto"]')) return;   // keep leaf-most text only
    if (inConversationLink(el)) return;                // drop left-sidebar previews
    const text = (el.innerText || '').trim();
    if (!text) return;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return;
    const center = (r.left + r.right) / 2;
    const incoming = center < (colCenter - margin);    // left-aligned => from page
    const key = text + '@' + Math.round(r.top);
    if (seen.has(key)) return;
    seen.add(key);
    result.push({ text, incoming, top: Math.round(r.top) });
  });
  result.sort((a, b) => a.top - b.top);
  return result;
}
"""


class ReplyMonitor:
    """Read a conversation's thread and detect newly received replies."""

    def __init__(self, page: Page, logger: logging.Logger) -> None:
        self._page = page
        self._log = logger

    async def incoming_snapshot(self) -> List[str]:
        """Return the texts of incoming (page) messages currently in the thread.

        Call this *before* sending so pre-existing automated greetings are
        captured as a baseline and not mistaken for a reply.
        """
        bubbles = await self._read_bubbles()
        return [b["text"] for b in bubbles if b.get("incoming")]

    async def detect_reply(self, baseline_incoming: List[str]) -> Optional[str]:
        """Return the reply text if a new incoming message appeared, else ``None``.

        ``baseline_incoming`` is the snapshot taken before sending. Any incoming
        message whose text is not in that baseline is treated as a reply; the
        most recent such message is returned.
        """
        bubbles = await self._read_bubbles()
        baseline = {self._normalize(t) for t in baseline_incoming}
        new_incoming = [
            b["text"] for b in bubbles
            if b.get("incoming") and self._normalize(b["text"]) not in baseline
        ]
        if not new_incoming:
            return None
        return self._clean_reply(new_incoming[-1])

    # -- internals ----------------------------------------------------------
    async def _read_bubbles(self) -> List[Dict[str, object]]:
        """Evaluate the in-page reader, tolerating transient evaluation errors."""
        try:
            bubbles = await self._page.evaluate(_READ_BUBBLES_JS)
        except Exception as exc:
            self._log.debug("Bubble read failed: %s", exc)
            return []
        return bubbles or []

    @staticmethod
    def _normalize(text: str) -> str:
        """Collapse whitespace and lowercase for tolerant comparison."""
        return " ".join(text.split()).lower()

    @staticmethod
    def _clean_reply(text: str) -> str:
        """Return a tidy single-line-ish version of the reply text."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return " ".join(lines) if lines else text.strip()
