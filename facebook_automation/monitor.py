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
(defined by the message composer).

A reply is an incoming message that appears **below our own sent message** in the
thread. That position is the primary test, because it is the one thing that
cannot be faked by timing: everything above the message we just sent was already
there, whatever the reader believed beforehand. Older revisions instead compared
against a *baseline* snapshot taken before sending, and trusted that snapshot
absolutely — so when the baseline came back empty (the thread had not finished
rendering, or the read was rejected outright) every message already in the
conversation looked new, and the newest of them was logged as a fresh reply.
That produced confident false positives: a school's "For inquiries, kindly call
…" from three days earlier was recorded as an 18-second response, and the
dashboard showed a 100% reply rate for a page that had answered nothing.

The baseline is still used, but only as a fallback for when our sent message
cannot be located in the thread, and only when the baseline read actually
succeeded. An unanchored, untrusted read now reports *no reply* — a false
negative, which is visible and harmless, rather than a fabricated answer
attributed to someone else's chatbot.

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
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple, Union

from playwright.async_api import Page

import config
import platforms


@dataclass(frozen=True)
class Baseline:
    """What was in the thread before we sent, and whether we actually know it.

    ``trusted`` is the field that matters. :meth:`ReplyMonitor.read_bubbles`
    returns an empty list both when the thread genuinely holds no messages and
    when the read was rejected, and the two used to be indistinguishable to the
    caller. Collapsing them meant a failed read was silently interpreted as an
    empty conversation, which is the strongest possible claim rather than the
    weakest.

    ``sent_text`` is the message we are about to send. It lets the detector
    anchor on our own bubble instead of relying on this snapshot at all.
    """

    texts: List[str] = field(default_factory=list)
    trusted: bool = True
    sent_text: Optional[str] = None

    @classmethod
    def coerce(cls, value: Union["Baseline", Sequence[str], None]) -> "Baseline":
        """Accept a bare list of texts as a trusted, unanchored baseline."""
        if isinstance(value, cls):
            return value
        return cls(texts=list(value or []))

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

    async def incoming_snapshot(self, sent_text: Optional[str] = None) -> Baseline:
        """Capture the thread as it stands *before* sending.

        Records whether the read succeeded, so a rejected read is not later
        mistaken for an empty conversation. Pass *sent_text* — the message about
        to be sent — so the detector can anchor on our own bubble.
        """
        ok, bubbles = await self._read()
        return Baseline(
            texts=[str(b["text"]) for b in bubbles if b.get("incoming")],
            trusted=ok,
            sent_text=sent_text,
        )

    async def detect_reply(
        self, baseline: Union[Baseline, Sequence[str], None]
    ) -> Optional[str]:
        """Return the reply text if the page has answered, else ``None``.

        Prefers position: an incoming message below our own sent message is new
        by construction, no matter what the pre-send snapshot said. Only when
        our message cannot be found in the thread does this fall back to
        comparing against the baseline, and only if that baseline is trustworthy.
        """
        base = Baseline.coerce(baseline)
        ok, bubbles = await self._read()
        if not ok:
            return None

        anchor = self._find_sent_message(bubbles, base.sent_text)
        if anchor is not None:
            # Everything below our own message postdates it. No baseline
            # arithmetic needed - and none wanted, since a page is entitled to
            # answer with the same words it used before we sent.
            new_incoming = [
                str(b["text"]) for b in bubbles[anchor + 1:] if b.get("incoming")
            ]
        elif base.trusted:
            new_incoming = self._beyond_baseline(bubbles, base.texts)
        else:
            # No anchor and no reliable baseline: we cannot tell an answer from
            # thread history. Reporting "no reply" understates what happened;
            # reporting a reply would invent one.
            self._log.warning(
                "Cannot tell new messages from existing ones in this %s thread: "
                "the pre-send read failed and the sent message was not found. "
                "Reporting no reply rather than guessing.",
                self._platform.label,
            )
            return None

        if not new_incoming:
            return None
        return self._clean_reply(new_incoming[-1])

    async def read_bubbles(self) -> List[Dict[str, object]]:
        """Return the thread's text bubbles, or ``[]`` if the read is untrustworthy.

        Public because ``diagnose.py`` reports on exactly what the production
        reader sees; a private method there would have to duplicate this logic.
        Callers that must distinguish "nothing there" from "could not tell" want
        :meth:`_read` instead — conflating the two is what produced phantom
        replies.
        """
        _ok, bubbles = await self._read()
        return bubbles

    async def _read(self) -> Tuple[bool, List[Dict[str, object]]]:
        """Return ``(read_succeeded, bubbles)``.

        The boolean is the part that cannot be inferred from the list: an empty
        list means "no messages" when ok, and "no idea" when not.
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
            return False, []

        if not isinstance(payload, dict):  # pragma: no cover - defensive
            return False, []
        if not payload.get("ok"):
            # Surfaced at WARNING because a rejected read means reply detection
            # is silently disabled until someone looks at it.
            self._log.warning(
                "Reply reader rejected this %s thread (%s). No reply will be "
                "detected here; check the site's layout or the window size.",
                self._platform.label,
                payload.get("reason", "unknown reason"),
            )
            return False, []
        return True, payload.get("bubbles") or []

    # -- internals ----------------------------------------------------------
    def _find_sent_message(
        self, bubbles: List[Dict[str, object]], sent_text: Optional[str]
    ) -> Optional[int]:
        """Index of our own sent message, or ``None`` if it is not on screen.

        Searches from the bottom: the same message is sent to a page on every
        cycle, so the thread routinely holds several identical outgoing bubbles
        and only the last one is the send we are currently waiting on.
        """
        if not sent_text:
            return None
        wanted = self._normalize(sent_text)
        if not wanted:
            return None
        for index in range(len(bubbles) - 1, -1, -1):
            bubble = bubbles[index]
            if bubble.get("incoming"):
                continue
            if self._normalize(str(bubble.get("text", ""))) == wanted:
                return index
        return None

    def _beyond_baseline(
        self, bubbles: List[Dict[str, object]], baseline_texts: List[str]
    ) -> List[str]:
        """Incoming messages present more often now than before we sent.

        Counting occurrences rather than testing set membership means a page
        that repeats an earlier line verbatim still registers as having replied.
        """
        remaining: Dict[str, int] = {}
        for text in baseline_texts:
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
        return new_incoming

    @staticmethod
    def _normalize(text: str) -> str:
        """Collapse whitespace and lowercase for tolerant comparison."""
        return " ".join(text.split()).lower()

    @staticmethod
    def _clean_reply(text: str) -> str:
        """Return a tidy single-line-ish version of the reply text."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return " ".join(lines) if lines else text.strip()
