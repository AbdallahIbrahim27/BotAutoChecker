"""Per-platform browser adapters.

The automation drives two different chat products through one browser. They
differ in small, specific ways — which cookie proves you are logged in, what a
composer looks like, how the site words "you cannot message this account" — and
in nothing else. This module holds exactly those differences, so the rest of the
codebase can stay platform-agnostic: :mod:`messenger` asks a
:class:`Platform` for its selectors rather than reading a global constant, and
:mod:`main` never branches on which site a target belongs to.

A target's platform is **inferred from its URL host**, never declared. That is
deliberate: a `Platform` column in ``pages.csv`` would be a second source of
truth that can disagree with the URL, and the disagreement would only surface as
a confusing failure mid-cycle. The host already says unambiguously which product
a conversation lives on.

Adding a third platform means adding one :class:`Platform` below and nothing
else.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse


@dataclass(frozen=True)
class Platform:
    """Everything that differs between one chat product and another."""

    key: str
    label: str

    #: Hosts a conversation URL may point at. Targets are operator-supplied and
    #: are handed to a browser carrying live sessions, so anything outside the
    #: union of these sets is refused at load time rather than navigated to.
    hosts: frozenset

    #: The cookie whose presence proves an authenticated session. Chosen
    #: carefully per platform — see the Instagram note below.
    auth_cookie: str

    #: Cookie domain suffix the auth cookie must belong to. Without this a
    #: cookie of the same name set by another site would read as "logged in".
    cookie_domain: str

    home_url: str
    login_url: str

    #: Tried in order; the first that becomes visible wins. Ordered
    #: most-specific first so a generic fallback cannot shadow a precise match.
    composer_selectors: Tuple[str, ...]

    #: Matched case-insensitively against the visible page text. A hit means the
    #: conversation cannot receive a message, so the page is skipped rather than
    #: retried.
    block_phrases: Tuple[str, ...]

    #: Substrings that identify an ``<a href>`` as a link to *another*
    #: conversation, i.e. a row in the left-hand thread list. The reply reader
    #: excludes text inside these, because that sidebar shows every chat by name
    #: together with a preview of its latest message — without the filter, one
    #: conversation's text is mis-attributed as a reply in another.
    thread_link_markers: Tuple[str, ...]

    def owns(self, host: str) -> bool:
        """Whether *host* belongs to this platform."""
        return host.lower() in self.hosts


# ---------------------------------------------------------------------------
# Messenger
# ---------------------------------------------------------------------------
MESSENGER = Platform(
    key="messenger",
    label="Messenger",
    hosts=frozenset({
        "facebook.com", "www.facebook.com", "m.facebook.com",
        "messenger.com", "www.messenger.com",
    }),
    # c_user holds the numeric account id and is only set once authenticated.
    auth_cookie="c_user",
    cookie_domain="facebook.com",
    home_url="https://www.facebook.com/",
    login_url="https://www.facebook.com/login",
    composer_selectors=(
        'div[aria-label="Message"][contenteditable="true"]',
        'div[aria-label^="Message"][role="textbox"]',
        'div[contenteditable="true"][role="textbox"]',
        'div[role="textbox"][contenteditable="true"]',
    ),
    block_phrases=(
        "Message unavailable",
        "You can't message this Page",
        "You can't message this account",
        "You can't reply to this conversation",
        "This content isn't available right now",
        "This person isn't available right now",
        "The link you followed may be broken",
    ),
    thread_link_markers=("/t/", "/messages/"),
)


# ---------------------------------------------------------------------------
# Instagram
# ---------------------------------------------------------------------------
INSTAGRAM = Platform(
    key="instagram",
    label="Instagram",
    hosts=frozenset({"instagram.com", "www.instagram.com"}),
    # sessionid, NOT csrftoken. Instagram sets csrftoken for anonymous visitors
    # too, so checking for it would report a logged-out browser as authenticated
    # and the run would fail later with a confusing "composer not found".
    auth_cookie="sessionid",
    cookie_domain="instagram.com",
    home_url="https://www.instagram.com/",
    login_url="https://www.instagram.com/accounts/login/",
    # Instagram has shipped both a <textarea> and a contenteditable composer at
    # different times, and currently varies by rollout. Both shapes are listed,
    # specific before generic. These are researched rather than measured — run
    # `python diagnose.py --platform instagram` against a real thread to confirm
    # which one matches, and prune the rest once known.
    composer_selectors=(
        'textarea[placeholder^="Message"]',
        'div[aria-label^="Message"][contenteditable="true"]',
        'div[aria-describedby][contenteditable="true"][role="textbox"]',
        'div[contenteditable="true"][role="textbox"]',
        'textarea[aria-label^="Message"]',
    ),
    block_phrases=(
        "This account is private",
        "You can't message this account",
        "Message could not be sent",
        "Sorry, this page isn't available",
        "This content isn't available right now",
        "User not found",
        "Restricted account",
        "Your message couldn't be sent",
    ),
    # Instagram thread URLs are /direct/t/<id>. "/direct/" is listed explicitly
    # as well as "/t/" so the filter still holds if the path shape changes.
    thread_link_markers=("/direct/t/", "/direct/", "/t/"),
)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
ALL: Tuple[Platform, ...] = (MESSENGER, INSTAGRAM)

BY_KEY: Dict[str, Platform] = {platform.key: platform for platform in ALL}

#: Union of every allowed host, used by URL validation.
ALL_HOSTS: frozenset = frozenset().union(*(p.hosts for p in ALL))

#: Union of every thread-link marker. The reply reader is handed the marker set
#: for the *current* platform, but the union is the safe default when the
#: platform is unknown.
ALL_THREAD_MARKERS: Tuple[str, ...] = tuple(
    sorted({marker for p in ALL for marker in p.thread_link_markers})
)

DEFAULT: Platform = MESSENGER


def for_host(host: Optional[str]) -> Optional[Platform]:
    """Return the platform owning *host*, or ``None`` if it is not allowed."""
    if not host:
        return None
    lowered = host.lower()
    for platform in ALL:
        if platform.owns(lowered):
            return platform
    return None


def for_url(url: str) -> Optional[Platform]:
    """Return the platform a conversation *url* belongs to, or ``None``."""
    try:
        return for_host(urlparse(url).hostname)
    except ValueError:  # pragma: no cover - malformed URL
        return None


def by_key(key: str, default: Optional[Platform] = None) -> Optional[Platform]:
    """Look a platform up by its key, case-insensitively."""
    return BY_KEY.get((key or "").strip().lower(), default)


def keys() -> Tuple[str, ...]:
    """Every platform key, for CLI choices and tests."""
    return tuple(platform.key for platform in ALL)
