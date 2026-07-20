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

**The geometry assumption is load-bearing and unverifiable from Python**, so the
reader validates it in-page and reports why a read is untrustworthy rather than
guessing. A read is rejected when the composer is missing or implausibly narrow
(the column centre would be meaningless) or when the number of candidate bubbles
exceeds :data:`config.MAX_PLAUSIBLE_BUBBLES` (the markup changed and the filter
is matching page chrome). Rejection yields "no reply detected" plus a warning,
which is a visible failure — the previous behaviour was to log whatever the
heuristic produced, so a layout change would have quietly written UI text into
the reply log as if a chatbot had said it.
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional

from playwright.async_api import Page

import config
import platforms

# Shared with ``diagnose.py``: the diagnostic tool exists to report what the
# production reader sees, so both must run the *same* traversal and the *same*
# sidebar filter. They were previously copy-pasted, which meant the diagnostic
# could drift and confidently describe logic no longer in use.
#
# Emitted into both readers below.
_TRAVERSAL_JS = r"""
  const main = document.querySelector('[role="main"]');
  const composerEl = main && (
       main.querySelector('[contenteditable="true"][role="textbox"]')
    || main.querySelector('div[role="textbox"]')
    || document.querySelector('[contenteditable="true"][role="textbox"]'));

  // True when el is inside a link that navigates to another conversation, i.e.
  // a sidebar row (or a "jump to chat" link) rather than a real message bubble.
  // The markers are supplied by the caller because each platform shapes these
  // URLs differently - Messenger uses /t/ and /messages/, Instagram /direct/t/.
  // Hard-coding one platform's shape would let the other's sidebar leak in and
  // be read as replies.
  const MARKERS = (typeof limits !== 'undefined' && limits && limits.threadMarkers)
    ? limits.threadMarkers
    : ['/t/', '/messages/'];
  const inConversationLink = (el) => {
    const a = el.closest('a[href]');
    if (!a) return false;
    const href = a.getAttribute('href') || '';
    return MARKERS.some((m) => href.includes(m));
  };

  // Every leaf-most text node in the thread, with its geometry.
  const collectLeaves = () => {
    const out = [];
    if (!main) return out;
    main.querySelectorAll('div[dir="auto"]').forEach((el) => {
      if (el.querySelector('div[dir="auto"]')) return;   // keep leaf-most text only
      const text = (el.innerText || '').trim();
      if (!text) return;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) return;
      out.push({ el, text, rect: r, link: inConversationLink(el) });
    });
    return out;
  };
"""

# Returns the OPEN thread's text bubbles, each tagged as incoming (from the page)
# or not, in top-to-bottom document order, plus the validity of the read itself.
#
# The critical filter: skip any text that lives inside a *conversation link*
# (``<a href=".../t/<id>">``). Every row in the left conversation sidebar is such
# a link (clicking it opens that chat), and its name + last-message preview would
# otherwise be read as a reply in whatever thread is currently open. Real message
# bubbles in the open thread are NOT wrapped in a conversation link, so this
# removes the sidebar regardless of how Facebook nests its containers. Direction
# is then geometry: left of the composer's column centre => incoming (from page).
_READ_BUBBLES_JS = (
    r"""
(limits) => {
"""
    + _TRAVERSAL_JS
    + r"""
  if (!main) return { ok: false, reason: 'no [role=main] element', bubbles: [] };
  if (!composerEl) {
    return { ok: false, reason: 'composer not found; cannot orient the thread', bubbles: [] };
  }

  const c = composerEl.getBoundingClientRect();
  if (c.width < limits.minComposerWidth) {
    return {
      ok: false,
      reason: 'composer is ' + Math.round(c.width) + 'px wide (min '
              + limits.minComposerWidth + '); geometry is unreliable',
      bubbles: [],
    };
  }

  const colCenter = (c.left + c.right) / 2;
  const margin = Math.max(30, (c.right - c.left) * 0.10);

  const leaves = collectLeaves().filter((n) => !n.link);
  if (leaves.length > limits.maxBubbles) {
    return {
      ok: false,
      reason: 'found ' + leaves.length + ' candidate text nodes (max '
              + limits.maxBubbles + '); the markup likely changed',
      bubbles: [],
    };
  }

  const result = [];
  const seen = new Set();
  leaves.forEach((n) => {
    const center = (n.rect.left + n.rect.right) / 2;
    const incoming = center < (colCenter - margin);    // left-aligned => from page
    const key = n.text + '@' + Math.round(n.rect.top);
    if (seen.has(key)) return;
    seen.add(key);
    result.push({ text: n.text, incoming, top: Math.round(n.rect.top) });
  });
  result.sort((a, b) => a.top - b.top);
  return { ok: true, reason: '', bubbles: result };
}
"""
)

# Ground-truth dump used by ``diagnose.py``: composer box + every leaf text node
# in main, flagged with its x-centre and whether it is inside a conversation link.
DUMP_JS = (
    r"""
(limits) => {
"""
    + _TRAVERSAL_JS
    + r"""
  if (!main) return { composer: null, items: [] };
  const comp = composerEl ? composerEl.getBoundingClientRect() : null;
  const items = collectLeaves().map((n) => ({
    text: n.text.slice(0, 60),
    cx: Math.round((n.rect.left + n.rect.right) / 2),
    left: Math.round(n.rect.left),
    link: n.link,
  }));
  return {
    composer: comp
      ? { left: Math.round(comp.left), right: Math.round(comp.right),
          width: Math.round(comp.width),
          center: Math.round((comp.left + comp.right) / 2) }
      : null,
    items,
  };
}
"""
)


class ReplyMonitor:
    """Read a conversation's thread and detect newly received replies.

    *platform* supplies the thread-link markers used to exclude the left-hand
    conversation sidebar from the read. It defaults to Messenger so existing
    callers are unaffected.
    """

    def __init__(
        self,
        page: Page,
        logger: logging.Logger,
        platform: Optional["platforms.Platform"] = None,
    ) -> None:
        self._page = page
        self._log = logger
        self._platform = platform or platforms.DEFAULT

    async def incoming_snapshot(self) -> List[str]:
        """Return the texts of incoming (page) messages currently in the thread.

        Call this *before* sending so pre-existing automated greetings are
        captured as a baseline and not mistaken for a reply.
        """
        bubbles = await self.read_bubbles()
        return [str(b["text"]) for b in bubbles if b.get("incoming")]

    async def detect_reply(self, baseline_incoming: List[str]) -> Optional[str]:
        """Return the reply text if a new incoming message appeared, else ``None``.

        ``baseline_incoming`` is the snapshot taken before sending. An incoming
        message counts as new when it appears more times than it did in the
        baseline, so a page that repeats an earlier line verbatim is still
        detected — comparing set membership alone treated a repeated canned
        answer as "already seen" and reported no reply.
        """
        bubbles = await self.read_bubbles()
        remaining: Dict[str, int] = {}
        for text in baseline_incoming:
            key = self._normalize(text)
            remaining[key] = remaining.get(key, 0) + 1

        new_incoming: List[str] = []
        for bubble in bubbles:
            if not bubble.get("incoming"):
                continue
            text = str(bubble["text"])
            key = self._normalize(text)
            if remaining.get(key, 0) > 0:
                remaining[key] -= 1     # accounted for by the baseline
                continue
            new_incoming.append(text)

        if not new_incoming:
            return None
        return self._clean_reply(new_incoming[-1])

    async def read_bubbles(self) -> List[Dict[str, object]]:
        """Return the thread's text bubbles, or ``[]`` if the read is untrustworthy.

        Public because ``diagnose.py`` reports on exactly what the production
        reader sees; a private method there would have to duplicate this logic.
        """
        limits = {
            "minComposerWidth": config.MIN_COMPOSER_WIDTH,
            "maxBubbles": config.MAX_PLAUSIBLE_BUBBLES,
            "threadMarkers": list(self._platform.thread_link_markers),
        }
        try:
            payload = await self._page.evaluate(_READ_BUBBLES_JS, limits)
        except Exception as exc:
            self._log.debug("Bubble read failed: %s", exc)
            return []

        if not isinstance(payload, dict):  # pragma: no cover - defensive
            return []
        if not payload.get("ok"):
            # Surfaced at WARNING because a rejected read means reply detection
            # is silently disabled until someone looks at it.
            self._log.warning(
                "Reply reader rejected this %s thread (%s). No reply will be "
                "detected here; check the site's layout or the window size.",
                self._platform.label,
                payload.get("reason", "unknown reason"),
            )
            return []
        return payload.get("bubbles") or []

    # -- internals ----------------------------------------------------------
    @staticmethod
    def _normalize(text: str) -> str:
        """Collapse whitespace and lowercase for tolerant comparison."""
        return " ".join(text.split()).lower()

    @staticmethod
    def _clean_reply(text: str) -> str:
        """Return a tidy single-line-ish version of the reply text."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return " ".join(lines) if lines else text.strip()
